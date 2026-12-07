#!/usr/bin/env python3
"""主页上的峰谷小挂件：它算出来的必须和 bin/peak.py 一样。

三道关：
  1. 内嵌在 index.html 里的节假日清单，必须跟 data/cn-holidays.txt 一字不差
     （两份数据是没法避免的：网页要能离线打开，不能去读本地文件；
       那就让测试来保证它俩不跑偏）
  2. 把 JS 的答案和 Python 的答案对拍——又一份独立实现，第四次了
  3. 换装的 CSS 显隐在真浏览器里真的生效：每套衣服只露出自己那组，配件只跟自己的衣服出现

机器上找不到浏览器就只跑第一道关。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import peak_cases  # noqa: E402
from browser_cases import find_chrome, run_script  # noqa: E402
from peak_cases import make_timestamps  # noqa: E402

ROOT = peak_cases.ROOT
HTML = ROOT / "index.html"
DATA = ROOT / "data" / "cn-holidays.txt"


def embedded_list(name: str) -> list[str]:
    """把 index.html 里内嵌的那串日期抠出来。"""
    text = HTML.read_text(encoding="utf-8")
    m = re.search(rf'var {name}\s*=\s*"([^"]*)"\.split\(" "\)', text)
    if not m:
        raise AssertionError(f"index.html 里找不到 {name}")
    return [d for d in m.group(1).split(" ") if d]


def data_file_lists() -> tuple[list[str], list[str]]:
    holidays, makeups = [], []
    for raw in DATA.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        (holidays if parts[1] == "holiday" else makeups).append(parts[0])
    return holidays, makeups


class TestEmbeddedCalendar(unittest.TestCase):
    def test_holidays_match_data_file(self):
        holidays, _ = data_file_lists()
        self.assertEqual(sorted(embedded_list("PEAK_HOLIDAYS")), sorted(holidays),
                         "index.html 里的节假日清单跟 data/cn-holidays.txt 不一致")

    def test_makeups_match_data_file(self):
        _, makeups = data_file_lists()
        self.assertEqual(sorted(embedded_list("PEAK_MAKEUPS")), sorted(makeups),
                         "index.html 里的调休清单跟 data/cn-holidays.txt 不一致")


def js_rows(stamps: list[datetime]) -> list[str]:
    """在无头浏览器里跑一遍 index.html，问它这些问题。"""
    chrome = find_chrome()
    if chrome is None:
        raise unittest.SkipTest("没找到浏览器，跳过 JS 对拍")

    page = HTML.read_text(encoding="utf-8")
    probe = """
