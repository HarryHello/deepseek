#!/usr/bin/env python3
"""重拍「视线跟随」对照图 assets/gaze.webp。

三个机位：指针在左 / 正中 / 右。做法是把角色 SVG 挪到固定位置、放大 10 倍，
让眼睛那块正好铺满取景框；再 dispatch 一个 pointermove 事件，等缓动把瞳孔转到位，
最后按固定矩形裁图——不用量包围盒，也不依赖页面布局。

用法（在仓库根目录）:
    python3 bin/gaze_sheet.py                    # 重拍 assets/gaze.webp
    python3 bin/gaze_sheet.py --out /tmp/视线.png  # 换个输出位置

依赖：无头 Chrome / Chromium + Pillow。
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
DEFAULT_OUT = ROOT / "assets" / "gaze.webp"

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

# 取景框：viewBox 里 (104,140)-(216,218) 这块（额头到嘴角）× 放大倍数 10
EYE_VIEW = (104, 140, 216, 218)
ZOOM = 10
CANVAS = ((EYE_VIEW[2] - EYE_VIEW[0]) * ZOOM, (EYE_VIEW[3] - EYE_VIEW[1]) * ZOOM)  # 1120×780
WINDOW = f"{CANVAS[0]},{CANVAS[1]}"

POSITIONS = [
    (-320, "指针在左"),
    (0, "指针在正中"),
    (320, "指针在右"),
]

CELL = (495, 345)
GAP = 10
LABEL_H = 20
MARGIN = 20
BG = (12, 20, 44)


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if pathlib.Path(candidate).exists():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def frozen_page(src: str, js: str) -> pathlib.Path:
    """页面上只留角色、放大 10 倍、关掉所有动画——取景框位置就是固定的。"""
    css = f"""
<style>
* {{ animation: none !important; transition: none !important; }}
html, body {{ margin: 0; padding: 0; background: {BG}; overflow: hidden; }}
#chara {{
  position: absolute !important; left: -{EYE_VIEW[0] * ZOOM}px !important;
  top: -{EYE_VIEW[1] * ZOOM}px !important;
  height: {400 * ZOOM}px !important; width: auto !important;
  margin: 0 !important; filter: none !important;
}}
</style>
"""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gaze-sheet-"))
    page = tmp / "page.html"
    body = src.replace("</head>", css + "</head>", 1)
    body = body.replace("</body>", "<script>" + js + "</script>\n</body>", 1)
    page.write_text(body, encoding="utf-8")
    return page


def shoot(chrome: str, page: pathlib.Path, out: pathlib.Path) -> None:
    got = subprocess.run(
        [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
         f"--window-size={WINDOW}", "--virtual-time-budget=4000",
         f"--screenshot={out}", page.as_uri()],
        capture_output=True, text=True, timeout=180,
    )
    if not out.exists():
        raise SystemExit(f"截图失败：{got.stderr[-500:]}")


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
    parser = argparse.ArgumentParser(description="重拍视线跟随对照图 assets/gaze.webp")
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT,
                        help="输出路径（默认 assets/gaze.webp）")
    args = parser.parse_args(argv)

    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise SystemExit("需要 Pillow：python3 -m pip install pillow")

    src = HTML.read_text(encoding="utf-8")
    chrome = find_chrome()
    if chrome is None:
        raise SystemExit("找不到无头 Chrome/Chromium——装一个再来")

    cell_w, cell_h = CELL
    width = MARGIN * 2 + len(POSITIONS) * cell_w + GAP * (len(POSITIONS) - 1)
    height = MARGIN * 2 + LABEL_H + cell_h
    sheet = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(sheet)
    font = load_font(17)

    with tempfile.TemporaryDirectory(prefix="gaze-shots-") as tmp:
        for i, (dx, label) in enumerate(POSITIONS):
            png = pathlib.Path(tmp) / f"gaze-{i}.png"
            # 把 svg 挪到 body 根上再 dispatch 指针事件：位置确定，动画关掉
            js = (
                "var svg = document.getElementById('chara');"
                "document.body.appendChild(svg);"
                "Array.prototype.forEach.call(document.body.children, function (el) {"
                "  if (el !== svg) el.style.display = 'none';"
                "});"
                "var b = svg.getBoundingClientRect();"
                "var ex = b.left + b.width * 0.5, ey = b.top + b.height * 0.44;"
                f"window.dispatchEvent(new PointerEvent('pointermove', {{clientX: ex + ({dx}), "
                "clientY: ey, bubbles: true}));"
            )
            page = frozen_page(src, js)
            shoot(chrome, page, png)
            im = Image.open(png).convert("RGB").crop((0, 0, CANVAS[0], CANVAS[1]))
            im = im.resize((cell_w, cell_h), Image.LANCZOS)
            x = MARGIN + i * (cell_w + GAP)
            sheet.paste(im, (x, MARGIN + LABEL_H))
            text_w = draw.textlength(label, font=font)
            draw.text((x + (cell_w - text_w) / 2, MARGIN), label,
                      font=font, fill=(214, 224, 245))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    save_image(sheet, args.out)
    print(f"拍好了：{args.out}（{width}×{height}，{len(POSITIONS)} 个机位）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
