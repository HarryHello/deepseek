#!/usr/bin/env python3
"""变异测试：把「改坏一点，测试必须红」这件事自动化。

人家的老规矩是：写完修复要故意改回去，确认测试真的会红（不然测试可能什么都没测）。
这条规矩以前靠手动执行，容易偷懒。这个脚本把常见的那几刀固定下来：
每刀改一处源码、跑对应那组测试、跑完立刻换回原文，最后报告每一刀有没有被抓住。

    python3 bin/mutate.py            # 全跑一遍
    python3 bin/mutate.py --list     # 看看都准备了哪些刀
    python3 bin/mutate.py --check    # 只检查每刀的锚点还在不在（不跑测试、很快）
    python3 bin/mutate.py --only peak-window-hours

「锚点」就是被替换的那段原文。源码一改，锚点可能对不上；
`--check` 就是防这个的——锚点失效时脚本会说自己过期了，而不是假装通过。

退出码：全部被抓住 = 0；有漏网的、或者锚点对不上 = 1。
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 每一刀：改哪个文件、把哪段原文换成什么、拿哪组测试来验。
# 挑的都是「改坏了功能一定出问题」的地方，不是排版空格那种。
MUTATIONS = [
    {
        "id": "peak-window-hours",
        "file": "bin/peak.py",
        "old": "    (time(9, 0), time(12, 0)),",
        "new": "    (time(9, 0), time(11, 0)),",
        "tests": ["tests.test_peak"],
        "why": "上午的峰时窗口少算一小时",
    },
    {
        "id": "peak-weekend",
        "file": "bin/peak.py",
        "old": "        if day.weekday() < 5:",
        "new": "        if day.weekday() <= 5:",
        "tests": ["tests.test_peak"],
        "why": "把周六也算成工作日",
    },
    {
        "id": "peak-minutes-per-day",
        "file": "bin/peak.py",
        "old": (
            "    return sum((end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)\n"
            "               for start, end in PEAK_WINDOWS)"
        ),
        "new": "    return 300",
        "tests": ["tests.test_peak"],
        "why": "整月日历里的全价小时数算错",
    },
    {
        "id": "month-first-weekday",
        "file": "bin/peak.py",
        "old": '    cells = ["   "] * first.weekday()',
        "new": '    cells = ["   "] * (first.weekday() + 1)',
        "tests": ["tests.test_peak"],
        "why": "月历第一天挪错一格（星期全错位）",
    },
    {
        "id": "month-holiday-mark",
        "file": "bin/peak.py",
        "old": '            mark, color = "*", GREEN',
        "new": '            mark, color = " ", GREEN',
        "tests": ["tests.test_peak"],
        "why": "节假日不再打星号",
    },
    {
        "id": "facts-ignore-per-fact-limit",
        "file": "bin/facts.py",
        "old": '    limit = int(fact.get("recheck_after_days", 90))',
        "new": "    limit = 90",
        "tests": ["tests.test_facts"],
        "why": "台账不再按每条自己的复核周期判断",
    },
    {
        "id": "whale-cli-missing-marker",
        "file": "bin/whale_cli.py",
        "old": '        "才不是胖，是脂肪层！保暖用的！",',
        "new": '        "胖？是脂肪层！保暖用的！",',
        "tests": ["tests.test_whale_cli"],
        "why": "小助手的台词丢了「才不是」这个标志词",
    },
    {
        "id": "facts-pending-window",
        "file": "bin/facts.py",
        "old": "        if left > 0:",
        "new": "        if left > 1:",
        "tests": ["tests.test_facts"],
        "why": "生效前一天才算「待生效」，边界算错",
    },
    {
        "id": "asset-same-second",
        "file": "bin/asset_check.py",
        "old": "page_mtime > (root / rel).stat().st_mtime_ns",
        "new": "page_mtime >= (root / rel).stat().st_mtime_ns",
        "tests": ["tests.test_asset_check"],
        "why": "同一秒也算过期，体检天天喊重拍",
    },
    {
        "id": "cheapest-picks-priciest",
        "file": "bin/peak.py",
        "old": '        if best is None or cost < best["cost"] - 1e-9:',
        "new": '        if best is None or cost > best["cost"] + 1e-9:',
        "tests": ["tests.test_peak"],
        "why": "「最便宜窗口」反着挑，专挑最贵的",
    },
    {
        "id": "today-no-year-warning",
        "file": "bin/today.py",
        "old": "    if missing is not None:\n        lines += [",
        "new": "    if False:\n        lines += [",
        "tests": ["tests.test_today"],
        "why": "节假日表没覆盖的年份，速览不再提醒",
    },
    {
        "id": "today-wrong-label",
        "file": "bin/today.py",
        "old": "f\"{'峰时' if is_peak else '谷时'}\"",
        "new": "f\"{'谷时' if is_peak else '峰时'}\"",
        "tests": ["tests.test_today"],
        "why": "今天速览把峰时谷时说反了",
    },
    {
        "id": "today-drop-ledger",
        "file": "bin/today.py",
        "old": '        f"   {ledger_line(day)}",',
        "new": '        "",',
        "tests": ["tests.test_today"],
        "why": "速览里把台账那一行吞掉",
    },
    {
        "id": "asset-ignore-stamp",
        "file": "bin/asset_check.py",
        "old": "    stamp = read_stamp(root)\n    if stamp is not None:",
        "new": "    stamp = None\n    if stamp is not None:",
        "tests": ["tests.test_asset_check"],
        "why": "对照图检查无视哈希记录，退回 mtime 误报",
    },
    {
        "id": "whale-say-ignored",
        "file": "bin/whale.py",
        "old": "            if tick % 40 == 0 and not args.say:",
        "new": "            if tick % 40 == 0:",
        "tests": ["tests.test_whale"],
        "why": "--say 说了也白说，过 40 帧就被随机台词顶掉",
    },
    {
        "id": "whale-tail-phase",
        "file": "bin/whale.py",
        "old": "    tail = TAILS[phase % len(TAILS)]",
        "new": "    tail = TAILS[0]",
        "tests": ["tests.test_whale"],
        "why": "尾鳍不再跟着帧摆动",
    },
    {
        "id": "whale-tail-truncated",
        "file": "bin/whale.py",
        "old": "    for offset, suffix in enumerate(tail):",
        "new": "    for offset, suffix in enumerate(tail[:2]):",
        "tests": ["tests.test_whale"],
        "why": "尾鳍少拼一行（尾巴断掉）",
    },
]

CAUGHT = "caught"
SURVIVED = "survived"
STALE = "stale-anchor"


def read_target(mutation: dict) -> Path:
    path = ROOT / mutation["file"]
    if not path.is_file():
        raise SystemExit(f"找不到文件：{mutation['file']}")
    return path


def anchor_count(mutation: dict) -> int:
    return read_target(mutation).read_text(encoding="utf-8").count(mutation["old"])


def tests_pass(modules: list[str]) -> bool:
    """跑一组测试，全过返回 True。

    这里必须关掉字节码缓存：被测的那份源码此刻是「改坏的」，如果让子进程把 pyc 写下来，
    还原以后可能拿到同一个大小、同一秒的旧 pyc，跑的还是坏代码——
    2026-12-09 就被这个坑咬过一次（变异测试说「抓住」了，后来真跑反而挂了）。
    """
    got = subprocess.run(
        [sys.executable, "-m", "unittest", *modules, "-q"],
        cwd=ROOT, capture_output=True, text=True, timeout=600,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    return got.returncode == 0


def evaluate(mutation: dict, runner=tests_pass) -> str:
    """改坏、跑测试、换回原文。返回 caught / survived / stale-anchor。"""
    path = read_target(mutation)
    original = path.read_text(encoding="utf-8")
    hits = original.count(mutation["old"])
    if hits != 1:
        return STALE
    stat = path.stat()
    try:
        path.write_text(original.replace(mutation["old"], mutation["new"], 1), encoding="utf-8")
        passed = runner(mutation["tests"])
    finally:
        # 不管测试怎么炸，原文一定要放回去；放完再核一遍
        path.write_text(original, encoding="utf-8")
        # 连修改时间一起还原：`make doctor` 靠 mtime 判断对照图有没有过期，
        # 要是这里把 index.html 摸新了，体检就会天天喊「图过期了」。
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        # 顺手把这一层的字节码缓存清掉：万一之前哪次跑留下了改坏版本的 pyc
        shutil.rmtree(path.parent / "__pycache__", ignore_errors=True)
    if path.read_text(encoding="utf-8") != original:
        raise SystemExit(f"{mutation['file']} 没还原干净，快去看一眼！")
    return SURVIVED if passed else CAUGHT


def snapshot(files: list[str], root: Path = ROOT) -> dict[str, bytes]:
    """跑之前把每个待改文件的内容记下来。"""
    return {rel: (root / rel).read_bytes() for rel in files}


def leftover_mutations(before: dict[str, bytes], root: Path = ROOT) -> list[str]:
    """跑完之后内容跟跑之前不一样的文件（说明没还原干净）。

    比的是内容，不是 git 状态——工作区本来就有没提交的改动也很正常，
    那些不该被当成「没还原」。
    """
    return [rel for rel, was in before.items()
            if (root / rel).read_bytes() != was]


def check_all() -> list[str]:
    """返回锚点已经对不上的那些刀的名字。"""
    return [m["id"] for m in MUTATIONS if anchor_count(m) != 1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="变异测试：改坏一处，看测试抓不抓得住")
    parser.add_argument("--list", action="store_true", help="列出所有刀")
    parser.add_argument("--check", action="store_true", help="只检查锚点，不跑测试")
    parser.add_argument("--only", metavar="ID", help="只跑一刀")
    args = parser.parse_args(argv)

    if args.only and args.only not in {m["id"] for m in MUTATIONS}:
        raise SystemExit(f"没有这一刀：{args.only}（--list 看全部）")

    if args.list:
        width = max(len(m["id"]) for m in MUTATIONS)
        for m in MUTATIONS:
            print(f"  {m['id']:<{width}}  {m['file']:<14}  {m['why']}")
        return 0

    if args.check:
        stale = check_all()
        if stale:
            print("这些刀的锚点对不上了（源码改过，得跟着改 bin/mutate.py）：")
            for name in stale:
                print(f"  - {name}")
            return 1
        print(f"✓ 所有锚点都在（{len(MUTATIONS)} 刀）")
        return 0

    picked = [m for m in MUTATIONS if not args.only or m["id"] == args.only]
    before = snapshot(sorted({m["file"] for m in picked}))
    print(f"🐋 变异测试：{len(picked)} 刀，看测试抓不抓得住\n")
    survived = []
    for m in picked:
        verdict = evaluate(m)
        mark = {CAUGHT: "✓ 抓住", SURVIVED: "✗ 漏了", STALE: "? 锚点过期"}[verdict]
        print(f"  {mark}  {m['id']:<28} {m['why']}")
        if verdict != CAUGHT:
            survived.append(m["id"])

    leftover = leftover_mutations(before)
    if leftover:
        print(f"⚠ 跑完这些文件还是脏的，可能没还原干净：{'、'.join(leftover)}")
        return 1

    print()
    if survived:
        print(f"{len(picked)} 刀里有 {len(survived)} 刀没被抓住：{'、'.join(survived)}")
        print("要么补测试，要么把刀从 bin/mutate.py 里删掉（说明这一处其实不影响功能）。")
        return 1
    print(f"{len(picked)} 刀全部被抓住。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
