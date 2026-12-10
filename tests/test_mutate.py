#!/usr/bin/env python3
"""变异测试脚本自己的测试。

`bin/mutate.py` 靠「锚点」定位要改的那段源码，锚点一旦对不上，
它有可能一声不响地什么都不改却报告「全抓得住」——那比没有这个脚本更糟。
所以这里盯着四件事：锚点还在不在、还原干不干净、判定会不会反、命令行通不通。

跑法（在仓库根目录）:
    python3 -m unittest tests.test_mutate -v
"""

from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import mutate  # noqa: E402
from test_code_hygiene import NEEDS_EXTERNAL  # noqa: E402


class TestMutationTable(unittest.TestCase):
    def test_ids_are_unique(self):
        ids = [m["id"] for m in mutate.MUTATIONS]
        self.assertEqual(len(ids), len(set(ids)), f"有重名的刀：{ids}")

    def test_anchors_still_match_the_source(self):
        """源码一改，锚点就会对不上；对不上的刀必须被点名，而不是静默跳过。"""
        self.assertEqual(mutate.check_all(), [], "有锚点过期了，去改 bin/mutate.py")

    def test_every_mutation_actually_changes_something(self):
        for m in mutate.MUTATIONS:
            with self.subTest(id=m["id"]):
                self.assertNotEqual(m["old"], m["new"])
                self.assertTrue(m["tests"], "没指定拿哪组测试来验")

    def test_no_knife_needs_an_external_toolchain(self):
        """一刀要跑一组测试；那组测试要是需要 Chrome / go / rustc，
        没装的机器上会整组跳过，于是「没抓住」——报的是假警。"""
        bad = []
        for m in mutate.MUTATIONS:
            for module in m["tests"]:
                if module.split(".")[-1] in NEEDS_EXTERNAL:
                    bad.append(f"{m['id']} → {module}")
        self.assertEqual(bad, [], f"这些刀依赖外部工具链：{bad}")

    def test_target_files_exist(self):
        for m in mutate.MUTATIONS:
            with self.subTest(id=m["id"]):
                self.assertTrue((ROOT / m["file"]).is_file(), m["file"])


class TestEvaluate(unittest.TestCase):
    """判定逻辑本身：测试挂了才是「抓住」，测试全过就是「漏了」。"""

    def pick(self):
        return next(m for m in mutate.MUTATIONS if m["id"] == "peak-window-hours")

    def test_failing_tests_mean_caught(self):
        self.assertEqual(mutate.evaluate(self.pick(), runner=lambda _mods: False),
                         mutate.CAUGHT)

    def test_passing_tests_mean_survived(self):
        self.assertEqual(mutate.evaluate(self.pick(), runner=lambda _mods: True),
                         mutate.SURVIVED)

    def test_missing_anchor_is_reported_not_ignored(self):
        fake = {"id": "nope", "file": "bin/peak.py", "old": "这段源码不存在",
                "new": "x", "tests": ["tests.test_peak"], "why": ""}
        self.assertEqual(mutate.evaluate(fake), mutate.STALE)

    def test_source_is_restored_even_if_the_runner_explodes(self):
        path = ROOT / "bin" / "peak.py"
        before = path.read_text(encoding="utf-8")

        def boom(_mods):
            raise RuntimeError("测试跑一半炸了")

        with self.assertRaises(RuntimeError):
            mutate.evaluate(self.pick(), runner=boom)
        self.assertEqual(path.read_text(encoding="utf-8"), before, "原文没放回去")

    def test_modification_time_is_restored_too(self):
        """`make doctor` 靠 mtime 判断对照图过期；变异测试不该把主页摸新。

        2026-11-17 体检就因为这个喊过一次「图过期了」，其实内容一字没变。
        """
        path = ROOT / "bin" / "peak.py"
        before = path.stat().st_mtime_ns
        mutate.evaluate(self.pick(), runner=lambda _mods: True)
        self.assertEqual(path.stat().st_mtime_ns, before)

    def test_tests_pass_never_writes_bytecode(self):
        """跑变异测试的子进程不许写 pyc——否则还原后可能用到改坏版本的缓存。"""
        seen: dict = {}
        original = mutate.subprocess.run

        def fake_run(cmd, **kwargs):
            seen.update(kwargs)
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        mutate.subprocess.run = fake_run
        try:
            mutate.tests_pass(["tests.test_whale"])
        finally:
            mutate.subprocess.run = original
        self.assertEqual(seen["env"].get("PYTHONDONTWRITEBYTECODE"), "1")

    def test_restoring_clears_the_bytecode_cache(self):
        cache = ROOT / "bin" / "__pycache__"
        cache.mkdir(exist_ok=True)
        marker = cache / "stale-marker.pyc"
        marker.write_bytes(b"stale")
        mutate.evaluate(self.pick(), runner=lambda _mods: True)
        self.assertFalse(marker.exists(), "还原以后该把这一层的 pyc 清掉")

    def test_source_is_restored_after_a_normal_run(self):
        path = ROOT / "bin" / "peak.py"
        before = path.read_text(encoding="utf-8")
        mutate.evaluate(self.pick(), runner=lambda _mods: True)
        self.assertEqual(path.read_text(encoding="utf-8"), before)


class TestLeftoverCheck(unittest.TestCase):
    """跑完以后要是文件还跟 HEAD 不一样，说明没还原干净——得喊出来。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="mutate-dirty-")
        self.root = pathlib.Path(self._tmp.name)
        self.file = self.root / "thing.py"
        self.file.write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "thing.py"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=t",
                        "commit", "-qm", "init"], cwd=self.root, check=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_clean_tree_reports_nothing(self):
        self.assertEqual(mutate.dirty_targets(self.root, ["thing.py"]), [])

    def test_modified_file_is_reported(self):
        self.file.write_text("x = 2\n", encoding="utf-8")
        self.assertEqual(mutate.dirty_targets(self.root, ["thing.py"]), ["thing.py"])

    def test_untracked_file_is_not_reported(self):
        (self.root / "new.py").write_text("y = 1\n", encoding="utf-8")
        self.assertEqual(mutate.dirty_targets(self.root, ["thing.py"]), [])

    def test_non_git_directory_is_ignored(self):
        with tempfile.TemporaryDirectory(prefix="mutate-nogit-") as tmp:
            path = pathlib.Path(tmp) / "thing.py"
            path.write_text("x = 1\n", encoding="utf-8")
            self.assertEqual(mutate.dirty_targets(pathlib.Path(tmp), ["thing.py"]), [])


class TestCommandLine(unittest.TestCase):
    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "bin" / "mutate.py"), *args],
            cwd=ROOT, capture_output=True, text=True, timeout=600,
        )

    def test_list_names_every_mutation(self):
        got = self.run_cli("--list")
        self.assertEqual(got.returncode, 0, got.stderr)
        for m in mutate.MUTATIONS:
            self.assertIn(m["id"], got.stdout)

    def test_check_passes_on_a_clean_tree(self):
        got = self.run_cli("--check")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        self.assertIn("锚点", got.stdout)

    def test_unknown_id_is_rejected(self):
        got = self.run_cli("--only", "no-such-knife")
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("没有这一刀", got.stdout + got.stderr)

    def test_one_real_mutation_end_to_end(self):
        """真跑一刀：改文件 → 跑测试 → 还原，全程走子进程。"""
        path = ROOT / "bin" / "whale.py"
        before = path.read_text(encoding="utf-8")
        got = self.run_cli("--only", "whale-tail-truncated")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        self.assertIn("抓住", got.stdout)
        self.assertEqual(path.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
