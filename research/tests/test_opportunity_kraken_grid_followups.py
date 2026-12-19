"""Contract tests for the fixed paired study and its development lock."""

import unittest
from collections import Counter

from research.opportunities import kraken_grid_followups as study


class FollowUps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(study.cases())

    def test_registered_accounts(self):
        self.assertEqual(len({r["case_id"] for r in self.rows}), 38626)
        self.assertEqual(
            Counter(r["strategy"] for r in self.rows),
            {"cash": 2, "hold": 224, "grid": 38400},
        )
        for row in self.rows:
            self.assertNotIn("ZEC", row["assets"])
            self.assertNotEqual(row["model"], "optimistic")
            self.assertFalse(row["forced_exit"])
            self.assertEqual(row["post_only"], row["strategy"] != "cash")
            self.assertEqual(row["initial_usd"], 2500)
            if row["treatment"] == "specialist":
                self.assertEqual(row["assets"], "BCH+LINK")
            if row["variant"] == "cash":
                self.assertEqual(row["reserve_usd"], int(row["treatment"][4:]) * 25)

    def make_window(self, window):
        rows = []
        for r in self.rows:
            if r["window"] != window:
                continue
            gain = (
                0
                if r["strategy"] != "grid"
                else 5
                if r["treatment"] == "reference"
                else 6
            )
            rows.append(
                dict(
                    r,
                    equity_usd=2500 + 25 * gain,
                    return_pct=gain,
                    stale_end=False,
                    max_drawdown_pct=12,
                    cycles=31,
                    haircut_usd=2500 + 25 * gain,
                    positive_years=2,
                    fills_per_day=1,
                )
            )
        return rows

    def test_hold_sharing_and_one_lock_per_arm(self):
        rows = self.make_window("development")
        screened, groups = study.compare(rows, "development")
        self.assertEqual(len(screened), 9600)
        self.assertTrue(all(v["selected"] is not None for v in groups.values()))
        self.assertEqual(sum(v["survivors"] for v in groups.values()), 9600)
        by_id = {r["case_id"]: r for r in rows}
        for r in rows:
            if r["strategy"] != "grid":
                continue
            hold = by_id[r["matched_hold"]]
            self.assertEqual(hold["strategy"], "hold")
            for k in ("reserve_usd", "universe", "assets", "window", "model"):
                self.assertEqual(r[k], hold[k])
            self.assertEqual(r["delta_pp"], int(r["treatment"] != "reference"))

    def test_stress_drawdown_can_veto_and_evaluation_cannot_pick(self):
        rows = self.make_window("evaluation")
        for row in rows:
            if row["model"] == "stress" and row["treatment"] == "inventory":
                row["max_drawdown_pct"] = 13
        _, groups = study.compare(rows, "evaluation")
        self.assertEqual(groups["inventory"]["original_gates"], 1056)
        self.assertEqual(groups["inventory"]["survivors"], 0)
        self.assertTrue(all(v["selected"] is None for v in groups.values()))

    def test_any_reference_drift_blocks_a_result(self):
        previous = {"eval": {"case_id": "eval", "fees_usd": "4.2", "spacing_bp": ""}}
        row = {"case_id": "reference-eval", "fees_usd": 4.2, "spacing_bp": None}
        self.assertEqual(study.check_reference([row], previous), 1)
        with self.assertRaisesRegex(ValueError, "fees_usd"):
            study.check_reference([dict(row, fees_usd=4.3)], previous)

    def test_missing_hold_is_never_a_cash_benchmark(self):
        rows = self.make_window("development")
        rows = [r for r in rows if r["case_id"] != "cash40-development-SOL-stress-hold"]
        with self.assertRaisesRegex(ValueError, "unmatched"):
            study.compare(rows, "development")
