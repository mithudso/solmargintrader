"""The short hypothesis must use a knowable event, with both legs charged."""

import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities.rejected_shorts import OUTPUT, crossovers, short


class ShortTests(unittest.TestCase):
    def setUp(self):
        self.t = pd.date_range("2023-01-01", periods=5, tz="UTC")
        self.prices = pd.DataFrame(
            {"a": [40, 100, 90, 70, 80], "b": [10, 20, 20, 18, 12]}, index=self.t
        )
        self.weight = pd.Series([True, True, False, False, False], index=self.t)

    def test_fixed_units_and_costs(self):
        record = short(self.prices, self.weight, detail=True)
        self.assertEqual(record["episodes"][0]["rolls"], 12)
        self.assertAlmostEqual(record["net"], 0.2 - 0.0082 * 1.8 - 0.0002 * 13)
        self.assertAlmostEqual(record["without_best"], 0.0)
        self.assertAlmostEqual(
            short(self.prices, self.weight, cost=0, roll=0, delay=2)["net"],
            1 - (80 / 90 + 12 / 20) / 2,
        )

    def test_falling_market_can_still_lose(self):
        prices = self.prices.astype(float)
        prices.iloc[3] = prices.iloc[1] * 0.99
        self.assertLess(short(prices, self.weight)["net"], 0.0)

    def test_no_infinite_credit_or_recovery(self):
        self.prices.iloc[2] = self.prices.iloc[1] * 2
        row = short(self.prices, self.weight)
        self.assertEqual(row["status"], "equity_exhausted")
        self.assertIsNone(row["net"])

    def test_missing_open_cannot_fill(self):
        self.prices.loc[self.t[1], "a"] = np.nan
        row = short(self.prices, self.weight, detail=True)
        self.assertEqual(row["episodes"][0]["entry"], self.t[2].isoformat())
        self.prices.loc[self.t[4], "a"] = np.nan
        with self.assertRaises(ValueError):
            short(self.prices, self.weight)

    def test_partial_roll_periods(self):
        self.prices.index = self.weight.index = pd.date_range(
            self.t[0], periods=5, freq="h"
        )
        self.assertEqual(
            short(self.prices, self.weight, detail=True)["episodes"][0]["rolls"], 0
        )

    def test_flat_start_and_prefix(self):
        t = pd.date_range("2022-01-01", periods=240, tz="UTC")
        btc = pd.Series(100.0, index=t)
        btc.iloc[201:205] = 105
        btc.iloc[220:225] = 108
        signal = crossovers(btc, t[203], t[-1])
        self.assertFalse(signal.loc[t[203], "all"])
        self.assertTrue(signal.loc[t[220], "all"])
        self.assertFalse((signal.long & signal.veto).any())
        pd.testing.assert_frame_equal(
            signal.loc[: t[221]], crossovers(btc.loc[: t[221]], t[203], t[221])
        )

    def test_flat_long_curve_preserves_short_drawdown(self):
        result = short(
            self.prices, self.weight, long_curve=pd.Series(1.0, index=self.t)
        )
        self.assertAlmostEqual(result["drawdown"], result["switch_drawdown"])

    def test_pinned_veto_stress(self):
        data = json.loads(OUTPUT.read_bytes())
        tests = data["2022-01-01"]["short_veto"]
        self.assertEqual(tests["base"]["trades"], 5)
        self.assertEqual(tests["base"]["wins"], 4)
        self.assertEqual(sum(x["rolls"] for x in tests["base"]["episodes"]), 180)
        self.assertGreater(tests["no_financing"]["net"], tests["base"]["net"])
        self.assertLess(tests["higher_carry"]["without_best"], 0)
        self.assertEqual(data["2026-01-01"]["short_veto"]["base"]["trades"], 0)
