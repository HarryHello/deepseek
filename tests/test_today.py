#!/usr/bin/env python3
"""「今天」速览（bin/today.py）。

它把几样东西拼在一屏：今天是什么日子、现在贵不贵、今天还剩多少峰时、哪两小时划算。
拼错一处就会给出误导人的建议，所以逐块验。

跑法（在仓库根目录）:
    python3 -m unittest tests.test_today -v
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))

import facts  # noqa: E402
import peak  # noqa: E402
import today  # noqa: E402

CN = ZoneInfo("Asia/Shanghai")


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "bin" / "today.py"), *args],
                          capture_output=True, text=True, timeout=60)


class TestLunar(unittest.TestCase):
    """农历 / 节气那行：表在 data/lunar-YYYY.tsv。"""

    @classmethod
    def setUpClass(cls):
        cls.cal = peak.load_calendar()

    def test_tables_cover_2026_and_2027(self):
        for year in (2026, 2027):
            table = today._lunar_table(year)
            self.assertEqual(len(table), 365, year)

    def test_today_shows_lunar_month_and_day(self):
        got = today.lunar_line(date(2026, 12, 19))
        self.assertIn("农历冬月十一", got)
        self.assertIn("冬至", got)
        self.assertIn("3 天后", got)

    def test_term_day_says_today(self):
        got = today.lunar_line(date(2026, 12, 22))
        self.assertIn("今日冬至", got)

    def test_month_start_uses_month_name_only(self):
        got = today.lunar_line(date(2027, 2, 6))   # 正月初一
        self.assertIn("农历正月", got)
        self.assertNotIn("正月正", got)

    def test_january_needs_last_years_table(self):
        # 2027-01-01 还在冬月里：月份那行在 2026 年的表里
        got = today.lunar_line(date(2027, 1, 1))
        self.assertIn("农历冬月廿四", got)

    def test_year_without_table_is_none(self):
        self.assertIsNone(today.lunar_line(date(2031, 1, 1)))

    def test_render_includes_the_lunar_line(self):
        got = today.render(peak.parse_when("2026-12-19 10:00", CN), self.cal)
        self.assertIn("农历冬月十一", got)
        self.assertIn("冬至", got)


class TestDayKind(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = peak.load_calendar()

    def test_workday(self):
        got = today.day_kind(self.cal, date(2026, 11, 24))
        self.assertIn("工作日", got)
        self.assertIn("9:00-12:00", got)

    def test_holiday_is_named(self):
        got = today.day_kind(self.cal, date(2026, 10, 5))
        self.assertIn("国庆节", got)
        self.assertIn("全天半价", got)

    def test_makeup_saturday(self):
        got = today.day_kind(self.cal, date(2026, 10, 10))
        self.assertIn("调休上班日", got)
        self.assertIn("按周末算", got)

    def test_plain_weekend(self):
        got = today.day_kind(self.cal, date(2026, 10, 11))
        self.assertEqual(got, "周末 · 全天半价")


class TestPeakMinutesLeft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = peak.load_calendar()

    def at(self, text: str) -> datetime:
        return peak.parse_when(text, CN)

    def test_morning_counts_both_windows(self):
        self.assertEqual(today.peak_minutes_left(self.cal, self.at("2026-11-24 08:00")), 420)

    def test_mid_morning_only_counts_whats_left(self):
        self.assertEqual(today.peak_minutes_left(self.cal, self.at("2026-11-24 10:00")), 360)

    def test_between_windows(self):
        self.assertEqual(today.peak_minutes_left(self.cal, self.at("2026-11-24 12:30")), 240)

    def test_after_the_last_window(self):
        self.assertEqual(today.peak_minutes_left(self.cal, self.at("2026-11-24 18:00")), 0)

    def test_holiday_has_none(self):
        self.assertEqual(today.peak_minutes_left(self.cal, self.at("2026-10-05 10:00")), 0)


class TestRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = peak.load_calendar()

    def render(self, text: str) -> str:
        return today.render(peak.parse_when(text, CN), self.cal)

    def test_workday_card(self):
        out = self.render("2026-11-24 10:00")
        self.assertIn("2026 年 11 月 24 日（周二）", out)
        self.assertIn("工作日", out)
        self.assertIn("现在　峰时（全价）", out)
        self.assertIn("今天还剩 6 小时", out)
        self.assertIn("连续 2 小时", out)

    def test_holiday_card_says_cheap_all_day(self):
        out = self.render("2026-10-05 10:00")
        self.assertIn("国庆节假期 · 全天半价", out)
        self.assertIn("今天还剩 0 分（已经没有了）", out)

    def test_ledger_line_reflects_the_facts(self):
        data = facts.load_facts()
        out = self.render("2026-11-24 10:00")
        self.assertIn(f"{len(data['facts'])} 条", out)


class TestOneline(unittest.TestCase):
    """状态栏版：一行，别换行，别啰嗦。"""

    @classmethod
    def setUpClass(cls):
        cls.cal = peak.load_calendar()

    def one(self, text: str) -> str:
        return today.render_oneline(peak.parse_when(text, CN), self.cal)

    def test_it_is_one_line(self):
        got = self.one("2026-11-24 10:00")
        self.assertNotIn("\n", got)
        self.assertIn("11-24 周二", got)
        self.assertIn("距转谷", got)

    def test_it_mentions_remaining_peak_time(self):
        self.assertIn("还剩 6 小时峰时", self.one("2026-11-24 10:00"))

    def test_it_skips_the_remaining_part_when_there_is_none(self):
        got = self.one("2026-11-24 19:00")
        self.assertNotIn("还剩", got)
        self.assertIn("谷时", got)


class TestYearCoverage(unittest.TestCase):
    """节假日表没覆盖的年份，速览也得说一声——不然会一本正经地算错。"""

    @classmethod
    def setUpClass(cls):
        cls.cal = peak.load_calendar()

    def test_render_warns_about_a_missing_year(self):
        out = today.render(peak.parse_when("2028-03-01 10:00", CN), self.cal)
        self.assertIn("没有 2028 年的数据", out)
        self.assertIn("cn-holidays.txt", out)

    def test_render_is_quiet_for_covered_years(self):
        out = today.render(peak.parse_when("2026-12-11 10:00", CN), self.cal)
        self.assertNotIn("⚠", out)

    def test_oneline_warns_too(self):
        got = today.render_oneline(peak.parse_when("2028-03-01 10:00", CN), self.cal)
        self.assertIn("2028 年数据未更新", got)
        self.assertNotIn("\n", got)


class TestCli(unittest.TestCase):
    def test_runs_and_prints_a_card(self):
        got = run_cli("--at", "2026-11-24 10:00")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("今天：2026 年 11 月 24 日", got.stdout)
        self.assertIn("台账", got.stdout)

    def test_oneline_prints_exactly_one_line(self):
        got = run_cli("--oneline", "--at", "2026-11-24 10:00")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(len(got.stdout.strip().splitlines()), 1)
        self.assertIn("峰时", got.stdout)

    def test_bad_time_is_rejected(self):
        got = run_cli("--at", "昨天下午")
        self.assertNotEqual(got.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
