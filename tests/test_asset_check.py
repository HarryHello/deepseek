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
import json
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


class TestGeneratedStamp(Fixture):
    """拍完图以后记下主页的哈希——这样判断跟 mtime、clone、checkout 都无关了。"""

    def record(self) -> dict:
        return asset_check.write_stamp(self.root)

    def test_matching_stamp_means_fresh(self):
        self.make_all(5000, 4900)          # mtime 上主页更新
        self.record()
        self.assertEqual(asset_check.stale_images(self.root), [])

    def test_changed_page_makes_every_image_stale(self):
        self.make_all(5000, 4900)
        self.record()
        (self.root / "index.html").write_text("改过了", encoding="utf-8")
        self.assertEqual(asset_check.stale_images(self.root), list(asset_check.IMAGES))

    def test_missing_images_are_not_listed(self):
        self.make_all(5000, 4900)
        self.record()
        (self.root / asset_check.IMAGES[0]).unlink()
        (self.root / "index.html").write_text("改过了", encoding="utf-8")
        got = asset_check.stale_images(self.root)
        self.assertNotIn(asset_check.IMAGES[0], got)
        self.assertEqual(len(got), len(asset_check.IMAGES) - 1)

    def test_stamp_records_the_current_hash(self):
        self.make_all(5000, 4900)
        path = self.record()
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["sha256"], asset_check.page_hash(self.root))
        self.assertEqual(payload["images"], list(asset_check.IMAGES))

    def test_corrupt_stamp_falls_back_to_mtime(self):
        self.make_all(5000, 4900)
        (self.root / asset_check.STAMP).write_text("这不是 json", encoding="utf-8")
        self.assertEqual(asset_check.stale_images(self.root), list(asset_check.IMAGES))

    def test_repository_images_are_webp(self):
        """对照图现在是 WebP（q86）：1.3MB → 220KB；别哪天又换回 PNG 了。"""
        for rel in asset_check.IMAGES:
            with self.subTest(image=rel):
                self.assertTrue(rel.endswith(".webp"), rel)
                self.assertTrue((ROOT / rel).is_file(), rel)

    def test_repository_stamp_is_current(self):
        """仓库里提交的那份记录必须跟现在的主页对得上，否则体检会喊重拍。"""
        self.assertEqual(asset_check.stale_images(ROOT), [],
                         "assets/generated.json 过期了，跑 make assets 重拍并提交")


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

    def test_write_records_and_clears_the_hint(self):
        self.make_all(5000, 4900)
        code, out = self.run_cli("--write")
        self.assertEqual(code, 0)
        self.assertIn("记下了", out)
        code, out = self.run_cli()
        self.assertEqual((code, out), (0, ""))

    def test_nothing_to_say_when_everything_is_fresh(self):
        self.make_all(1000, 2000)
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
