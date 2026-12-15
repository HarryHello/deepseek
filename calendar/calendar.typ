// 2027 年鲸鱼娘月历（宽幅版）· Typst 排版
// A4 横向：完整的 9:16 插画竖着站在页面一侧（单月左右交替，摊开时两侧各一张），
// 另一侧放日期卡。图片由 MiniMax Design 生成；日期与节假日由 gen_data.py 从
// data/cn-holidays.txt 读出并生成 data.typ。

#import "data.typ": months, holiday-names, makeups, lunar

#let navy   = rgb("#0B2545")
#let deep   = rgb("#123A63")
#let cream  = rgb("#FDFBF6")
#let gold   = rgb("#C9A227")
#let blue   = rgb("#3F6FE8")
#let soft   = rgb("#8FB4D6")
#let red    = rgb("#C2436B")

#let PW = 297mm
#let PH = 210mm
#let IW = PH * 9 / 16          // 118.125mm：9:16 插画在这个高度下的宽度
#let GAP = 14mm

#set page(width: PW, height: PH, margin: 0mm, fill: cream)
#set text(font: ("Hiragino Sans GB", "Helvetica"), fill: navy, size: 10pt)
#set par(leading: 0.6em)

#let weekdays = ("一", "二", "三", "四", "五", "六", "日")

// 节日小图标（SVG，模型出的 + 手写的兜底）
#let holiday-icons = (
  "元旦": "icons/yuandan.svg",
  "春节": "icons/chunjie.svg",
  "清明节": "icons/qingming.svg",
  "劳动节": "icons/laodong.svg",
  "端午节": "icons/duanwu.svg",
  "中秋节": "icons/zhongqiu.svg",
  "国庆节": "icons/guoqing.svg",
)
#let key-of(m, day) = m.num + "-" + (if day < 10 { "0" } else { "" }) + str(day)
#let holiday-of(m, day) = holiday-names.at(key-of(m, day), default: none)
#let is-makeup(m, day) = makeups.contains(key-of(m, day))

#let month-stats(m) = {
  let h = holiday-names.pairs().filter(((k, v)) => k.starts-with(m.num)).len()
  let mk = makeups.filter(k => k.starts-with(m.num)).len()
  let parts = ()
  if h > 0 { parts.push("假期 " + str(h) + " 天") }
  if mk > 0 { parts.push("调休 " + str(mk) + " 天") }
  if parts.len() == 0 { parts.push("普通月份") }
  parts.join(" · ")
}

#let day-cell(m, day) = {
  let name = holiday-of(m, day)
  let wd = calc.rem(m.first + day - 1, 7)     // 0 = 周一
  let color = if name != none { red } else if wd >= 5 { gold } else { navy }
  let lunar-day = lunar.at(key-of(m, day), default: "")
  block(width: 100%, height: 100%)[
    // 顶对齐而不是居中：带图标的格子比别的高，居中会把数字顶上去，全月就对不齐了
    #align(center + top, pad(top: 1.4mm, stack(dir: ttb, spacing: 0.9mm,
      // 第一行：公历数字 ＋「班」（若是调休）—— 每天位置固定，不因图标而歪
      box({
        text(size: 12pt, weight: "semibold", fill: color)[#day]
        if is-makeup(m, day) {
          h(0.6mm)
          text(size: 4.6pt, fill: soft)[班]
        }
      }),
      // 第二行：农历
      text(size: 5.2pt, fill: rgb(143, 168, 196))[#lunar-day],
      // 第三行：节日小图标（若有），放在农历下面的空白里
      if name != none {
        v(0.4mm)
        image(holiday-icons.at(name), width: 4.8mm)
      },
    )))
  ]
}

#let month-stats(m) = {
  let h = holiday-names.pairs().filter(((k, v)) => k.starts-with(m.num)).len()
  let mk = makeups.filter(k => k.starts-with(m.num)).len()
  let parts = ()
  if h > 0 { parts.push("假期 " + str(h) + " 天") }
  if mk > 0 { parts.push("调休 " + str(mk) + " 天") }
  if parts.len() == 0 { parts.push("普通月份") }
  parts.join(" · ")
}

