#!/usr/bin/env python3
"""给主页拍快照：README 里的预览图、指定衣服 / 表情的截图都用它。

以前这些图是手搓的，主页改一次就得重来一遍。2026-11-06 收进仓库：
读 index.html 找衣服和表情的真实名字，用无头 Chrome 截一张，存到指定位置。

用法（在仓库根目录）:
    python3 bin/shot.py                        # 拍 assets/preview.webp（900×1000 整页）
    python3 bin/shot.py --out /tmp/预览.png     # 换个输出位置
    python3 bin/shot.py --outfit hood          # 先换成鲸鱼帽再拍
    python3 bin/shot.py --mood sleepy          # 先换成困脸再拍
    python3 bin/shot.py --list                 # 只列出可用的衣服/表情，不开浏览器

依赖：无头 Chrome / Chromium（CI 里的浏览器测试也是这么找 Chrome 的）。
"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"
DEFAULT_OUT = ROOT / "assets" / "preview.webp"

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "chromium",
    "chromium-browser",
)

WINDOW = "900,1000"   # 跟 assets/preview.webp 一直以来的尺寸一致


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if pathlib.Path(candidate).exists():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def outfits_in(html: str) -> list[str]:
    return re.findall(r'class="outfit outfit-(\w+)"', html)


def moods_in(html: str) -> list[str]:
    """CSS 里定义过的表情（mood-normal 是默认，没有对应规则当它不算）。"""
    found = set(re.findall(r"#chara\.mood-(\w+)", html))
    return sorted({"normal"} | found)


def page_with(src: str, js: str) -> pathlib.Path:
    """把一段脚本注到 index.html 末尾，生成一个临时页面。"""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="shot-"))
    page = tmp / "page.html"
    body = src.replace("</body>", "<script>" + js + "</script>\n</body>", 1)
    page.write_text(body, encoding="utf-8")
    return page


def shoot(chrome: str, page: pathlib.Path, out: pathlib.Path) -> None:
    got = subprocess.run(
        [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
         f"--window-size={WINDOW}", "--virtual-time-budget=3000",
         f"--screenshot={out}", page.as_uri()],
        capture_output=True, text=True, timeout=180,
    )
    if not out.exists():
        raise SystemExit(f"截图失败：{got.stderr[-500:]}")


def save_image(png: pathlib.Path, out: pathlib.Path) -> None:
    """Chrome 只会截 PNG；要 WebP 就转一下。"""
    if out.suffix.lower() == ".webp":
        from PIL import Image
        Image.open(png).convert("RGB").save(out, "WEBP", quality=86, method=6)
    else:
        shutil.copyfile(png, out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="给主页拍快照（预览图 / 指定衣服或表情）")
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT,
                        help="输出路径（默认 assets/preview.webp）")
    parser.add_argument("--outfit", help="先换上的衣服（见 --list）")
    parser.add_argument("--mood", help="先换上的表情（见 --list）")
    parser.add_argument("--list", action="store_true", help="只列出可用的衣服和表情")
    args = parser.parse_args(argv)

    src = HTML.read_text(encoding="utf-8")
    outfits = outfits_in(src)
    moods = moods_in(src)

    if args.list:
        print("衣服：" + "、".join(outfits))
        print("表情：" + "、".join(moods))
        return 0

    if args.outfit and args.outfit not in outfits:
        raise SystemExit(f"没有这套衣服：{args.outfit}（可选：{' '.join(outfits)}）")
    if args.mood and args.mood not in moods:
        raise SystemExit(f"没有这个表情：{args.mood}（可选：{' '.join(moods)}）")

    chrome = find_chrome()
    if chrome is None:
        raise SystemExit("找不到无头 Chrome/Chromium——装一个，或者用 --list 只看清单")

    js = []
    if args.outfit:
        js.append(f"document.getElementById('chara').setAttribute('data-outfit','{args.outfit}');")
    if args.mood:
        js.append(f"var c = document.getElementById('chara'); c.className.baseVal = 'mood-{args.mood}';")
    page = page_with(src, "\n".join(js))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    # Chrome 的 --screenshot 只认 PNG：先拍成临时 PNG，要 WebP 再转
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="shot-")) / "shot.png"
    shoot(chrome, page, tmp)
    save_image(tmp, args.out)
    print(f"拍好了：{args.out}（{WINDOW.replace(',', '×')}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
