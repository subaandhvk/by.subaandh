"""Tests for the tracker numbers, on synthetic data (fixture/). Run: npm run test:numbers"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["FT_TRACKER_CONFIG"] = str(HERE / "fixture" / "config.json")
for k in ("FT_TRACKER_SHEET_ID", "FT_TRACKER_CREDENTIALS", "FT_TRACKER_SOURCE"):
    os.environ.pop(k, None)

import cli  # noqa: E402
import fmt  # noqa: E402
from metrics import Ctx, MetricError, compute, suggest  # noqa: E402
from source import ROOT, TrackerError, load_config, open_source, to_date, to_number  # noqa: E402


def ctx():
    cfg = load_config()
    return Ctx(cfg, open_source(cfg))


def calc(mid):
    return compute(ctx(), mid)[2]


class Formats(unittest.TestCase):
    def test_money(self):
        self.assertEqual(fmt.eur(129051.37), "€129,051")
        self.assertEqual(fmt.eur(0.5), "€1")
        self.assertEqual(fmt.eur(129051.37, cents=True), "€129,051.37")
        self.assertEqual(fmt.eur_k(129999.99), "€129k")
        self.assertEqual(fmt.eur_k(-1500), "-€1k")

    def test_pcts_sum_to_100(self):
        self.assertEqual(fmt.pcts([1, 1, 1]), [34, 33, 33])
        self.assertEqual(sum(fmt.pcts([54.4, 16.3, 9.1, 9.0, 6.9, 4.3])), 100)

    def test_parsing(self):
        self.assertEqual(to_number("€90,000.00", "x"), 90000)
        self.assertEqual(to_number("99.500,00", "x"), 99500)
        self.assertEqual(to_number("1 234,5", "x"), 1234.5)
        self.assertEqual(to_number(45658, "x"), 45658)
        self.assertEqual(to_date(45961, "dmy", "x"), dt.date(2025, 10, 31))  # sheet serial number
        self.assertEqual(to_date("31/10/2025", "dmy", "x"), dt.date(2025, 10, 31))
        self.assertEqual(to_date("10/31/2025", "mdy", "x"), dt.date(2025, 10, 31))
        with self.assertRaises(TrackerError):
            to_number("about 5k", "x")
        with self.assertRaises(TrackerError):
            to_date("Oct 2025", "dmy", "x")


class Metrics(unittest.TestCase):
    def test_net_worth_is_latest_row(self):
        r = calc("net_worth")
        self.assertEqual(r.value, 105000)
        self.assertEqual((r.display, r.variants["k"], r.as_of), ("€105,000", "€105k", dt.date(2025, 11, 30)))
        self.assertEqual(calc("net_worth_mine").value, 92000)

    def test_crossing_ignores_a_touch_that_did_not_hold(self):
        r = calc("crossed_100k")
        self.assertEqual(r.display, "October 2025")
        self.assertNotIn("age", r.variants)
        self.assertEqual(r.variants["before"], "€99,900")
        with self.assertRaises(MetricError):
            calc("crossed_250k")

    def test_history_keeps_last_value_per_month(self):
        r = calc("nw_history")
        header, rows = r.csv
        self.assertEqual(header, ["date", "value"])
        self.assertEqual(rows[0], ("Mar 2025", "90000"))
        self.assertEqual(rows[-1], ("Nov 2025", "105000"))
        self.assertEqual(len(rows), 9)

    def test_allocation(self):
        r = calc("allocation")
        self.assertEqual([x["pct"] for x in r.value], [34, 33, 33])
        self.assertEqual(sum(x["pct"] for x in r.value), 100)
        self.assertIn("stocks_etf.pct", r.variants)

    def test_transactions(self):
        self.assertEqual(calc("total_invested").value, 5250.5)
        r = calc("last12m_invested")  # (30 Nov 2024, 30 Nov 2025]: 500.5 + 1500 + 250
        self.assertEqual(r.value, 2250.5)
        self.assertEqual(r.variants["per_month"], "€188")
        self.assertEqual(calc("by_year_invested").csv[1], [("2024", "3500.5"), ("2025", "1750")])
        with self.assertRaises(MetricError):
            calc("total_travel")

    def test_suggest(self):
        ids = [h[0] for h in suggest("How I made €100k in under 4 years", load_config())]
        self.assertEqual(ids[0], "crossed_100k")
        ids = [h[0] for h in suggest("Where it's actually invested", load_config())]
        self.assertEqual(ids[0], "allocation")


class StatusFile(unittest.TestCase):
    def test_approval_is_recorded(self):
        src = (HERE / "fixture" / "status.md").read_text(encoding="utf8")  # synthetic, never the real live/status.md
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "status.md"
            p.write_text(src, encoding="utf8")
            cli.update_status("Where it is invested", "Stocks 54%", "Part 3", "log-03", path=p, day=dt.date(2026, 12, 1))
            out = p.read_text(encoding="utf8")
        self.assertIn("Last updated: 2026-12-01", out)
        self.assertNotIn("- none yet", out)
        self.assertIn('- Where it is invested: Stocks 54%. Post: "Part 3" (reels/log-03), approved 2026-12-01', out)
        self.assertNotIn("change log", out.lower())
        self.assertEqual(len(out.splitlines()), len(src.splitlines()))  # "- none yet" replaced by the approval


class Resolve(unittest.TestCase):
    def setUp(self):
        self.dir = ROOT / "reels" / "zz-test-numbers"
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "reel.json").write_text(json.dumps({"title": "t", "beats": [
            {"type": "text", "vo_line": "I reached [[net_worth.k]] in [[crossed_100k]]", "props": {"text": "[[allocation.cash.pct]]%"}},
            {"type": "line_chart", "data": "[[nw_history]]", "props": {"title": "x"}}]}), encoding="utf8")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_cli(self, *a):
        return subprocess.run([sys.executable, str(HERE / "cli.py"), *a], capture_output=True, text=True, env=os.environ)

    def test_resolve_then_approve(self):
        r = self.run_cli("resolve", "zz-test-numbers")
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads((self.dir / "numbers.json").read_text())
        self.assertEqual(set(doc["metrics"]), {"net_worth", "crossed_100k", "allocation", "nw_history"})
        self.assertFalse(doc["metrics"]["allocation"]["approved"])
        self.assertEqual(doc["metrics"]["nw_history"]["display"], "data/nw_history.csv")
        self.assertTrue((self.dir / "data" / "nw_history.csv").read_text().startswith("date,value\nMar 2025,90000\n"))
        stamp = doc["calculated_on"]
        # Unchanged figures → file untouched.
        before = (self.dir / "numbers.json").read_text()
        self.run_cli("resolve", "zz-test-numbers")
        self.assertEqual((self.dir / "numbers.json").read_text(), before)
        self.assertTrue(stamp)


if __name__ == "__main__":
    unittest.main()
