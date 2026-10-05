#!/usr/bin/env python3
"""对拍测试的共用部分：时间点清单 + 逐行比较。

被 tests/test_peak_go.py 和 tests/test_peak_rs.py 共用。
不是 test*.py，所以 unittest discover 不会把它当测试文件收走。
"""

from __future__ import annotations

import pathlib
import random
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOLIDAYS = ROOT / "data" / "cn-holidays.txt"
CN = ZoneInfo("Asia/Shanghai")
UTC = ZoneInfo("UTC")

sys.path.insert(0, str(ROOT / "bin"))
import peak  # noqa: E402


def make_timestamps() -> list[datetime]:
    """边界点 + 随机点。边界才是藏 bug 的地方。"""
    stamps: list[datetime] = []

    # 1) 逐小时扫过国庆假期前后（含调休上班的 10-10）
    day = date(2026, 9, 28)
    while day <= date(2026, 10, 14):
        for hour in range(24):
            stamps.append(datetime(day.year, day.month, day.day, hour, 0, tzinfo=CN))
        day += timedelta(days=1)

    # 2) 四个边界前后各一分钟
    for day in (date(2026, 10, 8), date(2026, 10, 10), date(2026, 10, 11)):
        for hour, minute in ((9, 0), (12, 0), (14, 0), (18, 0)):
            base = datetime(day.year, day.month, day.day, hour, minute, tzinfo=CN)
            for delta in (-60, -1, 0, 1, 60):
                stamps.append(base + timedelta(seconds=delta))

    # 3) 全年随机点（含 2027 年——节假日表没覆盖，两边也得以同样方式处理）
    rng = random.Random(20261005)
    start = datetime(2026, 1, 1, tzinfo=CN)
    span = int((datetime(2027, 3, 1, tzinfo=CN) - start).total_seconds())
    for _ in range(1200):
        stamps.append(start + timedelta(seconds=rng.randrange(span)))

    return stamps


def python_rows(stamps: list[datetime], makeup_as_peak: bool) -> list[str]:
    """Python 版（权威实现）在这些时间点上的答案。"""
    cal = peak.load_calendar()
    rows = []
    for when in stamps:
        sw, after = cal.next_switch(when, makeup_as_peak)
        period = "peak" if cal.is_peak(when, makeup_as_peak) else "off-peak"
        rows.append("|".join((
            when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            period,
            sw.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "peak" if after else "off-peak",
        )))
    return rows


def assert_agree(case, impl_rows: list[str], impl_name: str, makeup_as_peak: bool) -> None:
    """第 3、4 个参数存起来只是为了报错时能说清是哪种口径。"""
    stamps = make_timestamps()
    py_rows = python_rows(stamps, makeup_as_peak)
    case.assertEqual(
        len(impl_rows), len(py_rows),
        f"{impl_name} 输出 {len(impl_rows)} 行，Python 输出 {len(py_rows)} 行",
    )
    bad = [(a, b) for a, b in zip(impl_rows, py_rows) if a != b]
    if bad:
        sample = "\n".join(f"  {impl_name}: {a}\n  python : {b}" for a, b in bad[:5])
        case.fail(
            f"口径 makeup_as_peak={makeup_as_peak}："
            f"{len(bad)}/{len(py_rows)} 个时间点不一致\n{sample}"
        )
