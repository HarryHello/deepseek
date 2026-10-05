#!/usr/bin/env python3
"""对拍测试：Go 版峰谷计算器必须和 Python 版结果完全一致。

同一套规则写两遍，是故意的——两个独立实现同时算错的概率很低，
但凡有一边错了一个边界，这里就会红。机器上没装 go 就跳过。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import pathlib
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))

import peak  # noqa: E402

CN = ZoneInfo("Asia/Shanghai")
GO_SRC = ROOT / "bin" / "peakgo"
HOLIDAYS = ROOT / "data" / "cn-holidays.txt"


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


class TestGoMatchesPython(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("go") is None:
            raise unittest.SkipTest("机器上没有 go，跳过对拍")
        cls.tmp = pathlib.Path(tempfile.mkdtemp(prefix="peakgo-"))
        cls.binary = cls.tmp / "peakgo"
        build = subprocess.run(
            ["go", "build", "-o", str(cls.binary), "."],
            cwd=GO_SRC, capture_output=True, text=True, timeout=300,
        )
        if build.returncode != 0:
            raise AssertionError(f"go build 失败:\n{build.stderr}")
        cls.cal = peak.load_calendar()
        cls.stamps = make_timestamps()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(getattr(cls, "tmp", None), ignore_errors=True)

    def run_go(self, makeup_as_peak: bool) -> list[str]:
        args = [str(self.binary), "--lines", "--holidays", str(HOLIDAYS)]
        if makeup_as_peak:
            args.append("--makeup-as-peak")
        stdin_text = "\n".join(t.isoformat() for t in self.stamps) + "\n"
        got = subprocess.run(args, input=stdin_text, capture_output=True,
                             text=True, timeout=120)
        self.assertEqual(got.returncode, 0, got.stderr)
        return [ln for ln in got.stdout.splitlines() if ln.strip()]

    def python_rows(self, makeup_as_peak: bool) -> list[str]:
        rows = []
        for when in self.stamps:
            sw, after = self.cal.next_switch(when, makeup_as_peak)
            period = "peak" if self.cal.is_peak(when, makeup_as_peak) else "off-peak"
            rows.append("|".join((
                when.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ"),
                period,
                sw.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
                "peak" if after else "off-peak",
            )))
        return rows

    def assert_agree(self, makeup_as_peak: bool):
        go_rows = self.run_go(makeup_as_peak)
        py_rows = self.python_rows(makeup_as_peak)
        self.assertEqual(len(go_rows), len(py_rows), "输出行数都不一样")
        bad = [(a, b) for a, b in zip(go_rows, py_rows) if a != b]
        if bad:
            sample = "\n".join(f"  go: {a}\n  py: {b}" for a, b in bad[:5])
            self.fail(f"{len(bad)} 个时间点两边不一致（共 {len(py_rows)} 个）：\n{sample}")

    def test_differential_default(self):
        self.assert_agree(makeup_as_peak=False)

    def test_differential_makeup_as_peak(self):
        self.assert_agree(makeup_as_peak=True)

    def test_go_alone_on_a_known_point(self):
        """不靠对拍也能单独验一下 Go 版：10-08 10:00 是高峰，12:00 转空闲。"""
        got = subprocess.run(
            [str(self.binary), "--at", "2026-10-08 10:00", "--holidays", str(HOLIDAYS)],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn('"period": "peak"', got.stdout)
        self.assertIn("2026-10-08T12:00:00+08:00", got.stdout)


class TestGoTooling(unittest.TestCase):
    """源码得是干净的，不然对拍跑得再绿也没意义。"""

    @classmethod
    def setUpClass(cls):
        if shutil.which("go") is None:
            raise unittest.SkipTest("机器上没有 go")

    def test_gofmt_clean(self):
        got = subprocess.run(["gofmt", "-l", "."], cwd=GO_SRC,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(got.stdout.strip(), "", f"这些文件没格式化：{got.stdout}")

    def test_go_vet_clean(self):
        got = subprocess.run(["go", "vet", "./..."], cwd=GO_SRC,
                             capture_output=True, text=True, timeout=300)
        self.assertEqual(got.returncode, 0, got.stderr)