<script>
(function(){
  var ts = %s;
  var out = [];
  function iso(ms){ return new Date(ms).toISOString().replace('.000Z','Z'); }
  for (var i = 0; i < ts.length; i++) {
    var ms = Date.parse(ts[i]);
    var sw = window.whalePeak.nextSwitchAt(ms);
    out.push(iso(ms) + '|' + (window.whalePeak.isPeakAt(ms) ? 'peak' : 'off-peak')
             + '|' + iso(sw.at) + '|' + (sw.peak ? 'peak' : 'off-peak'));
  }
  var pre = document.createElement('pre');
  pre.id = 'PROBE';
  pre.textContent = out.join('\\n');
  document.body.appendChild(pre);
})();
</script>
""" % json.dumps([t.isoformat() for t in stamps])

    with tempfile.TemporaryDirectory(prefix="homepeak-") as tmp:
        page_file = pathlib.Path(tmp) / "page.html"
        page_file.write_text(page.replace("</body>", probe + "</body>"), encoding="utf-8")
        got = subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--virtual-time-budget=6000",
             "--window-size=900,1000", "--dump-dom", page_file.as_uri()],
            capture_output=True, text=True, timeout=180,
        )
    m = re.search(r'<pre id="PROBE">(.*?)</pre>', got.stdout, re.S)
    if not m:
        raise AssertionError(f"没拿到结果，浏览器输出：\n{got.stdout[-2000:]}\n{got.stderr[-1000:]}")
    body = (m.group(1).replace("&gt;", ">").replace("&lt;", "<")
            .replace("&quot;", '"').replace("&amp;", "&"))
    return [ln for ln in body.splitlines() if ln.strip()]


def parse_iso(text: str) -> datetime:
    """解析 JS 的 ISO 时间。

    3.11 以前的 fromisoformat 不认结尾的 `Z`（浏览器 toISOString 输出的就是这个），
    而 macOS 自带的 Python 还是 3.9——顺手兼容掉，别让人在旧机器上跑测试直接崩。
    """
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def parse_row(line: str) -> tuple[datetime, str, datetime, str]:
    now, period, nxt, after = line.split("|")
    return (parse_iso(now), period, parse_iso(nxt), after)


def embedded_names() -> dict[str, str]:
    """把 index.html 里内嵌的「日期 → 节日名」抠出来。"""
    m = re.search(r"var PEAK_HOLIDAY_NAMES\s*=\s*(\{[^}]*\});", HTML.read_text(encoding="utf-8"))
    if not m:
        raise AssertionError("index.html 里找不到 PEAK_HOLIDAY_NAMES")
    return json.loads(m.group(1))


def data_names() -> dict[str, str]:
    names = {}
    for raw in DATA.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "holiday":
            names[parts[0]] = parts[2]
    return names


class TestHolidayNames(unittest.TestCase):
    """谷时理由不能只说「节假日」——得说清楚是哪一家的假期。"""

    def test_names_match_the_data_file(self):
        self.assertEqual(embedded_names(), data_names())

    def test_every_holiday_has_a_name(self):
        missing = [d for d in data_file_lists()[0] if d not in data_names()]
        self.assertEqual(missing, [], f"这些节假日没有名字：{missing}")

    def test_names_look_like_holidays(self):
        for day, name in embedded_names().items():
            with self.subTest(day=day):
                self.assertTrue(name.endswith(("节", "假期")) or name in ("元旦",), name)


class TestIsoParsing(unittest.TestCase):
    def test_parse_iso_accepts_the_z_suffix(self):
        """浏览器 toISOString 给的是 ...Z；Python 3.11 以前不认，得自己兜。"""
        got = parse_iso("2026-09-27T16:00:00Z")
        self.assertEqual(got.utcoffset(), timedelta(0))
        self.assertEqual(got.year, 2026)

    def test_parse_iso_accepts_an_offset(self):
        got = parse_iso("2026-09-28T00:00:00+08:00")
        self.assertEqual(got.utcoffset(), timedelta(hours=8))


class TestJsMatchesPython(unittest.TestCase):
    def test_js_differential(self):
        stamps = make_timestamps()
        rows_js = [parse_row(r) for r in js_rows(stamps)]
        rows_py = [parse_row(r) for r in peak_cases.python_rows(stamps, False)]
        self.assertEqual(len(rows_js), len(rows_py))
        bad = [(a, b) for a, b in zip(rows_js, rows_py) if a != b]
        if bad:
            sample = "\n".join(f"  js: {a}\n  py: {b}" for a, b in bad[:5])
            self.fail(f"{len(bad)}/{len(rows_py)} 个时间点 JS 与 Python 不一致：\n{sample}")

    def test_widget_actually_renders(self):
        """不只是算得对，还得真的写进了页面。

        这里走浏览器探针而不是正则扒 HTML——给元素加个属性就把正则搞挂过一次。
        """
        chrome = find_chrome()
        if chrome is None:
            self.skipTest("没找到浏览器")
        got = run_script(chrome, "out.text = document.getElementById('peak-text').textContent;"
                                 "out.cls = document.getElementById('peak').className;")
        self.assertIn("现在是", got["text"])
        self.assertIn("还有", got["text"])
        self.assertTrue(set(got["cls"].split()) >= {"peak"}, got["cls"])


def run_probe(script: str) -> dict:
    """在无头浏览器里跑一段脚本，脚本往 out 里塞东西，这里拿回 JSON。"""
    chrome = find_chrome()
    if chrome is None:
        raise unittest.SkipTest("没找到浏览器，跳过 JS 探针")
    page = HTML.read_text(encoding="utf-8")
    probe = (
        "<script>\n(function(){\nvar out = {};\n" + script +
        "\nvar pre = document.createElement('pre'); pre.id = 'PROBE';"
        "pre.textContent = JSON.stringify(out); document.body.appendChild(pre);\n})();\n</script>"
    )
    with tempfile.TemporaryDirectory(prefix="homepeak-") as tmp:
        page_file = pathlib.Path(tmp) / "page.html"
        page_file.write_text(page.replace("</body>", probe + "</body>"), encoding="utf-8")
        got = subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--virtual-time-budget=4000",
             "--window-size=900,1000", "--dump-dom", page_file.as_uri()],
            capture_output=True, text=True, timeout=180,
        )
    m = re.search(r'<pre id="PROBE">(.*?)</pre>', got.stdout, re.S)
    if not m:
        raise AssertionError(f"没拿到探针结果\n{got.stdout[-2000:]}\n{got.stderr[-1000:]}")
    body = (m.group(1).replace("&gt;", ">").replace("&lt;", "<")
            .replace("&quot;", '"').replace("&amp;", "&"))
    return json.loads(body)


def covered_years_from_data() -> list[str]:
    holidays, makeups = data_file_lists()
    return sorted({day[:4] for day in holidays + makeups})


class TestSyncTool(unittest.TestCase):
    """同步工具：以后每年只改数据文件，跑一条命令把内嵌副本刷掉。"""

    def run_sync(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "bin" / "sync_holidays.py"), *args],
            capture_output=True, text=True, timeout=60,
        )

    def test_repository_is_in_sync(self):
        got = self.run_sync("--check")
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)

    def test_detects_drift(self):
        broken = HTML.read_text(encoding="utf-8").replace("2026-10-07", "2026-10-08", 1)
        with tempfile.TemporaryDirectory(prefix="syncdrift-") as tmp:
            path = pathlib.Path(tmp) / "broken.html"
            path.write_text(broken, encoding="utf-8")
            got = self.run_sync("--check", "--html", str(path))
        self.assertEqual(got.returncode, 1, got.stdout)
        self.assertIn("不一致", got.stdout)

    def test_detects_name_drift(self):
        """日历天数对、节日名对不上，也算不同步。"""
        broken = HTML.read_text(encoding="utf-8").replace('"国庆节"', '"国庆"', 1)
        with tempfile.TemporaryDirectory(prefix="syncnames-") as tmp:
            path = pathlib.Path(tmp) / "broken.html"
            path.write_text(broken, encoding="utf-8")
            got = self.run_sync("--check", "--html", str(path))
        self.assertEqual(got.returncode, 1, got.stdout)
        self.assertIn("节日名", got.stdout)

    def test_rewrite_is_idempotent(self):
        sys.path.insert(0, str(ROOT / "bin"))
        import sync_holidays

        holidays, makeups = sync_holidays.read_calendar()
        text = HTML.read_text(encoding="utf-8")
        once = sync_holidays.build(text, holidays, makeups)
        twice = sync_holidays.build(once, holidays, makeups)
        self.assertEqual(once, twice, "跑两遍结果应该一样")
        self.assertEqual(sync_holidays.check(once, holidays, makeups), [])


class TestPeakReason(unittest.TestCase):
    """谷时要顺口说清楚为什么：节假日 / 周末 / 调休上班日。"""

    def test_off_peak_reason(self):
        got = run_probe("""
