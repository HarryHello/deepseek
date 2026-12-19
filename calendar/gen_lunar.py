#!/usr/bin/env python3
"""生成 lunar-2027.tsv：2027 年每天的农历 + 节气。

平时不用重新跑：结果已经固化在仓库里（lunar-2027.tsv）。
只有想给别的年份再做一份时才需要——需要装第三方库：

    uv run --with lunar_python python3 gen_lunar.py 2027

输出三列：MM-DD <TAB> 农历 <TAB> 节气（没有就空着）
"""
from __future__ import annotations

import datetime
import sys
from pathlib import Path

from lunar_python import Solar

MONTHS = ["", "正月", "二月", "三月", "四月", "五月", "六月",
          "七月", "八月", "九月", "十月", "冬月", "腊月"]
DIGITS = "一二三四五六七八九十"


def day_name(d: int) -> str:
    if d <= 10:
        return "初" + DIGITS[d - 1]
    if d < 20:
        return "十" + DIGITS[d - 11]
    if d == 20:
        return "二十"
    if d < 30:
        return "廿" + DIGITS[d - 21]
    return "三十"


def lunar_label(lunar) -> str:
    if lunar.getDay() == 1:
        month = lunar.getMonth()
        return ("闰" if month < 0 else "") + MONTHS[abs(month)]
    return day_name(lunar.getDay())


def main() -> None:
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2027
    rows = []
    d = datetime.date(year, 1, 1)
    while d.year == year:
        lunar = Solar.fromYmd(d.year, d.month, d.day).getLunar()
        rows.append(f"{d.month:02d}-{d.day:02d}\t{lunar_label(lunar)}\t{lunar.getJieQi()}")
        d += datetime.timedelta(days=1)

    out = Path(__file__).resolve().parents[1] / "data" / f"lunar-{year}.tsv"
    out.write_text("\n".join(rows) + "\n", encoding="utf-8")
    terms = sum(1 for row in rows if row.split("\t")[2])
    print(f"{out.name}: {len(rows)} 天，农历 + {terms} 个节气")


if __name__ == "__main__":
    main()
