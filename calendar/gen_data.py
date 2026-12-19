#!/usr/bin/env python3
"""把 2027 年的日历数据和节假日读出来，生成 Typst 能直接吃的 data.typ。"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

HOLIDAYS = Path(__file__).resolve().parents[1] / "data" / "cn-holidays.txt"

MONTHS = [
    ("01", "一月", "JANUARY", "jan"), ("02", "二月", "FEBRUARY", "feb"),
    ("03", "三月", "MARCH", "mar"), ("04", "四月", "APRIL", "apr"),
    ("05", "五月", "MAY", "may"), ("06", "六月", "JUNE", "jun"),
    ("07", "七月", "JULY", "jul"), ("08", "八月", "AUGUST", "aug"),
    ("09", "九月", "SEPTEMBER", "sep"), ("10", "十月", "OCTOBER", "oct"),
    ("11", "十一月", "NOVEMBER", "nov"), ("12", "十二月", "DECEMBER", "dec"),
]


def read_holidays(year: int = 2027) -> tuple[dict[str, str], list[str]]:
    names: dict[str, str] = {}
    makeups: list[str] = []
    for raw in HOLIDAYS.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2 or not parts[0].startswith(str(year)):
            continue
        short = parts[0][5:]          # 2027-01-01 -> 01-01
        if parts[1] == "holiday" and len(parts) >= 3:
            names[short] = parts[2]
        elif parts[1] == "makeup":
            makeups.append(short)
    return names, sorted(makeups)


def read_lunar() -> tuple[dict[str, str], dict[str, str]]:
    """农历和节气表（lunar-2027.tsv，由 gen_lunar.py 生成后固化在仓库里）。

    每行三列：MM-DD <TAB> 农历 <TAB> 节气（没有就空着）。
    """
    path = Path(__file__).resolve().parents[1] / "data" / "lunar-2027.tsv"
    lunar: dict[str, str] = {}
    terms: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        parts = raw.split("\t")
        lunar[parts[0]] = parts[1]
        if len(parts) > 2 and parts[2]:
            terms[parts[0]] = parts[2]
    return lunar, terms


def main() -> None:
    names, makeups = read_holidays()
    rows = []
    for num, cn, en, key in MONTHS:
        first = date(2027, int(num), 1).weekday()      # 0 = 周一
        days = (date(2027, int(num) + 1, 1) - date(2027, int(num), 1)).days if num != "12" \
            else (date(2028, 1, 1) - date(2027, 12, 1)).days
        rows.append(
            f'  (num: "{num}", cn: "{cn}", en: "{en}", '
            f'img: "images/{key}.jpg", face: "small/{key}.png", '
            f"first: {first}, days: {days}),"
        )

    out = ["// 这个文件是 gen_data.py 生成的，别手改。", "", "#let months = ("]
    out += rows
    out.append(")")
    out.append("")
    out.append("#let holiday-names = (")
    for day, name in sorted(names.items()):
        out.append(f'  "{day}": "{name}",')
    out.append(")")
    out.append("")
    lunar, terms = read_lunar()
    out.append("#let lunar = (")
    for day, label in sorted(lunar.items()):
        out.append(f'  "{day}": "{label}",')
    out.append(")")
    out.append("")
    out.append("#let terms = (")
    for day, name in sorted(terms.items()):
        out.append(f'  "{day}": "{name}",')
    out.append(")")
    out.append("")
    out.append("#let makeups = (")
    for day in makeups:
        out.append(f'  "{day}",')
    out.append(")")
    Path("data.typ").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"节假日 {len(names)} 天，调休 {len(makeups)} 天，已写 data.typ")


if __name__ == "__main__":
    main()
