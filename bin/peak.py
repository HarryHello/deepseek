#!/usr/bin/env python3
"""DeepSeek 峰谷价时段计算器。

别再拿纸笔算人家什么时候便宜了。

规则（官方原文）：
    北京时间周一至周五（不含中国法定节假日）9:00-12:00、14:00-18:00 为高峰时段；
    其余时段，包括周末及中国法定节假日全天均为空闲时段。
    空闲时段价格为高峰时段价格的一半。
    —— https://api-docs.deepseek.com/zh-cn/quick_start/pricing
    来源与最近核对日期记在 data/facts.json 里（`make facts` 能看），别在这里写死日期。

节假日表放在 data/cn-holidays.txt，每年国务院发通知以后要更新那份文件。

用法:
    python3 bin/peak.py                      # 现在是什么时段
    python3 bin/peak.py --at "2026-10-08 10:00"
    python3 bin/peak.py --next 4             # 接下来四次切换
    python3 bin/peak.py --month              # 这个月的峰谷日历
    python3 bin/peak.py --month 2027-02      # 指定月份
    python3 bin/peak.py --cheapest 3         # 未来两天里最便宜的连续三小时
    python3 bin/peak.py --model pro          # 换一个模型看价格
    python3 bin/peak.py --tz UTC             # 用 UTC 显示
    python3 bin/peak.py --json               # 给脚本用
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

CN = ZoneInfo("Asia/Shanghai")
REPO = Path(__file__).resolve().parent.parent
DEFAULT_HOLIDAY_FILE = REPO / "data" / "cn-holidays.txt"
PRICING_URL = "https://api-docs.deepseek.com/zh-cn/quick_start/pricing"

# 高峰时段（北京时间）；区间左闭右开
PEAK_WINDOWS: tuple[tuple[time, time], ...] = (
    (time(9, 0), time(12, 0)),
    (time(14, 0), time(18, 0)),
)

# 每个模型：(名称, 空闲价, 高峰价)，单位 元 / 百万 tokens
PRICES: dict[str, dict] = {
    "flash": {
        "label": "deepseek-flash",
        "rows": (
            ("缓存命中输入", 0.02, 0.04),
            ("缓存未命中输入", 1.0, 2.0),
            ("输出", 4.0, 8.0),
        ),
    },
    "pro": {
        "label": "deepseek-v4-pro",
        "rows": (
            ("缓存命中输入", 0.15, 0.30),
            ("缓存未命中输入", 4.5, 9.0),
            ("输出", 13.5, 27.0),
        ),
    },
}

WEEKDAYS = "一二三四五六日"


# ---------------------------------------------------------------- 日历


@dataclass(frozen=True)
class Calendar:
    """中国的法定节假日与调休上班日。"""

    holidays: frozenset[date] = frozenset()
    makeups: frozenset[date] = frozenset()
    names: dict[date, str] = field(default_factory=dict, compare=False)
    source: str = ""

    @property
    def years(self) -> frozenset[int]:
        return frozenset(d.year for d in self.holidays | self.makeups)

    def peak_capable(self, day: date, makeup_as_peak: bool = False) -> bool:
        """这一天到底有没有高峰时段。"""
        if day in self.holidays:
            return False
        if day.weekday() < 5:
            return True
        # 调休上班日：官方只写了「周一至周五」，周末补班算不算高峰其实没明说，
        # 默认按字面处理（不算），想要另一种解释就 --makeup-as-peak
        return makeup_as_peak and day in self.makeups

    def is_peak(self, when: datetime, makeup_as_peak: bool = False) -> bool:
        # 峰谷窗口是按北京时间定的，所以内部一律先换算到北京，别拿显示时区的钟点去比
        local = when.astimezone(CN)
        if not self.peak_capable(local.date(), makeup_as_peak):
            return False
        clock = local.timetz().replace(tzinfo=None)
        return any(start <= clock < end for start, end in PEAK_WINDOWS)

    def note(self, when: datetime, makeup_as_peak: bool = False) -> str:
        """为什么是现在这个时段。"""
        local = when.astimezone(CN)
        day = local.date()
        if day in self.holidays:
            return f"{self.names.get(day, '法定节假日')}：法定节假日全天按空闲时段计费"
        if day.weekday() >= 5:
            if makeup_as_peak and day in self.makeups:
                return "调休上班日，按工作日算"
            return "周末：全天按空闲时段计费"
        if local.timetz().replace(tzinfo=None) < PEAK_WINDOWS[0][0]:
            return "工作日，但还没到 9:00"
        return "工作日的 9:00-12:00 / 14:00-18:00"

    def next_switch(
        self, when: datetime, makeup_as_peak: bool = False
    ) -> tuple[datetime, bool]:
        """下一次峰谷切换的时刻（北京时间），以及切换之后是什么时段。"""
        local = when.astimezone(CN)
        best: datetime | None = None
        for offset in range(0, 400):
            day = local.date() + timedelta(days=offset)
            if not self.peak_capable(day, makeup_as_peak):
                continue
            for start, end in PEAK_WINDOWS:
                for clock in (start, end):
                    candidate = datetime.combine(day, clock, tzinfo=CN)
                    if candidate > when and (best is None or candidate < best):
                        best = candidate
            if best is not None and offset > 0:
                break
        if best is None:  # 理论上不会发生，除非日历整个坏掉
            raise RuntimeError("算不出下一次切换，日历数据可能有问题")
        return best, self.is_peak(best, makeup_as_peak)


def load_calendar(path: Path = DEFAULT_HOLIDAY_FILE) -> Calendar:
    """读节假日表。格式：日期 类型 名称，`#` 开头是注释。"""
    if not path.exists():
        return Calendar(source=str(path))
    holidays: set[date] = set()
    makeups: set[date] = set()
    names: dict[date, str] = {}
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split(None, 2)
        if len(parts) < 2:
            raise ValueError(f"{path}:{lineno} 这行看不懂：{raw!r}")
        day = date.fromisoformat(parts[0])
        kind = parts[1].lower()
        name = parts[2].strip() if len(parts) > 2 else ""
        if kind == "holiday":
            holidays.add(day)
            names[day] = name or "法定节假日"
        elif kind == "makeup":
            makeups.add(day)
            names[day] = name or "调休上班"
        else:
            raise ValueError(f"{path}:{lineno} 类型只能是 holiday 或 makeup，收到 {kind!r}")
    return Calendar(frozenset(holidays), frozenset(makeups), names, str(path))


# ---------------------------------------------------------------- 时间


def parse_when(text: str, tz: ZoneInfo) -> datetime:
    s = text.strip()
    if s in ("now", "现在", ""):
        return datetime.now(tz)
    try:
        parsed = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%H:%M:%S", "%H:%M"):
            try:
                clock = datetime.strptime(s, fmt).time()
            except ValueError:
                continue
            return datetime.combine(datetime.now(tz).date(), clock, tzinfo=tz)
        raise SystemExit(f"看不懂这个时间：{text!r}（试试 2026-10-08 10:00 或者 10:00）")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed


def human_delta(seconds: float) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days} 天 {hours} 小时 {minutes} 分"
    if hours:
        return f"{hours} 小时 {minutes} 分"
    return f"{minutes} 分"


def stamp(when: datetime) -> str:
    return f"{when:%Y-%m-%d %H:%M}（周{WEEKDAYS[when.weekday()]}）"


# ---------------------------------------------------------------- 输出

RESET = "\033[0m"
GREEN = "\033[38;5;42m"
ORANGE = "\033[38;5;208m"
DIM = "\033[38;5;245m"
BOLD = "\033[1m"

USE_COLOR = True


def c(text: str, color: str) -> str:
    return f"{color}{text}{RESET}" if USE_COLOR else text


def width(text: str) -> int:
    """屏幕上的宽度：中日韩文字算两格。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def pad(text: str, target: int, align: str = "left") -> str:
    gap = max(0, target - width(text))
    return (" " * gap + text) if align == "right" else (text + " " * gap)


