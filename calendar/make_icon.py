#!/usr/bin/env python3
"""手写的兜底节日图标：模型那边排不上队时，至少有一套能用的印章小鱼。"""
from pathlib import Path

RED, WHITE, NAVY, GOLD, GREEN = "#C0392B", "#FDFBF6", "#0B2545", "#C9A227", "#4C8C4A"

FISH = """
  <ellipse cx="54" cy="56" rx="27" ry="19" fill="{c}"/>
  <path d="M27 56 L12 43 L12 69 Z" fill="{c}"/>
  <path d="M54 37 L61 48 L47 48 Z" fill="{c}"/>
  <circle cx="64" cy="52" r="3.4" fill="{navy}"/>
  <path d="M68 63 q6 3 10 -1" stroke="{navy}" stroke-width="2.4" fill="none" stroke-linecap="round"/>
"""

FALLBACK_ONLY = ("guoqing", "zhongqiu")   # 只兜这两个：别的用模型出的

MOTIFS = {
    # 国庆：三颗金星（画在鱼前面，小图也看得见）
    "guoqing": ('<circle cx="50" cy="50" r="48" fill="{red}"/>'.format(red=RED), "", f"""
  <path d="M22 16 l3.6 7.3 l8 1.2 l-5.8 5.6 l1.4 8 l-7.2 -3.8 l-7.2 3.8 l1.4 -8 l-5.8 -5.6 l8 -1.2 z" fill="{GOLD}"/>
  <path d="M78 14 l2.6 5.3 l5.8 .8 l-4.2 4.1 l1 5.8 l-5.2 -2.7 l-5.2 2.7 l1 -5.8 l-4.2 -4.1 l5.8 -.8 z" fill="{GOLD}"/>
  <path d="M80 72 l2.4 4.9 l5.4 .8 l-3.9 3.8 l.9 5.4 l-4.8 -2.5 l-4.8 2.5 l.9 -5.4 l-3.9 -3.8 l5.4 -.8 z" fill="{GOLD}"/>"""),
    # 劳动：一把小扫帚
    "laodong": ('<circle cx="50" cy="50" r="48" fill="{red}"/>'.format(red=RED), f"""
  <rect x="66" y="70" width="20" height="5" rx="2" fill="{GOLD}" transform="rotate(35 66 70)"/>
  <path d="M70 76 l14 8 l-5 9 l-14 -8 z" fill="{WHITE}"/>""", ""),
    # 端午：一只粽子
    "duanwu": ('<circle cx="50" cy="50" r="48" fill="{navy}"/>'.format(navy=NAVY), f"""
  <path d="M18 78 L30 58 L42 78 Z" fill="{GREEN}"/>
  <path d="M26 72 l8 -8" stroke="{WHITE}" stroke-width="1.6"/>""", ""),
    # 中秋：一轮月亮
    "zhongqiu": ('<circle cx="50" cy="50" r="48" fill="{navy}"/>'.format(navy=NAVY), f"""
  <circle cx="76" cy="28" r="12" fill="{GOLD}"/>""", ""),
}


def build(key: str) -> str:
    bg, motif, front = MOTIFS[key]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
{bg}{motif}
{FISH.format(c=WHITE, navy=NAVY)}
{front}
</svg>
"""


def main() -> None:
    out = Path("icons")
    out.mkdir(exist_ok=True)
    for key in FALLBACK_ONLY:
        (out / f"{key}.svg").write_text(build(key), encoding="utf-8")
        print("写了", out / f"{key}.svg")


if __name__ == "__main__":
    main()
