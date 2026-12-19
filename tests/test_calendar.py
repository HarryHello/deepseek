#!/usr/bin/env python3
"""2027 月历（calendar/）的测试。

月历的排版是 Typst 做的，但「数据对不对」和「素材在不在、编译出几页」是可以验的：
  · lunar-2027.tsv 是不是完整的 365 天
  · 农历跟节假日对得上（2027 春节初一是几号、端午、中秋）
  · gen_data.py 能把 12 个月、29 天假、5 天调休、365 条农历都写进 data.typ
  · calendar.typ 里提到的每张图都真的存在
  · 装了 typst 的话，真编译一遍，数一数是不是 19 页

没装 typst 的机器上，编译那项会自己跳过（其余照跑）。

跑法（在仓库根目录）:
    python3 -m unittest tests.test_calendar -v
"""

from __future__ import annotations

import datetime
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CAL = ROOT / "calendar"
DATA = ROOT / "data" / "cn-holidays.txt"


def read_lunar() -> dict[str, str]:
    table: dict[str, str] = {}
    for raw in (ROOT / "data" / "lunar-2027.tsv").read_text(encoding="utf-8").splitlines():
        if raw.strip():
            parts = raw.split("\t")
            table[parts[0]] = parts[1]
    return table


def read_terms() -> dict[str, str]:
    table: dict[str, str] = {}
    for raw in (ROOT / "data" / "lunar-2027.tsv").read_text(encoding="utf-8").splitlines():
        if raw.strip():
            parts = raw.split("\t")
            if len(parts) > 2 and parts[2]:
                table[parts[0]] = parts[2]
    return table


def holidays_2027() -> list[str]:
    out = []
    for raw in DATA.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line and line.startswith("2027-") and " holiday " in line:
            out.append(line.split()[0][5:])
    return out


class TestLunarTable(unittest.TestCase):
    def test_one_line_per_day_of_2027(self):
        table = read_lunar()
        expected = set()
        d = datetime.date(2027, 1, 1)
        while d.year == 2027:
            expected.add(f"{d.month:02d}-{d.day:02d}")
            d += datetime.timedelta(days=1)
        self.assertEqual(len(table), 365)
        self.assertEqual(set(table), expected)

    def test_known_holidays_line_up(self):
        table = read_lunar()
        self.assertEqual(table["02-06"], "正月")   # 春节：正月初一
        self.assertEqual(table["06-05"], "五月")   # 端午：五月初一（初五 = 06-09）
        self.assertEqual(table["06-09"], "初五")
        self.assertEqual(table["09-15"], "十五")   # 中秋：八月十五
        self.assertEqual(table["09-01"], "八月")   # 八月初一

    def test_every_holiday_has_a_lunar_label(self):
        table = read_lunar()
        missing = [d for d in holidays_2027() if d not in table]
        self.assertEqual(missing, [], f"这些节假日没有农历：{missing}")

    def test_labels_look_like_lunar_dates(self):
        table = read_lunar()
        months = {"正月", "二月", "三月", "四月", "五月", "六月",
                  "七月", "八月", "九月", "十月", "冬月", "腊月"}
        for day, label in table.items():
            with self.subTest(day=day):
                ok = label.endswith("月") or re.fullmatch(
                    r"初[一二三四五六七八九十]|十[一二三四五六七八九]|二十|廿[一二三四五六七八九]|三十",
                    label)
                self.assertTrue(ok, f"{day} 的农历「{label}」不像农历")