def price_table(model: str, peak_now: bool) -> str:
    info = PRICES[model]
    label_w = 18
    lines = [f"  {c(info['label'], BOLD)}（元 / 百万 tokens）", ""]
    lines.append(
        "    " + pad("", label_w) + pad("空闲价", 10, "right")
        + pad("高峰价", 10, "right") + pad("现在", 9, "right")
    )
    for name, off, on in info["rows"]:
        current = on if peak_now else off
        lines.append(
            "    " + pad(name, label_w)
            + f"{off:>10.2f}" + f"{on:>10.2f}" + f"{current:>9.2f}"
        )
    return "\n".join(lines)


def render_status(when: datetime, cal: Calendar, model: str, makeup_as_peak: bool) -> str:
    peak = cal.is_peak(when, makeup_as_peak)
    switch, peak_after = cal.next_switch(when, makeup_as_peak)
    switch = switch.astimezone(when.tzinfo)
    gap = human_delta((switch - when).total_seconds())

    state = c("高峰时段（全价）", ORANGE) if peak else c("空闲时段（半价）", GREEN)
    zone = "北京时间" if when.tzinfo == CN else f"时区 {when.tzname()}"
    out = [
        f"🐋 {c('DeepSeek 峰谷价', BOLD)}  {stamp(when)}  {zone}",
        "",
        f"  当前   {state}",
        f"  依据   {cal.note(when, makeup_as_peak)}",
        f"  下次   {stamp(switch)} 转 {'高峰' if peak_after else '空闲'}（还有 {gap}）",
        "",
        price_table(model, peak),
    ]
    year = when.astimezone(CN).year
    if year not in cal.years:
        out += [
            "",
            c(f"  ⚠ 节假日表里没有 {year} 年的数据，节假日那几天可能算错。", ORANGE),
            c(f"    更新 {cal.source or DEFAULT_HOLIDAY_FILE.name} 就好。", DIM),
        ]
    return "\n".join(out)


