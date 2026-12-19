"""Fixed-arm comparisons must preserve controls and intersect identical cells."""

import math
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from research.opportunities import kraken_grid_factorial as study


def arms(returns=(1, 3, 4, 8), risks=(10, 10, 10, 10)):
    return {
        name: {"return_pct": gain, "max_drawdown_pct": risk}
        for name, gain, risk in zip(study.ARMS, returns, risks, strict=True)
    }


def observations():
    metrics = arms()
    rows = []
    for spec in study.cases():
        cell = metrics[spec["treatment"]].copy()
        if spec["strategy"] != "grid":
            cell["return_pct"] = 0
        value = 2500 + 25 * cell["return_pct"]
        cell.update(
            equity_usd=value,
            haircut_usd=value,
            fills_per_day=2,
            fees_usd=12,
            cycles=40,
            positive_years=2,
            stale_end=False,
            peak_tier=3,
            effective_maker_bp=24.1,
            markout_bp=None,
            markout_count=0,
            realized_usd=value - 2500,
            unrealized_usd=0,
        )
        rows.append({**spec, **cell})
    return rows


class Factorial(unittest.TestCase):
    def test_reuses_only_identical_holds_and_cash(self):
        rows = list(study.cases())
        self.assertEqual(len({r["case_id"] for r in rows}), 16942)
        self.assertEqual(
            Counter(r["strategy"] for r in rows), {"cash": 2, "hold": 44, "grid": 16896}
        )
        self.assertEqual(
            Counter(r["treatment"] for r in rows if r["strategy"] == "grid"),
            {arm: 4224 for arm in study.ARMS},
        )
        self.assertEqual(
            study.FIXED, (("BCH", 100, 100), ("BCH", 25, 81), ("LTC", 500, 125))
        )
        for row in rows:
            self.assertEqual(row["initial_usd"], 2500)
            self.assertEqual(row["reserve_usd"], 250)
            self.assertEqual(row["post_only"], row["strategy"] != "cash")
            self.assertNotIn("ZEC", row["assets"])
            self.assertNotEqual(row["model"], "optimistic")

    def test_interaction_and_main_effects(self):
        result = study.interaction(arms())
        self.assertEqual(result["interaction_pp"], 2)
        self.assertEqual(result["trend_main_pp"], 4)
        self.assertEqual(result["inventory_main_pp"], 3)
        self.assertEqual(result["vs_reference_pp"], 7)
        self.assertEqual(result["vs_inventory_pp"], 5)
        self.assertEqual(result["vs_trend_pp"], 4)
        self.assertTrue(result["dominates_all"])
        additive = study.interaction(arms((1, 3, 4, 6)))
        self.assertFalse(additive["positive_interaction"])
        self.assertTrue(additive["dominates_singles"])

    def test_positive_interaction_alone_cannot_qualify(self):
        weak = study.interaction(arms((8, 5, 4, 5)))
        self.assertTrue(weak["positive_interaction"])
        self.assertFalse(weak["beats_singles"])
        risky = study.interaction(arms(risks=(10, 10, 9, 10)))
        self.assertTrue(risky["beats_singles"])
        self.assertFalse(risky["dominates_singles"])
        tradeoff = study.interaction(arms(risks=(9, 10, 10, 10)))
        self.assertTrue(tradeoff["dominates_singles"])
        self.assertFalse(tradeoff["dominates_all"])

    def test_nonfinite_or_partial_contrast_fails(self):
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            study.interaction(arms((1, 3, 4, math.nan)))
        incomplete = arms()
        del incomplete["trend"]
        with self.assertRaisesRegex(ValueError, "four"):
            study.interaction(incomplete)

    def test_stress_reversal_and_cross_window_intersections(self):
        rows = observations()
        by_id = {r["case_id"]: r for r in rows}
        # Different cells fail the paired risk comparison in each period.
        by_id["combined-development-BCH-stress-g25-s81"]["max_drawdown_pct"] = 11
        by_id["combined-evaluation-LTC-base-g500-s125"]["max_drawdown_pct"] = 11
        by_id["combined-development-BCH-base-g25-s81"].update(
            markout_count=2, markout_bp=-30
        )
        by_id["combined-development-LTC-base-g500-s125"].update(
            markout_count=1, markout_bp=15
        )
        effects, screened = study.match(rows)
        self.assertEqual((len(effects), len(screened)), (4224, 8448))
        for arm in study.ARMS:
            self.assertEqual(
                by_id[f"{arm}-evaluation-BCH-base-g100-s100"]["matched_hold"],
                "reference-evaluation-BCH-base-hold",
            )
        report = study.summarize(rows, effects, screened)
        joint = report["all_scenarios"]["combined_intersections"]
        self.assertEqual(joint["above_controls"]["dominates_singles"], 1054)
        self.assertEqual(joint["positive"]["beats_singles"], 1056)
        self.assertEqual(len(report["fixed"]), 48)
        for w in report["windows"].values():
            self.assertEqual(w["gates"]["combined"]["passes"], 1056)
            self.assertEqual(w["combined_passes_and_dominates_singles"], 1055)
            self.assertEqual(w["both_models"]["dominates_singles"], 1055)
            self.assertEqual(
                w["models"]["base"]["arms"]["combined"]["positive_frequent"], 1056
            )
        self.assertEqual(
            report["windows"]["development"]["models"]["base"]["arms"]["combined"][
                "weighted_markout_bp"
            ],
            -15,
        )
        self.assertIsNone(
            report["windows"]["evaluation"]["models"]["base"]["arms"]["combined"][
                "weighted_markout_bp"
            ]
        )
        self.assertEqual(
            report["both_windows"]["combined"]["passes_and_dominates_singles"], 1054
        )
        self.assertEqual(report["all_scenarios"]["paired"]["dominates_singles"], 1054)

    def test_mixed_controls_and_duplicate_accounts_fail_closed(self):
        rows = observations()
        hold = next(r for r in rows if r["strategy"] == "hold")
        hold["reserve_usd"] = 0
        with self.assertRaisesRegex(ValueError, "unmatched settings"):
            study.match(rows)
        rows[-1] = rows[0]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            study.match(rows)

    def test_relative_gain_can_still_lose_money(self):
        rows = observations()
        for r in rows:
            if r["strategy"] == "grid" and r["model"] == "stress":
                r["return_pct"] -= 10
                r["equity_usd"] -= 250
                r["haircut_usd"] -= 250
        effects, screened = study.match(rows)
        summary = study.summarize(rows, effects, screened)["all_scenarios"]
        self.assertEqual(summary["paired"]["beats_singles"], 1056)
        self.assertEqual(
            summary["combined_intersections"]["positive"]["beats_singles"], 0
        )

    def test_prior_drift_detects_diagnostics_and_missing_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            prior = Path(folder) / "prior.csv"
            rows = [
                {
                    "case_id": "trend-case",
                    "treatment": "trend",
                    "filtered_bids": 12,
                    "markout_bp": None,
                }
            ]
            study.table(prior, rows)
            self.assertEqual(study.check_prior(rows, prior), 1)
            changed = dict(rows[0], filtered_bids=11)
            with self.assertRaisesRegex(ValueError, "filtered_bids"):
                study.check_prior([changed], prior)
            missing = dict(rows[0], case_id="trend-other")
            with self.assertRaisesRegex(ValueError, "missing"):
                study.check_prior([*rows, missing], prior)
