"""Check pairing, controls and the five fixed transfers using synthetic account marks."""

from __future__ import annotations

import json
import unittest
from itertools import product

from research.opportunities import kraken_grid_paired as paired
from research.opportunities import kraken_grid_plan as plan


def fixture():
    for treatment in paired.TREATMENTS:
        markets = ("duo",) if treatment == "specialist" else paired.UNIVERSES
        for (i, (window, model)), market, g, s in product(
            enumerate(paired.SCENARIOS), markets, plan.SPACING_BP, plan.TARGET_BP
        ):
            change = int(treatment != "reference")
            # Each scenario has a different failing inventory cell.
            if (
                treatment == "inventory"
                and market == "BTC"
                and g == 25
                and s == plan.TARGET_BP[i]
            ):
                change = -1
            initial = {"BCH": 2, "LINK": 8, "duo": 5}.get(market, 0)
            yield {
                "treatment": treatment,
                "window": window,
                "model": model,
                "universe": market,
                "spacing_bp": g,
                "target_bp": s,
                "return_pct": initial + i + change,
                "hold_pct": 20 if treatment == "cash80" else -1,
                "delta_pp": change,
                "max_drawdown_pct": 20
                + initial
                - (change if treatment != "trend" else 0),
                "fees_usd": 10 + change,
                "turnover_usd": 120 + 12 * change,
                "fills_per_day": 2,
                "cycles": 30,
                "full_hours": 200 - change,
                "trapped_usd": 11 - change,
            }


class PairedGridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(fixture())
        cls.result = paired.summarize(cls.rows[::-1])

    def test_consistency_tracks_settings_instead_of_aggregate_counts(self):
        self.assertEqual(len(self.rows), 38400)
        counts = self.result["consistency"]["inventory"]
        self.assertEqual(counts["n"], 1056)
        self.assertEqual(counts["higher_return_lower_drawdown"], 1052)
        self.assertAlmostEqual(
            counts["higher_return_lower_drawdown_pct"], 100 * 1052 / 1056, places=5
        )
        for window, model in paired.SCENARIOS:
            batch = self.result["by_treatment"]["inventory"][window][model]
            self.assertEqual(batch["higher_return_lower_drawdown"], 1055)
            self.assertEqual(batch["median_delta"]["trapped_usd"], -1)
            self.assertEqual(batch["median_delta"]["fees_usd"], 1)
            self.assertEqual(batch["median_delta"]["turnover_usd"], 12)

    def test_reserve_matched_hold_and_strict_risk_improvement(self):
        counts = self.result["consistency"]
        self.assertEqual(counts["cash80"]["beats_cash_and_hold"], 0)
        self.assertEqual(counts["cash60"]["beats_cash_and_hold"], 1056)
        delta = self.result["by_treatment"]["cash80"]["development"]["base"][
            "median_delta"
        ]
        self.assertEqual(delta["return_pp"], 1)
        self.assertEqual(delta["hold_adjusted_pp"], -20)
        self.assertEqual(counts["trend"]["higher_return_no_extra_drawdown"], 1056)
        self.assertEqual(counts["trend"]["higher_return_lower_drawdown"], 0)
        self.assertEqual(counts["reference"]["higher_return"], 0)

    def test_specialist_uses_the_mean_and_keeps_all_prior_settings(self):
        self.assertEqual(self.result["consistency"]["specialist"]["n"], 96)
        duo = self.result["by_treatment"]["specialist"]["evaluation"]["stress"]
        self.assertEqual(duo["median_delta"]["drawdown_pp"], -1)
        self.assertEqual(duo["median_delta"]["return_pp"], 1)
        self.assertEqual(
            self.result["transfer_order"],
            [
                "development/base",
                "development/stress",
                "evaluation/base",
                "evaluation/stress",
            ],
        )
        records = self.result["transfers"]
        self.assertEqual(
            [(r["origin"], r["spacing_bp"], r["target_bp"]) for r in records],
            [
                ("BCH", 25, 500),
                ("BCH", 150, 500),
                ("BCH", 200, 125),
                ("BCH", 200, 150),
                ("LINK", 200, 300),
            ],
        )
        for record in records:
            markets = record["markets"]
            self.assertEqual(set(markets), {*plan.PRIMARY, "duo"})
            self.assertEqual(markets["BCH"]["return_pct"], [2, 3, 4, 5])
            self.assertEqual(markets["LINK"]["return_pct"], [8, 9, 10, 11])
            self.assertEqual(markets["duo"]["return_pct"], [6, 7, 8, 9])
            self.assertEqual(markets["duo"]["max_drawdown_pct"], [24] * 4)
            self.assertFalse(markets["ETH"]["beats_cash_and_hold_all"])
        json.dumps(self.result, allow_nan=False)

    def test_missing_duplicate_nonfinite_and_incorrect_comparisons_refused(self):
        row = self.rows[0]
        for rows, message in (
            (self.rows[1:], "missing"),
            ([row, row], "duplicate"),
            ([dict(row, fees_usd=float("nan"))], "nonfinite"),
            ([dict(row, delta_pp=1), *self.rows[1:]], "incorrect reference"),
        ):
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(ValueError, message),
            ):
                paired.summarize(rows)