def render_switches(when: datetime, cal: Calendar, count: int, makeup_as_peak: bool) -> str:
    lines = [f"接下来的 {count} 次切换：", ""]
    cursor = when
    for _ in range(count):
        switch, peak_after = cal.next_switch(cursor, makeup_as_peak)
        shown = switch.astimezone(when.tzinfo)
        gap = human_delta((switch - cursor).total_seconds())
        mark = c("转高峰", ORANGE) if peak_after else c("转空闲", GREEN)
        lines.append(f"  {stamp(shown)}  {mark}   （距上一个节点 {gap}）")
        cursor = switch
    return "\n".join(lines)


def peak_minutes(cal: Calendar, start: datetime, minutes: int,
                 makeup_as_peak: bool) -> int:
    """从 start 开始这 minutes 分钟里，有多少分钟是高峰。"""
    total = 0
    cursor = start
    for _ in range(minutes):
        if cal.is_peak(cursor, makeup_as_peak):
            total += 1
        cursor += timedelta(minutes=1)
    return total


def window_cost(cal: Calendar, start: datetime, minutes: int,
                makeup_as_peak: bool) -> tuple[float, int]:
    """这段连续时间的价格当量（单位：小时全价）和其中高峰的分钟数。"""
    peak = peak_minutes(cal, start, minutes, makeup_as_peak)
    return (peak + (minutes - peak) * 0.5) / 60, peak


def cheapest_window(cal: Calendar, when: datetime, hours: float,
                    makeup_as_peak: bool = False,
                    step_minutes: int = 30, horizon_hours: int = 48) -> dict:
    """未来 horizon 小时里，最便宜的连续 hours 小时从哪儿开始。

    每 step_minutes 分钟试一个开始时间——不追求数学上的最优，
    只求「比人肉挑的强」，而且能一眼看懂。
    """
    minutes = int(round(hours * 60))
    if minutes <= 0:
        raise ValueError("时长要大于 0")
    if minutes > horizon_hours * 60:
        raise ValueError(f"最多只能找 {horizon_hours} 小时以内的窗口")

    base = when.replace(second=0, microsecond=0)
    # 从下一个整半点开始试，别推荐「十分钟后」这种来不及收拾的时间
    base += timedelta(minutes=step_minutes - base.minute % step_minutes)
    horizon = base + timedelta(hours=horizon_hours)

    # 一分钟一分钟地把「价格当量」累加成前缀和，之后每段窗口就是一次减法
    prefix = [0.0]
    cursor = base
    while cursor < horizon:
        prefix.append(prefix[-1] + (1.0 if cal.is_peak(cursor, makeup_as_peak) else 0.5))
        cursor += timedelta(minutes=1)

    best: dict | None = None
    slots = (horizon - base - timedelta(minutes=minutes)).total_seconds() // 60
    for offset in range(0, int(slots) + 1, step_minutes):
        start = base + timedelta(minutes=offset)
        cost = (prefix[offset + minutes] - prefix[offset]) / 60
        if best is None or cost < best["cost"] - 1e-9:
            best = {
                "start": start,
                "end": start + timedelta(minutes=minutes),
                "cost": cost,
                "peak_minutes": peak_minutes(cal, start, minutes, makeup_as_peak),
                "minutes": minutes,
            }
    return best


