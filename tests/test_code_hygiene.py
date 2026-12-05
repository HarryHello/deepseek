#!/usr/bin/env python3
"""代码卫生检查：那些"不算 bug、但迟早咬人"的东西。

这是 2026-10-22 做技术债盘点时固化下来的。当时扫出 3 处未使用的 import、
Makefile 漏了两个测试文件、还有一处写死的过期日期——都是小毛病，
但没人盯着就会一直长。所以把扫描本身变成测试。

几条都很快（不碰 go / rustc / 浏览器），所以跟着 make test 一起跑。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import ast
import pathlib
import re
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
BIN = ROOT / "bin"
TESTS = ROOT / "tests"
README = ROOT / "README.md"
MAKEFILE = ROOT / "Makefile"

# 这些测试要外部工具链（go / rustc / 浏览器），不归 test-py 管
NEEDS_EXTERNAL = {"test_peak_go", "test_peak_rs", "test_home_peak", "test_a11y"}


def unused_imports(path: pathlib.Path) -> list[tuple[str, int]]:
    """用 AST 找出导入了却没用到的名字。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.append((alias.asname or alias.name.split(".")[0], node.lineno))
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                imported.append((alias.asname or alias.name, node.lineno))

    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    used |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    used |= {n.value.id for n in ast.walk(tree)
             if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}

    return [(name, line) for name, line in imported
            if name not in ("annotations", "*") and name not in used]


def python_files(folder: pathlib.Path) -> list[pathlib.Path]:
    return sorted(p for p in folder.glob("*.py") if "__pycache__" not in str(p))


class TestImports(unittest.TestCase):
    def test_no_unused_imports_in_bin(self):
        problems = []
        for path in python_files(BIN):
            problems += [f"{path.relative_to(ROOT)}:{line} {name}"
                         for name, line in unused_imports(path)]
        self.assertEqual(problems, [], "这些 import 没用上：\n  " + "\n  ".join(problems))

    def test_no_unused_imports_in_tests(self):
        problems = []
        for path in python_files(TESTS):
            problems += [f"{path.relative_to(ROOT)}:{line} {name}"
                         for name, line in unused_imports(path)]
        self.assertEqual(problems, [], "这些 import 没用上：\n  " + "\n  ".join(problems))


class TestCompiles(unittest.TestCase):
    def test_every_python_file_compiles(self):
        for path in python_files(BIN) + python_files(TESTS):
            with self.subTest(file=path.name):
                compile(path.read_text(encoding="utf-8"), str(path), "exec")


class TestCoverage(unittest.TestCase):
    def test_every_tool_is_mentioned_in_some_test(self):
        """bin/ 下每个工具，都该至少被一个测试文件提到。"""
        test_text = "\n".join(p.read_text(encoding="utf-8") for p in python_files(TESTS))
        naked = [p.name for p in python_files(BIN) if p.stem not in test_text]
        self.assertEqual(naked, [], f"这些工具没有任何测试提到：{naked}")

    def test_make_test_py_covers_all_toolchain_free_tests(self):
        """`make test-py` 说好了跑不需要外部工具链的全部测试，那就一个都别漏。"""
        listed = set(re.findall(r"tests\.(\w+)", MAKEFILE.read_text(encoding="utf-8")))
        expected = {p.stem for p in python_files(TESTS)
                    if p.stem.startswith("test_") and p.stem not in NEEDS_EXTERNAL}
        self.assertEqual(sorted(listed & expected), sorted(expected),
                         f"test-py 漏了：{sorted(expected - listed)}")
        self.assertEqual(listed & NEEDS_EXTERNAL, set(),
                         f"test-py 不该包含需要外部工具链的：{sorted(listed & NEEDS_EXTERNAL)}")


class TestDocs(unittest.TestCase):
    def test_readme_relative_links_exist(self):
        text = README.read_text(encoding="utf-8")
        missing = []
        for m in re.finditer(r"\]\((?!https?:)([^)#]+)", text):
            target = m.group(1).strip()
            if target and not (ROOT / target).exists():
                missing.append(target)
        self.assertEqual(missing, [], f"README 里这些链接指向不存在的文件：{missing}")

    def test_no_stale_hardcoded_check_date_in_tool_docstrings(self):
        """核对日期归 data/facts.json 管，工具里别再写死——写死了就一定会过期。"""
        offenders = []
        for path in python_files(BIN):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            doc = ast.get_docstring(tree) or ""
            if re.search(r"20\d\d-\d\d-\d\d\s*抓取", doc):
                offenders.append(path.name)
        self.assertEqual(offenders, [],
                         f"这些文件的文档里写死了抓取日期，改成指向 data/facts.json：{offenders}")


