"""Fee-only book substitutions. Test without external data or private tapes."""

import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import fee_books as books


class FeeBooks(unittest.TestCase):
    def test_rates_include_baseline_and_use_asset_specific_uniques(self):
        schedules = {
            "manual": {"SOL": 0, "ZEC": 0},
            "ultra": {"SOL": 2, "ZEC": 10},
            "kraken": {"SOL": 10, "ZEC": 10},
        }
        self.assertEqual(books._rates(schedules, "SOL"), [0, 2, 10, 90])
        self.assertEqual(books._rates(schedules, "ZEC"), [0, 10, 90])
        for row in ({}, {"SOL": True}, {"SOL": -1}, {"SOL": 10000}):
            with self.assertRaises(ValueError):
                books._rates({"bad": row}, "SOL")

    def test_depth_one_charge_per_leg_unresolved_and_unentered(self):
        row = {
            "gross_bp": 100,
            "slots": 5,
            "completed": 2,
            "excluded": {
                "unresolved_exit_gap": 1,
                "unresolved_exit_depth": 1,
                "entry_gap": 1,
            },
            "net_by_fee_per_side_bp": {
                "90": books.depth._fee_row(1.01, 1, 90, 2, 2, 5)
            },
        }
        case = books._depth_case(row, [0, 80, 90])
        self.assertEqual(case["fees_bp"]["0"][0], 100)
        net, adverse, stress = case["fees_bp"]["80"]
        ratio = 101 * 0.992 / (100 * 1.008)
        self.assertAlmostEqual(net, (ratio - 1) * 10000, places=5)
        self.assertAlmostEqual(adverse, (net * 2 - 20000) / 5, places=5)
        self.assertAlmostEqual(stress, (ratio * 0.9998 / 1.0002 - 1) * 10000, places=5)
        with self.assertRaisesRegex(ValueError, "90 bp depth"):
            books._depth_case(row | {"gross_bp": 0}, [90])

    def test_depth_snapshot_mismatch_blocks_run(self):
        with (
            patch.object(books.depth, "run", return_value={}),
            self.assertRaisesRegex(ValueError, "baseline"),
        ):
            books._depth([90])

    def test_public_panel_uses_only_pinned_coinbase_first_days(self):
        keys = [
            k
            for k in books.quotes.inventory()
            if k.startswith("coinbase/quotes/") and k.endswith("/SOL-USD.csv.gz")
        ]
        manifest = dict.fromkeys(keys, "pinned")

        def tape(key, digest, start):
            self.assertEqual(digest, "pinned")
            self.assertEqual(
                key,
                pd.Timestamp(start, unit="us", tz="UTC").strftime(
                    "coinbase/quotes/%Y/%m/01/SOL-USD.csv.gz"
                ),
            )
            times = (
                np.arange(86400, step=40, dtype=np.int64) * books.quotes.SECOND
                + start
                + 5 * books.quotes.SECOND
            )
            return pd.DataFrame(
                {
                    "timestamp": times,
                    "local_timestamp": times,
                    "ask_price": 101.0,
                    "bid_price": 99.0,
                    "ask_amount": 1.0,
                    "bid_amount": 1.0,
                }
            )

        with patch.object(books.quotes, "tape", side_effect=tape) as read:
            panel = books._panel("SOL", manifest)
        self.assertEqual(read.call_count, 36)
        self.assertEqual(len(panel), 77760)
        self.assertTrue(panel.mid.eq(100).all())
        self.assertTrue(panel.bid.isna().all())

    def test_touch_cases_prices_notional_pressure_years_and_missing_exits(self):
        panel = pd.DataFrame(
            {
                "year": [2023, 2024, 2025, 2025],
                "mid": 100.0,
                "pressure": [0.5, -0.5, 0.0, 0.25],
                "half_spread_bp": 100.0,
                "ask": 101.0,
                "available_buy": 1.0,
                "bid": [99.0, 100.0, 101.0, float("nan")],
                "available_sell": [1.0, 1.0, 1.0, float("nan")],
                "funding": False,
                "silent": [False, True, True, True],
                "future_mid_bp": 0.0,
                "buy_shortfall_bp": 100.0,
                "sell_shortfall_bp": 100.0,
            }
        )
        baseline = {}
        for path, rows, size, floor in books._touch_cases(panel):
            prior = baseline
            for key in path[:-1]:
                prior = prior.setdefault(key, {})
            prior[path[-1]] = books.quotes.summarize(
                rows, [25, 90], size, minimum=floor
            )
        cases = books._touch(panel, [0, 2, 80, 90], baseline)
        json.dumps(cases, allow_nan=False)
        self.assertEqual(len(cases), 15)
        self.assertEqual(cases["units/0.1"]["unresolved"], 1)
        self.assertEqual(cases["touch_0.1/bid_heavy"]["paired"], 1)
        self.assertEqual(cases["touch_0.1/ask_heavy"]["paired"], 1)
        self.assertEqual(cases["touch_0.1/other"]["slots"], 2)
        self.assertEqual(cases["years_0.1/2025"]["slots"], 2)
        self.assertEqual(cases["notional_sensitivity/1/0.01"]["unresolved"], 2)
        self.assertEqual(
            cases["notional_sensitivity/5/0.01"]["fees_bp"]["2"], [None, 0, None, None]
        )
        mean, adverse, continuous, trim = cases["units/0.1"]["fees_bp"]["2"]
        self.assertAlmostEqual(
            mean, (100 / 101 * 0.9998 / 1.0002 - 1) * 10000, places=5
        )
        self.assertAlmostEqual(adverse, (3 * mean - 10000) / 4, places=5)
        self.assertAlmostEqual(
            continuous, (99 / 101 * 0.9998 / 1.0002 - 1) * 10000, places=5
        )
        self.assertEqual(continuous, trim)
        baseline["units"]["0.1"]["fees_bp"]["90"]["paired_mean_bp"] = 0
        with self.assertRaisesRegex(ValueError, "touch baseline"):
            books._touch(panel, [2, 90], baseline)