def render_cheapest(when: datetime, cal: Calendar, hours: float,
                    makeup_as_peak: bool) -> str:
    got = cheapest_window(cal, when, hours, makeup_as_peak)
    start, end = got["start"].astimezone(when.tzinfo), got["end"].astimezone(when.tzinfo)
    peak_min = got["peak_minutes"]
    off_min = got["minutes"] - peak_min
    full = got["minutes"] / 60
    saved = full - got["cost"]
    lines = [
        f"🐋 接下来 48 小时里，最便宜的连续 {fmt_hours(hours)}",
        "",
        f"  开始   {stamp(start)}",
        f"  结束   {stamp(end)}",
        f"  构成   高峰 {peak_min} 分钟 / 空闲 {off_min} 分钟",
        f"  花费   相当于 {got['cost']:.2f} 小时全价"
        f"（全靠高峰要 {full:.2f} 小时）",
    ]
    if saved > 0:
        lines.append(f"  省下   {saved:.2f} 小时全价 ≈ 省 {(saved / full) * 100:.0f}%")
    else:
        lines.append("  说明   这段时间本来就没有空闲时段，挑哪天都一样。")
    return "\n".join(lines)


def fmt_hours(hours: float) -> str:
    if float(hours).is_integer():
        return f"{int(hours)} 小时"
    return f"{hours:g} 小时"


def parse_month(text: str, today: date) -> tuple[int, int]:
    """把 'YYYY-MM' 解析成 (年, 月)；空串表示今天所在的月份。"""
    s = text.strip()
    if not s:
        return today.year, today.month
    try:
        parsed = datetime.strptime(s, "%Y-%m").date()
    except ValueError:
        raise SystemExit(f"看不懂这个月份：{text!r}（要写成 2027-02 这样）")
    return parsed.year, parsed.month