out.texts = {};
function at(iso) {
  window.whalePeak.renderAt(Date.parse(iso));
  return document.getElementById('peak-text').textContent;
}
out.texts.holiday = at('2026-10-05T10:00:00+08:00');   // 国庆假期
out.texts.saturday = at('2026-10-10T10:00:00+08:00');  // 调休上班的周六
out.texts.sunday = at('2026-10-11T10:00:00+08:00');    // 普通周日
out.texts.peak = at('2026-10-08T10:00:00+08:00');      // 普通工作日高峰
""")
        self.assertIn("国庆节", got["texts"]["holiday"])
        self.assertIn("假期", got["texts"]["holiday"])
        self.assertIn("调休上班日", got["texts"]["saturday"])
        self.assertIn("周末", got["texts"]["sunday"])
        self.assertIn("峰时", got["texts"]["peak"])
        self.assertNotIn("（周末）", got["texts"]["peak"])


class TestYearCoverage(unittest.TestCase):
    """节假日表没覆盖的年份，挂件要自己说出来——不然它会悄悄算错。"""

    def test_covered_years_match_data_file(self):
        got = run_probe("out.years = window.whalePeak.coveredYears;")
        self.assertEqual([str(y) for y in got["years"]], covered_years_from_data())

    def test_warns_only_on_uncovered_years(self):
        first = int(covered_years_from_data()[0])
        future = first + 5
        got = run_probe(f"""
out.hasCovered = window.whalePeak.hasDataFor(Date.parse('{first}-10-08T10:00:00+08:00'));
out.hasFuture = window.whalePeak.hasDataFor(Date.parse('{future}-01-05T10:00:00+08:00'));
window.whalePeak.renderAt(Date.parse('{first}-10-08T10:00:00+08:00'));
out.textCovered = document.getElementById('peak-text').textContent;
out.classCovered = document.getElementById('peak').className;
window.whalePeak.renderAt(Date.parse('{future}-01-05T10:00:00+08:00'));
out.textFuture = document.getElementById('peak-text').textContent;
out.classFuture = document.getElementById('peak').className;
""")
        self.assertTrue(got["hasCovered"])
        self.assertFalse(got["hasFuture"])
        self.assertNotIn("还没更新", got["textCovered"])
        self.assertNotIn("is-stale", got["classCovered"])
        self.assertIn(f"{future} 年的节假日表还没更新", got["textFuture"])
        self.assertIn("is-stale", got["classFuture"])


class TestSeasonalOutfit(unittest.TestCase):
    """人家会看季节穿衣服：冬天冬装、夏天水手服、其余女仆装。"""

    def test_default_outfit_follows_season(self):
        got = run_probe("""
