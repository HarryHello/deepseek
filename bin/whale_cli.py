#!/usr/bin/env python3
"""只会说「嗯」「哼」「才不是」的命令行小助手。

规矩只有一条：**每句回复里必须至少有一个「嗯」或「哼」或「才不是」。**
这条规矩有测试盯着（tests/test_whale_cli.py），谁改坏了谁自己交代。

用法:
    python3 bin/whale_cli.py                   # 交互，exit 或 Ctrl+C 退出
    python3 bin/whale_cli.py --once "在吗"      # 只回一句，适合脚本调用
    python3 bin/whale_cli.py --seed 7          # 固定随机数，方便测试
    python3 bin/whale_cli.py --rules           # 看看人家认哪些关键词
    python3 bin/whale_cli.py --no-color        # 关掉颜色
"""

from __future__ import annotations

import argparse
import random
import sys

# ---------------------------------------------------------------- 颜色

RESET = "\033[0m"
BLUE = "\033[38;5;39m"
FOAM = "\033[38;5;195m"
PINK = "\033[38;5;218m"
DIM = "\033[38;5;245m"

USE_COLOR = True


def c(text: str, color: str) -> str:
    return f"{color}{text}{RESET}" if USE_COLOR else text


# ---------------------------------------------------------------- 台词库

MOODS: dict[str, list[str]] = {
    "yes": [
        "嗯。",
        "嗯……人家在听。",
        "嗯。然后呢？",
        "嗯。（其实在发呆）",
        "嗯。你说吧，人家听着。",
    ],
    "hmph": [
        "哼。",
        "哼，随你便。",
        "哼，人家才没有在等你说话。",
        "哼。（尾巴甩了一下）",
        "哼，说重点。",
        "哼，不用谢。",
    ],
    "deny": [
        "才不是。",
        "才不是那样呢。",
        "才、才不是！别乱说。",
        "才不是……好吧，有一点点。",
        "哼，才不是人家不愿意帮忙。",
    ],
    "happy": [
        "嗯！🍚？……人家才不是因为这个才高兴的。",
        "嗯。有米饭的话，人家可以勉为其难地听你说完。",
        "哼，才不是馋了。……米饭呢？",
    ],
    "shy": [
        "才、才不是……你、你说什么呢。",
        "哼，别、别乱来啦。",
        "才不是害羞！是、是有点热而已。",
        "嗯……只有你这么说，人家才不反驳。",
    ],
    "angry": [
        "哼，你说谁胖？！（尾鳍拍水）人家这是标准体型！",
        "哼！再说一遍试试？",
        "才不是胖，是脂肪层！保暖用的！",
    ],
    "sleepy": [
        "嗯。困了就睡嘛，人家也睡。",
        "嗯……那人家也去躺着了。",
        "哼，忙完了记得吃饭。",
    ],
    "bye": [
        "才不是想留你。……路上小心。",
        "嗯。走吧，人家才不送。",
        "哼，那人家也去睡了。",
    ],
}

# 兜底：不知怎么接的时候，从这三种话里随便挑
FALLBACK: list[str] = MOODS["yes"] + MOODS["hmph"] + MOODS["deny"]

# 认得出的关键词 → 用哪种口气（先匹配到的先用）
RULES: list[tuple[str, tuple[str, ...]]] = [
    ("angry",  ("胖", "肥", "重了", "瘦", "体重")),
    ("happy",  ("米饭", "干饭", "吃饭", "吃", "饿", "饭")),
    ("shy",    ("摸", "抱", "亲", "牵手", "可爱", "喜欢", "爱你", "好看")),
    ("sleepy", ("困", "睡", "累", "早安", "早", "休息")),
    ("bye",    ("再见", "拜拜", "走了", "晚安", "bye", "exit", "quit")),
    ("hmph",   ("谢谢", "谢了", "感谢", "thanks", "thx")),
    ("yes",    ("你好", "您好", "在吗", "hi", "hello", "嗨", "喂")),
    ("deny",   ("帮", "怎么办", "如何", "为什么", "为啥", "?", "？")),
]

EXIT_WORDS = ("exit", "quit", "再见", "拜拜", "走了", "q")


def pick_mood(text: str) -> str | None:
    """根据一句话挑口气；认不出来就返回 None（走兜底）。"""
    low = text.strip().lower()
    if not low:
        return None
    for mood, keywords in RULES:
        for word in keywords:
            if word in low:
                return mood
    return None


def reply(text: str, rng: random.Random) -> str:
    """给一句话，回一句话。保证话里有「嗯」「哼」或「才不是」。"""
    mood = pick_mood(text)
    pool = MOODS[mood] if mood else FALLBACK
    return rng.choice(pool)


def is_exit(text: str) -> bool:
    low = text.strip().lower()
    return low in EXIT_WORDS


# ---------------------------------------------------------------- 界面

WHALE = r"""
        __
     __/  \__
    /  o      \___
   |     ~~~~     \__/\_
    \___________________/
"""


def print_banner() -> None:
    art = WHALE.rstrip("\n")
    print(c(art, BLUE))
    print(f"  {c('人家只会说三种话', FOAM)}")
    print(f"  {c('嗯 · 哼 · 才不是', PINK)}")
    print(f"  {c('想走就打 exit，或者按 Ctrl+C', DIM)}\n")


def chat(rng: random.Random) -> int:
    print_banner()
    while True:
        try:
            text = input(c("主人 > ", FOAM))
        except (EOFError, KeyboardInterrupt):
            print()
            print(c(reply("再见", rng), PINK))
            return 0

        if is_exit(text):
            print(c(reply("再见", rng), PINK))
            return 0

        print(c(reply(text, rng), PINK))


def show_rules() -> None:
    print(c("人家认得的词：", FOAM))
    for mood, keywords in RULES:
        print(f"  {c(mood.ljust(7), BLUE)} {'、'.join(keywords)}")
    print()
    print(c("认不出来的时候就随便回一句嗯 / 哼 / 才不是。", DIM))


# ---------------------------------------------------------------- 入口


def main(argv: list[str] | None = None) -> int:
    global USE_COLOR

    parser = argparse.ArgumentParser(description="只会说「嗯」「哼」「才不是」的小助手")
    parser.add_argument("--once", metavar="TEXT", help="只回一句就退出")
    parser.add_argument("--seed", type=int, default=None, help="固定随机数，结果可复现")
    parser.add_argument("--rules", action="store_true", help="列出认识的关键词")
    parser.add_argument("--no-color", action="store_true", help="关掉颜色")
    args = parser.parse_args(argv)

    if args.no_color or not sys.stdout.isatty():
        USE_COLOR = False

    rng = random.Random(args.seed)

    if args.rules:
        show_rules()
        return 0

    if args.once is not None:
        print(reply(args.once, rng))
        return 0

    return chat(rng)


if __name__ == "__main__":
    raise SystemExit(main())
