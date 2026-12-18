#!/usr/bin/env python3
"""换装系统的一致性：JS 清单、SVG 分组、CSS 显隐、README 顺序，必须是一套。

换装是「加一套要改四处」的活：SVG 分组、CSS 显隐、JS 里的 OUTFITS /
OUTFIT_NAMES / OUTFIT_LINES，还有 README 里那句「在 A → B → … 之间循环」。
只要漏一处，页面不会报错，而是那套衣服永远穿不上、或者穿上以后没名字——
2026-10-29 加第六、第七套冬装时就是照着这份清单改的，所以顺手把它固化了。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"
README = ROOT / "README.md"

HTML_TEXT = HTML.read_text(encoding="utf-8")
README_TEXT = README.read_text(encoding="utf-8")


def js_list(name: str) -> list[str]:
    """从 index.html 里抠出 `var NAME = ['a', 'b'];` 这种数组。"""
    m = re.search(rf"var {name} = \[([^\]]+)\];", HTML_TEXT)
    if not m:
        raise AssertionError(f"index.html 里找不到 {name}")
    return [x.strip().strip("'\"") for x in m.group(1).split(",") if x.strip()]


def js_map(name: str) -> dict[str, str]:
    """从 index.html 里抠出 `var NAME = { a: '...', b: '...' };` 这种表。"""
    m = re.search(rf"var {name} = \{{([^}}]+)\}};", HTML_TEXT, re.S)
    if not m:
        raise AssertionError(f"index.html 里找不到 {name}")
    return dict(re.findall(r"(\w+):\s*'([^']*)'", m.group(1)))


class TestOutfitSources(unittest.TestCase):
    def setUp(self):
        self.outfits = js_list("OUTFITS")
        self.svg_groups = re.findall(r'class="outfit outfit-(\w+)"', HTML_TEXT)
        self.names = js_map("OUTFIT_NAMES")
        self.lines = js_map("OUTFIT_LINES")

    def test_js_list_matches_svg_groups(self):
        """OUTFITS 里有的，SVG 里都得有分组；反过来也一样。"""
        self.assertEqual(sorted(set(self.svg_groups)), sorted(set(self.outfits)),
                         "JS 的 OUTFITS 跟 SVG 的 .outfit-xxx 分组对不上")
        self.assertEqual(len(self.svg_groups), len(set(self.svg_groups)),
                         "SVG 里有重复的 outfit 分组")

    def test_names_cover_every_outfit(self):
        self.assertEqual(sorted(self.names), sorted(set(self.outfits)),
                         "OUTFIT_NAMES 少/多了条目")
        self.assertTrue(all(v.strip() for v in self.names.values()), "有衣服没名字")

    def test_lines_cover_every_outfit(self):
        self.assertEqual(sorted(self.lines), sorted(set(self.outfits)),
                         "OUTFIT_LINES 少/多了条目")
        self.assertTrue(all(v.strip() for v in self.lines.values()), "有衣服没台词")

    def test_names_are_unique(self):
        values = list(self.names.values())
        self.assertEqual(len(values), len(set(values)), f"衣服名字重复：{values}")

    def test_css_shows_each_outfit(self):
        """每套衣服都得有一条 `[data-outfit="x"] .outfit-x{display:block}` 的规则。"""
        shown = set(re.findall(r'#chara\[data-outfit="(\w+)"\]\s*\.outfit-\w+', HTML_TEXT))
        self.assertEqual(shown, set(self.outfits),
                         "CSS 里给衣服的显隐选择器对不上 OUTFITS")

    def test_overlay_groups_hidden_by_default_and_shown_with_outfit(self):
        """叠在头发上的配件（帽兜、发带）必须默认隐藏，只跟自己的衣服一起显示。"""
        overlays = set(re.findall(r'class="overlay-(\w+)"', HTML_TEXT))
        self.assertTrue(overlays, "index.html 里没有叠层配件（overlay-xxx）")
        hide_block = re.search(r"#chara \.outfit,[\s\S]*?\{display:none\}", HTML_TEXT)
        self.assertIsNotNone(hide_block, "找不到 .outfit 默认隐藏的那条 CSS")
        for name in sorted(overlays):
            with self.subTest(overlay=name):
                self.assertIn(f".overlay-{name}", hide_block.group(0),
                              f"叠层配件 {name} 没有默认隐藏，会一直显示在别的衣服上")
                self.assertRegex(HTML_TEXT, rf'#chara\[data-outfit="\w+"\]\s*\.overlay-{name}',
                                 f"叠层配件 {name} 没有对应的显隐选择器")
                self.assertIn(name, self.outfits, f"叠层配件 {name} 找不到对应衣服")

    def test_default_outfit_is_valid(self):
        m = re.search(r'id="chara"[^>]*data-outfit="(\w+)"', HTML_TEXT)
        self.assertIsNotNone(m, "找不到角色默认穿的衣服")
        default = m.group(1)
        self.assertIn(default, self.outfits, "默认衣服不在 OUTFITS 里")
        counter = re.search(r'id="outfit-name"[^>]*>([^<]+)<', HTML_TEXT)
        self.assertIsNotNone(counter, "找不到「穿着：xxx」那个占位文字")
        self.assertEqual(counter.group(1).strip(), self.names[default],
                         "页面初始的「穿着」文字跟默认衣服的名字对不上")

    def test_readme_cycle_order_matches(self):
        """README 里那句「在 A → B → … 之间循环」的顺序，得跟 OUTFITS 一致。"""
        m = re.search(r"在(.+?)之间循环", README_TEXT)
        self.assertIsNotNone(m, "README 里找不到换装顺序那句")
        readme_order = [x.strip() for x in m.group(1).split("→")]
        self.assertEqual(readme_order, [self.names[x] for x in self.outfits],
                         "README 的换装顺序跟 OUTFITS 对不上")

class TestOutfitsSheetScript(unittest.TestCase):
    SCRIPT = ROOT / "bin" / "outfits_sheet.py"

    def test_script_help_works(self):
        """一键重画对照图的脚本：至少得能 --help，而且认得 index.html。"""
        self.assertTrue(self.SCRIPT.exists(), "bin/outfits_sheet.py 不见了")
        got = subprocess.run([sys.executable, str(self.SCRIPT), "--help"],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(got.returncode, 0, f"--help 失败：{got.stderr[-300:]}")
        self.assertIn("outfits.webp", got.stdout)
        self.assertIn("index.html", self.SCRIPT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