out.months = {};
for (var m = 0; m < 12; m++) out.months[m] = window.whaleOutfit.defaultOutfitFor(m);
""")
        expected = {0: "winter", 1: "winter", 2: "maid", 3: "maid", 4: "maid",
                    5: "sailor", 6: "sailor", 7: "sailor", 8: "maid", 9: "maid",
                    10: "winter", 11: "winter"}
        self.assertEqual({int(k): v for k, v in got["months"].items()}, expected)

        # 季节默认值必须真的是主页里存在的衣服，不能凭空造一个
        html = HTML.read_text(encoding="utf-8")
        outfits = re.findall(r'class="outfit outfit-(\w+)"', html)
        for name in set(got["months"].values()):
            self.assertIn(name, outfits, f"季节默认衣服 {name} 不在主页里")


class TestSavedState(unittest.TestCase):
    """存档：刷新以后米饭和衣服还在——存档坏掉的时候也不能把页面搞坏。"""

    def run_saved(self, seed: str) -> dict:
        chrome = find_chrome()
        if chrome is None:
            raise unittest.SkipTest("没找到浏览器，跳过存档探针")
        return run_script(
            chrome,
            "out.label = document.getElementById('outfit-name').textContent;"
            "out.outfit = document.getElementById('chara').getAttribute('data-outfit');"
            "out.rice = document.getElementById('count').textContent;",
            head_script="try{localStorage.setItem('whale-home',"
                        f"{json.dumps(seed)}"
                        ");}catch(e){}",
        )

    def seasonal_default(self) -> str:
        month = datetime.now().month
        if month in (11, 12, 1, 2):
            return "winter"
        if month in (6, 7, 8):
            return "sailor"
        return "maid"

    def test_saved_state_is_restored(self):
        got = self.run_saved('{"rice":7,"outfit":5}')
        self.assertEqual(got["rice"], "7")
        self.assertEqual(got["outfit"], "winter")
        self.assertEqual(got["label"], "毛边冬大衣")

    def test_out_of_range_outfit_falls_back_to_season(self):
        """旧版本可能存过更大的编号；越界时不该随机穿一件。"""
        got = self.run_saved('{"outfit":99}')
        self.assertEqual(got["outfit"], self.seasonal_default())

    def test_fractional_outfit_does_not_render_undefined(self):
        """2.7 这种编号会让 applyOutfit 算出 undefined，页面上就空着——必须兜住。"""
        got = self.run_saved('{"outfit":2.7}')
        self.assertNotEqual(got["outfit"], "undefined")
        self.assertTrue(got["label"], "衣服名不该是空的")
        self.assertEqual(got["outfit"], self.seasonal_default())

    def test_fractional_rice_is_floored(self):
        got = self.run_saved('{"rice":3.7}')
        self.assertEqual(got["rice"], "3")

    def test_negative_rice_is_ignored(self):
        got = self.run_saved('{"rice":-5}')
        self.assertEqual(got["rice"], "0")

    def test_storage_that_throws_is_survived(self):
        """浏览器禁了存储（隐私模式之类）：页面照常能用，别把错误抛给主人看。"""
        chrome = find_chrome()
        if chrome is None:
            raise unittest.SkipTest("没找到浏览器，跳过存档探针")
        head = """
window.__errs = [];
window.onerror = function (m) { window.__errs.push(String(m)); };
Object.defineProperty(window, 'localStorage', {
  value: {
    getItem: function () { throw new Error('blocked'); },
    setItem: function () { throw new Error('blocked'); },
    removeItem: function () { throw new Error('blocked'); }
  }
});
"""
        got = run_script(chrome, """
