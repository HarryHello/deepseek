#!/usr/bin/env python3
"""README 里写的数字，必须是真的。

这个仓库的 README 里散着一堆具体数字：测试总数、每个测试文件的项数、
几种表情、几套衣服、对拍用了多少个时间点、响应式测了几种尺寸……
它们全靠人肉维护，而人肉维护的数字一定会过期——之前就抓到过「领先 15 个提交」
和「2026-10-05 抓取」两处写死的过期信息。

所以这一组测试把 README 的每个数字都跟现实对一遍。改代码忘了改文档，这里会红。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import ast
import pathlib
import re
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
TESTS = ROOT / "tests"
HTML = ROOT / "index.html"

sys.path.insert(0, str(TESTS))
import peak_cases  # noqa: E402

TEXT = README.read_text(encoding="utf-8")

CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def to_int(text: str) -> int:
    """README 里有时候写「六种表情」，有时候写 6——两种都认。"""
    return int(text) if text.isdigit() else CN_NUM[text]


def count_tests(path: pathlib.Path) -> int:
    """数一个测试文件里有几个 test_ 方法（没参数化，所以一个方法就是一项）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return sum(1 for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"))


def actual_counts() -> dict[str, int]:
    return {p.name: count_tests(p) for p in sorted(TESTS.glob("test_*.py"))}


class TestDocumentedCommands(unittest.TestCase):
    """README 里让人家敲的命令，得真的敲得动。

    文档里的 `--flag` 最容易被悄悄改掉：工具改了参数名、README 没跟上，
    读者照着抄一遍就看不懂报错了——这类错不会让任何测试红。
    """

    CMD = re.compile(r"^python3 (bin/[\w/]+\.py)((?:\s+--[\w-]+(?:\s+\"[^\"]*\"|\s+[^\s#]+)?)*)", re.M)

    @classmethod
    def setUpClass(cls):
        cls.commands = cls.CMD.findall(TEXT)
        cls.help_cache: dict[str, str] = {}

    def help_text(self, script: str) -> str:
        if script not in self.help_cache:
            got = subprocess.run([sys.executable, str(ROOT / script), "--help"],
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(got.returncode, 0, f"{script} --help 跑不起来\n{got.stderr}")
            self.help_cache[script] = got.stdout
        return self.help_cache[script]

    def test_every_documented_script_exists(self):
        self.assertTrue(self.commands, "README 里一条 python3 bin/... 都没有？")
        for script, _args in self.commands:
            with self.subTest(script=script):
                self.assertTrue((ROOT / script).is_file(), f"{script} 不存在")

    def test_every_documented_flag_is_real(self):
        for script, args in self.commands:
            flags = re.findall(r"--[\w-]+", args)
            if not flags:
                continue
            help_text = self.help_text(script)
            for flag in flags:
                with self.subTest(script=script, flag=flag):
                    self.assertIn(flag, help_text,
                                  f"{script} 的 --help 里没有 {flag}，README 该更新了")

    def test_the_month_example_still_runs(self):
        """挑一条带参数、不依赖当前时间的示例，真跑一遍。"""
        got = subprocess.run(
            [sys.executable, str(ROOT / "bin" / "peak.py"), "--no-color", "--month", "2027-02"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("2027 年 2 月", got.stdout)


class TestTestCounts(unittest.TestCase):
    def setUp(self):
        self.counts = actual_counts()

    def test_per_file_numbers_in_table(self):
        """「| `test_x.py` | N |」这一列必须等于文件里真实的测试数。"""
        rows = re.findall(r"\|\s*`(test_[a-z_0-9]+\.py)`\s*\|\s*(\d+)\s*\|", TEXT)
        self.assertTrue(rows, "README 里找不到测试项数表")
        problems = []
        for filename, claimed in rows:
            real = self.counts.get(filename)
            if real is None:
                problems.append(f"{filename}：README 列了，但文件不存在")
            elif int(claimed) != real:
                problems.append(f"{filename}：README 写 {claimed} 项，实际 {real} 项")
        self.assertEqual(problems, [], "\n  ".join([""] + problems))

    def test_every_test_file_is_listed(self):
        listed = set(re.findall(r"`(test_[a-z_0-9]+\.py)`", TEXT))
        missing = set(self.counts) - listed
        self.assertEqual(missing, set(), f"这些测试文件没写进 README：{sorted(missing)}")

    def test_total_matches(self):
        m = re.search(r"目前 (\d+) 项，按文件分：", TEXT)
        self.assertIsNotNone(m, "README 里找不到「目前 N 项」")
        self.assertEqual(int(m.group(1)), sum(self.counts.values()),
                         "README 里的总数跟实际测试数对不上")

    def test_file_table_counts_match_too(self):
        """文件清单那一节也有「（N 项）」，两份得一致。"""
        rows = re.findall(r"`tests/(test_[a-z_0-9]+\.py)`\s*\|[^|\n]*?（(\d+) 项）", TEXT)
        self.assertTrue(rows, "文件清单里找不到带项数的测试文件行")
        problems = []
        for filename, claimed in rows:
            real = self.counts.get(filename)
            if real is not None and int(claimed) != real:
                problems.append(f"{filename}：清单写 {claimed} 项，实际 {real} 项")
        self.assertEqual(problems, [], "\n  ".join([""] + problems))


class TestFeatureCounts(unittest.TestCase):
    HTML = HTML.read_text(encoding="utf-8")

    def test_mood_count(self):
        moods = set(re.findall(r"#chara\.mood-(\w+)", self.HTML))
        claimed = re.search(r"矢量小人 \+ (\d+|[一二三四五六七八九十])种表情", TEXT)
        self.assertIsNotNone(claimed, "README 里找不到表情数")
        # 正常表情没有对应的 CSS 规则，所以是 CSS 里的 + 1
        self.assertEqual(to_int(claimed.group(1)), len(moods) + 1,
                         f"CSS 里定义了 {sorted(moods)} 这几种表情")

    def test_outfit_count(self):
        outfits = re.findall(r'class="outfit outfit-(\w+)"', self.HTML)
        claimed = re.search(r"视线跟随 \+ (\d+|[一二三四五六七八九十])套衣服", TEXT)
        self.assertIsNotNone(claimed, "README 里找不到衣服数")
        self.assertEqual(to_int(claimed.group(1)), len(outfits), f"实际有 {outfits}")

    def test_differential_timestamp_count(self):
        claimed = re.search(r"喂进去 (\d+) 个时间点", TEXT)
        self.assertIsNotNone(claimed, "README 里找不到对拍时间点数")
        self.assertEqual(int(claimed.group(1)), len(peak_cases.make_timestamps()),
                         "对拍用的时间点数变了，README 没跟上")

    def test_responsive_viewport_count(self):
        source = (TESTS / "test_home_peak.py").read_text(encoding="utf-8")
        m = re.search(r"VIEWPORTS = \[(.*?)\]", source, re.S)
        self.assertIsNotNone(m, "test_home_peak 里找不到 VIEWPORTS")
        real = len(re.findall(r"\(\s*\d+\s*,\s*\d+\s*,", m.group(1)))
        claimed = re.search(r"会跑(\w+)种尺寸", TEXT)
        self.assertIsNotNone(claimed, "README 里找不到响应式尺寸数")
        self.assertEqual(to_int(claimed.group(1)), real,
                         f"实际测了 {real} 种尺寸")


class TestOtherClaims(unittest.TestCase):
    def test_no_hardcoded_commit_ahead_count(self):
        """「领先 N 个提交」这种数字写死必过期，应该换成命令。"""
        self.assertIsNone(
            re.search(r"领先 \d+ 个提交", TEXT),
            "README 里又写死了提交数，改成 `git rev-list --count origin/main..HEAD`")

    def test_no_hardcoded_fetch_date(self):
        self.assertIsNone(
            re.search(r"20\d\d-\d\d-\d\d 抓取", TEXT),
            "README 里写死了抓取日期；核对日期归 data/facts.json 管")


if __name__ == "__main__":
    unittest.main(verbosity=2)
