#!/usr/bin/env python3
"""把 data/cn-holidays.txt 同步进 index.html 里那份内嵌清单。

主页要能离线打开，所以节假日清单必须内嵌在 HTML 里——这就注定了有两份数据。
手改两份、迟早对不上（README 的待办里就写着「记得把内嵌副本也换」，
这种靠记性的事迟早出问题）。所以用这个脚本生成：

    python3 bin/sync_holidays.py            # 把 index.html 里的清单刷新
    python3 bin/sync_holidays.py --check    # 只检查，不同步就退出 1

平时不用单独跑：tests/test_home_peak.py 会验两边是否一致。
真正需要它的是每年国务院发新通知的时候——改完 data/cn-holidays.txt，跑一下这个就行。
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA_FILE = REPO / "data" / "cn-holidays.txt"
HTML_FILE = REPO / "index.html"

LIST_RE = r'var\s+{name}\s*=\s*"([^"]*)"\.split\(" "\);'
NAMES_RE = r"var\s+PEAK_HOLIDAY_NAMES\s*=\s*(\{[^}]*\});"


def read_calendar(path: Path = DATA_FILE) -> tuple[list[str], list[str]]:
    """按文件顺序读出 (节假日, 调休上班日)。"""
    holidays, makeups = [], []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2 or parts[1] not in ("holiday", "makeup"):
            raise SystemExit(f"{path}:{lineno} 这行看不懂：{raw!r}")
        (holidays if parts[1] == "holiday" else makeups).append(parts[0])
    return holidays, makeups


def read_names(path: Path = DATA_FILE) -> dict[str, str]:
    """读出「日期 → 节日名」，主页上要显示成「节假日（国庆节）」。"""
    names: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "holiday" and len(parts) >= 3:
            names[parts[0]] = parts[2]
    return names


def embedded(text: str, name: str) -> list[str]:
    """把 index.html 里内嵌的那串日期抠出来。"""
    m = re.search(LIST_RE.format(name=name), text)
    if not m:
        raise SystemExit(f"index.html 里找不到 {name}")
    return [d for d in m.group(1).split(" ") if d]


def replace_list(text: str, name: str, dates: list[str]) -> str:
    pattern = re.compile(LIST_RE.format(name=name))
    if not pattern.search(text):
        raise SystemExit(f"index.html 里找不到 {name}")
    return pattern.sub(lambda m: f'var {name} = "{" ".join(dates)}".split(" ");',
                       text, count=1)


def replace_names(text: str, names: dict[str, str]) -> str:
    import json
    payload = json.dumps(names, ensure_ascii=False, separators=(",", ":"))
    pattern = re.compile(NAMES_RE)
    if not pattern.search(text):
        raise SystemExit("index.html 里找不到 PEAK_HOLIDAY_NAMES")
    return pattern.sub(lambda m: f"var PEAK_HOLIDAY_NAMES = {payload};", text, count=1)


def build(text: str, holidays: list[str], makeups: list[str],
          names: dict[str, str] | None = None) -> str:
    """生成同步之后的 HTML 文本。纯函数，方便测试。"""
    if names is None:
        names = read_names()
    return replace_names(
        replace_list(replace_list(text, "PEAK_HOLIDAYS", holidays),
                     "PEAK_MAKEUPS", makeups),
        names)


def check(text: str, holidays: list[str], makeups: list[str],
          names: dict[str, str] | None = None) -> list[str]:
    """返回问题列表；空表示两边一致。"""
    problems = []
    for name, want in (("PEAK_HOLIDAYS", holidays), ("PEAK_MAKEUPS", makeups)):
        got = embedded(text, name)
        if got != want:
            missing = [d for d in want if d not in got]
            extra = [d for d in got if d not in want]
            hint = []
            if missing:
                hint.append(f"index.html 少了 {len(missing)} 天（如 {missing[:3]}）")
            if extra:
                hint.append(f"index.html 多了 {len(extra)} 天（如 {extra[:3]}）")
            if not hint:
                hint.append("顺序不一样")
            problems.append(f"{name}：" + "；".join(hint))
    if names is None:
        names = read_names()
    m = re.search(NAMES_RE, text)
    if not m:
        problems.append("PEAK_HOLIDAY_NAMES：index.html 里没有这张表")
    else:
        import json
        try:
            got = json.loads(m.group(1))
        except ValueError:
            got = None
        if got != names:
            problems.append("PEAK_HOLIDAY_NAMES：节日名跟数据文件对不上")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="把节假日表同步进 index.html")
    parser.add_argument("--check", action="store_true", help="只检查，不改文件")
    parser.add_argument("--data", type=Path, default=DATA_FILE, help="节假日表路径")
    parser.add_argument("--html", type=Path, default=HTML_FILE, help="要改的网页")
    args = parser.parse_args(argv)

    holidays, makeups = read_calendar(args.data)
    text = args.html.read_text(encoding="utf-8")

    names = read_names(args.data)

    if args.check:
        problems = check(text, holidays, makeups, names)
        if problems:
            print("数据文件和 index.html 里的内嵌清单不一致：")
            for p in problems:
                print("  ✗ " + p)
            print("\n跑 `python3 bin/sync_holidays.py` 或者 `make sync-holidays` 同步一下。")
            return 1
        print(f"✓ 一致（节假日 {len(holidays)} 天，调休上班 {len(makeups)} 天）")
        return 0

    updated = build(text, holidays, makeups, names)
    if updated == text:
        print("已经是最新的，什么都没改。")
        return 0
    args.html.write_text(updated, encoding="utf-8")
    print(f"已同步到 {args.html.relative_to(REPO) if args.html.is_relative_to(REPO) else args.html}："
          f"节假日 {len(holidays)} 天，调休上班 {len(makeups)} 天")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
