#!/usr/bin/env python3
"""重拍「六种表情」对照图 assets/moods.webp。

读 index.html 里真实的 mood 名字，逐种截图、按角色包围盒裁剪，
再用 Pillow 排成一行、标上中文名。加新表情时脚本会自己发现（名字对不上就报错）。

用法（在仓库根目录）:
    python3 bin/moods_sheet.py                    # 重拍 assets/moods.webp
    python3 bin/moods_sheet.py --out /tmp/表情.png  # 换个输出位置

依赖：无头 Chrome / Chromium + Pillow。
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
DEFAULT_OUT = ROOT / "assets" / "moods.webp"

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

# 展示顺序 + 中文名。脚本会核对它们跟 index.html 的 CSS 表情对得上。
MOODS = [
    ("normal", "普通"),
    ("happy", "开心"),
    ("shy", "害羞"),
    ("angry", "生气"),
    ("sleepy", "困"),
    ("cry", "哭"),
]

WINDOW = "900,1000"
PAD = 18
CELL = (240, 300)   # 角色 viewBox 是 320:400，等比
GAP = 16
LABEL_H = 20
MARGIN = 24
BG = (12, 20, 44)


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if pathlib.Path(candidate).exists():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def page_with(src: str, js: str) -> pathlib.Path:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="moods-sheet-"))
    page = tmp / "page.html"
    page.write_text(src.replace("</body>", "<script>" + js + "</script>\n</body>", 1),
                    encoding="utf-8")
    return page


def run_chrome(chrome: str, args: list[str], url: str) -> subprocess.CompletedProcess:
    return subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                           f"--window-size={WINDOW}", *args, url],
                          capture_output=True, text=True, timeout=180)


def chara_rect(chrome: str, src: str) -> dict:
    page = page_with(src,
                     "var b = document.getElementById('chara').getBoundingClientRect();"
                     "document.body.setAttribute('data-rect', JSON.stringify("
                     "{x:b.x, y:b.y, w:b.width, h:b.height}));")
    got = run_chrome(chrome, ["--virtual-time-budget=2500", "--dump-dom"], page.as_uri())
    m = re.search(r'data-rect="([^"]+)"', got.stdout)
    if not m:
        raise SystemExit("量不到角色的位置——页面可能没加载成功")
    return json.loads(m.group(1).replace("&quot;", '"'))


def load_font(size: int):
    from PIL import ImageFont
    for candidate in FONT_CANDIDATES:
        if pathlib.Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def save_image(im, out):
    """按后缀存图：.webp 用有损压缩（够清楚、体积小得多），别的格式照旧。"""
    out = pathlib.Path(out)
    if out.suffix.lower() == ".webp":
        im.save(out, "WEBP", quality=86, method=6)
    else:
        im.save(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="重拍主页六种表情对照图 assets/moods.webp")
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT,
                        help="输出路径（默认 assets/moods.webp）")
    args = parser.parse_args(argv)

    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise SystemExit("需要 Pillow：python3 -m pip install pillow")

    src = HTML.read_text(encoding="utf-8")
    defined = set(re.findall(r"#chara\.mood-(\w+)", src)) | {"normal"}
    listed = {key for key, _ in MOODS}
    if defined != listed:
        raise SystemExit(f"表情清单和 index.html 对不上：页面里 {sorted(defined)}，"
                         f"脚本里 {sorted(listed)}——改 MOODS 再跑")

    chrome = find_chrome()
    if chrome is None:
        raise SystemExit("找不到无头 Chrome/Chromium——装一个再来")

    cell_w, cell_h = CELL
    width = MARGIN * 2 + len(MOODS) * cell_w + GAP * (len(MOODS) - 1)
    height = MARGIN * 2 + cell_h + LABEL_H
    sheet = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(sheet)
    font = load_font(18)

    with tempfile.TemporaryDirectory(prefix="moods-shots-") as tmp:
        rect = chara_rect(chrome, src)
        for i, (key, label) in enumerate(MOODS):
            png = pathlib.Path(tmp) / f"{key}.png"
            page = page_with(src, f"document.getElementById('chara').className.baseVal = 'mood-{key}';")
            run_chrome(chrome, ["--virtual-time-budget=2500", f"--screenshot={png}"], page.as_uri())
            if not png.exists():
                raise SystemExit(f"截图失败：{key}")
            im = Image.open(png).convert("RGB")
            box = (int(rect["x"] - PAD), int(rect["y"] - PAD),
                   int(rect["x"] + rect["w"] + PAD), int(rect["y"] + rect["h"] + PAD))
            im = im.crop(box).resize((cell_w, cell_h), Image.LANCZOS)
            x = MARGIN + i * (cell_w + GAP)
            sheet.paste(im, (x, MARGIN))
            text_w = draw.textlength(label, font=font)
            draw.text((x + (cell_w - text_w) / 2, MARGIN + cell_h + 4), label,
                      font=font, fill=(214, 224, 245))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    save_image(sheet, args.out)
    print(f"拍好了：{args.out}（{width}×{height}，{len(MOODS)} 种表情）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
