#!/usr/bin/env python3
"""重新生成 assets/outfits.webp：主页七套衣服的对照图。

换装每加一套，对照图也得跟着重画。以前是手搓的临时脚本，2026-10-30 收进仓库：
读 index.html 里**真实的**换装分组和名字表，用无头 Chrome 逐套截图，再用 Pillow 拼成一张。
以后加了新衣服，跑一次 `make outfits` 就行，不用记那堆参数。

用法（在仓库根目录）:
    python3 bin/outfits_sheet.py                  # 重新生成 assets/outfits.webp
    python3 bin/outfits_sheet.py --out /tmp/a.png  # 换个输出位置
    python3 bin/outfits_sheet.py --list            # 只打印会画哪几套（不开浏览器）

依赖：无头 Chrome / Chromium + Pillow。CI 里那几个浏览器测试也是这么找 Chrome 的。
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"
DEFAULT_OUT = ROOT / "assets" / "outfits.webp"

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "chromium",
    "chromium-browser",
)

FONT_CANDIDATES = (
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
)

WINDOW = "900,1000"     # 跟先前手搓对照图时一致的窗口尺寸，角色约 520px 高
PAD = 18                # 裁角色时多留一点边
CELL = (300, 375)       # 每格缩放后的尺寸
LABEL_H = 44            # 名字那一行的高度
GAP = 14                # 格子之间的间距
BG = (12, 20, 44)       # 对照图底色


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if pathlib.Path(candidate).exists():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def parse_outfits(html: str) -> list[tuple[str, str]]:
    """从 index.html 里抠出 [(key, 显示名), ...]，顺序跟 OUTFITS 一致。"""
    m = re.search(r"var OUTFITS = \[([^\]]+)\];", html)
    if not m:
        raise SystemExit("index.html 里找不到 OUTFITS 数组")
    order = [x.strip().strip("'\"") for x in m.group(1).split(",") if x.strip()]

    m = re.search(r"var OUTFIT_NAMES = \{([^}]+)\};", html, re.S)
    if not m:
        raise SystemExit("index.html 里找不到 OUTFIT_NAMES 表")
    names = dict(re.findall(r"(\w+):\s*'([^']*)'", m.group(1)))

    missing = [key for key in order if key not in names]
    if missing:
        raise SystemExit(f"这些衣服没有显示名：{missing}")
    return [(key, names[key]) for key in order]


def page_with(src: str, js: str) -> pathlib.Path:
    """把一段脚本注到 index.html 末尾，生成一个临时页面。"""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="outfits-sheet-"))
    page = tmp / "page.html"
    page.write_text(src.replace("</body>", "<script>" + js + "</script>\n</body>", 1),
                    encoding="utf-8")
    return page


def run_chrome(chrome: str, args: list[str], url: str) -> subprocess.CompletedProcess:
    return subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                           f"--window-size={WINDOW}", *args, url],
                          capture_output=True, text=True, timeout=180)


def chara_rect(chrome: str, src: str) -> dict:
    """量一下角色在页面里的包围盒（每套衣服布局一样，量一次就够）。"""
    page = page_with(src,
                     "var b = document.getElementById('chara').getBoundingClientRect();"
                     "document.body.setAttribute('data-rect', JSON.stringify("
                     "{x:b.x, y:b.y, w:b.width, h:b.height}));")
    got = run_chrome(chrome, ["--virtual-time-budget=2500", "--dump-dom"], page.as_uri())
    m = re.search(r'data-rect="([^"]+)"', got.stdout)
    if not m:
        raise SystemExit("量不到角色的位置——页面可能没加载成功")
    return json.loads(m.group(1).replace("&quot;", '"'))


def screenshot(chrome: str, src: str, key: str, out: pathlib.Path) -> None:
    page = page_with(src, f"document.getElementById('chara').setAttribute('data-outfit','{key}');")
    got = run_chrome(chrome, ["--virtual-time-budget=2500", f"--screenshot={out}"], page.as_uri())
    if not out.exists():
        raise SystemExit(f"截图失败（{key}）：{got.stderr[-500:]}")


def load_font(size: int):
    from PIL import ImageFont
    for candidate in FONT_CANDIDATES:
        if pathlib.Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def compose(shots: list[tuple[pathlib.Path, str, dict]], out: pathlib.Path) -> tuple[int, int]:
    """把裁好的角色格子拼成一张对照图。"""
    from PIL import Image, ImageDraw

    cell_w, cell_h = CELL
    width = GAP + len(shots) * (cell_w + GAP)
    height = GAP + cell_h + LABEL_H + GAP
    sheet = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(sheet)
    font = load_font(26)

    for i, (png, label, rect) in enumerate(shots):
        im = Image.open(png).convert("RGB")
        box = (int(rect["x"] - PAD), int(rect["y"] - PAD),
               int(rect["x"] + rect["w"] + PAD), int(rect["y"] + rect["h"] + PAD))
        im = im.crop(box).resize((cell_w, cell_h), Image.LANCZOS)
        x = GAP + i * (cell_w + GAP)
        sheet.paste(im, (x, GAP))
        text_w = draw.textlength(label, font=font)
        draw.text((x + (cell_w - text_w) / 2, GAP + cell_h + 10), label,
                  font=font, fill=(214, 224, 245))

    out.parent.mkdir(parents=True, exist_ok=True)
    save_image(sheet, out)
    return sheet.size


def save_image(im, out):
    """按后缀存图：.webp 用有损压缩（够清楚、体积小得多），别的格式照旧。"""
    out = pathlib.Path(out)
    if out.suffix.lower() == ".webp":
        im.save(out, "WEBP", quality=86, method=6)
    else:
        im.save(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="重新生成主页换装对照图 assets/outfits.webp")
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT,
                        help="输出路径（默认 assets/outfits.webp）")
    parser.add_argument("--list", action="store_true", help="只打印会画哪几套，不开浏览器")
    args = parser.parse_args(argv)

    try:
        from PIL import Image  # noqa: F401  这里只是提前确认 Pillow 在
    except ImportError:
        raise SystemExit("需要 Pillow：python3 -m pip install pillow")

    src = HTML.read_text(encoding="utf-8")
    outfits = parse_outfits(src)

    if args.list:
        for key, label in outfits:
            print(f"{key:10s} {label}")
        return 0

    chrome = find_chrome()
    if chrome is None:
        raise SystemExit("找不到无头 Chrome/Chromium——装一个，或者用 --list 只看清单")

    with tempfile.TemporaryDirectory(prefix="outfits-shots-") as tmp:
        rect = chara_rect(chrome, src)
        shots = []
        for key, label in outfits:
            png = pathlib.Path(tmp) / f"{key}.png"
            screenshot(chrome, src, key, png)
            shots.append((png, label, rect))
        size = compose(shots, args.out)

    print(f"画好了：{args.out}（{size[0]}×{size[1]}，{len(outfits)} 套衣服）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