class TestSelfContained(unittest.TestCase):
    """主页说自己是「单文件、零依赖，双击就能看」——这条得有人守着。

    加一行 `<link href="https://fonts.googleapis.com/...">` 就能让离线打开悄悄变慢变丑，
    而且不会有任何报错，所以把它变成测试。
    """

    def setUp(self):
        self.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_no_http_urls(self):
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)

    def test_no_external_resources(self):
        for needle in ("<link", "<script src", "@import", "<img", " src="):
            with self.subTest(needle=needle):
                self.assertNotIn(needle, self.html,
                                 f"主页里出现了外部资源引用：{needle}")

    def test_it_is_a_single_file(self):
        """页面里只能有一个 <script> 块（就是自己那段），样式也全写在 <style> 里。"""
        self.assertEqual(self.html.count("<script"), 1)
        self.assertEqual(self.html.count("<style"), 1)
        self.assertEqual(self.html.count("</html>"), 1)


class TestSingleFileCss(unittest.TestCase):
    """单文件主页没有构建步骤，没人帮着删 CSS——那就让测试当那个「没人」。"""

    def setUp(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.style = re.search(r"<style>(.*?)</style>", html, re.S).group(1)

    def test_every_custom_property_is_used(self):
        declared = set(re.findall(r"--([\w-]+)\s*:", self.style))
        used = set(re.findall(r"var\(--([\w-]+)\)", self.style))
        unused = sorted(declared - used)
        self.assertEqual(unused, [], f"这些 CSS 变量定义了却没人用：{unused}")

    def test_every_keyframe_is_referenced(self):
        defined = set(re.findall(r"@keyframes\s+([\w-]+)", self.style))
        used = set(re.findall(r"animation(?:-name)?\s*:\s*([\w-]+)", self.style))
        orphan = sorted(defined - used)
        self.assertEqual(orphan, [], f"这些动画定义了却没人播：{orphan}")

    def test_every_animation_refers_to_a_defined_keyframe(self):
        defined = set(re.findall(r"@keyframes\s+([\w-]+)", self.style))
        used = set(re.findall(r"animation(?:-name)?\s*:\s*([\w-]+)", self.style))
        missing = sorted(used - defined)
        self.assertEqual(missing, [], f"这些动画名没定义（浏览器会静默忽略）：{missing}")


class TestNoJs(unittest.TestCase):
    """关掉脚本时得说一声——不然主人会以为这页坏了。"""

    def setUp(self):
        self.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_there_is_a_noscript_notice(self):
        self.assertIn("<noscript>", self.html)
        self.assertIn("</noscript>", self.html)

    def test_the_notice_says_what_needs_javascript(self):
        block = re.search(r"<noscript>(.*?)</noscript>", self.html, re.S).group(1)
        self.assertIn("JavaScript", block)
        self.assertIn("按钮", block)

    def test_the_notice_sits_inside_body(self):
        body_start = self.html.index("<body")
        block_at = self.html.index("<noscript>")
        self.assertGreater(block_at, body_start)


class TestMakeHelp(unittest.TestCase):
    """`make help` 是唯一的命令目录：能敲的目标都得在里面，别让人对着 Makefile 猜。"""

    def setUp(self):
        text = MAKEFILE.read_text(encoding="utf-8")
        self.phony = re.search(r"^\.PHONY:(.*)$", text, re.M).group(1).split()
        self.described = [
            m.group(1) for m in
            re.finditer(r"^([a-z][a-z0-9-]*):[^\n]*##", text, re.M)
        ]

    def test_phony_targets_are_all_described(self):
        """`.PHONY` 里登记了、却没有 `##` 说明的目标，`make help` 会漏掉它。"""
        missing = sorted(set(self.phony) - set(self.described))
        self.assertEqual(missing, [], f"这些目标没写 `##` 说明，make help 里看不见：{missing}")

    def test_nothing_described_is_missing_from_phony(self):
        extra = sorted(set(self.described) - set(self.phony))
        self.assertEqual(extra, [], f"这些目标写了说明却没进 .PHONY：{extra}")

    def test_help_actually_prints_them(self):
        got = subprocess.run(["make", "help"], cwd=ROOT, capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr)
        for name in self.phony:
            with self.subTest(name=name):
                self.assertRegex(got.stdout, rf"(?m)^\s*{re.escape(name)}\s")


class TestGitignore(unittest.TestCase):
    def test_build_artifacts_are_ignored(self):
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for pattern in ("__pycache__", "bin/peakgo/peakgo", "bin/peakrs/peakrs"):
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