document.getElementById('feed').click();
out.rice = document.getElementById('count').textContent;
out.label = document.getElementById('outfit-name').textContent;
out.errs = window.__errs;
""", head_script=head)
        self.assertEqual(got["rice"], "1", "禁了存储，喂饭按钮就不干活了？")
        self.assertTrue(got["label"], "禁了存储，衣服名字空了")
        self.assertEqual(got["errs"], [])

    def test_broken_json_is_ignored(self):
        got = self.run_saved("not-json")
        self.assertEqual(got["rice"], "0")
        self.assertEqual(got["outfit"], self.seasonal_default())


class TestInteractions(unittest.TestCase):
    """按钮和快捷键真的连到了东西上——包括顺手把存档写下去。"""

    def probe(self, script: str) -> dict:
        chrome = find_chrome()
        if chrome is None:
            raise unittest.SkipTest("没找到浏览器，跳过交互探针")
        return run_script(chrome, script)

    def test_feed_click_counts_and_saves(self):
        got = self.probe("""
document.getElementById('feed').click();
out.rice = document.getElementById('count').textContent;
out.saved = JSON.parse(localStorage.getItem('whale-home') || '{}');
out.mood = document.getElementById('chara').className.baseVal;
""")
        self.assertEqual(got["rice"], "1")
        self.assertEqual(got["saved"].get("rice"), 1, "点了喂饭却没存档")
        self.assertIn("mood-happy", got["mood"])

    def test_keyboard_one_takes_the_same_path(self):
        """按 1 和点按钮必须是同一条路：计数、台词、存档一个都不能少。"""
        got = self.probe("""
window.dispatchEvent(new KeyboardEvent('keydown', {key: '1'}));
out.rice = document.getElementById('count').textContent;
out.saved = JSON.parse(localStorage.getItem('whale-home') || '{}');
""")
        self.assertEqual(got["rice"], "1")
        self.assertEqual(got["saved"].get("rice"), 1, "快捷键没有走存档那条路")

    def test_keyboard_ignores_modifier_combos(self):
        """Ctrl/Cmd + 1 是浏览器自己的快捷键，不该被吃掉。"""
        got = self.probe("""
window.dispatchEvent(new KeyboardEvent('keydown', {key: '1', ctrlKey: true}));
window.dispatchEvent(new KeyboardEvent('keydown', {key: '1', metaKey: true}));
out.rice = document.getElementById('count').textContent;
""")
        self.assertEqual(got["rice"], "0")

    def test_dress_click_changes_outfit_and_saves(self):
        got = self.probe("""
var chara = document.getElementById('chara');
out.before = chara.getAttribute('data-outfit');
document.getElementById('dress').click();
out.after = chara.getAttribute('data-outfit');
out.label = document.getElementById('outfit-name').textContent;
out.saved = JSON.parse(localStorage.getItem('whale-home') || '{}');
""")
        self.assertNotEqual(got["after"], got["before"], "换了衣服但画面没变")
        self.assertTrue(got["label"], "衣服名字空着")
        self.assertIsInstance(got["saved"].get("outfit"), int, "换了衣服却没存档")
        self.assertNotEqual(got["saved"].get("outfit"), got["before"])

    def test_sleep_click_sets_the_sleepy_face(self):
        got = self.probe("""
document.getElementById('sleep').click();
out.mood = document.getElementById('chara').className.baseVal;
""")
        self.assertIn("mood-sleepy", got["mood"])

    def test_triple_click_title_gets_angry(self):
        """说人家胖？连点标题三下就知道了（README 里故意没说是啥）。"""
        got = self.probe("""
var t = document.getElementById('title');
t.click(); t.click(); t.click();
out.mood = document.getElementById('chara').className.baseVal;
out.line = document.getElementById('line').textContent;
""")
        self.assertIn("mood-angry", got["mood"])
        self.assertIn("胖", got["line"])


class TestGaze(unittest.TestCase):
    """视线跟随：眼珠朝主人那边转，但不许转出眼眶。

    动画本身在无头浏览器里跑不完（不产帧），所以测的是那道算术和「有没有真的接上」：
    指针一动，`window.whaleGaze.target` 就得跟着变。
    """

    def probe(self, script: str, flags: tuple[str, ...] = ()) -> dict:
        chrome = find_chrome()
        if chrome is None:
            raise unittest.SkipTest("没找到浏览器，跳过视线探针")
        return run_script(chrome, script, flags=flags)

    def test_looks_right_and_left(self):
        got = self.probe("""
var g = window.whaleGaze;
out.right = g.offset(300, 0);
out.left = g.offset(-300, 0);
""")
        self.assertAlmostEqual(got["right"]["x"], 3.8, places=6)
        self.assertEqual(got["right"]["y"], 0)
        self.assertAlmostEqual(got["left"]["x"], -3.8, places=6)

    def test_looks_up_and_down(self):
        got = self.probe("""
