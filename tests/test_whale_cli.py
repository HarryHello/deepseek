#!/usr/bin/env python3
"""鲸鱼娘小助手的测试。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import io
import pathlib
import random
import subprocess
import sys
import unittest
from contextlib import redirect_stdout

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))

import whale_cli  # noqa: E402

MARKERS = ("嗯", "哼", "才不是")


class TestInvariant(unittest.TestCase):
    """招牌规矩：每句话里都得有「嗯」「哼」或「才不是」。"""

    def test_every_line_has_a_marker(self):
        for mood, lines in whale_cli.MOODS.items():
            for line in lines:
                with self.subTest(mood=mood, line=line):
                    self.assertTrue(
                        any(m in line for m in MARKERS),
                        f"{mood} 里的「{line}」一个标志词都没有",
                    )

    def test_replies_always_keep_the_promise(self):
        """随便丢什么进去，出来的话都得守规矩。"""
        rng = random.Random(20261004)
        inputs = [
            "你好", "人家胖吗", "有米饭吗", "摸摸头", "困了", "再见",
            "帮我写个排序", "为什么天是蓝的？", "asdfghjkl", "", "   ", "🙂",
            "hello", "EXIT", "谢谢", "主人最好了",
        ]
        for text in inputs:
            for _ in range(20):
                got = whale_cli.reply(text, rng)
                with self.subTest(text=text, got=got):
                    self.assertIsInstance(got, str)
                    self.assertTrue(got.strip(), "回了句空的")
                    self.assertTrue(any(m in got for m in MARKERS))

    def test_fallback_lines_also_keep_it(self):
        for line in whale_cli.FALLBACK:
            self.assertTrue(any(m in line for m in MARKERS), line)


class TestRouting(unittest.TestCase):
    """关键词该走到哪张嘴。"""

    CASES = [
        ("人家是不是胖了", "angry"),
        ("我想吃米饭", "happy"),
        ("摸摸头", "shy"),
        ("好困啊", "sleepy"),
        ("再见", "bye"),
        ("谢谢你", "hmph"),
        ("你好呀", "yes"),
        ("这个 bug 怎么办？", "deny"),
    ]

    def test_keywords_route_to_expected_mood(self):
        for text, expected in self.CASES:
            with self.subTest(text=text):
                self.assertEqual(whale_cli.pick_mood(text), expected)

    def test_unknown_input_has_no_mood(self):
        for text in ("asdfghjkl", "zxcv", "🙂", "", "   "):
            with self.subTest(text=text):
                self.assertIsNone(whale_cli.pick_mood(text))

    def test_reply_comes_from_the_matched_pool(self):
        rng = random.Random(1)
        for _ in range(30):
            self.assertIn(whale_cli.reply("好困啊", rng), whale_cli.MOODS["sleepy"])

    def test_unknown_input_comes_from_fallback(self):
        rng = random.Random(1)
        for _ in range(30):
            self.assertIn(whale_cli.reply("qwerty", rng), whale_cli.FALLBACK)

    def test_exit_words(self):
        for word in ("exit", "QUIT", "再见", "拜拜", " q "):
            with self.subTest(word=word):
                self.assertTrue(whale_cli.is_exit(word))
        for word in ("不退", "你好", ""):
            with self.subTest(word=word):
                self.assertFalse(whale_cli.is_exit(word))


class TestDeterminism(unittest.TestCase):
    def test_same_seed_same_answer(self):
        a = [whale_cli.reply("你好", random.Random(7)) for _ in range(3)]
        b = [whale_cli.reply("你好", random.Random(7)) for _ in range(3)]
        self.assertEqual(a, b)

    def test_different_seed_can_differ(self):
        picks = {whale_cli.reply("随便说点什么", random.Random(s)) for s in range(40)}
        self.assertGreater(len(picks), 1, "40 个种子都挑了同一句，兜底池是不是被写死了")


class TestCli(unittest.TestCase):
    """真的把脚本跑起来看一眼。"""

    def run_cli(self, *args, stdin: str = ""):
        return subprocess.run(
            [sys.executable, str(ROOT / "bin" / "whale_cli.py"), *args],
            input=stdin, capture_output=True, text=True, timeout=30,
        )

    def test_once_prints_exactly_one_line(self):
        got = self.run_cli("--once", "你好", "--seed", "3")
        self.assertEqual(got.returncode, 0, got.stderr)
        lines = [ln for ln in got.stdout.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, f"应该只有一行，实际：{lines!r}")
        self.assertTrue(any(m in lines[0] for m in MARKERS))

    def test_once_has_no_color_codes_when_piped(self):
        got = self.run_cli("--once", "你好")
        self.assertNotIn("\033[", got.stdout)

    def test_rules_flag_lists_every_mood(self):
        got = self.run_cli("--rules")
        self.assertEqual(got.returncode, 0, got.stderr)
        for mood, _ in whale_cli.RULES:
            self.assertIn(mood, got.stdout)

    def test_interactive_session_exits_cleanly(self):
        got = self.run_cli(stdin="你好\n人家胖吗\nexit\n")
        self.assertEqual(got.returncode, 0, got.stderr)
        said = [ln for ln in got.stdout.splitlines() if any(m in ln for m in MARKERS)]
        self.assertGreaterEqual(len(said), 3, f"说了 {len(said)} 句：{said!r}")

    def test_empty_line_still_gets_an_answer(self):
        got = self.run_cli(stdin="\nexit\n")
        self.assertEqual(got.returncode, 0, got.stderr)
        said = [ln for ln in got.stdout.splitlines() if any(m in ln for m in MARKERS)]
        self.assertGreaterEqual(len(said), 2, said)

    def test_main_once_writes_to_stdout(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = whale_cli.main(["--once", "你好", "--seed", "5", "--no-color"])
        self.assertEqual(code, 0)
        self.assertTrue(any(m in buf.getvalue() for m in MARKERS))


if __name__ == "__main__":
    unittest.main(verbosity=2)