class TestSolarTerms(unittest.TestCase):
    """二十四节气：2027 年正好 24 个，日期要对得上。"""

    def test_24_terms(self):
        terms = read_terms()
        self.assertEqual(len(terms), 24)

    def test_known_dates(self):
        terms = read_terms()
        self.assertEqual(terms["02-04"], "立春")
        self.assertEqual(terms["04-05"], "清明")
        self.assertEqual(terms["06-21"], "夏至")
        self.assertEqual(terms["12-22"], "冬至")

    def test_names_are_the_24_known_terms(self):
        known = {"立春", "雨水", "惊蛰", "春分", "清明", "谷雨", "立夏", "小满", "芒种", "夏至",
                 "小暑", "大暑", "立秋", "处暑", "白露", "秋分", "寒露", "霜降", "立冬", "小雪",
                 "大雪", "冬至", "小寒", "大寒"}
        self.assertEqual(set(read_terms().values()), known)

    def test_terms_are_about_15_days_apart(self):
        days = sorted(read_terms())
        nums = [int(d[:2]) * 100 + int(d[3:]) for d in days]
        gaps = []
        for a, b in zip(nums, nums[1:]):
            da = datetime.date(2027, a // 100, a % 100)
            db = datetime.date(2027, b // 100, b % 100)
            gaps.append((db - da).days)
        for g in gaps:
            self.assertTrue(13 <= g <= 17, gaps)


class TestGenData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        got = subprocess.run([sys.executable, "gen_data.py"], cwd=CAL,
                             capture_output=True, text=True, timeout=120)
        if got.returncode != 0:
            raise AssertionError(f"gen_data.py 跑挂了\n{got.stderr}")
        cls.typ = (CAL / "data.typ").read_text(encoding="utf-8")

    def test_twelve_months(self):
        self.assertEqual(len(re.findall(r"\(num: \"\d\d\"", self.typ)), 12)

    def test_holiday_and_makeup_entries(self):
        holidays = self.typ.split("#let holiday-names = (")[1].split(")")[0]
        makeups = self.typ.split("#let makeups = (")[1].split(")")[0]
        self.assertEqual(len(re.findall(r'"\d\d-\d\d":', holidays)), 29, "2027 年应该有 29 天假")
        self.assertEqual(len(re.findall(r'"\d\d-\d\d",', makeups)), 5, "2027 年应该有 5 天调休")

    def test_lunar_entries(self):
        lunar = self.typ.split("#let lunar = (")[1].split(")")[0]
        self.assertEqual(len(re.findall(r'"\d\d-\d\d":', lunar)), 365)

    def test_term_entries(self):
        terms = self.typ.split("#let terms = (")[1].split(")")[0]
        self.assertEqual(len(re.findall(r'"\d\d-\d\d":', terms)), 24)

    def test_month_first_weekdays_are_plausible(self):
        for num, first in re.findall(r'\(num: "(\d\d)".*?first: (\d)', self.typ):
            with self.subTest(month=num):
                self.assertEqual(int(first), datetime.date(2027, int(num), 1).weekday())


class TestCalendarAssets(unittest.TestCase):
    def test_every_image_referenced_exists(self):
        src = (CAL / "calendar.typ").read_text(encoding="utf-8")
        refs = set(re.findall(r'"(ads/[\w.-]+\.jpg|images/[\w.-]+\.jpg|ads/cover26p\.jpg|ads/back26p\.jpg)"', src))
        self.assertTrue(refs, "calendar.typ 里一张图都没引用？")
        missing = [r for r in refs if not (CAL / r).is_file()]
        self.assertEqual(missing, [], f"calendar.typ 引用了不存在的图：{missing}")

    def test_holiday_icons_exist(self):
        src = (CAL / "calendar.typ").read_text(encoding="utf-8")
        icons = re.findall(r'"(icons/[\w-]+\.svg)"', src)
        self.assertTrue(icons)
        missing = [i for i in icons if not (CAL / i).is_file()]
        self.assertEqual(missing, [], f"这些图标不存在：{missing}")


class TestTypstBuild(unittest.TestCase):
    """有 typst 就真编一遍，数页数。"""

    def test_compiles_to_nineteen_pages(self):
        typst = shutil.which("typst")
        if typst is None:
            self.skipTest("没装 typst，跳过编译")
        # 先确保 data.typ 是新的
        subprocess.run([sys.executable, "gen_data.py"], cwd=CAL,
                       capture_output=True, text=True, timeout=120, check=True)
        with tempfile.TemporaryDirectory(prefix="calendar-") as tmp:
            got = subprocess.run(
                [typst, "compile", "calendar.typ", str(pathlib.Path(tmp) / "p-{p}.png"),
                 "--format", "png", "--ppi", "30"],
                cwd=CAL, capture_output=True, text=True, timeout=600,
            )
            self.assertEqual(got.returncode, 0, got.stderr[-800:])
            pages = sorted(pathlib.Path(tmp).glob("p-*.png"))
            self.assertEqual(len(pages), 19, f"编出来 {len(pages)} 页，应该是 19 页")


if __name__ == "__main__":
    unittest.main(verbosity=2)