var g = window.whaleGaze;
out.down = g.offset(0, 300);
out.up = g.offset(0, -300);
""")
        self.assertAlmostEqual(got["down"]["y"], 3.0, places=6)
        self.assertAlmostEqual(got["up"]["y"], -3.0, places=6)
        self.assertEqual(got["down"]["x"], 0)

    def test_nearby_pointer_is_a_gentle_look(self):
        """离眼睛越近，越往正前方看——免得贴着屏幕时眼珠翻白。"""
        got = self.probe("""
var g = window.whaleGaze;
out.near = g.offset(20, 0);
out.far = g.offset(400, 0);
""")
        self.assertAlmostEqual(got["near"]["x"], 3.8 * 20 / 240, places=6)
        self.assertGreater(got["far"]["x"], got["near"]["x"])

    def test_pointer_on_the_eye_looks_straight(self):
        got = self.probe("out.fix = window.whaleGaze.offset(0, 0);")
        self.assertEqual(got["fix"], {"x": 0, "y": 0})

    def test_never_leaves_the_eye_socket(self):
        """360 度扫一圈，横向不超过 3.8、纵向不超过 3.0。"""
        got = self.probe("""
var g = window.whaleGaze, worst = {x: 0, y: 0};
for (var i = 0; i < 72; i++) {
  var a = i * Math.PI * 2 / 72;
  for (var d = 1; d <= 900; d += 7) {
    var o = g.offset(Math.cos(a) * d, Math.sin(a) * d);
    worst.x = Math.max(worst.x, Math.abs(o.x));
    worst.y = Math.max(worst.y, Math.abs(o.y));
  }
}
out.worst = worst;
""")
        self.assertLessEqual(got["worst"]["x"], 3.8 + 1e-9)
        self.assertLessEqual(got["worst"]["y"], 3.0 + 1e-9)
        self.assertGreater(got["worst"]["x"], 3.7, "扫了一圈都没转到边上，幅度太小")

    def test_pointer_move_actually_feeds_the_offset(self):
        got = self.probe("""
var chara = document.getElementById('chara');
var box = chara.getBoundingClientRect();
window.dispatchEvent(new PointerEvent('pointermove', {
  clientX: box.left + box.width / 2 + 400,
  clientY: box.top + box.height * 0.44
}));
out.target = {x: window.whaleGaze.target.x, y: window.whaleGaze.target.y};
""")
        self.assertAlmostEqual(got["target"]["x"], 3.8, places=3)
        self.assertAlmostEqual(got["target"]["y"], 0, places=3)

    def test_reduced_motion_keeps_the_eyes_still(self):
        """主人把「减少动态效果」打开时，眼珠就不跟着转了。"""
        got = self.probe("""
var chara = document.getElementById('chara');
var box = chara.getBoundingClientRect();
window.dispatchEvent(new PointerEvent('pointermove', {
  clientX: box.left + box.width / 2 + 400,
  clientY: box.top + box.height * 0.44
}));
out.reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
out.target = {x: window.whaleGaze.target.x, y: window.whaleGaze.target.y};
""", flags=("--force-prefers-reduced-motion",))
        self.assertTrue(got["reduce"])
        self.assertEqual(got["target"], {"x": 0, "y": 0})


class TestPeakRefresh(unittest.TestCase):
    """挂件每 30 秒自己重算一次，不然页面开着半天还在说上一小时的价。"""

    CN = ZoneInfo("Asia/Shanghai")

    def clock_at(self, when: datetime) -> str:
        """把页面里的 Date.now 挪到指定时刻，但依然跟着虚拟时间往前走。"""
        target = int(when.timestamp() * 1000)
        return (
            "(function(){var real = Date.now; var off = %d - real();"
            "Date.now = function(){ return real() + off; };})();" % target
        )

    def probe(self, when: datetime, wait_ms: int) -> dict:
        chrome = find_chrome()
        if chrome is None:
            raise unittest.SkipTest("没找到浏览器，跳过刷新探针")
        script = (
            "out.before = document.getElementById('peak-text').textContent;"
            f"setTimeout(function(){{ out.after = document.getElementById('peak-text').textContent;"
            "out.cls = document.getElementById('peak').className; }, %d);" % wait_ms
        )
        return run_script(chrome, script, budget=wait_ms + 4000,
                          head_script=self.clock_at(when), flush_after_ms=wait_ms + 2000)

    def test_crossing_noon_flips_to_off_peak(self):
        """11:59:40 的时候是峰时，过 30 秒跨进 12:00 就该自己变成谷时。"""
        got = self.probe(datetime(2026, 11, 19, 11, 59, 40, tzinfo=self.CN), 35000)
        self.assertIn("现在是峰时", got["before"])
        self.assertIn("现在是谷时", got["after"])
        self.assertNotIn("is-peak", got["cls"])

    def test_countdown_refreshes_even_when_the_state_does_not_change(self):
        """就算一直是峰时，倒计时也得跟着走——不然页面开着就冻在那一刻了。"""
        got = self.probe(datetime(2026, 11, 19, 10, 0, 0, tzinfo=self.CN), 90000)
        self.assertIn("现在是峰时", got["before"])
        self.assertIn("现在是峰时", got["after"])
        self.assertNotEqual(got["before"], got["after"], "倒计时没有跟着时间走")
        self.assertIn("还有 2 小时 0 分", got["before"])
        self.assertIn("还有 1 小时", got["after"])


class TestReducedMotion(unittest.TestCase):
    """主人在系统里点了「减少动态效果」：环境动画该停，但自己点的按钮还该有反馈。"""

    SCRIPT = """