#let month-page(m, on-left) = {
  let img-x = if on-left { 0mm } else { PW - IW }
  let col-x = if on-left { IW + GAP } else { GAP }
  let col-w = PW - IW - GAP * 2

  // ---------- 完整 9:16 插画，满高竖放 ----------
  place(top + left, dx: img-x, image(m.img, width: IW, height: PH, fit: "cover"))
  // 图片内侧压一道很淡的过渡，贴住纸色
  let fade = if on-left {
    gradient.linear(rgb(253, 251, 246, 0%), rgb(253, 251, 246, 55%))
  } else {
    gradient.linear(rgb(253, 251, 246, 55%), rgb(253, 251, 246, 0%))
  }
  place(top + left, dx: if on-left { IW - 8mm } else { PW - IW },
    rect(width: 8mm, height: PH, fill: fade))

  // ---------- 月份标题 ----------
  place(top + left, dx: col-x, dy: 15mm)[
    #text(size: 60pt, weight: "bold", tracking: 1pt)[#m.num]
    #h(3mm)
    #box(baseline: 32%)[
      #text(size: 15pt)[#m.cn]
      #linebreak()
      #text(size: 7pt, fill: soft, tracking: 3pt)[#m.en]
    ]
  ]
  place(top + left, dx: col-x, dy: 43mm,
    line(length: col-w, stroke: 0.6pt + rgb(214, 228, 244)))

  // ---------- 日期卡 ----------
  place(top + left, dx: col-x, dy: 48mm,
    rect(width: col-w, height: 136mm, radius: 3mm,
      fill: white, stroke: 0.6pt + rgb(214, 228, 244)))

  let rows = calc.ceil((m.first + m.days) / 7)
  place(top + left, dx: col-x + 9mm, dy: 56mm, block(width: col-w - 18mm, height: 112mm)[
    #grid(
      columns: (1fr,) * 7,
      rows: (7mm,) + (1fr,) * rows,
      column-gutter: 1.5mm, row-gutter: 1mm,
      ..weekdays.map(w => align(center, text(size: 8pt, weight: "semibold",
        fill: rgb(127, 160, 194), tracking: 1pt)[#w])),
      ..range(0, m.first).map(_ => []),
      ..range(1, m.days + 1).map(d => day-cell(m, d)),
      ..range(0, calc.rem(7 - calc.rem(m.first + m.days, 7), 7)).map(_ => []),
    )
  ])

  place(top + left, dx: col-x + 9mm, dy: 175mm,
    text(size: 8pt, fill: rgb(127, 160, 194))[#month-stats(m)])

  // ---------- 页脚 ----------
  place(bottom + left, dx: col-x, dy: -11mm,
    text(size: 7.5pt, fill: soft)[2027 · 鲸鱼娘月历])
  place(bottom + left, dx: col-x + col-w - 16mm, dy: -11mm,
    text(size: 7.5pt, fill: soft)[#m.num / 12])
}

// ==================== 封面（Design Image 2.6 出图，字在画里） ====================
#page(fill: navy)[
  #place(top + left, image("ads/cover26p.jpg", width: PW, height: PH, fit: "stretch"))
]

// ==================== 广告插页 ====================
#let ad-page(path) = {
  place(top + left, image(path, width: PW, height: PH, fit: "cover"))
}

#let ad-halfprice = {
  place(top + left, image("ads/d.jpg", width: PW, height: PH, fit: "cover"))
  place(top + left, dx: 16mm, dy: 34mm, block(width: 108mm)[
    #text(size: 9pt, fill: rgb(255, 232, 190), tracking: 4pt)[峰 谷 牌 · 新 品]
    #v(3mm)
    #text(size: 42pt, weight: "bold", fill: white)[半价时间]
    #v(1mm)
    #text(size: 15pt, fill: rgb(230, 240, 255))[贩卖机]
    #v(5mm)
    #line(length: 60mm, stroke: 0.8pt + rgb(255, 220, 170))
    #v(5mm)
    #text(size: 11pt, fill: rgb(225, 238, 252))[
      凌晨一点的三个小时，打五折。
      #linebreak()
      投一枚硬币，掉出一段只在天黑后才营业的时间。
    ]
  ])
  place(bottom + left, dx: 16mm, dy: -14mm,
    text(size: 7.5pt, fill: rgb(200, 220, 240))[鲸鱼娘杂货 · 只在谷时营业])
}

#let ad-orca = {
  place(top + left, rect(width: PW, height: PH, fill: rgb("#123A63")))
  place(top + center, dy: -2mm, image("ads/b3.jpg", width: PW, height: PH + 4mm, fit: "cover"))
  place(top + left, dx: 14mm, dy: 12mm,
    box(fill: rgb(10, 26, 46, 74%), radius: 2.5mm,
      inset: (x: 7mm, y: 6mm))[
      #text(size: 9pt, fill: rgb(255, 226, 170), tracking: 4pt)[虎 鲸 牌 · 家 电]
      #v(2mm)
      #text(size: 44pt, weight: "bold", fill: white)[蓝色大虎鲸]
      #v(1.5mm)
      #text(size: 14pt, fill: rgb(255, 236, 205))[消耗您家里多余的白饭]
      #v(4mm)
      #text(size: 8pt, fill: rgb(200, 222, 244))[一小时 30 碗 · 不挑食 · 附赠米饭碗]
    ])
}

#let ad-pillow = {
  place(top + left, image("ads/e.jpg", width: PW, height: PH, fit: "cover"))
  place(top + right, dx: -18mm, dy: 16mm,
    box(width: 112mm, fill: rgb(253, 251, 246, 86%), radius: 2.5mm,
      inset: (x: 6mm, y: 5mm))[
      #align(right)[
        #text(size: 9pt, fill: rgb(120, 150, 185), tracking: 4pt)[鲸 鱼 娘 牌 · 冬 季 目 录]
        #v(2mm)
        #text(size: 36pt, weight: "bold", fill: navy)[大尾巴抱枕]
        #v(1mm)
        #text(size: 12pt, fill: rgb(60, 90, 120))[抱着睡，比抱着人踏实。]
      ]
    ])
  place(bottom + right, dx: -18mm, dy: -14mm,
    text(size: 8pt, fill: rgb(110, 140, 175))[毛绒 · 九十厘米 · 附赠一把米饭香])
}

// ==================== 十二个月 ====================
#for (i, m) in months.enumerate() {
  page(header: none, footer: none)[
    #month-page(m, calc.even(i))
  ]
  // 每两个月后夹一张广告
  if i + 1 == 2 {
    page(header: none, footer: none)[#ad-halfprice]
  } else if i + 1 == 4 {
    page(header: none, footer: none)[#ad-page("ads/a.jpg")]
  } else if i + 1 == 6 {
    page(header: none, footer: none)[#ad-orca]
  } else if i + 1 == 8 {
    page(header: none, footer: none)[#ad-page("ads/c.jpg")]
  } else if i + 1 == 10 {
    page(header: none, footer: none)[#ad-pillow]
  }
}

// ==================== 封底（Design Image 2.6 出图，字在画里） ====================
#page(fill: cream)[
  #place(top + left, image("ads/back26p.jpg", width: PW, height: PH, fit: "stretch"))
]
