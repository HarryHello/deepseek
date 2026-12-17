#!/usr/bin/env python3
"""CI 配置与 Makefile 的一致性。

这台机器上没有 YAML 解析器（PyYAML 没装），所以这里不做完整 YAML 校验，
只把关结构：CI 里 `make` 的每个目标，Makefile 里都得真的存在——
不然线上会红在一个跟代码毫无关系的地方。

完整的 YAML 解析是用 Ruby 自带的 psych 手工验过的：
    ruby -ryaml -e 'YAML.load_file(".github/workflows/ci.yml")'

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
MAKEFILE = ROOT / "Makefile"


class TestCiConfig(unittest.TestCase):
    def setUp(self):
        if not CI.exists() or not MAKEFILE.exists():
            self.skipTest("还没有 CI 配置或 Makefile")
        self.ci = CI.read_text(encoding="utf-8")
        self.mk = MAKEFILE.read_text(encoding="utf-8")

    def test_ci_runs_lint_and_tests(self):
        self.assertIn("make lint", self.ci)
        self.assertIn("make test", self.ci)

    def test_every_make_target_used_in_ci_exists(self):
        used = set(re.findall(r"\bmake\s+([a-z][\w-]*)", self.ci))
        defined = set(re.findall(r"^([a-z][\w-]*):", self.mk, re.M))
        self.assertTrue(used, "CI 里一个 make 都没用？")
        missing = used - defined
        self.assertEqual(missing, set(), f"CI 用了 Makefile 里没有的目标：{sorted(missing)}")

    def ci_python_versions(self) -> list[str]:
        """CI 矩阵里要跑的那几个 Python 版本。"""
        m = re.search(r"python-version:\s*\[([^\]]*)\]", self.ci)
        if not m:
            single = re.search(r'python-version:\s*"(\d+\.\d+)"', self.ci)
            return [single.group(1)] if single else []
        return re.findall(r'"(\d+\.\d+)"', m.group(1))

    def test_ci_runs_at_least_one_python(self):
        versions = self.ci_python_versions()
        self.assertTrue(versions, "CI 里看不出要跑哪个 Python")
        for version in versions:
            major, minor = (int(x) for x in version.split("."))
            self.assertGreaterEqual((major, minor), (3, 9), f"{version} 太老，zoneinfo 都没有")

    def test_ci_versions_match_what_we_verified(self):
        """CI 跑的版本要和 README 里说的、人家实际验过的一致（3.10 和 3.12）。"""
        versions = set(self.ci_python_versions())
        self.assertEqual(versions, {"3.10", "3.12"},
                         f"CI 现在跑 {sorted(versions)}，跟验过的不一样")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for version in versions:
            self.assertIn(f"Python {version}", readme,
                          f"CI 跑 {version}，README 里却没提这个版本")

    def test_ci_installs_typst_for_the_calendar_tests(self):
        """月历的编译测试要 typst；CI 不装的话那一项会静默跳过。"""
        self.assertIn("typst", self.ci)
        self.assertIn("typst-x86_64-unknown-linux-musl", self.ci)

    def test_ci_has_a_timeout(self):
        """卡住的 job 要自己死掉，别占着 6 小时把额度烧完。"""
        self.assertRegex(self.ci, r"timeout-minutes:\s*\d+")

    def test_ci_can_be_started_by_hand(self):
        """推之前想先跑一遍？workflow_dispatch 是唯一的手动入口。"""
        self.assertIn("workflow_dispatch", self.ci)

    def test_ci_uses_a_supported_runner(self):
        self.assertRegex(self.ci, r"runs-on:\s*ubuntu-")

    def test_ci_dry_run_clones_and_runs_both_commands(self):
        """推之前想预演一遍：`make ci` 得在干净 clone 里跑 lint 和 test。"""
        dry = subprocess.run(["make", "-n", "ci"], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("git clone", dry.stdout, "得从仓库 clone 一份干净的")
        self.assertIn("lint", dry.stdout)
        self.assertIn("test", dry.stdout)

    def test_ci_target_is_documented(self):
        self.assertIn("make ci ", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_make_test_actually_runs_unittest(self):
        dry = subprocess.run(["make", "-n", "test"], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("unittest", dry.stdout, "make test 得真的在跑测试")

    def test_make_targets_mentioned_in_readme_exist(self):
        """README 里让人家 `make xxx` 的地方，Makefile 里得真有这个目标。"""
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        used = set(re.findall(r"\bmake\s+([a-z][\w-]*)", readme))
        defined = set(re.findall(r"^([a-z][\w-]*):", self.mk, re.M))
        self.assertTrue(used, "README 里一个 make 都没提？")
        missing = used - defined
        self.assertEqual(missing, set(), f"README 写了但 Makefile 没有的目标：{sorted(missing)}")

    def test_makefile_python_scripts_exist(self):
        """Makefile 里 `python3 bin/xxx.py`（peak、facts、shot、responsive_sheet、moods_sheet、gaze_sheet……）提到的脚本都得在。"""
        scripts = set(re.findall(r"python3 (bin/[a-z_]+\.py)", self.mk))
        self.assertTrue(scripts, "Makefile 里一个 python 脚本都没提？")
        missing = [name for name in sorted(scripts) if not (ROOT / name).exists()]
        self.assertEqual(missing, [], f"Makefile 写了但文件不存在：{missing}")

    def test_assets_target_regenerates_every_sheet(self):
        """`make assets` 得把每张对照图的脚本都串上，漏一个就会有图悄悄过期。"""
        dry = subprocess.run(["make", "-n", "assets"], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        scripts = sorted(p.name for p in (ROOT / "bin").glob("*sheet.py")) + ["shot.py"]
        missing = [name for name in scripts if name not in dry.stdout]
        self.assertEqual(missing, [], f"make assets 漏了：{missing}")

    def test_ci_checks_the_toolchains_it_needs(self):
        """对拍依赖 go / rustc，CI 里得先确认它们在。"""
        for tool in ("go version", "rustc --version"):
            self.assertIn(tool, self.ci)


if __name__ == "__main__":
    unittest.main(verbosity=2)
