#!/usr/bin/env python3
"""对照图过期检查（bin/asset_check.py）。

这段逻辑以前是 Makefile 里的一行 shell，写不进测试；
搬成脚本以后，终于能在临时目录里把「谁比谁新」这几种情况摆出来验一遍。

跑法（在仓库根目录）:
    python3 -m unittest tests.test_asset_check -v
"""

from __future__ import annotations

import contextlib
import io
import os
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))

import asset_check  # noqa: E402


class Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="asset-check-")
        self.root = pathlib.Path(self._tmp.name)
        (self.root / "assets").mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def touch(self, rel: str, seconds: int) -> pathlib.Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
        os.utime(path, (seconds, seconds))
        return path

    def make_all(self, page_seconds: int, image_seconds: int) -> None:
        self.touch("index.html", page_seconds)
        for i, rel in enumerate(asset_check.IMAGES):
            self.touch(rel, image_seconds + i)


class TestStaleImages(Fixture):
    def test_page_newer_than_images_is_reported(self):
        self.make_all(5000, 4900)
        self.assertEqual(asset_check.stale_images(self.root), list(asset_check.IMAGES))

    def test_images_newer_than_page_is_fine(self):
        self.make_all(1000, 2000)
        self.assertEqual(asset_check.stale_images(self.root), [])

    def test_only_the_stale_ones_are_listed(self):
        self.make_all(5000, 4900)
        fresh = asset_check.IMAGES[2]
        os.utime(self.root / fresh, (9000, 9000))
        got = asset_check.stale_images(self.root)
        self.assertNotIn(fresh, got)
        self.assertEqual(len(got), len(asset_check.IMAGES) - 1)

    def test_missing_image_is_not_reported(self):
        """图还没生成过（或者被删了）不该被当成「过期」，那是另一回事。"""
        self.make_all(5000, 4900)
        (self.root / asset_check.IMAGES[0]).unlink()
        self.assertNotIn(asset_check.IMAGES[0], asset_check.stale_images(self.root))

    def test_missing_page_reports_nothing(self):
        for rel in asset_check.IMAGES:
            self.touch(rel, 100)
        self.assertEqual(asset_check.stale_images(self.root), [])

    def test_same_mtime_is_not_stale(self):
        self.make_all(5000, 4900)
        for rel in asset_check.IMAGES:
            os.utime(self.root / rel, (5000, 5000))
        self.assertEqual(asset_check.stale_images(self.root), [])


class TestCommandLine(Fixture):
    def run_cli(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = asset_check.main(["--root", str(self.root), *args])
        return code, buf.getvalue()

    def test_prints_the_hint_with_the_file_names(self):
        self.make_all(5000, 4900)
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("make assets", out)
        for rel in asset_check.IMAGES:
            self.assertIn(rel, out)

    def test_quiet_mode_says_nothing(self):
        self.make_all(5000, 4900)
        code, out = self.run_cli("--quiet")
        self.assertEqual(code, 0)
        self.assertEqual(out, "")

    def test_nothing_to_say_when_everything_is_fresh(self):
        self.make_all(1000, 2000)
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
