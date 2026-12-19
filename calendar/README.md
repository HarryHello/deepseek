# 2027 年鲸鱼娘月历（Typst 源码）

A4 横向，19 页：封面 → 12 个月（每页一张完整 9:16 插画 + 日期卡，格子里是公历数字 + 农历/节气，节日带小图标）→ 5 张假广告 → 封底。

## 怎么编译

```bash
cd calendar
python3 gen_data.py                 # 读 ../data/cn-holidays.txt，生成 data.typ
typst compile calendar.typ "2027-鲸鱼娘月历.pdf"
```

或者在仓库根目录：

```bash
make calendar
```

## 这里面有什么

| 文件 | 说明 |
| --- | --- |
| `calendar.typ` | 排版主文件（A4 横向、左右交替、日期卡、节日图标、广告页） |
| `gen_data.py` | 把 2027 年的日期、节假日、农历、节气（`../data/cn-holidays.txt`、`../data/lunar-2027.tsv`）读出来，生成 `data.typ` |
| `../data/lunar-2027.tsv` | 2027 年每天的农历 + 节气（三列；`gen_lunar.py` 生成后固化，不用再装库） |
| `gen_lunar.py` | 生成 `../data/lunar-YYYY.tsv`（需要 `lunar_python`；平时不用跑） |
| `make_icon.py` | 手写的兜底节日图标（模型那边排不上队时用） |
| `images/` | 12 个月的插画（900px 宽） |
| `ads/` | 5 张假广告 + 封面封底的底图（1400px 宽） |
| `icons/` | 7 枚节日小图标（SVG：印章、嘟嘟脸、铅笔素描三种风格） |

## 为什么素材是 JPEG 不是 WebP

实测同一张 900px 插画：WebP（q82）**190KB**，JPEG（q82）**268KB**——WebP 确实更小、同码率画质也更好。
但 Typst 往 PDF 里嵌 WebP 会先解码成无损，试编译一页：JPEG → **268KB**，WebP → **2.7MB**，
整本 PDF 从 5.7MB 涨到 **52MB**。

所以：仓库里存 JPEG（PDF 才不会爆），WebP 留给网页显示用。真要上 WebP，得在构建时再转一次 JPEG。

## 关于素材

- **插画和广告**是 MiniMax Design 出的图：H3 Image（2k）出的无字插画，文案用 Typst 叠上去
  （广告文案用宋体：`Songti SC` / `Noto Serif CJK SC`）；封面封底和「蓝色大肥鱼」那张是
  Design Image 2.6 Pro 出的千禧年风海报，字直接画在图里（外面补了镜像边，避免裁切）。
- 仓库里放的是**压缩版**（总共约 5MB），够复现版式；全分辨率的原图和 PDF 在 MiniMax Design
  项目的 `1/calendar-2027/` 里，没有进仓库——免得一个仓库被图片撑爆。
- 想换成自己的图，把 `images/` 和 `ads/` 里的同名文件替换掉即可，`calendar.typ` 不用改。
