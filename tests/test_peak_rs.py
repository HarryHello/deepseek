#!/usr/bin/env python3
"""峰谷规则的 Rust 实现 vs Python 实现：对拍。

Rust 版故意不依赖任何 crate（没有 chrono），用 rustc 一条命令就能编译，
所以这里不需要联网、不需要 cargo。机器上没装 rustc 就跳过。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import peak_cases  # noqa: E402
from peak_cases import HOLIDAYS, assert_agree, make_timestamps  # noqa: E402

ROOT = peak_cases.ROOT
RS_SRC = ROOT / "bin" / "peakrs" / "main.rs"


class TestRustMatchesPython(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("rustc") is None:
            raise unittest.SkipTest("机器上没有 rustc，跳过对拍")
        cls.tmp = pathlib.Path(tempfile.mkdtemp(prefix="peakrs-"))
        cls.binary = cls.tmp / "peakrs"
        build = subprocess.run(
            ["rustc", "-O", "--edition", "2021", str(RS_SRC), "-o", str(cls.binary)],
            capture_output=True, text=True, timeout=300,
        )
        if build.returncode != 0:
            raise AssertionError(f"rustc 编译失败:\n{build.stderr}")
        cls.build_stderr = build.stderr
        cls.stamps = make_timestamps()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(getattr(cls, "tmp", None), ignore_errors=True)

    def run_rs(self, makeup_as_peak: bool) -> list[str]:
        args = [str(self.binary), "--lines", "--holidays", str(HOLIDAYS)]
        if makeup_as_peak:
            args.append("--makeup-as-peak")
        stdin_text = "\n".join(t.isoformat() for t in self.stamps) + "\n"
        got = subprocess.run(args, input=stdin_text, capture_output=True,
                             text=True, timeout=120)
        self.assertEqual(got.returncode, 0, got.stderr)
        return [ln for ln in got.stdout.splitlines() if ln.strip()]

    def test_differential_default(self):
        assert_agree(self, self.run_rs(False), "rust", False)

    def test_differential_makeup_as_peak(self):
        assert_agree(self, self.run_rs(True), "rust", True)

    def test_rust_compiles_without_warnings(self):
        """自己写的日历换算是这次的重点，编译器一句 warning 都不该有。"""
        warnings = [ln for ln in self.build_stderr.splitlines() if "warning" in ln]
        self.assertEqual(warnings, [], f"rustc 报警告了：{warnings}")

    def test_rust_alone_on_a_known_point(self):
        got = subprocess.run(
            [str(self.binary), "--at", "2026-10-08 10:00", "--holidays", str(HOLIDAYS)],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn('"period": "peak"', got.stdout)
        self.assertIn("2026-10-08T12:00:00+08:00", got.stdout)

    def test_rust_rejects_garbage_input(self):
        got = subprocess.run(
            [str(self.binary), "--at", "明年八月", "--holidays", str(HOLIDAYS)],
            capture_output=True, text=True, timeout=60,
        )
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("看不懂", got.stderr)


class TestRustSource(unittest.TestCase):
    def test_no_external_crates(self):
        """说好了只用 std，就不许偷偷 use 外部 crate。"""
        src = RS_SRC.read_text(encoding="utf-8")
        uses = set(re.findall(r"^\s*use\s+([a-zA-Z_]\w*)", src, re.M))
        # std 是标准库，super/crate 是模块内引用，都不算外部依赖
        self.assertEqual(uses - {"std", "super", "crate"}, set(),
                         f"出现了外部依赖：{sorted(uses)}")
        self.assertNotIn("extern crate", src)

    def test_rust_unit_tests_pass(self):
        """Rust 源码自带 3 个单元测试（星期约定、日历往返、ISO 解析）。"""
        if shutil.which("rustc") is None:
            self.skipTest("机器上没有 rustc")
        with tempfile.TemporaryDirectory(prefix="peakrs-test-") as tmp:
            binary = pathlib.Path(tmp) / "peakrs_test"
            build = subprocess.run(
                ["rustc", "-O", "--edition", "2021", "--test", str(RS_SRC), "-o", str(binary)],
                capture_output=True, text=True, timeout=300,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("3 passed", run.stdout)
