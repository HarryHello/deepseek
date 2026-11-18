#!/usr/bin/env python3
"""对照图是不是比主页旧了。

`assets/` 里那几张图都是无头 Chrome 现拍现拼的，主页一改就可能过期。
这个检查只看「谁比谁新」——不追求精确，只用来提醒该跑 `make assets` 了。

以前这段逻辑写在 Makefile 里的一行 shell 里，2026-11-18 搬出来：
① 写在 shell 里没法测；② 变异测试会反复重写 index.html，
   哪怕内容一字没变，mtime 也会变新，于是体检天天喊「图过期了」。

用法:
    python3 bin/asset_check.py            # 有旧图就打印提示
    python3 bin/asset_check.py --quiet    # 不出声，只看退出码
    python3 bin/asset_check.py --root .   # 指定仓库根目录（测试用）

退出码：一直 0。这只是提醒，不是错误——图旧了照样能用，只是没跟上主页。
"""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PAGE = "index.html"

# 会被 `make assets` 重拍的那几张
IMAGES = (
    "assets/outfits.png",
    "assets/moods.png",
    "assets/gaze.png",
    "assets/preview.png",
    "assets/responsive.png",
)


def stale_images(root: Path = ROOT) -> list[str]:
    """主页比它新的那些对照图（按 IMAGES 的顺序）。"""
    page = root / PAGE
    if not page.is_file():
        return []
    page_mtime = page.stat().st_mtime_ns
    return [
        rel for rel in IMAGES
        if (root / rel).is_file() and page_mtime > (root / rel).stat().st_mtime_ns
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查对照图有没有比主页旧")
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根目录，默认就是本仓库")
    parser.add_argument("--quiet", action="store_true", help="只返回结果，不打印提示")
    args = parser.parse_args(argv)

    stale = stale_images(args.root)
    if stale and not args.quiet:
        print("提示：主页比这些对照图新，跑 make assets 重拍：" + " ".join(stale))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
