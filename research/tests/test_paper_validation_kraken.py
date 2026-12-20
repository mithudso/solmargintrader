"""Independent checks of the new daily gate, clock and audit paths."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import numpy as np

from research.paper_validation import kraken as lab


class DailyScreen(unittest.TestCase):
    def setUp(self):
        self.nav = np.arange(1000.0, 1051.0)
        self.fills = np.arange(51)
        self.broken = np.zeros(50, dtype=bool)

    def masks(self):
        return lab.daily_masks(self.nav, self.fills, self.broken)

    def test_minimum_history_gap_and_recovery(self):
        self.broken[25] = True
        expected = np.r_[20:26, 46:50]
        for gate in self.masks().values():
            np.testing.assert_array_equal(np.flatnonzero(gate), expected)

    def test_window_excludes_lifetime_activity_and_future_fill(self):
        self.fills[1:41] = 1
        mask = self.masks()["history_only"]
        self.assertTrue(mask[30])
        self.assertFalse(mask[31:41].any())
        self.assertTrue(mask[41])

    def test_one_and_two_winners_can_explain_apparent_profit(self):
        self.nav = np.r_[1000.0, 1000 + np.cumsum([50] + [-1] * 19 + [50] + [-1] * 29)]
        masks = self.masks()
        self.assertTrue(masks["positive"][20])
        self.assertFalse(masks["without_best"][20])
        self.assertTrue(masks["without_best"][21])
        self.assertFalse(masks["without_two"][21])

    def test_later_marks_fills_and_gaps_cannot_change_prior_masks(self):
        original = self.masks()
        self.nav[26:] -= 400
        self.fills[26:] += 100
        self.broken[25:] = True
        for key, mask in self.masks().items():
            np.testing.assert_array_equal(mask[:26], original[key][:26])
            self.assertFalse(mask[26:].any())

    def test_first_fill_four_hours_after_observed_midnight(self):
        target = np.zeros((301, 3))
        target[:, 0] = 0.5
        mask = np.zeros(50, dtype=bool)
        mask[20] = True
        permitted = lab.screened(target, mask)
        first = 20 * 6 + 1
        np.testing.assert_array_equal(
            np.flatnonzero(permitted[:, 0]), np.arange(first, first + 6)
        )
        priced = np.full((301, 3), 100.0)
        result = lab.k.replay(priced, permitted, "btc")
        self.assertEqual([v["hour"] for v in result[2]], [20 * 24 + 4, 21 * 24 + 4])
        self.assertLess(result[0]["end"], lab.k.START)
        self.assertGreater(result[0]["fees"], 0)
        self.assertGreater(result[0]["execution"], 0)
        report = lab.metrics(result, 1)
        self.assertEqual(report["skipped_days"], 49)
        self.assertAlmostEqual(report["mean_usd_per_day"], report["net_usd"] / 50)

    def test_midnight_fill_clock_boundaries(self):
        trades = [{"hour": h} for h in (0, 24, 28, 48, 52)]
        _, counts = lab._marks(({"end": lab.k.START}, np.zeros(3), trades))
        np.testing.assert_array_equal(counts, [0, 2, 4, 5])

    def test_reconciled_trial_with_two_best_days_removed(self):
        nav = np.array([2500, 2600, 2650, 2640, 2636])
        result = lab.k.replay(np.full((25, 3), 100.0), np.zeros((25, 3)), "btc")
        result[0]["end"] = nav[-1]
        report = lab.metrics((result[0], np.diff(np.log(nav)), []), 4)
        self.assertEqual(report["net_usd"], 136)
        self.assertEqual(report["without_two_mean_usd"], -7)
        self.assertEqual(report["without_two_net_usd"], -14)

    def test_paired_differences_keep_same_days_and_short_final_block(self):
        noisy = np.arange(31) ** 3
        differences = lab.paired(noisy + 3 * lab.k.SCALE, noisy)
        self.assertEqual(differences["delta_usd_per_day"], 3)
        self.assertEqual(differences["middle_95pct_usd_per_day"], [3, 3])
        with self.assertRaises(ValueError):
            lab.paired(noisy, noisy[:-1])

    def test_challenge_each_realized_window(self):
        self.broken[21] = True
        mask = self.masks()["without_two"]
        result = lab.challenge(self.nav, self.fills, self.broken, mask)
        self.assertEqual(result["challenged_positive_windows"], 10)
        self.assertEqual(
            result["unexpected_verdicts"],
            {"stale": 0, "no_activity": 0, "lost_continuity": 0},
        )

    def test_reject_inconsistent_mark_or_decreasing_counters(self):
        self.fills[30] = 1
        with self.assertRaises(ValueError):
            self.masks()
        self.fills[30] = 30
        self.nav[-1] = np.nan
        with self.assertRaises(ValueError):
            self.masks()


class Hindsight(unittest.TestCase):
    def replay(self, midnight, intervals):
        prices = np.repeat(np.array(midnight, dtype=float), lab.BARS)
        prices = np.repeat(prices[: 1 - lab.BARS, None], 3, axis=1)
        target = np.zeros_like(prices)
        target[:, 0] = 0.98
        raw = lab.k.replay(prices, target, "btc")
        result = lab.hindsight(prices, target, "btc", 5, lab._daily(raw))
        self.assertTrue((target[:, 0] == 0.98).all())
        expected = target.copy()
        for start, stop in intervals:
            expected[start * 6 : stop * 6] = 0
        alternative = lab.k.replay(prices, expected, "btc")[0]
        for field in ("end", "fills", "fees", "execution", "tiers"):
            self.assertEqual(result[field], alternative[field])
        self.assertEqual(
            lab.metrics(raw, len(midnight) - 1)["without_two_net_usd"],
            result["arithmetic_net_usd"],
        )
        self.assertAlmostEqual(
            result["net_usd"] - result["arithmetic_net_usd"],
            result["delta_vs_arithmetic_usd"],
        )
        return result

    def test_cash_reset_reprices_reentries_and_rolling_tiers(self):
        result = self.replay([100, 100, 150, 150, 220, 220], [(1, 2), (3, 4)])
        self.assertEqual(result["cash_days_utc"], ["2025-01-02", "2025-01-04"])
        self.assertEqual(result["fills"], 6)
        self.assertGreater(len(result["tiers"]), 1)
        self.assertLess(result["delta_vs_arithmetic_usd"], 0)
        self.assertAlmostEqual(result["mean_usd_per_day"], result["net_usd"] / 5)

    def test_adjacent_days_have_a_single_exit_and_reentry(self):
        result = self.replay([100, 100, 150, 220, 220], [(1, 3)])
        self.assertEqual(result["fills"], 4)

    def test_first_and_final_days_do_not_create_extra_fills(self):
        result = self.replay([100, 150, 150, 220], [(0, 1), (2, 3)])
        self.assertEqual(result["fills"], 2)

    def test_tied_cash_days_and_unpriced_exit(self):
        prices = np.full((19, 3), 100.0)
        target = np.zeros_like(prices)
        changes = np.zeros(3, dtype=int)
        result = lab.hindsight(prices, target, "btc", 5, changes)
        self.assertEqual(result["cash_days_utc"], ["2025-01-01", "2025-01-02"])
        self.assertEqual(result["net_usd"], 0)
        prices[6, 0] = np.nan
        with self.assertRaises(ValueError):
            lab.hindsight(prices, target, "btc", 5, changes)


class Snapshot(unittest.TestCase):
    def test_read_only_no_database_creation(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            with self.assertRaises(sqlite3.OperationalError):
                lab.forward(root)
            self.assertEqual(list(root.iterdir()), [])

    def test_anchors_reject_missing_slots_and_gap_crossings(self):
        end = 40 * lab.DAY
        status = {"decision": end, "at": end + 1, "gaps": 1, "skipped": 0}
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE observations (decision,at,summary)")
            for n in range(4):
                day = end - n * lab.DAY
                item = {
                    **status,
                    "decision": day,
                    "at": day + 1,
                    "accounts": {},
                    "gaps": int(n != 2),
                }
                db.execute(
                    "INSERT INTO observations VALUES(?,?,?)",
                    (day, day + 1, lab.walk.pack(item)),
                )
            self.assertEqual(len(lab._anchors(db, status)), 2)
            db.execute("DELETE FROM observations WHERE decision=?", (end - lab.DAY,))
            self.assertEqual(len(lab._anchors(db, status)), 1)
            db.execute("UPDATE observations SET at=decision+181")
            self.assertEqual(lab._anchors(db, status), [])

    def test_status_expires_even_when_prices_look_valid(self):
        status = {"decision": 100, "at": 101}
        with patch.object(lab.dashboard.time, "time", return_value=221):
            self.assertTrue(lab.dashboard._ready(status))
        with patch.object(lab.dashboard.time, "time", return_value=222):
            self.assertFalse(lab.dashboard._ready(status))


if __name__ == "__main__":
    unittest.main()
