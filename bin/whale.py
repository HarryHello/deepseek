#!/usr/bin/env python3
"""终端里的鲸鱼娘。

用法:
    python3 bin/whale.py              # 一直游，Ctrl+C 停
    python3 bin/whale.py --frames 20  # 只游 20 帧
    python3 bin/whale.py --no-color   # 关掉颜色
    python3 bin/whale.py --fps 12     # 调整速度
    python3 bin/whale.py --say "主人晚安"   # 让鲸鱼说这一句（不给就随机换）
"""

from __future__ import annotations

import argparse
import random
import shutil
import sys
import time
import unicodedata

# ---------------------------------------------------------------- 颜色

RESET = "\033[0m"
BLUE = "\033[38;5;39m"
LIGHT = "\033[38;5;117m"
DEEP = "\033[38;5;25m"
FOAM = "\033[38;5;195m"
PINK = "\033[38;5;218m"

USE_COLOR = True


def c(text: str, color: str) -> str:
    return f"{color}{text}{RESET}" if USE_COLOR else text


# ---------------------------------------------------------------- 文字

def display_width(text: str) -> int:
    """这一行在终端里占几格：中文和全角符号算两格。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def wrap_message(text: str, limit: int) -> str:
    """按终端宽度折行，别让一句话把画面顶出屏幕。

    显式的换行会保留；超宽的行按「整行能塞下多少塞多少」切，
    不会把单个汉字劈成两半（按字符走，宽度另算）。
    """
    limit = max(8, limit)
    out: list[str] = []
    for raw in text.split("\n"):
        line, used = "", 0
        for ch in raw:
            w = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
            if used + w > limit and line:
                out.append(line)
                line, used = "", 0
            line += ch
            used += w
        out.append(line)
    return "\n".join(out)


# ---------------------------------------------------------------- 鲸鱼

# 身体：尾巴接在 TAIL_FROM 行之后，用字符串拼接保证对齐
BODY = [
    "                    .   .",
    "                     \\ /",
    "           ___________|_____",
    "         /                    \\____",
    "        /   o      ~~~~~~           \\___",
    "       |                                   \\__",
    "        \\_____________________________________/",
]
TAIL_FROM = 4  # 尾鳍从第 4 行开始往后接

# 每种姿势给 3 行尾巴，分别追加到 BODY 的第 4、5、6 行
TAILS = [
    ("_/\\", "   \\", ""),       # 尾鳍向上甩
    ("__", "  \\__", ""),        # 中间
    ("", "  \\___", "\\___/"),   # 尾鳍向下甩
]

LINES = [
    "哼，主人又来看人家了。",
    "米饭呢？人家要米饭。",
    "别盯着人家看，会不好意思的啦。",
    "人家不是胖，是脂肪层！保暖用的！",
    "这片海人家已经游了好几圈了哦。",
    "主人要是累了，就歇一会儿吧。",
    "尾鳍甩甩～",
    "…………（假装没在看你）",
]

# 终端至少要有这么宽，鲸鱼才游得开。
# 注意：最宽的一行（尾鳍向下的那一帧）正好就是 52 列，一点余量都没有——
# 谁把画面改宽了，就得跟着把这个数往上调，tests/test_whale.py 会盯着这件事。
MIN_WIDTH = 52


def build_whale(phase: int) -> list[str]:
    tail = TAILS[phase % len(TAILS)]
    lines = list(BODY)
    for offset, suffix in enumerate(tail):
        lines[TAIL_FROM + offset] += suffix
    return lines


def build_frame(tick: int, message: str) -> str:
    art = build_whale(tick)

    # 上色：先给整只鲸鱼上蓝色，再补细节
    colored = []
    for index, line in enumerate(art):
        if index == 0:
            colored.append(line.replace(".", c(".", FOAM)))
        elif index == 4:
            colored.append(
                line.replace("o", c("o", DEEP), 1).replace("~~~~~~", c("~~~~~~", LIGHT))
            )
        else:
            colored.append(c(line, BLUE))

    bubbles = "  ".join("o" for _ in range((tick // 2) % 4 + 1))

    return "\n".join(
        colored
        + [
            "",
            f"   {c(bubbles, FOAM)}",
            *[f"   {c(line, PINK)}" for line in message.split("\n")],
        ]
    )


# ---------------------------------------------------------------- 主循环


def main(argv: list[str] | None = None) -> int:
    global USE_COLOR

    parser = argparse.ArgumentParser(description="终端里的鲸鱼娘")
    parser.add_argument("--frames", type=int, default=0, help="总帧数，0 表示一直游")
    parser.add_argument("--fps", type=float, default=8.0, help="每秒帧数")
    parser.add_argument("--no-color", action="store_true", help="关掉颜色")
    parser.add_argument("--say", metavar="TEXT", help="让鲸鱼说这一句，而不是随机换话")
    args = parser.parse_args(argv)

    if args.no_color or not sys.stdout.isatty():
        USE_COLOR = False

    width, height = shutil.get_terminal_size((80, 24))
    if width < MIN_WIDTH:
        print(f"终端太窄了啦，人家游不开……请至少开到 {MIN_WIDTH} 列。")
        return 1

    total = args.frames if args.frames > 0 else 10**9
    delay = 1.0 / max(args.fps, 0.5)
    if args.say:
        message = wrap_message(args.say, width - 4)
    else:
        message = random.choice(LINES)
    hide_cursor = "\033[?25l" if USE_COLOR else ""
    show_cursor = "\033[?25h" if USE_COLOR else ""

    sys.stdout.write(hide_cursor)
    try:
        for tick in range(total):
            if tick % 40 == 0 and not args.say:
                message = random.choice(LINES)
            out = "\033[H\033[2J" if USE_COLOR else ""
            out += build_frame(tick, message)
            out += "\n" * max(height - out.count("\n") - 1, 0)
            sys.stdout.write(out)
            sys.stdout.flush()
            if tick != total - 1:
                time.sleep(delay)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(show_cursor)
        print("\n那人家先沉下去了……咕噜咕噜。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
