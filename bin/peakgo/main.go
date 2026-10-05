// 峰谷价规则的 Go 实现。
//
// 这份代码是为了跟 bin/peak.py 对拍而写的：同一套规则、两种语言，
// 喂同样的时间点，结果必须一字不差。对不上的时候，那个不一致就是 bug。
//
// 用法:
//
//	go run . --at "2026-10-08 10:00"
//	echo "2026-10-08T10:00:00+08:00" | go run . --lines
package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
	_ "time/tzdata" // 把时区数据编进二进制，免得换台机器就找不到 Asia/Shanghai
)

var (
	cn      = mustLoad("Asia/Shanghai")
	utc     = time.UTC
	windows = []struct{ start, end int }{{9, 12}, {14, 18}} // 北京时间，左闭右开
)

func mustLoad(name string) *time.Location {
	loc, err := time.LoadLocation(name)
	if err != nil {
		panic(err)
	}
	return loc
}

type calendar struct {
	holidays map[string]string // 2026-10-01 -> 国庆节
	makeups  map[string]bool
}

func loadCalendar(path string) (*calendar, error) {
	cal := &calendar{holidays: map[string]string{}, makeups: map[string]bool{}}
	data, err := os.ReadFile(path)
	if err != nil {
		if os.IsNotExist(err) {
			return cal, nil // 没有节假日表也能跑，只是节假日那几天会算成工作日
		}
		return nil, err
	}
	for i, raw := range strings.Split(string(data), "\n") {
		line := strings.TrimSpace(strings.SplitN(raw, "#", 2)[0])
		if line == "" {
			continue
		}
		parts := strings.Fields(line)
		if len(parts) < 2 {
			return nil, fmt.Errorf("%s:%d 这行看不懂: %q", path, i+1, raw)
		}
		name := ""
		if len(parts) > 2 {
			name = strings.Join(parts[2:], " ")
		}
		switch parts[1] {
		case "holiday":
			if name == "" {
				name = "法定节假日"
			}
			cal.holidays[parts[0]] = name
		case "makeup":
			cal.makeups[parts[0]] = true
		default:
			return nil, fmt.Errorf("%s:%d 类型只能是 holiday 或 makeup，收到 %q", path, i+1, parts[1])
		}
	}
	return cal, nil
}

func (c *calendar) peakCapable(day time.Time, makeupAsPeak bool) bool {
	key := day.Format("2006-01-02")
	if _, ok := c.holidays[key]; ok {
		return false
	}
	if wd := day.Weekday(); wd != time.Saturday && wd != time.Sunday {
		return true
	}
	return makeupAsPeak && c.makeups[key]
}

func (c *calendar) isPeak(t time.Time, makeupAsPeak bool) bool {
	local := t.In(cn)
	if !c.peakCapable(local, makeupAsPeak) {
		return false
	}
	h := local.Hour()
	for _, w := range windows {
		if h >= w.start && h < w.end {
			return true
		}
	}
	return false
}

func (c *calendar) nextSwitch(t time.Time, makeupAsPeak bool) (time.Time, bool) {
	local := t.In(cn)
	var best time.Time
	for offset := 0; offset < 400; offset++ {
		day := local.AddDate(0, 0, offset)
		y, m, d := day.Date()
		midnight := time.Date(y, m, d, 0, 0, 0, 0, cn)
		if !c.peakCapable(midnight, makeupAsPeak) {
			continue
		}
		for _, w := range windows {
			for _, h := range []int{w.start, w.end} {
				cand := time.Date(y, m, d, h, 0, 0, 0, cn)
				if cand.After(t) && (best.IsZero() || cand.Before(best)) {
					best = cand
				}
			}
		}
		if !best.IsZero() && offset > 0 {
			break
		}
	}
	return best, c.isPeak(best, makeupAsPeak)
}

func parseWhen(text string, loc *time.Location) (time.Time, error) {
	text = strings.TrimSpace(text)
	for _, layout := range []string{"2006-01-02 15:04:05", "2006-01-02T15:04:05", "2006-01-02 15:04", "2006-01-02T15:04", "2006-01-02"} {
		if t, err := time.ParseInLocation(layout, text, loc); err == nil {
			return t, nil
		}
	}
	return time.Time{}, fmt.Errorf("看不懂这个时间: %q", text)
}

func main() {
	at := flag.String("at", "", "查某个时刻，如 '2026-10-08 10:00'")
	holidays := flag.String("holidays", "", "节假日表路径，默认 ../data/cn-holidays.txt")
	lines := flag.Bool("lines", false, "从 stdin 读 ISO 时间，每行输出 时间|时段|下次切换")
	makeupAsPeak := flag.Bool("makeup-as-peak", false, "把调休上班的周末也算高峰")
	flag.Parse()

	path := *holidays
	if path == "" {
		exe, _ := os.Executable()
		path = filepath.Join(filepath.Dir(exe), "..", "..", "data", "cn-holidays.txt")
	}
	cal, err := loadCalendar(path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}

	if *lines {
		scanner := bufio.NewScanner(os.Stdin)
		for scanner.Scan() {
			raw := strings.TrimSpace(scanner.Text())
			if raw == "" {
				continue
			}
			t, err := time.Parse(time.RFC3339, raw)
			if err != nil {
				fmt.Fprintln(os.Stderr, err)
				os.Exit(1)
			}
			sw, after := cal.nextSwitch(t, *makeupAsPeak)
			period := "off-peak"
			if cal.isPeak(t, *makeupAsPeak) {
				period = "peak"
			}
			next := "peak"
			if !after {
				next = "off-peak"
			}
			fmt.Printf("%s|%s|%s|%s\n",
				t.UTC().In(utc).Format(time.RFC3339), period,
				sw.In(cn).Format(time.RFC3339), next)
		}
		return
	}

	when := time.Now().In(cn)
	if *at != "" {
		when, err = parseWhen(*at, cn)
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
	}
	sw, after := cal.nextSwitch(when, *makeupAsPeak)
	period := "off-peak"
	if cal.isPeak(when, *makeupAsPeak) {
		period = "peak"
	}
	next := "peak"
	if !after {
		next = "off-peak"
	}
	out := map[string]any{
		"now":             when.In(cn).Format(time.RFC3339),
		"period":          period,
		"next_switch":     sw.In(cn).Format(time.RFC3339),
		"next_is":         next,
		"seconds_until":   int(sw.Sub(when).Seconds()),
		"holidays_loaded": len(cal.holidays),
		"makeup_as_peak":  *makeupAsPeak,
		"implementation":  "go",
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	enc.SetEscapeHTML(false)
	_ = enc.Encode(out)
}
