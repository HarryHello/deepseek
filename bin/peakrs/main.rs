// 峰谷价规则的 Rust 实现（第三个独立实现，同样拿来做对拍）。
//
// 故意不依赖任何 crate：没有 chrono、没有 chrono-tz，日期换算自己写。
// 理由有两条：
//   1) 只有 std 才能用 rustc 一条命令编译，测试里不用联网拉依赖
//   2) 中国自 1991 年起不再实行夏令时，Asia/Shanghai 恒为 UTC+8，
//      所以固定偏移 + 自算日历是安全的（本工具只服务峰谷判断，不做通用时区库）
//
// 编译与使用:
//   rustc -O bin/peakrs/main.rs -o /tmp/peakrs
//   /tmp/peakrs --at "2026-10-08 10:00"
//   echo "2026-10-08T10:00:00+08:00" | /tmp/peakrs --lines
use std::collections::{HashMap, HashSet};
use std::env;
use std::fs;
use std::io::{self, BufRead};
use std::process::exit;

/// 北京时间偏移（秒）。中国不用夏令时，固定 +8。
const CN_OFFSET: i64 = 8 * 3600;

/// 高峰时段（北京时间，左闭右开）：9:00-12:00、14:00-18:00
const WINDOWS: [(i64, i64); 2] = [(9, 12), (14, 18)];

// ---------------------------------------------------------------- 日历换算

/// Howard Hinnant 的 days_from_civil：公历日期 → 1970-01-01 起的天数
fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let mp = if m > 2 { m - 3 } else { m + 9 };
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}

/// 逆运算：天数 → 公历 (年, 月, 日)
fn civil_from_days(z: i64) -> (i64, i64, i64) {
    let z = z + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (if m <= 2 { y + 1 } else { y }, m, d)
}

fn key(y: i64, m: i64, d: i64) -> String {
    format!("{:04}-{:02}-{:02}", y, m, d)
}

// ---------------------------------------------------------------- 节假日表

#[derive(Default)]
struct Calendar {
    holidays: HashMap<String, String>,
    makeups: HashSet<String>,
}

impl Calendar {
    fn load(path: &str) -> Result<Calendar, String> {
        let mut cal = Calendar::default();
        let text = match fs::read_to_string(path) {
            Ok(t) => t,
            Err(_) => return Ok(cal), // 没表也能跑，只是节假日会当成工作日
        };
        for (i, raw) in text.lines().enumerate() {
            let line: String = raw.split('#').next().unwrap_or("").trim().to_string();
            if line.is_empty() {
                continue;
            }
            let parts: Vec<&str> = line.split_whitespace().collect();
            if parts.len() < 2 {
                return Err(format!("{}:{} 这行看不懂: {:?}", path, i + 1, raw));
            }
            match parts[1] {
                "holiday" => {
                    let name = if parts.len() > 2 {
                        parts[2..].join(" ")
                    } else {
                        "法定节假日".to_string()
                    };
                    cal.holidays.insert(parts[0].to_string(), name);
                }
                "makeup" => {
                    cal.makeups.insert(parts[0].to_string());
                }
                other => {
                    return Err(format!(
                        "{}:{} 类型只能是 holiday 或 makeup，收到 {:?}",
                        path,
                        i + 1,
                        other
                    ))
                }
            }
        }
        Ok(cal)
    }

    /// 这一天到底有没有高峰时段
    fn peak_capable(&self, y: i64, m: i64, d: i64, makeup_as_peak: bool) -> bool {
        let k = key(y, m, d);
        if self.holidays.contains_key(&k) {
            return false;
        }
        let days = days_from_civil(y, m, d);
        // 星期几：1970-01-01 是周四。按「周一=0」的约定（跟 Python 的 weekday() 一致），
        // 周四要落在 3 上，所以偏移是 +3 而不是 +4 —— 这里差一天，
        // 整个峰谷判断就会把周五当成周六。第一版就是栽在这儿的，对拍当场抓住。
        let weekday = (days + 3).rem_euclid(7);
        if weekday < 5 {
            return true;
        }
        // 调休上班的周末算不算高峰，官方没明说；默认按字面（不算）
        makeup_as_peak && self.makeups.contains(&k)
    }

