#!/usr/bin/env python3
"""主页上的峰谷小挂件：它算出来的必须和 bin/peak.py 一样。

两道关：
  1. 内嵌在 index.html 里的节假日清单，必须跟 data/cn-holidays.txt 一字不差
     （两份数据是没法避免的：网页要能离线打开，不能去读本地文件；
       那就让测试来保证它俩不跑偏）
  2. 把 JS 的答案和 Python 的答案对拍——又一份独立实现，第四次了

机器上找不到浏览器就只跑第一道关。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import peak_cases  # noqa: E402
from peak_cases import make_timestamps  # noqa: E402

ROOT = peak_cases.ROOT
HTML = ROOT / "index.html"
DATA = ROOT / "data" / "cn-holidays.txt"

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "chromium",
    "chromium-browser",
)


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if pathlib.Path(candidate).exists():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def embedded_list(name: str) -> list[str]:
    """把 index.html 里内嵌的那串日期抠出来。"""
    text = HTML.read_text(encoding="utf-8")
    m = re.search(rf'var {name}\s*=\s*"([^"]*)"\.split\(" "\)', text)
    if not m:
        raise AssertionError(f"index.html 里找不到 {name}")
    return [d for d in m.group(1).split(" ") if d]


def data_file_lists() -> tuple[list[str], list[str]]:
    holidays, makeups = [], []
    for raw in DATA.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        (holidays if parts[1] == "holiday" else makeups).append(parts[0])
    return holidays, makeups


class TestEmbeddedCalendar(unittest.TestCase):
    def test_holidays_match_data_file(self):
        holidays, _ = data_file_lists()
        self.assertEqual(sorted(embedded_list("PEAK_HOLIDAYS")), sorted(holidays),
                         "index.html 里的节假日清单跟 data/cn-holidays.txt 不一致")

    def test_makeups_match_data_file(self):
        _, makeups = data_file_lists()
        self.assertEqual(sorted(embedded_list("PEAK_MAKEUPS")), sorted(makeups),
                         "index.html 里的调休清单跟 data/cn-holidays.txt 不一致")


def js_rows(stamps: list[datetime]) -> list[str]:
    """在无头浏览器里跑一遍 index.html，问它这些问题。"""
    chrome = find_chrome()
    if chrome is None:
        raise unittest.SkipTest("没找到浏览器，跳过 JS 对拍")

    page = HTML.read_text(encoding="utf-8")
    probe = """
<script>
(function(){
  var ts = %s;
  var out = [];
  function iso(ms){ return new Date(ms).toISOString().replace('.000Z','Z'); }
  for (var i = 0; i < ts.length; i++) {
    var ms = Date.parse(ts[i]);
    var sw = window.whalePeak.nextSwitchAt(ms);
    out.push(iso(ms) + '|' + (window.whalePeak.isPeakAt(ms) ? 'peak' : 'off-peak')
             + '|' + iso(sw.at) + '|' + (sw.peak ? 'peak' : 'off-peak'));
  }
  var pre = document.createElement('pre');
  pre.id = 'PROBE';
  pre.textContent = out.join('\\n');
  document.body.appendChild(pre);
})();
</script>
""" % json.dumps([t.isoformat() for t in stamps])

    with tempfile.TemporaryDirectory(prefix="homepeak-") as tmp:
        page_file = pathlib.Path(tmp) / "page.html"
        page_file.write_text(page.replace("</body>", probe + "</body>"), encoding="utf-8")
        got = subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--virtual-time-budget=6000",
             "--window-size=900,1000", "--dump-dom", page_file.as_uri()],
            capture_output=True, text=True, timeout=180,
        )
    m = re.search(r'<pre id="PROBE">(.*?)</pre>', got.stdout, re.S)
    if not m:
        raise AssertionError(f"没拿到结果，浏览器输出：\n{got.stdout[-2000:]}\n{got.stderr[-1000:]}")
    body = (m.group(1).replace("&gt;", ">").replace("&lt;", "<")
            .replace("&quot;", '"').replace("&amp;", "&"))
    return [ln for ln in body.splitlines() if ln.strip()]


def parse_row(line: str) -> tuple[datetime, str, datetime, str]:
    now, period, nxt, after = line.split("|")
    return (datetime.fromisoformat(now), period, datetime.fromisoformat(nxt), after)


class TestJsMatchesPython(unittest.TestCase):
    def test_js_differential(self):
        stamps = make_timestamps()
        rows_js = [parse_row(r) for r in js_rows(stamps)]
        rows_py = [parse_row(r) for r in peak_cases.python_rows(stamps, False)]
        self.assertEqual(len(rows_js), len(rows_py))
        bad = [(a, b) for a, b in zip(rows_js, rows_py) if a != b]
        if bad:
            sample = "\n".join(f"  js: {a}\n  py: {b}" for a, b in bad[:5])
            self.fail(f"{len(bad)}/{len(rows_py)} 个时间点 JS 与 Python 不一致：\n{sample}")

    def test_widget_actually_renders(self):
        """不只是算得对，还得真的写进了页面。"""
        chrome = find_chrome()
        if chrome is None:
            self.skipTest("没找到浏览器")
        with tempfile.TemporaryDirectory(prefix="homepeak-") as tmp:
            got = subprocess.run(
                [chrome, "--headless=new", "--disable-gpu", "--virtual-time-budget=3000",
                 "--window-size=900,1000", "--dump-dom", HTML.as_uri()],
                capture_output=True, text=True, timeout=120,
            )
        m = re.search(r'<p class="peak([^"]*)" id="peak">.*?<span id="peak-text">([^<]*)</span>',
                      got.stdout, re.S)
        self.assertIsNotNone(m, "页面上没找到峰谷那一行")
        self.assertIn("现在是", m.group(2))
        self.assertIn("还有", m.group(2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
