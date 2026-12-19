"""End-to-end checks for prospective data, time, funding and registration."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from research.opportunities import kraken_grid_paper as paper

H = paper.HOUR
T = 500000 * H


def observe(closed, *, skip=()):
    # Deliberately wide bars would trade in the seed if clock alignment leaked.
    return {
        coin: {
            T + i * H: [10000, 11000, 9000, 10000 + i, 100 * 10**8]
            for i in range(-190, closed)
            if i not in skip
        }
        for coin in paper.COINS
    }


class Prospective(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "study"
        self.p = paper.protocol(T - 17)

    def run_at(self, action, hours, **kwargs):
        with mock.patch.object(
            paper,
            "_observe",
            return_value=(observe(hours, **kwargs), T + hours * H + 21),
        ):
            return paper.run(self.path, action)

    def test_before_start_no_trade_no_registration_replacement(self):
        first = self.run_at("init", -1)
        self.assertEqual(first["status"], "waiting")
        self.assertIsNone(first["passed_both"])
        self.assertEqual(len(first["accounts"]), 29)
        self.assertEqual(len(first["comparisons"]), 6)
        self.assertTrue(
            all(r["equity_usd"] == 2500 and r["fills"] == 0 for r in first["accounts"])
        )
        self.assertTrue(all(c["qualified"] is None for c in first["comparisons"]))
        second = self.run_at("step", 0)
        self.assertEqual(second["hours"], 0)
        self.assertEqual(first["start_utc"], paper.utc(T))
        self.assertEqual(first["protocol_sha256"], second["protocol_sha256"])
        with self.assertRaises(FileExistsError):
            self.run_at("init", 0)
        with mock.patch.object(paper.feed, "fetch", side_effect=AssertionError):
            self.assertEqual(paper.run(self.path, "status"), second)
        self.assertTrue((self.path / "index.html").is_file())

    @unittest.skipUnless(shutil.which("c++"), "needs C++17")
    def test_frozen_history_resume_and_partial_day(self):
        self.run_at("init", -1)
        r = self.run_at("step", 2)
        self.assertEqual((r["hours"], r["status"]), (2, "collecting"))
        self.assertTrue(
            any(a["fills"] for a in r["accounts"] if a["variant"] == "combined")
        )
        self.assertTrue(all(sum(a["tier_hours"]) == 2 for a in r["accounts"]))
        self.assertTrue(all(a["cash_usd"] >= 250 for a in r["accounts"]))
        self.assertEqual(
            len(r["fill_log"].splitlines()), sum(x["fills"] for x in r["accounts"])
        )
        with mock.patch.object(paper.engine, "simulate", side_effect=AssertionError):
            self.assertEqual(r, self.run_at("step", 2))
        next_tick = self.run_at("step", 3)
        self.assertEqual(next_tick["hours"], 3)
        self.assertIsNone(next_tick["passed_both"])
        for row in r["fill_log"].splitlines():
            self.assertIn(row, next_tick["fill_log"].splitlines())

    def test_corrupted_state_and_unapproved_protocol_fail_closed(self):
        self.run_at("init", -1)
        with (
            mock.patch.object(paper, "HOURS", 24),
            self.assertRaisesRegex(ValueError, "protocol changed"),
        ):
            self.run_at("step", 0)
        f = self.path / "paper.json"
        state = json.loads(f.read_bytes())
        state["data"]["tape"]["BCH"][0][3] += 1
        f.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.run_at("step", 0)

    def test_missing_or_changed_input_is_never_filled_in(self):
        with self.assertRaisesRegex(ValueError, "initial signal"):
            paper.extend(self.p, {}, observe(-1, skip=(-11,)), T - H)
        old = paper.extend(self.p, {}, observe(-1), T - H)
        bars = observe(3)
        bars["BCH"][T - 2 * H][3] += 1
        with self.assertRaisesRegex(ValueError, "revised"):
            paper.extend(self.p, old, bars, T + 3 * H)
        with self.assertRaisesRegex(ValueError, "unfinished"):
            paper.extend(self.p, old, observe(4), T + 3 * H)
        with self.assertRaisesRegex(ValueError, "lost Kraken"):
            paper.extend(self.p, old, observe(721), T + 721 * H)
        data = paper.extend(self.p, old, observe(3, skip=(1,)), T + 3 * H)
        self.assertEqual(data["tape"]["BCH"][-2], paper.GAP)
        with self.assertRaisesRegex(ValueError, "backwards"):
            paper.extend(self.p, data, observe(2), T + 2 * H)

    @unittest.skipUnless(shutil.which("c++"), "needs C++17")
    def test_horizon_caps_future_and_withholds_gapped_result(self):
        with mock.patch.object(paper, "HOURS", 24):
            self.run_at("init", -1)
            result = self.run_at("step", 26, skip=(1,))
            self.assertEqual(result["hours"], 24)
            self.assertEqual(result["status"], "inconclusive")
            self.assertIsNone(result["passed_both"])
            self.assertTrue(all(c["qualified"] is None for c in result["comparisons"]))
            dashboard = self.path / "index.html"
            final = dashboard.read_bytes()
            dashboard.write_text("old")
            with mock.patch.object(paper.feed, "fetch", side_effect=AssertionError):
                self.assertEqual(paper.run(self.path, "step"), result)
                self.assertEqual(dashboard.read_bytes(), final)
                dashboard.unlink()
                self.assertEqual(paper.run(self.path, "step"), result)
                self.assertEqual(dashboard.read_bytes(), final)
            self.path = self.path.parent / "another"
            self.run_at("init", -1)
            clean = self.run_at("step", 29)
            self.assertEqual(clean["status"], "complete")
            self.assertEqual(clean["passed_both"], [])
            self.assertEqual(clean["observed_until_utc"], paper.utc(T + 24 * H))

    def test_frequency_inventory_and_relative_drawdown_are_binding(self):
        hold = {"equity_usd": 2505, "inventory_usd": 0}
        candidate = {
            "equity_usd": 2510,
            "inventory_usd": 400,
            "cycles": 30,
            "max_drawdown_pct": 25,
            "fills_per_day": 2,
        }
        self.assertTrue(paper._qualifies(candidate, hold, []))
        for key, val in [
            ("inventory_usd", 500),
            ("cycles", 29),
            ("max_drawdown_pct", 25.1),
            ("fills_per_day", 1.99),
        ]:
            self.assertFalse(paper._qualifies({**candidate, key: val}, hold, []))
        self.assertFalse(
            paper._qualifies(
                candidate,
                hold,
                [{**candidate, "equity_usd": 2506, "max_drawdown_pct": 24}],
            )
        )

    def test_rollover_rejected(self):
        with (
            mock.patch.object(paper.time, "time", side_effect=[T - 1, T]),
            mock.patch.object(paper.feed, "fetch", return_value=observe(0)),
            self.assertRaisesRegex(ValueError, "crossed"),
        ):
            paper._observe()