function dur(sel){ var el = document.querySelector(sel); return el ? getComputedStyle(el).animationDuration : null; }
out.rays = dur('.rays');
out.bubble = dur('.bubble');
document.getElementById('feed').click();
out.swimmer = getComputedStyle(document.querySelector('.swimmer')).animationDuration;
out.emote = document.querySelector('.swimmer').getAttribute('class');
"""

    def probe(self, flags: tuple[str, ...] = ()) -> dict:
        chrome = find_chrome()
        if chrome is None:
            raise unittest.SkipTest("没找到浏览器，跳过动态效果探针")
        return run_script(chrome, self.SCRIPT, flags=flags)

    @staticmethod
    def seconds(value: str) -> float:
        return float(value.rstrip("s").split(",")[0])

    def test_ambient_animations_run_by_default(self):
        got = self.probe()
        self.assertGreater(self.seconds(got["rays"]), 1.0)
        self.assertGreater(self.seconds(got["bubble"]), 1.0)

    def test_reduced_motion_stops_the_scenery(self):
        got = self.probe(flags=("--force-prefers-reduced-motion",))
        self.assertLessEqual(self.seconds(got["rays"]), 0.01, "光束还在慢慢晃")
        self.assertLessEqual(self.seconds(got["bubble"]), 0.01, "气泡还在往上飘")

    def test_reduced_motion_keeps_the_button_feedback(self):
        """喂一碗饭蹦一下是主人自己点的，不该跟着一起被停掉。"""
        got = self.probe(flags=("--force-prefers-reduced-motion",))
        self.assertIn("emote-happy", got["emote"])
        self.assertGreater(self.seconds(got["swimmer"]), 0.1, "点按钮没有反馈了")


class TestOutfitRendering(unittest.TestCase):
    """换装的显隐规则，光看 CSS 文本不够，得让真浏览器算一遍 computedStyle。"""

    def test_each_outfit_shows_only_itself_and_its_overlay(self):
        html = HTML.read_text(encoding="utf-8")
        outfits = re.findall(r'class="outfit outfit-(\w+)"', html)
        overlays = re.findall(r'class="(overlay-\w+)"', html)
        self.assertTrue(outfits, "index.html 里没有换装分组")
        self.assertTrue(overlays, "index.html 里没有叠层配件")

        got = run_probe("""
out.rows = {};
var names = %s;
var overlays = %s;
var chara = document.getElementById('chara');
names.forEach(function(name) {
  chara.setAttribute('data-outfit', name);
  var shown = [];
  chara.querySelectorAll('.outfit').forEach(function(g) {
    if (getComputedStyle(g).display === 'none') return;
    var key = g.getAttribute('class').split(' ').filter(function(c) {
      return c.indexOf('outfit-') === 0;
    })[0];
    shown.push(key);
  });
  var shownOverlays = [];
  overlays.forEach(function(cls) {
    chara.querySelectorAll('.' + cls).forEach(function(node) {
      if (getComputedStyle(node).display !== 'none') shownOverlays.push(cls);
    });
  });
  out.rows[name] = {outfits: shown.sort(), overlays: shownOverlays.sort()};
});
""" % (json.dumps(outfits), json.dumps(overlays)))

        for name in outfits:
            with self.subTest(outfit=name):
                row = got["rows"][name]
                self.assertEqual(row["outfits"], ["outfit-" + name],
                                 f"穿 {name} 时显示的是 {row['outfits']}")
                mine = f"overlay-{name}"
                expected = [mine] if mine in overlays else []
                self.assertEqual(row["overlays"], expected,
                                 f"穿 {name} 时配件显示的是 {row['overlays']}")


def measure_layout(chrome: str, w: int, h: int) -> dict:
    """在一个 w×h 的 iframe 里打开主页，量它的布局。

    为什么要 iframe：无头 Chrome 的窗口宽度有下限（实测夹到 500），
    直接用 --window-size 造不出 375 宽的手机视口。
    """
    with tempfile.TemporaryDirectory(prefix="homepeak-") as tmp:
        folder = pathlib.Path(tmp)
        (folder / "page.html").write_text(HTML.read_text(encoding="utf-8"), encoding="utf-8")
        wrapper = f"""<!DOCTYPE html><html><body style="margin:0;background:#000">
