#!/usr/bin/env python3
"""终端 ASCII 鲸鱼的测试。

这是人家最早写的那个工具，一直没测试——补上。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import contextlib
import io
import pathlib
import re
import subprocess
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))

import whale  # noqa: E402

ESC = "\033"


class WhaleTestCase(unittest.TestCase):
    """守住全局开关：main() 会把 USE_COLOR 改掉，别污染别的测试。"""

    def setUp(self):
        self._color = whale.USE_COLOR
        self._sys = whale.sys
        self._time = whale.time

    def tearDown(self):
        whale.USE_COLOR = self._color
        whale.sys = self._sys
        whale.time = self._time


class TestMessageWrapping(WhaleTestCase):
    """自定义台词要自己折行，别把鲸鱼顶出屏幕。"""

    def test_short_text_is_untouched(self):
        self.assertEqual(whale.wrap_message("哼", 40), "哼")

    def test_long_cjk_text_wraps_within_limit(self):
        text = "主人晚安今天也辛苦啦这是人家自己写的一句台词看看会不会折行"
        wrapped = whale.wrap_message(text, 12)
        lines = wrapped.splitlines()
        self.assertGreater(len(lines), 1, "这么长还没折？")
        for line in lines:
            self.assertLessEqual(whale.display_width(line), 12, line)
        self.assertEqual("".join(lines), text, "折行不许丢字")

    def test_explicit_newlines_are_kept(self):
        wrapped = whale.wrap_message("第一行\n第二行", 40)
        self.assertEqual(wrapped.splitlines(), ["第一行", "第二行"])

    def test_width_counts_cjk_as_two(self):
        self.assertEqual(whale.display_width("abc"), 3)
        self.assertEqual(whale.display_width("米饭"), 4)

    def test_multiline_message_keeps_the_indent(self):
        whale.USE_COLOR = False       # 只看排版，别让颜色转义挡在缩进后面
        frame = whale.build_frame(0, "第一行\n第二行")
        self.assertIn("   第一行", frame)
        self.assertIn("   第二行", frame)


class TestArt(WhaleTestCase):
    def test_art_has_same_line_count_as_body(self):
        for phase in range(6):
            with self.subTest(phase=phase):
                self.assertEqual(len(whale.build_whale(phase)), len(whale.BODY))

    def test_body_part_is_identical_across_phases(self):
        base = whale.build_whale(0)
        for phase in (1, 2, 3):
            with self.subTest(phase=phase):
                head = whale.build_whale(phase)[: whale.TAIL_FROM]
                self.assertEqual(head, base[: whale.TAIL_FROM])

    def test_tail_actually_moves(self):
        arts = {"\n".join(whale.build_whale(p)) for p in range(3)}
        self.assertEqual(len(arts), 3, "三种尾巴姿势应该产生三份不同的画面")

    def test_phase_wraps_around(self):
        for phase in range(3):
            with self.subTest(phase=phase):
                self.assertEqual(whale.build_whale(phase), whale.build_whale(phase + 3))

    def test_every_tail_row_is_applied(self):
        """三种姿势的每一行尾巴都得真的拼上去。

        改坏一行（比如 `tail[:2]`）画面只是「短了一截」，看起来仍然像条鲸鱼，
        只比较三份画面不同是抓不住的——所以逐行对着 TAILS 核一遍。
        """
        for phase, tail in enumerate(whale.TAILS):
            art = whale.build_whale(phase)
            for offset, suffix in enumerate(tail):
                with self.subTest(phase=phase, row=offset):
                    expected = whale.BODY[whale.TAIL_FROM + offset] + suffix
                    self.assertEqual(art[whale.TAIL_FROM + offset], expected)

    def test_tail_lands_on_the_expected_rows(self):
        art = whale.build_whale(0)  # 尾鳍向上甩
        self.assertTrue(art[4].endswith("_/\\"))
        self.assertTrue(art[5].endswith("   \\"))
        self.assertEqual(art[6], whale.BODY[6], "这一行不该被尾巴碰到")

    def test_art_fits_the_minimum_width_it_demands(self):
        """main() 要求终端至少 MIN_WIDTH 列——那鲸鱼自己就不能超过这个宽度。

        现在是「正好等于」：尾鳍向下的那一帧最宽，52 列，一点余量都没有。
        这条测试就是防止有人把画面画宽了、却忘了把门槛一起调上去。
        """
        widest = 0
        for phase in range(3):
            for line in whale.build_whale(phase):
                widest = max(widest, len(line))
        self.assertLessEqual(widest, whale.MIN_WIDTH,
                             f"最宽的一行 {widest} 列，超过了 {whale.MIN_WIDTH} 列的门槛")

    def test_minimum_width_is_not_absurd(self):
        """门槛也不能乱涨，不然窄终端就永远看不了鲸鱼了。"""
        self.assertGreaterEqual(whale.MIN_WIDTH, 40)
        self.assertLessEqual(whale.MIN_WIDTH, 80)

    def test_art_lines_are_strings_without_trailing_escapes(self):
        for line in whale.build_whale(0):
            self.assertIsInstance(line, str)
            self.assertNotIn(ESC, line, "上色是 build_frame 的事，原始画面不该带转义序列")


class TestFrame(WhaleTestCase):
    def test_message_is_shown(self):
        frame = whale.build_frame(0, "米饭呢？")
        self.assertIn("米饭呢？", frame)

    def test_no_color_has_no_escapes(self):
        whale.USE_COLOR = False
        frame = whale.build_frame(3, "哼")
        self.assertNotIn(ESC, frame)

    def test_color_adds_escapes(self):
        whale.USE_COLOR = True
        frame = whale.build_frame(3, "哼")
        self.assertIn(ESC, frame)
        self.assertIn(whale.RESET, frame)

    def test_bubbles_cycle_every_two_ticks(self):
        expected = [1, 1, 2, 2, 3, 3, 4, 4]
        whale.USE_COLOR = False
        for tick, want in enumerate(expected):
            with self.subTest(tick=tick):
                frame = whale.build_frame(tick, "哼")
                m = re.search(r"^ +(o(?:  o)*)$", frame, re.M)
                self.assertIsNotNone(m, f"第 {tick} 帧没找到气泡行")
                self.assertEqual(m.group(1).count("o"), want)

    def test_frames_differ_between_tail_phases(self):
        frames = {whale.build_frame(t, "哼") for t in range(3)}
        self.assertEqual(len(frames), 3)


class TestColorHelper(WhaleTestCase):
    def test_wraps_when_on(self):
        whale.USE_COLOR = True
        self.assertEqual(whale.c("汪", whale.BLUE), f"{whale.BLUE}汪{whale.RESET}")

    def test_plain_when_off(self):
        whale.USE_COLOR = False
        self.assertEqual(whale.c("汪", whale.BLUE), "汪")


class FakeTTY(io.StringIO):
    def isatty(self) -> bool:
        return True


class TestMain(WhaleTestCase):
    def run_main(self, argv, *, tty=False, width=80, height=24, interrupt_after=None):
        """跑一遍 main()，把 stdout / sleep 都换成假的。

        注意两个出口：whale.py 里既用 sys.stdout.write（走我们塞进去的假 stdout），
        也用 print()（走真正的 sys.stdout，得用 redirect_stdout 收）——两个都要接住。
        """
        out = FakeTTY() if tty else io.StringIO()
        captured = io.StringIO()
        sleeps: list[float] = []
        calls = {"n": 0}

        def fake_sleep(seconds):
            sleeps.append(seconds)
            calls["n"] += 1
            if interrupt_after is not None and calls["n"] >= interrupt_after:
                raise KeyboardInterrupt

        whale.sys = types.SimpleNamespace(
            stdout=out,
            stderr=sys.stderr,
            exit=sys.exit,
        )
        whale.time = types.SimpleNamespace(sleep=fake_sleep)
        whale.shutil = types.SimpleNamespace(
            get_terminal_size=lambda *_: __import__("os").terminal_size((width, height))
        )
        with contextlib.redirect_stdout(captured):
            code = whale.main(argv)
        return code, out.getvalue() + captured.getvalue(), sleeps

    def test_frames_flag_prints_that_many_frames(self):
        code, out, _ = self.run_main(["--frames", "3", "--no-color"])
        self.assertEqual(code, 0)
        self.assertEqual(sum(out.count(line) for line in whale.LINES), 3)

    def test_no_color_when_piped(self):
        code, out, _ = self.run_main(["--frames", "2"])
        self.assertEqual(code, 0)
        self.assertNotIn(ESC, out)

    def test_color_when_tty(self):
        code, out, _ = self.run_main(["--frames", "2"], tty=True)
        self.assertEqual(code, 0)
        self.assertIn(ESC, out)
        self.assertIn("\033[?25l", out, "应该把光标藏起来")
        self.assertIn("\033[?25h", out, "收尾要把光标还回去")

    def test_narrow_terminal_refuses_and_exits_1(self):
        code, out, _ = self.run_main(["--frames", "1"], width=51)
        self.assertEqual(code, 1)
        self.assertIn("太窄", out)
        self.assertNotIn(".   .", out, "拒绝了就不该再画鲸鱼")

    def test_minimum_width_is_accepted(self):
        code, out, _ = self.run_main(["--frames", "1", "--no-color"], width=52)
        self.assertEqual(code, 0)
        self.assertIn(".   .", out)

    def test_say_keeps_the_same_line(self):
        """给了台词就一直说这一句，不许过一会儿又换回随机台词。"""
        code, out, _ = self.run_main(["--frames", "3", "--say", "主人晚安", "--no-color"])
        self.assertEqual(code, 0)
        self.assertEqual(out.count("主人晚安"), 3)
        for line in whale.LINES:
            self.assertNotIn(line, out)

    def test_say_wraps_to_the_terminal_width(self):
        text = "人家" * 40          # 160 列，比 80 列终端宽得多
        code, out, _ = self.run_main(["--frames", "1", "--say", text, "--no-color"], width=80)
        self.assertEqual(code, 0)
        shown = [ln for ln in out.splitlines() if "人家" in ln]
        self.assertGreater(len(shown), 1, "这么长一句应该有折行")
        for line in shown:
            self.assertLessEqual(whale.display_width(line.strip()), 80, line)

    def test_say_without_a_value_is_rejected(self):
        with self.assertRaises(SystemExit) as caught, \
                contextlib.redirect_stderr(io.StringIO()):
            self.run_main(["--frames", "1", "--say"])
        self.assertNotEqual(caught.exception.code, 0)

    def test_fps_turns_into_delay(self):
        _, _, sleeps = self.run_main(["--frames", "3", "--no-color", "--fps", "4"])
        self.assertEqual(len(sleeps), 2, "3 帧只该睡 2 次（最后一帧不用等）")
        self.assertAlmostEqual(sleeps[0], 0.25, places=6)

    def test_absurd_fps_is_clamped(self):
        _, _, sleeps = self.run_main(["--frames", "2", "--no-color", "--fps", "0"])
        self.assertAlmostEqual(sleeps[0], 2.0, places=6, msg="fps=0 应该被夹到 0.5")

    def test_ctrl_c_says_goodbye_and_exits_cleanly(self):
        code, out, _ = self.run_main(["--frames", "10", "--no-color"], interrupt_after=2)
        self.assertEqual(code, 0)
        self.assertIn("沉下去", out)

    def test_long_message_does_not_break_the_padding(self):
        """留白只补不裁，不该出现负数把画面顶乱。"""
        code, out, _ = self.run_main(["--frames", "1", "--no-color"], height=5)
        self.assertEqual(code, 0)
        self.assertIn(".   .", out)


class TestCliSubprocess(unittest.TestCase):
    """真的把脚本跑起来看一眼（进程外，能验 tty 之外的路径）。"""

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "bin" / "whale.py"), *args],
            capture_output=True, text=True, timeout=60,
        )

    def test_frames_and_exit_code(self):
        got = self.run_cli("--frames", "2", "--fps", "60", "--no-color")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(sum(got.stdout.count(line) for line in whale.LINES), 2)

    def test_piped_output_is_plain(self):
        got = self.run_cli("--frames", "1", "--fps", "60")
        self.assertNotIn(ESC, got.stdout)

    def test_help_works(self):
        got = self.run_cli("--help")
        self.assertEqual(got.returncode, 0)
        self.assertIn("鲸鱼", got.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
