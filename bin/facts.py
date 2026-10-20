#!/usr/bin/env python3
"""外部事实台账：这个仓库靠哪些随时会变的事实活着。

bin/peak.py 那一整套东西，建立在几条外部事实上：峰谷规则、价格、节假日、
以及计费政策的生效日期。事实变了而代码没变，工具就会一本正经地给错答案，
而且没有任何一处会报错——这是最麻烦的那种坏。

台账（data/facts.json）记下每条事实的来源、核对日期、隔多久该再看一眼。
tests/test_facts.py 会盯着台账和代码是否还一致（价格、节假日天数、时段）。

用法:
    python3 bin/facts.py                     # 看台账
    python3 bin/facts.py --strict            # 有该复核的就退出 1
    python3 bin/facts.py --json
    python3 bin/facts.py --now 2026-11-02    # 假装今天是那天（测试用）
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FACTS_FILE = REPO / "data" / "facts.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from peak import pad, width  # noqa: E402  跟峰谷工具共用中文对齐

RESET = "\033[0m"
GREEN = "\033[38;5;42m"
YELLOW = "\033[38;5;214m"
RED = "\033[38;5;203m"
BLUE = "\033[38;5;39m"
DIM = "\033[38;5;245m"
BOLD = "\033[1m"

USE_COLOR = True


def c(text: str, color: str) -> str:
    return f"{color}{text}{RESET}" if USE_COLOR else text


def load_facts(path: Path = FACTS_FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_day(text: str) -> date:
    return date.fromisoformat(text)


def fact_state(fact: dict, today: date) -> tuple[str, str, int]:
    """返回 (状态, 展示文字, 是否有问题)。"""
    checked = parse_day(fact["checked_at"])
    age = (today - checked).days
    limit = int(fact.get("recheck_after_days", 90))

    starts_at = fact.get("starts_at")
    if starts_at:
        start = datetime.fromisoformat(starts_at).date()
        left = (start - today).days
        if left > 0:
            return "pending", f"还有 {left} 天生效", 0
        return "live", f"已生效 {-left} 天，台账该更新了", 1

    if age > limit:
        return "stale", f"该复核了（{age} 天没看，上限 {limit}）", 1
    return "ok", f"新鲜（{age} 天前核对）", 0


def render(data: dict, today: date) -> tuple[str, int]:
    facts = data["facts"]
    lines = [
        f"🐋 {c('外部事实台账', BOLD)}  {today.isoformat()}",
        "",
        "  " + pad("id", 26) + pad("核对于", 13) + pad("距今天", 9) + "状态",
    ]
    problems = 0
    for fact in facts:
        state, text, bad = fact_state(fact, today)
        problems += bad
        checked = parse_day(fact["checked_at"])
        age = (today - checked).days
        color = {"ok": GREEN, "pending": BLUE, "live": RED, "stale": YELLOW}[state]
        lines.append(
            "  "
            + pad(fact["id"], 26)
            + pad(fact["checked_at"], 13)
            + pad(f"{age} 天", 9)
            + c(text, color)
        )
        lines.append("  " + c(f"    ↳ {fact['summary']}", DIM))
    lines.append("")
    if problems:
        lines.append(c(f"  {problems} 条需要处理（--strict 会让退出码变成 1）", YELLOW))
    else:
        lines.append(c("  全部在复核周期内。", GREEN))
    lines.append(c("  来源与详细备注见 data/facts.json", DIM))
    return "\n".join(lines), problems


def render_json(data: dict, today: date) -> str:
    out = []
    for fact in data["facts"]:
        state, text, bad = fact_state(fact, today)
        out.append({
            "id": fact["id"],
            "checked_at": fact["checked_at"],
            "age_days": (today - parse_day(fact["checked_at"])).days,
            "recheck_after_days": fact.get("recheck_after_days"),
            "state": state,
            "state_text": text,
            "needs_attention": bool(bad),
            "starts_at": fact.get("starts_at"),
            "source": fact["source"],
            "summary": fact["summary"],
        })
    return json.dumps({"today": today.isoformat(), "facts": out},
                      ensure_ascii=False, indent=2)


def main(argv: list[str] | None = None) -> int:
    global USE_COLOR

    parser = argparse.ArgumentParser(description="外部事实台账")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--strict", action="store_true", help="有该复核的就退出 1")
    parser.add_argument("--now", metavar="YYYY-MM-DD", help="假装今天是那天（测试用）")
    parser.add_argument("--no-color", action="store_true")
    args = parser.parse_args(argv)

    if args.no_color or not sys.stdout.isatty():
        USE_COLOR = False

    data = load_facts()
    today = parse_day(args.now) if args.now else date.today()

    if args.json:
        print(render_json(data, today))
        return 0

    text, problems = render(data, today)
    print(text)
    return 1 if (args.strict and problems) else 0


if __name__ == "__main__":
    raise SystemExit(main())