    fn is_peak(&self, epoch: i64, makeup_as_peak: bool) -> bool {
        let local = epoch + CN_OFFSET;
        let days = local.div_euclid(86400);
        let sod = local.rem_euclid(86400);
        let (y, m, d) = civil_from_days(days);
        if !self.peak_capable(y, m, d, makeup_as_peak) {
            return false;
        }
        let hour = sod / 3600;
        WINDOWS.iter().any(|(s, e)| hour >= *s && hour < *e)
    }

    /// 下一次峰谷切换的时刻（epoch 秒），以及切换之后是什么时段
    fn next_switch(&self, epoch: i64, makeup_as_peak: bool) -> (i64, bool) {
        let days0 = (epoch + CN_OFFSET).div_euclid(86400);
        let mut best: Option<i64> = None;
        for offset in 0..400 {
            let days = days0 + offset;
            let (y, m, d) = civil_from_days(days);
            if !self.peak_capable(y, m, d, makeup_as_peak) {
                continue;
            }
            for (s, e) in WINDOWS.iter() {
                for hour in [*s, *e] {
                    let cand = days_from_civil(y, m, d) * 86400 + hour * 3600 - CN_OFFSET;
                    if cand > epoch && best.map_or(true, |b| cand < b) {
                        best = Some(cand);
                    }
                }
            }
            if best.is_some() && offset > 0 {
                break;
            }
        }
        let sw = best.expect("算不出下一次切换，日历数据可能有问题");
        (sw, self.is_peak(sw, makeup_as_peak))
    }
}

// ---------------------------------------------------------------- 时间文本

fn fmt_cn(epoch: i64) -> String {
    let local = epoch + CN_OFFSET;
    let (days, sod) = (local.div_euclid(86400), local.rem_euclid(86400));
    let (y, m, d) = civil_from_days(days);
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}+08:00",
        y,
        m,
        d,
        sod / 3600,
        (sod % 3600) / 60,
        sod % 60
    )
}

fn fmt_utc(epoch: i64) -> String {
    let (days, sod) = (epoch.div_euclid(86400), epoch.rem_euclid(86400));
    let (y, m, d) = civil_from_days(days);
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z",
        y,
        m,
        d,
        sod / 3600,
        (sod % 3600) / 60,
        sod % 60
    )
}

/// 解析 ISO 8601，带 ±HH:MM 偏移或 Z
fn parse_iso(text: &str) -> Option<i64> {
    let s = text.trim();
    if s.len() < 19 {
        return None;
    }
    let num = |a: usize, b: usize| s.get(a..b)?.parse::<i64>().ok();
    let (y, mo, d) = (num(0, 4)?, num(5, 7)?, num(8, 10)?);
    let (h, mi, se) = (num(11, 13)?, num(14, 16)?, num(17, 19)?);
    let rest = &s[19..];
    let offset = if rest.is_empty() || rest == "Z" {
        0
    } else {
        let sign = if rest.starts_with('-') { -1 } else { 1 };
        let hh: i64 = rest.get(1..3)?.parse().ok()?;
        let mm: i64 = rest.get(4..6)?.parse().ok()?;
        sign * (hh * 3600 + mm * 60)
    };
    Some(days_from_civil(y, mo, d) * 86400 + h * 3600 + mi * 60 + se - offset)
}

/// "--at" 用：接受 "YYYY-MM-DD HH:MM"，按北京时间理解
fn parse_human(text: &str) -> Option<i64> {
    let s = text.trim().replace('T', " ");
    let (date, clock) = s.split_once(' ').unwrap_or((s.as_str(), "00:00"));
    let d: Vec<&str> = date.split('-').collect();
    let c: Vec<&str> = clock.split(':').collect();
    if d.len() != 3 || c.len() < 2 {
        return None;
    }
    let (y, mo, dd) = (
        d[0].parse::<i64>().ok()?,
        d[1].parse::<i64>().ok()?,
        d[2].parse::<i64>().ok()?,
    );
    let (h, mi) = (c[0].parse::<i64>().ok()?, c[1].parse::<i64>().ok()?);
    Some(days_from_civil(y, mo, dd) * 86400 + h * 3600 + mi * 60 - CN_OFFSET)
}

