#!/usr/bin/env python3
"""今天的速览：什么日子、现在贵不贵、今天还剩多少峰时、哪两小时最划算。

比一个个敲 `peak.py` / `facts.py` 省事，早上想「今天什么时候干活」时看这一屏就够。

    python3 bin/today.py
    python3 bin/today.py --at "2026-10-05 10:00"   # 看看别的日子长什么样

只读、不联网、不花钱。
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import facts as facts_mod  # noqa: E402
import peak  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WEEKDAYS = "一二三四五六日"


def _lunar_table(year: int) -> dict[str, tuple[str, str]]:
    """读一年的农历表（date → (农历, 节气)）；表不在就返回空。

    表在 data/lunar-YYYY.tsv（calendar/gen_lunar.py 生成，2026 / 2027 两年）。
    """
    path = ROOT / "data" / f"lunar-{year}.tsv"
    if not path.is_file():
        return {}
    table: dict[str, tuple[str, str]] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw.strip():
            parts = raw.split("\t")
            table[parts[0]] = (parts[1], parts[2] if len(parts) > 2 else "")
    return table


def _lunar_month(day) -> str | None:
    """最近的「某月」那一行——表里只有初一写月份，别的日子要倒回去找。"""
    best = None
    for year in (day.year - 1, day.year):
        rows = _lunar_table(year)
        for raw in sorted(rows):
            that = date(year, int(raw[:2]), int(raw[3:]))
            if that > day:
                break
            label = rows[raw][0]
            if label.endswith("月"):
                best = label
    return best


def lunar_line(day) -> str | None:
    """今天的农历 + 下一个节气（往后最多看 31 天）。没有这一年的表就 None。"""
    table = _lunar_table(day.year)
    key = f"{day.month:02d}-{day.day:02d}"
    if key not in table:
        return None
    label, term = table[key]
    if not label.endswith("月"):
        month = _lunar_month(day)
        if month:
            label = month + label
    if term:
        return f"农历{label} · 今日{term}"
    # 往后的第一个节气：年末那几个要跨到下一年去找
    for year in (day.year, day.year + 1):
        rows = _lunar_table(year)
        for raw in sorted(rows):
            that = date(year, int(raw[:2]), int(raw[3:]))
            if that <= day:
                continue
            t = rows[raw][1]
            if t:
                delta = (that - day).days
                if delta <= 31:
                    return f"农历{label} · 下一个节气：{t}（{delta} 天后）"
                return f"农历{label}"
    return f"农历{label}"


def day_kind(cal: peak.Calendar, day) -> str:
    """今天是什么日子，人话版。"""
    if day in cal.holidays:
        return f"{cal.names.get(day, '法定节假日')}假期 · 全天半价"
    if day.weekday() >= 5:
        if day in cal.makeups:
            return "调休上班日 · 按周末算（全天半价）"
        return "周末 · 全天半价"
    return "工作日 · 高峰 9:00-12:00 / 14:00-18:00"


def peak_minutes_left(cal: peak.Calendar, when: datetime, makeup: bool = False) -> int:
    """从 now 到今晚 24:00，还有多少分钟是高峰。"""
    local = when.astimezone(peak.CN)
    end = datetime.combine(local.date() + timedelta(days=1), time(0, 0), tzinfo=peak.CN)
    cursor = local.replace(second=0, microsecond=0)
    total = 0
    while cursor < end:
        if cal.is_peak(cursor, makeup):
            total += 1
        cursor += timedelta(minutes=1)
    return total


def fmt_minutes(total: int) -> str:
    hours, minutes = divmod(total, 60)
    if hours and minutes:
        return f"{hours} 小时 {minutes} 分"
    if hours:
        return f"{hours} 小时"
    return f"{minutes} 分"


def ledger_line(today) -> str:
    try:
        data = facts_mod.load_facts()
    except (FileNotFoundError, ValueError):
        return "台账：读不出来"
    due = 0
    for fact in data["facts"]:
        _, _, needs = facts_mod.fact_state(fact, today)
        due += needs
    fresh = len(data["facts"]) - due
    if due:
        return f"台账：{fresh} 条新鲜，{due} 条该复核了（跑 make facts 看）"
    return f"台账：{fresh} 条全在复核周期内"


def year_missing(cal: peak.Calendar, when: datetime) -> int | None:
    """今天所在的年份，节假日表里有没有？没有就返回那个年份。"""
    year = when.astimezone(peak.CN).year
    return None if year in cal.years else year


def render(when: datetime, cal: peak.Calendar) -> str:
    local = when.astimezone(peak.CN)
    day = local.date()
    is_peak = cal.is_peak(when)
    switch, after = cal.next_switch(when)
    gap = peak.human_delta((switch - when).total_seconds())
    left = peak_minutes_left(cal, when)
    cheap = peak.cheapest_window(cal, when, 2)

    lines = [
        f"🐋 今天：{day.year} 年 {day.month} 月 {day.day} 日"
        f"（周{WEEKDAYS[day.weekday()]}）",
        f"   {day_kind(cal, day)}",
        *([f"   {lunar}"] if (lunar := lunar_line(day)) else []),
        "",
        f"   现在　{'峰时（全价）' if is_peak else '谷时（半价）'}"
        f" · 距转{'谷' if is_peak else '峰'}还有 {gap}",
        f"   峰时　今天还剩 {fmt_minutes(left)}"
        + ("（已经没有了）" if left == 0 else ""),
        f"   划算　{cheap['start']:%H:%M}-{cheap['end']:%H:%M}"
        f" 连续 2 小时，全价 {cheap['cost']:.2f} 小时",
        "",
        f"   {ledger_line(day)}",
    ]
    missing = year_missing(cal, when)
    if missing is not None:
        lines += [
            "",
            f"   ⚠ 节假日表里没有 {missing} 年的数据，节假日那几天可能算错。",
            f"     更新 data/cn-holidays.txt 再跑 make sync-holidays。",
        ]
    return "\n".join(lines)


def render_oneline(when: datetime, cal: peak.Calendar) -> str:
    """塞进状态栏的一行。"""
    local = when.astimezone(peak.CN)
    day = local.date()
    is_peak = cal.is_peak(when)
    switch, after = cal.next_switch(when)
    gap = peak.human_delta((switch - when).total_seconds())
    left = peak_minutes_left(cal, when)
    tail = f" · 今天还剩 {fmt_minutes(left)}峰时" if left else ""
    missing = year_missing(cal, when)
    warn = f" ⚠ {missing} 年数据未更新" if missing is not None else ""
    return (
        f"{local:%m-%d} 周{WEEKDAYS[local.weekday()]} · "
        f"{'峰时' if is_peak else '谷时'}"
        f"（距转{'谷' if is_peak else '峰'} {gap}）{tail}{warn}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="今天的速览")
    parser.add_argument("--at", metavar="WHEN", help="查某个时刻，如 '2026-10-05 10:00'")
    parser.add_argument("--tz", default="Asia/Shanghai", help="显示用的时区")
    parser.add_argument("--oneline", action="store_true", help="只打一行，适合塞进状态栏")
    args = parser.parse_args(argv)

    cal = peak.load_calendar()
    tz = ZoneInfo(args.tz)
    when = peak.parse_when(args.at, tz) if args.at else datetime.now(tz)
    print(render_oneline(when, cal) if args.oneline else render(when, cal))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
