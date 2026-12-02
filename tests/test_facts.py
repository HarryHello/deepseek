#!/usr/bin/env python3
"""事实台账的测试。

重点不是"台账能读"，而是**台账跟代码不许跑偏**：
台账里写 flash 输出是 4.00/8.00，peak.py 里就也必须是 4.00/8.00；
台账说 33 天节假日，数据文件里就得真躺 33 天。

另外 staleness 的判断用 `--now` 注入日期，不看墙上时钟——不然测试会随时间自己变红。

跑法（在仓库根目录）:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import unittest
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))

import facts  # noqa: E402
import peak  # noqa: E402

FACTS = facts.load_facts()
BY_ID = {f["id"]: f for f in FACTS["facts"]}


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "bin" / "facts.py"), "--no-color", *args],
        capture_output=True, text=True, timeout=60,
    )


class TestStructure(unittest.TestCase):
    def test_ids_are_unique_and_present(self):
        ids = [f["id"] for f in FACTS["facts"]]
        self.assertEqual(len(ids), len(set(ids)), f"id 重复：{ids}")
        self.assertTrue(ids)

    def test_required_fields(self):
        for fact in FACTS["facts"]:
            with self.subTest(id=fact["id"]):
                for key in ("id", "summary", "source", "checked_at", "recheck_after_days"):
                    self.assertIn(key, fact)

    def test_sources_are_https(self):
        for fact in FACTS["facts"]:
            with self.subTest(id=fact["id"]):
                self.assertTrue(fact["source"].startswith("https://"), fact["source"])

    def test_dates_parse(self):
        for fact in FACTS["facts"]:
            with self.subTest(id=fact["id"]):
                date.fromisoformat(fact["checked_at"])
                self.assertIsInstance(fact["recheck_after_days"], int)
                self.assertGreater(fact["recheck_after_days"], 0)

    def test_starts_at_is_after_checked_at(self):
        """还没生效的事，生效时间总得在核对之后。"""
        for fact in FACTS["facts"]:
            if "starts_at" not in fact:
                continue
            with self.subTest(id=fact["id"]):
                self.assertGreater(
                    facts.datetime.fromisoformat(fact["starts_at"]).date(),
                    date.fromisoformat(fact["checked_at"]),
                )


class TestMatchesCode(unittest.TestCase):
    """台账 ↔ 代码，谁也不许单方面改口。"""

    def test_flash_prices_match_peak_py(self):
        ledger = BY_ID["deepseek-price-flash"]["prices"]["flash"]
        code = {name: [off, on] for name, off, on in peak.PRICES["flash"]["rows"]}
        self.assertEqual(code["缓存命中输入"], ledger["cache_hit"])
        self.assertEqual(code["缓存未命中输入"], ledger["cache_miss"])
        self.assertEqual(code["输出"], ledger["output"])

    def test_pro_prices_match_peak_py(self):
        ledger = BY_ID["deepseek-price-pro"]["prices"]["pro"]
        code = {name: [off, on] for name, off, on in peak.PRICES["pro"]["rows"]}
        self.assertEqual(code["缓存命中输入"], ledger["cache_hit"])
        self.assertEqual(code["缓存未命中输入"], ledger["cache_miss"])
        self.assertEqual(code["输出"], ledger["output"])

    def test_peak_windows_match_code(self):
        self.assertEqual(peak.PEAK_WINDOWS, ((peak.time(9), peak.time(12)),
                                             (peak.time(14), peak.time(18))))
        summary = BY_ID["deepseek-peak-rule"]["summary"]
        for needle in ("9:00-12:00", "14:00-18:00", "周一至周五"):
            self.assertIn(needle, summary)

    def test_holiday_counts_match_data_file(self):
        """每条 cn-holidays-YYYY 台账，都要和数据文件里那一年的天数对上。"""
        cal = peak.load_calendar()
        data_years = sorted(cal.years)
        ledger_years = sorted(int(fid.rsplit("-", 1)[1]) for fid in BY_ID
                              if fid.startswith("cn-holidays-"))
        self.assertEqual(ledger_years, data_years,
                         "数据文件里的年份和台账条目对不上")
        for year in data_years:
            with self.subTest(year=year):
                counts = BY_ID[f"cn-holidays-{year}"]["counts"]
                days = [d for d in cal.holidays if d.year == year]
                made = [d for d in cal.makeups if d.year == year]
                self.assertEqual(len(days), counts["holidays"],
                                 f"{year} 年节假日天数和台账对不上")
                self.assertEqual(len(made), counts["makeups"],
                                 f"{year} 年调休天数和台账对不上")

    def test_no_price_fact_for_unknown_model(self):
        for fact in FACTS["facts"]:
            for model in fact.get("prices", {}):
                with self.subTest(id=fact["id"], model=model):
                    self.assertIn(model, peak.PRICES, f"台账写了一个 peak.py 里没有的模型：{model}")


class TestStaleness(unittest.TestCase):
    """用注入日期验状态机，不碰墙上时钟。"""

    def check(self, day: str) -> dict:
        got = run_cli("--now", day)
        self.assertEqual(got.returncode, 0, got.stderr)
        return {f["id"]: f for f in json.loads(run_cli("--now", day, "--json").stdout)["facts"]}

    def test_fresh_on_the_checked_day(self):
        rows = self.check("2026-11-01")
        self.assertEqual(rows["deepseek-peak-rule"]["state"], "ok")
        self.assertEqual(rows["cn-holidays-2026"]["state"], "ok")

    def test_billing_fact_records_effective_date(self):
        """11-01 已经生效了，所以这条不该再是「待生效」，而是长期事实。"""
        fact = BY_ID["search-fetch-billing"]
        self.assertNotIn("starts_at", fact, "已经生效的事实不该再挂 starts_at，否则会一直喊该更新")
        self.assertEqual(fact["effective_since"], "2026-11-01T00:00:00+08:00")
        self.assertIn("计费", fact["summary"])

    def test_each_fact_uses_its_own_recheck_period(self):
        """周期是每条自己的，不是全台账一个 90 天。

        这条专门防「把 limit 写死成 90」——真出错时，边上的日期测试会跟着日期漂移。
        """
        fact = {"id": "x", "checked_at": "2026-01-01", "recheck_after_days": 10}
        state, _, needs = facts.fact_state(fact, date(2026, 1, 11))
        self.assertEqual((state, needs), ("ok", 0), "第 10 天还算新鲜（上限是 10）")
        state, _, needs = facts.fact_state(fact, date(2026, 1, 12))
        self.assertEqual((state, needs), ("stale", 1), "第 11 天该复核了")

    def test_server_side_tools_are_no_longer_per_call(self):
        """2026-11-18 12:00 起，模型调用的服务端搜索/抓取不再按次扣费（并进 token）。"""
        fact = BY_ID["search-fetch-billing"]
        self.assertIn("2026-11-18", fact["summary"])
        self.assertIn("不再按次计费", fact["summary"])
        self.assertIn("token", fact["summary"])
        self.assertIn("5 元", fact["summary"], "直连 API 的价格仍然要写清楚")

    def test_billing_fact_is_ok_after_november(self):
        rows = self.check("2026-11-02")
        self.assertEqual(rows["search-fetch-billing"]["state"], "ok")
        self.assertFalse(rows["search-fetch-billing"]["needs_attention"])

    def test_strict_exits_1_when_something_is_due(self):
        self.assertEqual(run_cli("--now", "2026-10-20", "--strict").returncode, 0)
        self.assertEqual(run_cli("--now", "2027-01-15", "--strict").returncode, 1)

    def test_old_facts_go_stale(self):
        rows = self.check("2027-06-01")
        self.assertEqual(rows["deepseek-peak-rule"]["state"], "stale")
        self.assertEqual(run_cli("--now", "2027-06-01", "--strict").returncode, 1)

    def test_json_shape(self):
        payload = json.loads(run_cli("--now", "2026-10-20", "--json").stdout)
        self.assertIn("today", payload)
        self.assertEqual(len(payload["facts"]), len(FACTS["facts"]))
        for row in payload["facts"]:
            for key in ("id", "state", "age_days", "needs_attention", "source", "summary"):
                self.assertIn(key, row)


class TestStateMachine(unittest.TestCase):
    def test_pending_fact_goes_live(self):
        """带 starts_at 的事实：生效前是 pending，之后是 live（该更新）。"""
        fact = {"id": "synthetic", "summary": "s", "source": "https://example.com",
                "checked_at": "2026-01-01", "recheck_after_days": 30,
                "starts_at": "2026-02-01T00:00:00+08:00"}
        self.assertEqual(facts.fact_state(fact, date(2026, 1, 31))[0], "pending")
        self.assertEqual(facts.fact_state(fact, date(2026, 2, 1))[0], "live")


class TestCli(unittest.TestCase):
    def test_plain_run_mentions_every_fact(self):
        got = run_cli("--now", "2026-10-20")
        self.assertEqual(got.returncode, 0, got.stderr)
        for fact in FACTS["facts"]:
            self.assertIn(fact["id"], got.stdout)

    def test_no_color_codes_when_piped(self):
        self.assertNotIn("\033[", run_cli("--now", "2026-10-20").stdout)

    def test_bad_date_exits(self):
        got = run_cli("--now", "明年")
        self.assertNotEqual(got.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
