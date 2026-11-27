#!/usr/bin/env python3
"""无障碍检查：读屏和键盘用户也要能用这个小窝。

2026-10-24 补的一轮，之前完全没查过这个维度。当时量出来的问题：
  · 按钮没有 aria-keyshortcuts，<kbd> 里的数字被拼进了可读名称（"喂米饭1"）
  · #line 不是 live region，点按钮后台词变了读屏不知道
  · 装饰层没 aria-hidden，无障碍树里多一堆空盒子
  · 没有自定义 :focus-visible，深色底上键盘焦点圈不够明显

一半是读 HTML 就能查的（属性、CSS 规则），一半得在浏览器里量（可读名称、焦点顺序）。
找不到浏览器就只跑前一半。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import pathlib
import re
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from browser_cases import HTML, find_chrome, run_script  # noqa: E402

TEXT = HTML.read_text(encoding="utf-8")
BUTTONS = re.findall(r"<button[^>]*>.*?</button>", TEXT, re.S)


def tag_with_id(ident: str) -> str:
    m = re.search(rf"<[a-z0-9]+[^>]*\bid=\"{ident}\"[^>]*>", TEXT, re.S)
    if not m:
        raise AssertionError(f"index.html 里找不到 id={ident}")
    return m.group(0)


class TestMarkup(unittest.TestCase):
    def test_document_language(self):
        self.assertIn('<html lang="zh-CN">', TEXT)

    def test_chara_has_role_and_label(self):
        m = re.search(r'<svg[^>]*id="chara"[^>]*>', TEXT, re.S)
        self.assertIsNotNone(m)
        self.assertIn('role="img"', m.group(0))
        label = re.search(r'aria-label="([^"]+)"', m.group(0))
        self.assertIsNotNone(label)
        self.assertGreater(len(label.group(1)), 10, "aria-label 得说清楚这是谁")

    def test_decorative_layers_are_hidden(self):
        for selector in ('class="scene"', 'class="glow"'):
            with self.subTest(element=selector):
                m = re.search(rf"<[a-z]+[^>]*{re.escape(selector)}[^>]*>", TEXT)
                self.assertIsNotNone(m, f"找不到 {selector}")
                self.assertIn('aria-hidden="true"', m.group(0))

    def test_button_shortcuts_are_announced(self):
        self.assertEqual(len(BUTTONS), 4, "应该有四个按钮")
        for ident, key in (("feed", "1"), ("pat", "2"), ("dress", "3"), ("sleep", "4")):
            with self.subTest(button=ident):
                tag = tag_with_id(ident)
                self.assertIn(f'aria-keyshortcuts="{key}"', tag)

    def test_key_badges_are_hidden_from_screen_readers(self):
        self.assertEqual(TEXT.count('<kbd aria-hidden="true">'), 4)

    def test_line_is_a_live_region(self):
        tag = tag_with_id("line")
        self.assertIn('aria-live="polite"', tag)

    def test_peak_line_is_not_a_chatty_live_region(self):
        """峰谷那行每 30 秒刷新倒计时，做成 polite 会一直打断读屏。"""
        tag = tag_with_id("peak")
        self.assertIn('aria-live="off"', tag)

    def test_focus_visible_styles_exist(self):
        for selector in ("button:focus-visible", "h1:focus-visible"):
            with self.subTest(selector=selector):
                self.assertIn(selector, TEXT)
        self.assertRegex(TEXT, r"button:focus-visible\{[^}]*outline:2px solid")

    def test_button_names_have_no_glued_digit(self):
        """<kbd> 是装饰，别让它把"喂米饭"变成"喂米饭1"。"""
        for markup in BUTTONS:
            with self.subTest(button=markup[:40]):
                name = re.sub(r"<kbd[^>]*>.*?</kbd>", "", markup, flags=re.S)
                name = re.sub(r"<[^>]+>", "", name).strip()
                self.assertTrue(name, "按钮没有可读文字")
                self.assertFalse(re.search(r"\d$", name), f"可读名称末尾粘了数字：{name}")


class TestBrowser(unittest.TestCase):
    """在真浏览器里量可读名称和焦点顺序。"""

    SCRIPT = """
function nameOf(el) {
  var clone = el.cloneNode(true);
  Array.prototype.forEach.call(clone.querySelectorAll('[aria-hidden="true"]'),
                               function (n) { n.remove(); });
  return clone.textContent.replace(/\\s+/g, ' ').trim();
}
var btns = Array.prototype.slice.call(document.querySelectorAll('button'));
out.names = btns.map(nameOf);
out.ids = btns.map(function (b) { return b.id; });
out.tabIndexes = btns.map(function (b) { return b.tabIndex; });
out.lineLive = document.getElementById('line').getAttribute('aria-live');
out.shortcutSupport = btns.map(function (b) { return b.getAttribute('aria-keyshortcuts'); });
"""

    def test_noscript_hint_is_not_in_the_layout_when_js_runs(self):
        """开着脚本时，那句「要 JavaScript」的提示不该占着位置。"""
        chrome = find_chrome()
        if chrome is None:
            self.skipTest("没找到浏览器")
        got = run_script(chrome, """
out.shown = document.querySelectorAll('.noscript').length;
out.tags = document.querySelectorAll('noscript').length;
""")
        self.assertEqual(got["shown"], 0, "开着脚本还把提示挂在页面上")
        self.assertEqual(got["tags"], 1, "noscript 元素本身应该在（关掉脚本时才生效）")

    def test_accessible_names_and_focus_order(self):
        chrome = find_chrome()
        if chrome is None:
            self.skipTest("没找到浏览器")
        got = run_script(chrome, self.SCRIPT)
        self.assertEqual(got["ids"], ["feed", "pat", "dress", "sleep"],
                         "Tab 顺序应该就是按钮在页面上的顺序")
        self.assertTrue(all(t >= 0 for t in got["tabIndexes"]), "按钮都得能 Tab 到")
        self.assertEqual(got["shortcutSupport"], ["1", "2", "3", "4"])
        self.assertEqual(got["lineLive"], "polite")
        for name in got["names"]:
            self.assertTrue(name, "按钮没有可读名称")
            self.assertFalse(re.search(r"\d$", name), f"可读名称末尾粘了数字：{name}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
