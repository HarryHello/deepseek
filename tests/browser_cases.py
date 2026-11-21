#!/usr/bin/env python3
"""浏览器相关测试的公共小工具。

被 tests/test_home_peak.py 和 tests/test_a11y.py 共用。
不是 test*.py，所以 unittest discover 不会把它当测试收走。
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"

CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "chromium",
    "chromium-browser",
)


def find_chrome() -> str | None:
    for candidate in CANDIDATES:
        if pathlib.Path(candidate).exists():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def run_script(chrome: str, script: str, *, page: pathlib.Path = HTML,
               budget: int = 4000, size: str = "900,1000",
               head_script: str | None = None, flush_after_ms: int = 0,
               flags: tuple[str, ...] = ()) -> dict:
    """在无头浏览器里打开页面，跑一段往 `out` 里塞东西的脚本，拿回 JSON。

    `head_script` 会被塞进 `<head>`，赶在主页自己的脚本之前执行——
    想模拟「上次已经存过档」这种状态，就得赶在这个点写 localStorage。
    `flush_after_ms` 让探针晚一点再写结果：要看「过了 30 秒之后页面变没变」时用。
    `flags` 是额外的 Chrome 开关（比如 `--force-prefers-reduced-motion`）。
    """
    flush = (
        "var pre = document.createElement('pre'); pre.id = 'PROBE';"
        "pre.textContent = JSON.stringify(out); document.body.appendChild(pre);"
    )
    if flush_after_ms:
        flush = f"setTimeout(function(){{{flush}}}, {flush_after_ms});"
    probe = (
        "<script>\n(function(){\nvar out = {};\n" + script + "\n" + flush + "\n})();\n</script>"
    )
    with tempfile.TemporaryDirectory(prefix="browser-case-") as tmp:
        target = pathlib.Path(tmp) / "page.html"
        html = page.read_text(encoding="utf-8")
        if head_script:
            html = html.replace("</head>", f"<script>{head_script}</script></head>", 1)
        target.write_text(html.replace("</body>", probe + "</body>"), encoding="utf-8")
        got = subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             f"--window-size={size}", f"--virtual-time-budget={budget}",
             *flags, "--dump-dom", target.as_uri()],
            capture_output=True, text=True, timeout=180,
        )
    m = re.search(r'<pre id="PROBE">(.*?)</pre>', got.stdout, re.S)
    if not m:
        raise AssertionError(f"探针没结果\n{got.stdout[-1500:]}\n{got.stderr[-800:]}")
    body = (m.group(1).replace("&gt;", ">").replace("&lt;", "<")
            .replace("&quot;", '"').replace("&amp;", "&"))
    return json.loads(body)
