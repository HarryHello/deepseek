#!/usr/bin/env python3
"""重拍「屏幕放得下吗」的对照图：手机竖屏 vs 手机横屏。

无头 Chrome 的窗口宽度有下限（实测夹到 500），拍不出 390 宽的视口，
所以用 iframe 当取景框——跟 tests/test_home_peak.py 里量布局的办法一样。
两张 iframe 截在同一张画布上，旁边标好尺寸。

用法（在仓库根目录）:
    python3 bin/responsive_sheet.py                     # 重拍 assets/responsive.webp
    python3 bin/responsive_sheet.py --out /tmp/对照.png   # 换个输出位置

依赖：无头 Chrome / Chromium。
"""

from __future__ import annotations

import argparse
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"
DEFAULT_OUT = ROOT / "assets" / "responsive.webp"

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "chromium",
    "chromium-browser",
)

# 两张对照：一张手机竖屏（一屏放得下），一张手机横屏（矮视口会收起来）
PANES = [
    (390, 844, "手机竖屏 390×844"),
    (812, 375, "手机横屏 812×375"),
]

MARGIN = 24
GAP = 26
LABEL_H = 18
LABEL_GAP = 4


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if pathlib.Path(candidate).exists():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def wrapper_html() -> str:
    cells = []
    for w, h, label in PANES:
        cells.append(
            f'<div class="cell"><div class="label">{label}</div>'
            f'<iframe src="page.html" width="{w}" height="{h}" scrolling="no"></iframe></div>'
        )
    canvas_w = MARGIN + sum(w for w, _, _ in PANES) + GAP * (len(PANES) - 1) + MARGIN
    canvas_h = MARGIN + LABEL_H + LABEL_GAP + max(h for _, h, _ in PANES) + MARGIN
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; background: #111; }}
.wrap {{ display: flex; align-items: flex-start; gap: {GAP}px; padding: {MARGIN}px; }}
.cell {{ display: flex; flex-direction: column; gap: {LABEL_GAP}px; }}
.label {{ color: #9fb4d8; font: 12px/{LABEL_H}px -apple-system, "Hiragino Sans GB", sans-serif;
          height: {LABEL_H}px; white-space: nowrap; }}
iframe {{ border: 0; display: block; background: #000; }}
</style></head><body><div class="wrap">{''.join(cells)}</div></body></html>"""


def save_image(png: pathlib.Path, out: pathlib.Path) -> None:
    """Chrome 只会截 PNG；要 WebP 就转一下。"""
    if out.suffix.lower() == ".webp":
        from PIL import Image
        Image.open(png).convert("RGB").save(out, "WEBP", quality=86, method=6)
    else:
        shutil.copyfile(png, out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="重拍手机竖屏 / 横屏的排版对照图")
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT,
                        help="输出路径（默认 assets/responsive.webp）")
    args = parser.parse_args(argv)

    chrome = find_chrome()
    if chrome is None:
        raise SystemExit("找不到无头 Chrome/Chromium——装一个再来")

    canvas_w = MARGIN + sum(w for w, _, _ in PANES) + GAP * (len(PANES) - 1) + MARGIN
    canvas_h = MARGIN + LABEL_H + LABEL_GAP + max(h for _, h, _ in PANES) + MARGIN

    with tempfile.TemporaryDirectory(prefix="responsive-sheet-") as tmp:
        folder = pathlib.Path(tmp)
        (folder / "page.html").write_text(HTML.read_text(encoding="utf-8"), encoding="utf-8")
        page = folder / "wrapper.html"
        page.write_text(wrapper_html(), encoding="utf-8")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        shot_png = folder / "shot.png"
        got = subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--allow-file-access-from-files", f"--window-size={canvas_w},{canvas_h}",
             "--virtual-time-budget=6000", f"--screenshot={shot_png}", page.as_uri()],
            capture_output=True, text=True, timeout=180,
        )
        if not shot_png.exists():
            raise SystemExit(f"截图失败：{got.stderr[-500:]}")
        save_image(shot_png, args.out)

    print(f"拍好了：{args.out}（{canvas_w}×{canvas_h}，{len(PANES)} 个视口）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