// ---------------------------------------------------------------- 入口

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    let mut at = String::new();
    let mut holidays = String::from("data/cn-holidays.txt");
    let mut lines_mode = false;
    let mut makeup_as_peak = false;

    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--at" => {
                i += 1;
                at = args.get(i).cloned().unwrap_or_default();
            }
            "--holidays" => {
                i += 1;
                holidays = args.get(i).cloned().unwrap_or(holidays);
            }
            "--lines" => lines_mode = true,
            "--makeup-as-peak" => makeup_as_peak = true,
            other => {
                eprintln!("不认识的参数: {}", other);
                exit(2);
            }
        }
        i += 1;
    }

    let cal = match Calendar::load(&holidays) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("{}", e);
            exit(1);
        }
    };

    if lines_mode {
        let stdin = io::stdin();
        for line in stdin.lock().lines() {
            let raw = match line {
                Ok(l) => l.trim().to_string(),
                Err(_) => break,
            };
            if raw.is_empty() {
                continue;
            }
            let epoch = match parse_iso(&raw) {
                Some(e) => e,
                None => {
                    eprintln!("看不懂这个时间: {:?}", raw);
                    exit(1);
                }
            };
            let (sw, after) = cal.next_switch(epoch, makeup_as_peak);
            println!(
                "{}|{}|{}|{}",
                fmt_utc(epoch),
                if cal.is_peak(epoch, makeup_as_peak) {
                    "peak"
                } else {
                    "off-peak"
                },
                fmt_cn(sw),
                if after { "peak" } else { "off-peak" }
            );
        }
        return;
    }

    let when = if at.is_empty() {
        // 没给 --at 就用现在（Unix 纪元秒 + 本地无夏令时的假设）
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs() as i64)
            .unwrap_or(0)
    } else {
        match parse_human(&at) {
            Some(e) => e,
            None => {
                eprintln!("看不懂这个时间: {:?}（试试 2026-10-08 10:00）", at);
                exit(1);
            }
        }
    };

    let (sw, after) = cal.next_switch(when, makeup_as_peak);
    println!("{{");
    println!("  \"now\": \"{}\",", fmt_cn(when));
    println!(
        "  \"period\": \"{}\",",
        if cal.is_peak(when, makeup_as_peak) {
            "peak"
        } else {
            "off-peak"
        }
    );
    println!("  \"next_switch\": \"{}\",", fmt_cn(sw));
    println!(
        "  \"next_is\": \"{}\",",
        if after { "peak" } else { "off-peak" }
    );
    println!("  \"seconds_until\": {},", sw - when);
    println!("  \"holidays_loaded\": {},", cal.holidays.len());
    println!("  \"makeup_as_peak\": {},", makeup_as_peak);
    println!("  \"implementation\": \"rust\"");
    println!("}}");
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 周一 = 0 的约定（跟 Python 的 date.weekday() 对齐）。
    /// 这条错了会连带把周五当周六，第一版就是这里翻的车。
    #[test]
    fn weekday_convention_is_monday_zero() {
        assert_eq!((days_from_civil(1970, 1, 1) + 3).rem_euclid(7), 3); // 周四
        assert_eq!((days_from_civil(2026, 10, 8) + 3).rem_euclid(7), 3); // 周四
        assert_eq!((days_from_civil(2026, 10, 9) + 3).rem_euclid(7), 4); // 周五
        assert_eq!((days_from_civil(2026, 10, 11) + 3).rem_euclid(7), 6); // 周日
        assert_eq!((days_from_civil(2026, 10, 12) + 3).rem_euclid(7), 0); // 周一
    }

    #[test]
    fn civil_days_roundtrip() {
        for &(y, m, d) in &[
            (1970, 1, 1),
            (2000, 2, 29),
            (2024, 2, 29),
            (2026, 2, 28),
            (2026, 3, 1),
            (2026, 10, 8),
            (2027, 12, 31),
        ] {
            assert_eq!(civil_from_days(days_from_civil(y, m, d)), (y, m, d));
        }
    }

    #[test]
    fn parse_iso_handles_offsets() {
        let utc = parse_iso("2026-10-08T02:00:00Z").unwrap();
        let cn = parse_iso("2026-10-08T10:00:00+08:00").unwrap();
        assert_eq!(utc, cn, "同一时刻的两种写法必须解析成同一个点");
        assert_eq!(fmt_utc(utc), "2026-10-08T02:00:00Z");
        assert_eq!(fmt_cn(cn), "2026-10-08T10:00:00+08:00");
    }
}
