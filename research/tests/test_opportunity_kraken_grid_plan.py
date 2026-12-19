"""Contract for planned cases only. No historical strategy outcomes are accessed."""

from __future__ import annotations

import csv
import io
import unittest
from collections import defaultdict
from contextlib import redirect_stdout
from itertools import product
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_grid_plan as plan


class GridPlan(unittest.TestCase):
    def test_full_factorial_is_matched_to_both_controls(self) -> None:
        groups = defaultdict(set)
        controls = set()
        cash = set()
        keys = set()
        for row in plan.cases():
            keys.add(row["case_id"])
            key = row["window"], row["universe"], row["model"]
            if row["strategy"] == "cash":
                cash.add(row["window"])
                self.assertEqual(row["order_type"], "none")
                continue
            self.assertEqual(row["order_type"], "limit")
            self.assertTrue(row["post_only"])
            self.assertFalse(row["forced_exit"])
            self.assertEqual(row["initial_usd"] - row["reserve_usd"], 2250)
            if row["strategy"] == "hold":
                controls.add(key)
                continue
            self.assertEqual(row["slots_per_pair"], 3)
            self.assertEqual(row["scope"] == "sensitivity", row["universe"] == "ZEC")
            groups[key].add((row["spacing_bp"], row["target_bp"]))
        self.assertEqual(len(keys), 6986)
        self.assertEqual(cash, set(plan.WINDOWS))
        self.assertEqual(
            set(groups), set(product(plan.WINDOWS, plan.MARKETS, plan.MODELS))
        )
        self.assertEqual(controls, set(groups))
        for pairs in groups.values():
            self.assertEqual(pairs, set(product(plan.SPACING_BP, plan.TARGET_BP)))
        self.assertEqual(
            plan.manifest()["counts"], {"grid": 6912, "hold": 72, "cash": 2}
        )

    def test_isolated_baskets_and_aligned_windows(self) -> None:
        self.assertEqual(plan.MARKETS["majors"], ("BTC", "ETH", "SOL"))
        self.assertEqual(set(plan.MARKETS["broad"]), set(plan.TERMS) - {"ZEC"})
        self.assertEqual(len(plan.MARKETS["broad"]), 9)
        self.assertEqual(plan.WINDOWS["development"][1], plan.WINDOWS["evaluation"][0])
        self.assertEqual(plan.WINDOWS["evaluation"][1], "2026-10-01")
        self.assertEqual(plan.MODELS["stress"], (20, 50, 10))
        self.assertEqual(plan.MODELS["base"], (5, 100, 100))

    def test_targets_bracket_fee_break_even(self) -> None:
        config = plan.manifest()
        self.assertFalse(config["kraken_plus_waiver"])
        self.assertEqual(config["rolling_hours"], 720)
        self.assertEqual(len(config["tiers"]), 17)
        self.assertEqual(config["tiers"][1]["prior_volume_usd"], 2500)
        self.assertTrue({80, 81}.issubset(plan.TARGET_BP))
        self.assertTrue(set(plan.SPACING_BP).issubset(plan.TARGET_BP))
        fee = config["tiers"][0]["maker_bp"]
        # Net of two fees on $250 of coin, in 0.0001 USD ledger units.
        self.assertEqual(fee, 40)
        for target, expected in ((80, -80), (81, 169), (100, 4900)):
            delta = (10000 + target) * (10000 - fee) - 10000 * (10000 + fee)
            self.assertEqual(250 * delta, 10000 * expected)

    def test_csv_is_a_lossless_case_list(self) -> None:
        output = io.StringIO()
        with patch("sys.argv", ["plan", "--csv"]), redirect_stdout(output):
            plan.main()
        output.seek(0)
        for row, original in zip(csv.DictReader(output), plan.cases(), strict=True):
            self.assertEqual(
                row, {k: "" if v is None else str(v) for k, v in original.items()}
            )

    def test_rejects_unpinned_history_before_parsing(self) -> None:
        with self.assertRaisesRegex(ValueError, "unexpected Kraken hourly archive"):
            plan.coverage(Path(__file__))
