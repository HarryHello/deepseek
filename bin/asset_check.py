#!/usr/bin/env python3
"""对照图是不是跟得上主页。

`assets/` 里那几张图都是无头 Chrome 现拍现拼的，主页一改就可能过期。

一开始只用「谁比谁新」（mtime）判断，结果接连踩两次：

  ① 变异测试会反复重写 index.html，内容一字没变、mtime 变新 → 天天喊「图过期了」；
  ② 换成 git clone 到新目录，所有文件 mtime 都是同一秒 → 又是随机误报。

所以改成**记内容不看时间**：`make assets` 拍完以后把主页的 sha256 记进
`assets/generated.json`，检查时比哈希就行——跟 clone、checkout、编辑器保存都没关系。

还没有记录的老仓库（或有人删了这个文件）时，退回按 mtime 比，至少不会失去提醒。

用法:
    python3 bin/asset_check.py            # 有旧图就打印提示
    python3 bin/asset_check.py --quiet    # 不出声，只看退出码
    python3 bin/asset_check.py --write    # 记下「现在的主页配现在这几张图」（make assets 会调）
    python3 bin/asset_check.py --root .   # 指定仓库根目录（测试用）

退出码：一直 0。这只是提醒，不是错误——图旧了照样能用，只是没跟上主页。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PAGE = "index.html"
STAMP = "assets/generated.json"

# 会被 `make assets` 重拍的那几张
IMAGES = (
    "assets/outfits.webp",
    "assets/moods.webp",
    "assets/gaze.webp",
    "assets/preview.webp",
    "assets/responsive.webp",
)


def page_hash(root: Path = ROOT) -> str:
    return hashlib.sha256((root / PAGE).read_bytes()).hexdigest()


def read_stamp(root: Path = ROOT) -> dict | None:
    path = root / STAMP
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def write_stamp(root: Path = ROOT) -> Path:
    """记下「这一次的主页配这一次的图」。"""
    path = root / STAMP
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"page": PAGE, "sha256": page_hash(root), "images": list(IMAGES)}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def stale_images(root: Path = ROOT) -> list[str]:
    """需要重拍的那些对照图（按 IMAGES 的顺序）。"""
    page = root / PAGE
    if not page.is_file():
        return []
    present = [rel for rel in IMAGES if (root / rel).is_file()]

    stamp = read_stamp(root)
    if stamp is not None:
        if stamp.get("sha256") == page_hash(root):
            return []
        return present          # 主页变过了：这几张都该重拍

    # 没有记录时的退路：按修改时间粗判
    page_mtime = page.stat().st_mtime_ns
    return [rel for rel in present if page_mtime > (root / rel).stat().st_mtime_ns]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查对照图有没有跟上主页")
    parser.add_argument("--root", type=Path, default=ROOT, help="仓库根目录，默认就是本仓库")
    parser.add_argument("--quiet", action="store_true", help="只返回结果，不打印提示")
    parser.add_argument("--write", action="store_true",
                        help="记下当前主页的哈希（拍完图以后跑）")
    args = parser.parse_args(argv)

    if args.write:
        path = write_stamp(args.root)
        print(f"记下了：{path.relative_to(args.root) if path.is_relative_to(args.root) else path}")
        return 0

    stale = stale_images(args.root)
    if stale and not args.quiet:
        print("提示：主页改过，这些对照图该重拍了，跑 make assets：" + " ".join(stale))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
