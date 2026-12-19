"""Synthetic tests for the historical grid screen. No market data or external state."""

from __future__ import annotations

import json
import unittest

from research.opportunities import kraken_grid_plan as plan
from research.opportunities.kraken_grid_screen import intervals, screen


def accounts(window: str = "development") -> dict[str, dict]:
    cases = {}
    for row in plan.cases():
        if row["window"] == window:
            cash = row["strategy"] == "cash"
            row.update(
                equity_usd=2500 if cash else 2600,
                haircut_usd=2500 if cash else 2580,
                max_drawdown_pct=25,
                cycles=30,
                positive_years=2,
                fills_per_day=1,
                stale_end=False,
            )
            cases[row["case_id"]] = row
    return cases


def mark(rows: dict, name: str, setting: str, base: float, stress: float) -> None:
    for model, end in (("base", base), ("stress", stress)):
        rows[f"development-{name}-{model}-{setting}"].update(
            equity_usd=end, haircut_usd=end
        )


class GridScreen(unittest.TestCase):
    def test_ranking_tie_breaks_frequency_and_exclusions(self) -> None:
        rows = accounts()
        for coin in ("BTC", "ETH", "ADA", "LTC", "ZEC"):
            mark(rows, coin, "g25-s25", 3000, 3000)
        mark(rows, "BTC", "g25-s50", 3001, 3300)
        mark(rows, "ETH", "g25-s50", 3001, 2900)
        rows["development-ETH-base-g25-s25"]["max_drawdown_pct"] = 10
        rows["development-ETH-stress-g25-s25"]["max_drawdown_pct"] = 24
        rows["development-LTC-base-g25-s25"]["fills_per_day"] = 2
        rows["development-LTC-stress-g25-s25"]["fills_per_day"] = 2
        rows["development-ADA-optimistic-g25-s25"]["cycles"] = 0
        summary = screen(list(reversed(rows.values())))
        self.assertEqual(
            summary["shortlist"], ["BTC-g25-s50", "ETH-g25-s25", "ADA-g25-s25"]
        )
        self.assertEqual(summary["counts"]["passes"], 6)
        self.assertEqual(summary["counts"]["frequent"], 1)
        self.assertEqual(len(summary["candidates"]), 1056)
        json.dumps(summary, allow_nan=False)

    def test_both_models_and_strict_majority_of_orthogonal_neighbors(self) -> None:
        rows = accounts()
        mark(rows, "BTC", "g25-s25", 2700, 2700)
        mark(rows, "BTC", "g25-s50", 2550, 2500)
        mark(rows, "BTC", "g50-s80", 2700, 2700)
        mark(rows, "BTC", "g50-s81", 2499, 2590)
        mark(rows, "BTC", "g50-s75", 2499, 2590)
        rows["development-BTC-stress-g50-s80"].update(
            max_drawdown_pct=25.01, cycles=29, positive_years=1
        )
        summary = screen(list(rows.values()))
        by_id = {c["id"]: c for c in summary["candidates"]}
        self.assertEqual(by_id["BTC-g25-s25"]["reasons"], "stress_neighbors")
        interior = by_id["BTC-g50-s80"]
        self.assertEqual(interior["base_positive_neighbors"], 2)
        self.assertEqual(interior["stress_positive_neighbors"], 4)
        self.assertEqual(
            set(interior["reasons"].split(",")),
            {
                "base_neighbors",
                "stress_drawdown",
                "stress_cycles",
                "stress_years",
            },
        )
        self.assertEqual(summary["shortlist"], [])

    def test_haircut_and_stale_control(self) -> None:
        rows = accounts()
        mark(rows, "SOL", "g25-s25", 2800, 2900)
        mark(rows, "ETH", "g25-s25", 2800, 2900)
        rows["development-SOL-stress-hold"]["stale_end"] = True
        rows["development-ETH-base-g25-s25"]["haircut_usd"] = 2580
        summary = screen(list(rows.values()))
        self.assertEqual(summary["shortlist"], [])
        by_id = {c["id"]: c for c in summary["candidates"]}
        self.assertIsNone(by_id["SOL-g25-s25"]["worst_excess_pct"])
        self.assertEqual(by_id["ETH-g25-s25"]["reasons"], "base_hold")

    def test_no_reselection_or_partial_windows(self) -> None:
        rows = list(accounts("evaluation").values())
        for row in rows:
            if row["strategy"] == "grid":
                row["haircut_usd"] = 2590
        summary = screen(rows)
        self.assertEqual(summary["counts"]["passes"], 1056)
        self.assertEqual(summary["shortlist"], [])
        for malformed in [
            rows[:-1],
            rows + [rows[0]],
            rows + list(accounts().values()),
        ]:
            with self.assertRaises(ValueError):
                screen(malformed)

    def test_paired_blocks_and_truncated_last_block(self) -> None:
        self.assertEqual(intervals({}, []), [])
        daily = {}
        for model in ("base", "stress"):
            series = [2500 * 1.0001**i for i in range(1, 639)]
            for suffix in ("g25-s25", "hold"):
                daily[f"evaluation-BTC-{model}-{suffix}"] = series
        result = intervals(daily, ["BTC-g25-s25"])
        self.assertEqual(len(result), 4)
        for row in result:
            expected = 100 * (1.0001**638 - 1) if row["control"] == "cash" else 0
            self.assertEqual(row["crosses_zero"], expected == 0)
            for key in ("excess_pct", "lower_pct", "upper_pct"):
                self.assertAlmostEqual(row[key], expected)
        daily["evaluation-BTC-stress-hold"] = [2500]
        with self.assertRaises(ValueError):
            intervals(daily, ["BTC-g25-s25"])
        with self.assertRaises(ValueError):
            intervals(daily, ["ZEC-g25-s25"])

    def test_pairing_preserves_variable_control_returns(self) -> None:
        # Independent block starts would invent variance even against an identical path.
        series = [2500 + (i % 31 - 15) * 5 for i in range(638)]
        daily = {
            f"evaluation-BTC-{model}-{suffix}": series
            for model in ("base", "stress")
            for suffix in ("g25-s25", "hold")
        }
        result = intervals(daily, ["BTC-g25-s25"])
        self.assertEqual(result, intervals(daily, ["BTC-g25-s25"]))
        for row in result:
            if row["control"] == "hold":
                self.assertEqual((row["lower_pct"], row["upper_pct"]), (0, 0))
            else:
                self.assertLess(row["lower_pct"], 0)
                self.assertGreater(row["upper_pct"], 0)