def peak_minutes_per_day() -> int:
    """一个有高峰时段的普通日子，全价一共多少分钟。"""
    return sum((end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
               for start, end in PEAK_WINDOWS)


def render_month(
    when: datetime, cal: Calendar, year: int, month: int, makeup_as_peak: bool
) -> str:
    """一个月的峰谷日历：哪几天要早起上峰时，一眼看完。"""
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    days = (nxt - first).days

    peak_days: list[date] = []
    cells = ["   "] * first.weekday()
    grid: list[str] = []
    for i in range(1, days + 1):
        day = date(year, month, i)
        if day in cal.holidays:
            mark, color = "*", GREEN
        elif cal.peak_capable(day, makeup_as_peak):
            mark, color = " ", ORANGE
            peak_days.append(day)
        else:
            mark, color = ("+" if day in cal.makeups else " "), GREEN
        cells.append(c(f"{i:2d}{mark}", color))
        if len(cells) == 7:
            grid.append("  " + "  ".join(cells))
            cells = []
    if cells:
        grid.append("  " + "  ".join(cells + ["   "] * (7 - len(cells))))

    head = "  " + "  ".join(pad(w, 3, "right") for w in WEEKDAYS)
    minutes = len(peak_days) * peak_minutes_per_day()
    hours = f"{minutes // 60} 小时" + (f" {minutes % 60} 分" if minutes % 60 else "")
    today = when.astimezone(CN).date()

    out = [f"🐋 {c(f'{year} 年 {month} 月', BOLD)} · 峰谷日历   （北京时间）", ""]
    out.append(c(head, DIM))
    out += grid
    out += [
        "",
        f"  {c('橙色', ORANGE)} = 有高峰时段（全价）   "
        f"{c('绿色', GREEN)} = 全天半价   * 法定节假日   + 调休上班日",
        f"  这个月 {len(peak_days)} 天有峰时，一共 {hours} 全价；"
        f"其余 {days - len(peak_days)} 天全天半价。",
    ]
    if today.year == year and today.month == month:
        state = "有高峰时段" if cal.peak_capable(today, makeup_as_peak) else "全天半价"
        out.append(f"  今天 {today.month}-{today.day}（周{WEEKDAYS[today.weekday()]}）· {state}")
    if year not in cal.years:
        out += [
            "",
            c(f"  ⚠ 节假日表里没有 {year} 年的数据，节假日那几天可能算错。", ORANGE),
            c(f"    更新 {cal.source or DEFAULT_HOLIDAY_FILE.name} 就好。", DIM),
        ]
    return "\n".join(out)


def month_as_json(
    cal: Calendar, year: int, month: int, makeup_as_peak: bool
) -> str:
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    days = [
        {
            "date": d.isoformat(),
            "weekday": f"周{WEEKDAYS[d.weekday()]}",
            "peak_capable": cal.peak_capable(d, makeup_as_peak),
            "holiday": cal.names.get(d),
            "makeup_workday": d in cal.makeups,
        }
        for d in (first + timedelta(days=i) for i in range((nxt - first).days))
    ]
    return json.dumps(
        {
            "month": f"{year:04d}-{month:02d}",
            "timezone": "Asia/Shanghai",
            "peak_days": sum(1 for d in days if d["peak_capable"]),
            "peak_minutes_per_day": peak_minutes_per_day(),
            "days": days,
        },
        ensure_ascii=False,
        indent=2,
    )


def as_json(when: datetime, cal: Calendar, model: str, makeup_as_peak: bool) -> str:
    peak = cal.is_peak(when, makeup_as_peak)
    switch, peak_after = cal.next_switch(when, makeup_as_peak)
    info = PRICES[model]
    return json.dumps(
        {
            "now": when.isoformat(),
            "timezone": str(when.tzinfo),
            "peak": peak,
            "period": "peak" if peak else "off-peak",
            "reason": cal.note(when, makeup_as_peak),
            "next_switch": switch.astimezone(when.tzinfo).isoformat(),
            "next_is_peak": peak_after,
            "seconds_until_switch": int((switch - when).total_seconds()),
            "model": info["label"],
            "prices": {
                name: {"off_peak": off, "peak": on, "now": on if peak else off}
                for name, off, on in info["rows"]
            },
            "pricing_source": PRICING_URL,
        },
        ensure_ascii=False,
        indent=2,
    )


# ---------------------------------------------------------------- 入口


def main(argv: list[str] | None = None) -> int:
    global USE_COLOR

    parser = argparse.ArgumentParser(description="DeepSeek 峰谷价时段计算器")
    parser.add_argument("--at", metavar="WHEN", help="查某个时刻，如 '2026-10-08 10:00' 或 '10:00'")
    parser.add_argument("--tz", default="Asia/Shanghai", help="显示用的时区，默认 Asia/Shanghai")
    parser.add_argument("--model", choices=sorted(PRICES), default="flash", help="看哪个模型的价格")
    parser.add_argument("--next", type=int, default=0, metavar="N", help="列出接下来 N 次切换")
    parser.add_argument("--month", nargs="?", const="", default=None, metavar="YYYY-MM",
                        help="看某个整月的峰谷日历（不给月份＝这个月）")
    parser.add_argument("--cheapest", type=float, metavar="HOURS",
                        help="未来 48 小时里，最便宜的连续 HOURS 小时")
    parser.add_argument("--holidays", type=Path, default=DEFAULT_HOLIDAY_FILE, help="自定义节假日表")
    parser.add_argument("--makeup-as-peak", action="store_true",
                        help="把调休上班的周末也算高峰（官方没明说，默认不算）")
    parser.add_argument("--json", action="store_true", help="输出 JSON，给脚本用")
    parser.add_argument("--no-color", action="store_true", help="关掉颜色")
    args = parser.parse_args(argv)

    if args.no_color or not sys.stdout.isatty():
        USE_COLOR = False

    try:
        tz = ZoneInfo(args.tz)
    except Exception:
        raise SystemExit(f"不认识的时区：{args.tz}")
    try:
        cal = load_calendar(args.holidays)
    except ValueError as exc:
        raise SystemExit(str(exc))

    when = parse_when(args.at, tz) if args.at else datetime.now(tz)

    if args.cheapest is not None:
        try:
            print(render_cheapest(when, cal, args.cheapest, args.makeup_as_peak))
        except ValueError as exc:
            raise SystemExit(str(exc))
    elif args.month is not None:
        today = when.astimezone(CN).date()
        year, month = parse_month(args.month, today)
        if args.json:
            print(month_as_json(cal, year, month, args.makeup_as_peak))
        else:
            print(render_month(when, cal, year, month, args.makeup_as_peak))
    elif args.json:
        print(as_json(when, cal, args.model, args.makeup_as_peak))
    elif args.next > 0:
        print(render_switches(when, cal, args.next, args.makeup_as_peak))
    else:
        print(render_status(when, cal, args.model, args.makeup_as_peak))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
