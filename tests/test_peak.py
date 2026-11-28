#!/usr/bin/env python3
"""峰谷计算器的测试。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))

import peak  # noqa: E402

CN = ZoneInfo("Asia/Shanghai")
UTC = ZoneInfo("UTC")

# 2026-10-08 是周四，国庆假期（10-01~10-07）结束后的第一个工作日
WORKDAY = date(2026, 10, 8)


def at(day: date | str, hh: int, mm: int = 0, tz=CN) -> datetime:
    if isinstance(day, str):
        day = date.fromisoformat(day)
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)


# 国办通知里每年各假期的天数，以及调休上班的天数。
# 数据文件里出现新一年时，把通知里的天数抄进来——没登记会红，这是故意的。
NOTICE_DAYS = {
    2026: ({"元旦": 3, "春节": 9, "清明节": 3, "劳动节": 5, "端午节": 3, "中秋节": 3, "国庆节": 7}, 6),
    2027: ({"元旦": 3, "春节": 9, "清明节": 3, "劳动节": 5, "端午节": 1, "中秋节": 1, "国庆节": 7}, 5),
}


class TestWindows(unittest.TestCase):
    """工作日的四个边界。"""

    def setUp(self):
        self.cal = peak.load_calendar()

    CASES = [
        (8, 59, False), (9, 0, True), (11, 59, True), (12, 0, False),
        (13, 59, False), (14, 0, True), (17, 59, True), (18, 0, False),
        (23, 0, False), (0, 30, False),
    ]

    def test_workday_boundaries(self):
        for hh, mm, expected in self.CASES:
            with self.subTest(clock=f"{hh:02d}:{mm:02d}"):
                self.assertEqual(self.cal.is_peak(at(WORKDAY, hh, mm)), expected)

    def test_weekend_is_all_off_peak(self):
        # 10-11 是周日
        for hh in (2, 10, 15, 20):
            with self.subTest(hh=hh):
                self.assertFalse(self.cal.is_peak(at("2026-10-11", hh)))

    def test_holiday_weekday_is_all_off_peak(self):
        # 10-05 是周一，但在国庆假期里
        for hh in (10, 15):
            with self.subTest(hh=hh):
                self.assertFalse(self.cal.is_peak(at("2026-10-05", hh)))
        # 02-16 是周一，春节
        self.assertFalse(self.cal.is_peak(at("2026-02-16", 10)))
        self.assertIn("春节", self.cal.note(at("2026-02-16", 10)))

    def test_holiday_covers_every_day_of_the_notice(self):
        """数据文件里出现过的每一年，都要跟国办通知的天数对得上。"""
        for year, (expected, makeups) in NOTICE_DAYS.items():
            with self.subTest(year=year):
                days = {d for d in self.cal.holidays if d.year == year}
                counted: dict[str, int] = {}
                for day in days:
                    counted[self.cal.names[day]] = counted.get(self.cal.names[day], 0) + 1
                self.assertEqual(counted, expected, f"{year} 年的假期天数跟通知对不上")
                self.assertEqual(len(days), sum(expected.values()))
                made = [d for d in self.cal.makeups if d.year == year]
                self.assertEqual(len(made), makeups, f"{year} 年的调休天数跟通知对不上")
        missing = sorted({d.year for d in self.cal.holidays | self.cal.makeups} - set(NOTICE_DAYS))
        self.assertEqual(missing, [], f"这些年份还没登记通知天数，补进 NOTICE_DAYS：{missing}")

    def test_no_date_is_both_holiday_and_makeup(self):
        self.assertFalse(self.cal.holidays & self.cal.makeups)

    def test_makeup_weekend(self):
        # 10-10 是周六，被调成上班日。官方只说「周一至周五」是高峰，默认不按高峰算。
        sat = "2026-10-10"
        self.assertFalse(self.cal.is_peak(at(sat, 10)))
        self.assertTrue(self.cal.is_peak(at(sat, 10), makeup_as_peak=True))
        self.assertIn("调休", self.cal.note(at(sat, 10), makeup_as_peak=True))


class TestNextSwitch(unittest.TestCase):
    def setUp(self):
        self.cal = peak.load_calendar()

    CASES = [
        # 从假期凌晨出发，要跳过整个假期，落到 10-08 09:00
        ("2026-10-05 02:25", "2026-10-08 09:00", True),
        # 高峰中间：下一次是当天 12:00 转空闲
        ("2026-10-08 10:00", "2026-10-08 12:00", False),
        # 午休：下一次是 14:00 转高峰
        ("2026-10-08 12:30", "2026-10-08 14:00", True),
        # 下班：下一次是明天 09:00
        ("2026-10-08 18:30", "2026-10-09 09:00", True),
        # 周五下班后：周六是调休上班日但默认不算高峰，于是要等到周一
        ("2026-10-09 18:30", "2026-10-12 09:00", True),
        # 周六白天也一样
        ("2026-10-10 10:00", "2026-10-12 09:00", True),
        # 边界前一秒
        ("2026-10-08 08:59", "2026-10-08 09:00", True),
    ]

    def test_next_switch(self):
        for start, expected, expected_peak in self.CASES:
            with self.subTest(start=start):
                when = peak.parse_when(start, CN)
                got, is_peak = self.cal.next_switch(when)
                self.assertEqual(got, peak.parse_when(expected, CN))
                self.assertEqual(is_peak, expected_peak)

    def test_switches_alternate_over_a_fortnight(self):
        """连走两周，状态必须严格交替，不能出现连峰或连谷。"""
        when = peak.parse_when("2026-10-05 02:25", CN)
        state = self.cal.is_peak(when)
        for _ in range(40):
            when, after = self.cal.next_switch(when)
            self.assertNotEqual(state, after, f"{when} 没换状态")
            state = after
            self.assertLessEqual(self.cal.is_peak(when + timedelta(seconds=1)), after)


class TestTimezone(unittest.TestCase):
    """峰谷窗口按北京时间定义，用别的时区看时不能算错。"""

    def setUp(self):
        self.cal = peak.load_calendar()

    def test_utc_input_is_converted(self):
        # 2026-10-08 10:00 UTC == 18:00 北京，已经下班，应该是空闲
        self.assertFalse(self.cal.is_peak(at("2026-10-08", 10, tz=UTC)))
        # 02:00 UTC == 10:00 北京，高峰
        self.assertTrue(self.cal.is_peak(at("2026-10-08", 2, tz=UTC)))

    def test_same_instant_different_timezones_agree(self):
        a = at("2026-10-08", 10, tz=UTC)
        b = at("2026-10-08", 18, tz=CN)
        self.assertEqual(a, b)
        self.assertEqual(self.cal.is_peak(a), self.cal.is_peak(b))

    def test_cli_with_utc(self):
        got = run_cli("--at", "2026-10-08 10:00", "--tz", "UTC")
        self.assertIn("空闲", got)
        got = run_cli("--at", "2026-10-08 02:00", "--tz", "UTC")
        self.assertIn("高峰", got)


class TestParsing(unittest.TestCase):
    def test_iso_forms(self):
        for text in ("2026-10-08 10:00", "2026-10-08T10:00", "2026-10-08"):
            with self.subTest(text=text):
                got = peak.parse_when(text, CN)
                self.assertEqual((got.year, got.month, got.day), (2026, 10, 8))

    def test_time_only_uses_today(self):
        got = peak.parse_when("10:00", CN)
        self.assertEqual(got.date(), datetime.now(CN).date())
        self.assertEqual((got.hour, got.minute), (10, 0))

    def test_now(self):
        got = peak.parse_when("now", CN)
        self.assertLess(abs((datetime.now(CN) - got).total_seconds()), 5)

    def test_garbage_exits(self):
        with self.assertRaises(SystemExit):
            peak.parse_when("明天下午", CN)

    def test_human_delta(self):
        self.assertEqual(peak.human_delta(90), "1 分")
        self.assertEqual(peak.human_delta(3600 * 3 + 60), "3 小时 1 分")
        self.assertEqual(peak.human_delta(86400 * 2 + 3600 * 5), "2 天 5 小时 0 分")
        self.assertEqual(peak.human_delta(-10), "0 分")


class TestRendering(unittest.TestCase):
    def test_cjk_width(self):
        self.assertEqual(peak.width("abc"), 3)
        self.assertEqual(peak.width("空闲价"), 6)
        self.assertEqual(peak.width("a空闲"), 5)

    def test_pad(self):
        self.assertEqual(peak.width(peak.pad("空闲价", 10)), 10)
        self.assertEqual(peak.width(peak.pad("输出", 10, "right")), 10)

    def test_price_table_columns_line_up(self):
        import re

        table = peak.price_table("flash", peak_now=False)
        rows = [ln for ln in table.splitlines() if re.search(r"\d\.\d\d", ln)]
        self.assertEqual(len(rows), 3, table)
        # 每行数值的起始屏幕列必须一致，否则中文双宽会把表格挤歪
        starts = {peak.width(ln[: re.search(r"[\d.]", ln).start()]) for ln in rows}
        self.assertEqual(len(starts), 1, table)

    def test_render_has_essentials(self):
        cal = peak.load_calendar()
        text = peak.render_status(peak.parse_when("2026-10-08 10:00", CN), cal, "flash", False)
        for needle in ("高峰时段", "deepseek-flash", "0.04", "8.00", "下次"):
            self.assertIn(needle, text)

    def test_year_warning(self):
        """表里没覆盖的年份要警告，覆盖的年份不警告。

        2026-10-31 改成从日历数据推「第一个没覆盖的年份」——这样明年往表里加新一年，
        这条测试会自己跟着走，不用再回来改数字。
        """
        cal = peak.load_calendar()
        covered = sorted(cal.years)
        self.assertTrue(covered, "节假日表是空的？")
        uncovered = max(covered) + 1
        text = peak.render_status(peak.parse_when(f"{uncovered}-01-05 10:00", CN), cal, "flash", False)
        self.assertIn(f"没有 {uncovered} 年的数据", text)
        text_covered = peak.render_status(
            peak.parse_when(f"{covered[-1]}-10-08 10:00", CN), cal, "flash", False)
        self.assertNotIn("⚠", text_covered)


def run_cli(*args: str) -> str:
    got = subprocess.run(
        [sys.executable, str(ROOT / "bin" / "peak.py"), "--no-color", *args],
        capture_output=True, text=True, timeout=30,
    )
    if got.returncode != 0:
        raise AssertionError(f"退出码 {got.returncode}\n{got.stderr}")
    return got.stdout


class TestCli(unittest.TestCase):
    def test_json_shape(self):
        payload = json.loads(run_cli("--at", "2026-10-08 10:00", "--json"))
        self.assertTrue(payload["peak"])
        self.assertEqual(payload["period"], "peak")
        self.assertEqual(payload["model"], "deepseek-flash")
        self.assertEqual(payload["prices"]["输出"]["now"], 8.0)
        self.assertEqual(payload["prices"]["输出"]["off_peak"], 4.0)
        self.assertEqual(payload["next_switch"], "2026-10-08T12:00:00+08:00")

    def test_json_off_peak(self):
        payload = json.loads(run_cli("--at", "2026-10-05 12:00", "--json"))
        self.assertFalse(payload["peak"])
        self.assertEqual(payload["period"], "off-peak")
        self.assertIn("国庆", payload["reason"])

    def test_next_lists_requested_count(self):
        out = run_cli("--at", "2026-10-05 02:25", "--next", "3")
        self.assertEqual(out.count("转"), 3)
        self.assertIn("2026-10-08 09:00", out)

    def test_model_switch(self):
        out = run_cli("--at", "2026-10-08 10:00", "--model", "pro")
        self.assertIn("deepseek-v4-pro", out)
        self.assertIn("27.00", out)

    def test_no_color_codes_when_piped(self):
        self.assertNotIn("\033[", run_cli("--at", "2026-10-08 10:00"))

    def test_bad_timezone(self):
        got = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "peak.py"), "--tz", "Mars/Olympus"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("时区", got.stdout + got.stderr)

    def test_makeup_flag(self):
        default = run_cli("--at", "2026-10-10 10:00")
        flag = run_cli("--at", "2026-10-10 10:00", "--makeup-as-peak")
        self.assertIn("空闲", default)
        self.assertIn("高峰", flag)


class TestMonthView(unittest.TestCase):
    """整月日历：哪几天要早起上峰时，一眼看完。"""

    @classmethod
    def setUpClass(cls):
        cls.cal = peak.load_calendar()

    def setUp(self):
        self._color = peak.USE_COLOR
        peak.USE_COLOR = False  # 测排版，别让 ANSI 转义混进来

    def tearDown(self):
        peak.USE_COLOR = self._color

    def render(self, when: str, year: int, month: int, makeup_as_peak: bool = False) -> str:
        return peak.render_month(
            peak.parse_when(when, CN), self.cal, year, month, makeup_as_peak)

    @staticmethod
    def grid_rows(text: str) -> list[str]:
        """日历正文那几行（含日期的行），不含标题和脚注。"""
        return [ln for ln in text.splitlines() if ln.strip() and ln.strip()[0].isdigit()]

    def test_every_row_same_width(self):
        """中文双宽 + 空格填充，每行屏幕宽度必须一致，否则日子会看起来跳。"""
        rows = self.grid_rows(self.render("2026-11-13 10:00", 2026, 11))
        self.assertEqual(len(rows), 6, "2026 年 11 月从周日开头，占 6 行")
        widths = {peak.width(ln) for ln in rows}
        self.assertEqual(len(widths), 1, rows)
        self.assertEqual(widths.pop(), 2 + 7 * 3 + 6 * 2)

    def test_first_day_sits_in_its_weekday_column(self):
        # 2026-11-01 是周日，所以第一行前面 6 格是空的
        rows = self.grid_rows(self.render("2026-11-13 10:00", 2026, 11))
        self.assertEqual(rows[0].split(), ["1"])
        # 2027-02-01 是周一，第一行第一格就该是 1
        rows = self.grid_rows(self.render("2027-02-10 10:00", 2027, 2))
        self.assertEqual(rows[0].split()[0], "1")
        self.assertIn("5*", " ".join(rows), "春节从 2-5 开始")

    def test_holidays_and_makeup_are_marked(self):
        rows = " ".join(self.grid_rows(self.render("2026-10-08 10:00", 2026, 10)))
        self.assertIn("1*", rows, "国庆当天该打假日星号")
        self.assertIn("10+", rows, "10-10 调休上班该打加号")
        self.assertNotIn("8*", rows, "10-08 是普通工作日，不该有星号")

    def test_footer_counts_agree_with_calendar(self):
        text = self.render("2026-11-13 10:00", 2026, 11)
        expected = sum(
            self.cal.peak_capable(date(2026, 11, d)) for d in range(1, 31))
        self.assertIn(f"这个月 {expected} 天有峰时", text)
        self.assertIn(f"其余 {30 - expected} 天全天半价", text)

    def test_makeup_as_peak_moves_the_count(self):
        """默认调休不算峰；开了开关，补班那天要变成橙色，峰时天数 +1。"""
        data = json.loads(peak.month_as_json(self.cal, 2026, 10, False))
        flagged = json.loads(peak.month_as_json(self.cal, 2026, 10, True))
        self.assertFalse(data["days"][9]["peak_capable"])
        self.assertEqual(flagged["peak_days"], data["peak_days"] + 1)

    def test_today_line_only_in_its_own_month(self):
        self.assertIn("今天 11-13", self.render("2026-11-13 10:00", 2026, 11))
        self.assertNotIn("今天", self.render("2026-11-13 10:00", 2026, 10))

    def test_year_warning_shows_up(self):
        cal = self.cal
        uncovered = max(cal.years) + 1
        text = peak.render_month(
            peak.parse_when("2026-11-13 10:00", CN), cal, uncovered, 3, False)
        self.assertIn(f"没有 {uncovered} 年的数据", text)

    def test_json_month_shape(self):
        payload = json.loads(peak.month_as_json(self.cal, 2028, 2, False))
        self.assertEqual(payload["month"], "2028-02")
        self.assertEqual(len(payload["days"]), 29, "2028 是闰年")
        self.assertEqual(payload["peak_minutes_per_day"], 420)
        self.assertEqual(payload["days"][0]["weekday"], "周二")
        self.assertEqual(
            payload["peak_days"],
            sum(1 for d in payload["days"] if d["peak_capable"]))

    def test_json_marks_spring_festival(self):
        payload = json.loads(peak.month_as_json(self.cal, 2027, 2, False))
        by_day = {d["date"]: d for d in payload["days"]}
        self.assertIn("春节", by_day["2027-02-05"]["holiday"] or "")
        self.assertTrue(by_day["2027-02-14"]["makeup_workday"])


class TestMonthCli(unittest.TestCase):
    def test_bare_month_uses_current_month(self):
        out = run_cli("--at", "2027-02-10 10:00", "--month")
        self.assertIn("2027 年 2 月", out)
        self.assertIn("今天 2-10", out)

    def test_explicit_month(self):
        out = run_cli("--at", "2026-11-13 10:00", "--month", "2026-10")
        self.assertIn("2026 年 10 月", out)
        self.assertIn("1*", out, "国庆当天该打假日星号")
        self.assertIn("10+", out, "10-10 调休上班该打加号")

    def test_month_json(self):
        payload = json.loads(run_cli("--at", "2026-11-13 10:00", "--month", "2026-11", "--json"))
        self.assertEqual(payload["month"], "2026-11")
        self.assertEqual(len(payload["days"]), 30)

    def test_bad_month_is_rejected(self):
        got = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "peak.py"), "--month", "2027-13"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("月份", got.stdout + got.stderr)


class TestCheapestWindow(unittest.TestCase):
    """未来两天里最便宜的连续 N 小时——挑窗口不能挑出个更贵的。"""

    @classmethod
    def setUpClass(cls):
        cls.cal = peak.load_calendar()

    def at(self, text: str) -> datetime:
        return peak.parse_when(text, CN)

    def test_prefers_off_peak_at_night(self):
        got = peak.cheapest_window(self.cal, self.at("2026-11-24 08:00"), 3)
        self.assertEqual(got["start"], self.at("2026-11-24 18:00"))
        self.assertEqual(got["peak_minutes"], 0)
        self.assertAlmostEqual(got["cost"], 1.5)

    def test_ties_go_to_the_earliest_start(self):
        """中午 12 点和晚上 18 点一样便宜，那就选中午——别让人白等六个小时。"""
        got = peak.cheapest_window(self.cal, self.at("2026-11-24 08:00"), 1)
        self.assertEqual(got["start"], self.at("2026-11-24 12:00"))

    def test_holiday_is_cheap_everywhere(self):
        got = peak.cheapest_window(self.cal, self.at("2026-10-05 10:00"), 4)
        self.assertEqual(got["peak_minutes"], 0)
        self.assertAlmostEqual(got["cost"], 2.0)

    def test_window_cost_counts_peak_minutes(self):
        cost, peak_min = peak.window_cost(self.cal, self.at("2026-11-24 09:00"), 180, False)
        self.assertEqual(peak_min, 180)
        self.assertAlmostEqual(cost, 3.0)

    def test_window_cost_mixes_peak_and_off_peak(self):
        # 11:00-13:00：一小时高峰 + 一小时空闲
        cost, peak_min = peak.window_cost(self.cal, self.at("2026-11-24 11:00"), 120, False)
        self.assertEqual(peak_min, 60)
        self.assertAlmostEqual(cost, 1.5)

    def test_start_is_on_the_half_hour_and_in_the_future(self):
        when = self.at("2026-11-24 08:13")
        got = peak.cheapest_window(self.cal, when, 2)
        self.assertGreater(got["start"], when)
        self.assertEqual(got["start"].minute % 30, 0)
        self.assertEqual(got["start"].second, 0)
        self.assertEqual(got["end"] - got["start"], timedelta(hours=2))

    def test_it_never_recommends_a_more_expensive_window(self):
        """拿一个到处都有高峰的早晨，逐个小时验：算出来的必须是最便宜的。"""
        when = self.at("2026-11-24 07:00")
        for hours in (1, 2, 3, 5):
            with self.subTest(hours=hours):
                got = peak.cheapest_window(self.cal, when, hours)
                base = when.replace(second=0, microsecond=0)
                base += timedelta(minutes=30 - base.minute % 30)
                worst = 0.0
                for offset in range(0, 48 * 60 - int(hours * 60) + 1, 30):
                    cost, _ = peak.window_cost(
                        self.cal, base + timedelta(minutes=offset), int(hours * 60), False)
                    worst = max(worst, cost)
                self.assertLessEqual(got["cost"], worst)
                self.assertGreaterEqual(got["cost"], hours * 0.5 - 1e-9)

    def test_rejects_silly_durations(self):
        for hours in (0, -1, 49):
            with self.subTest(hours=hours):
                with self.assertRaises(ValueError):
                    peak.cheapest_window(self.cal, self.at("2026-11-24 08:00"), hours)


class TestCheapestCli(unittest.TestCase):
    def test_prints_the_window(self):
        out = run_cli("--at", "2026-11-24 08:00", "--cheapest", "3")
        self.assertIn("最便宜的连续 3 小时", out)
        self.assertIn("2026-11-24 18:00", out)
        self.assertIn("省下", out)

    def test_rejects_zero(self):
        got = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "peak.py"), "--cheapest", "0"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("大于 0", got.stdout + got.stderr)

    def test_rejects_more_than_two_days(self):
        got = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "peak.py"), "--cheapest", "49"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("48", got.stdout + got.stderr)


class TestDataFile(unittest.TestCase):
    def test_all_lines_are_in_known_years(self):
        """数据文件里只该出现登记过通知天数的年份，混进怪年份要拦住。"""
        cal = peak.load_calendar()
        for day in cal.holidays | cal.makeups:
            with self.subTest(day=day):
                self.assertIn(day.year, NOTICE_DAYS,
                              f"{day} 的年份没登记进 NOTICE_DAYS")

    def test_missing_file_is_not_fatal(self):
        cal = peak.load_calendar(pathlib.Path("/tmp/肯定不存在的文件.txt"))
        self.assertEqual(cal.holidays, frozenset())
        # 没有节假日数据时，工作日 10:00 就是高峰（这是预期行为，不是 bug）
        self.assertTrue(cal.is_peak(at(WORKDAY, 10)))

    def test_bad_line_raises(self):
        bad = pathlib.Path("/tmp/bad-holidays.txt")
        bad.write_text("这不是日期 holiday 乱写的\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            peak.load_calendar(bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
