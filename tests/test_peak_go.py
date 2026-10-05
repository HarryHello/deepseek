#!/usr/bin/env python3
"""峰谷规则的 Go 实现 vs Python 实现：对拍。

机器上没装 go 就跳过。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import peak_cases  # noqa: E402
from peak_cases import HOLIDAYS, assert_agree, make_timestamps  # noqa: E402

ROOT = peak_cases.ROOT
GO_SRC = ROOT / "bin" / "peakgo"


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

    def test_differential_default(self):
        assert_agree(self, self.run_go(False), "go", False)

    def test_differential_makeup_as_peak(self):
        assert_agree(self, self.run_go(True), "go", True)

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