<iframe id="f" src="page.html" width="{w}" height="{h}" style="border:0;display:block" scrolling="no"></iframe>
<script>
document.getElementById('f').addEventListener('load', function () {{
  setTimeout(function () {{
    var d = document.getElementById('f').contentDocument, win = d.defaultView;
    function R(sel) {{
      var e = d.querySelector(sel); if (!e) return null;
      var r = e.getBoundingClientRect();
      return {{t: Math.round(r.top), b: Math.round(r.bottom),
               w: Math.round(r.width), h: Math.round(r.height)}};
    }}
    var out = {{ vw: win.innerWidth, vh: win.innerHeight,
      docW: d.documentElement.scrollWidth, bodyH: d.body.scrollHeight,
      overflowY: win.getComputedStyle(d.body).overflowY,
      chara: R('#chara'), panel: R('.panel') }};
    var pre = document.createElement('pre'); pre.id = 'PROBE';
    pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }}, 800);
}});
</script></body></html>"""
        page = folder / "wrapper.html"
        page.write_text(wrapper, encoding="utf-8")
        got = subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--allow-file-access-from-files",
             f"--window-size={max(w, 520)},{max(h, 340)}",
             "--virtual-time-budget=6000", "--dump-dom", page.as_uri()],
            capture_output=True, text=True, timeout=180,
        )
    m = re.search(r'<pre id="PROBE">(.*?)</pre>', got.stdout, re.S)
    if not m:
        raise AssertionError(f"iframe 探针没结果（{w}x{h}）\n{got.stdout[-1500:]}\n{got.stderr[-800:]}")
    return json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))


class TestResponsive(unittest.TestCase):
    """手机 / 横屏 / 平板 / 桌面：不许内容被静默裁掉，也不许横向滚动。

    body 原来是 overflow:hidden，比屏幕高的内容会被直接切掉——手机上一试就露馅。
    这里量的是真实布局：横向不溢出、角色不被切、面板要是放不下就必须能滚。
    """

    VIEWPORTS = [
        (320, 240, "极小视口"),   # 这一档一定放不下，用来验「放不下时能不能滚」
        (320, 568, "小手机"),
        (390, 844, "iPhone 14"),
        (812, 375, "手机横屏"),
        (768, 1024, "平板"),
        (1440, 900, "桌面"),
    ]

    def test_layout_never_clips(self):
        chrome = find_chrome()
        if chrome is None:
            self.skipTest("没找到浏览器")
        for w, h, label in self.VIEWPORTS:
            with self.subTest(device=f"{label} {w}x{h}"):
                d = measure_layout(chrome, w, h)
                vw, vh = d["vw"], d["vh"]
                chara, panel = d["chara"], d["panel"]
                self.assertIsNotNone(chara, "找不到角色")
                self.assertGreater(chara["w"], 0)
                self.assertGreater(chara["h"], 0)
                self.assertLessEqual(d["docW"], vw + 1,
                                     f"横向溢出了 {d['docW'] - vw}px（会多出一条横向滚动）")
                self.assertGreaterEqual(chara["t"], -1,
                                        f"角色顶部被切掉 {abs(chara['t'])}px")
                # 注意：overflow:hidden 时 scrollHeight 照样报告被裁的内容，
                # 所以"能不能滚"必须看 overflow-y 的计算值，不能只看高度。
                scrollable = (d["bodyH"] > vh + 1
                              and d["overflowY"] in ("auto", "scroll"))
                self.assertTrue(panel["b"] <= vh + 1 or scrollable,
                                f"面板底部在 {panel['b']}，视口只有 {vh}，"
                                f"overflow-y={d['overflowY']}，而且滚不动")
                self.assertLessEqual(chara["w"], vw + 1,
                                     "角色比视口还宽")


if __name__ == "__main__":
    unittest.main(verbosity=2)
