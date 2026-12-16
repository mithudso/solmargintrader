import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import perp_repricing as study


class PerpRepricingTest(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame(
            {"open": 100.0, "high": 120.0, "low": 90.0, "close": 100.0, "volume": 100},
            index=pd.date_range("2025-01-01", periods=3, tz="UTC"),
        )
        self.signal = pd.Series([1.0, 0, 0], index=self.frame.index)
        self.rate = np.zeros((3, 24))

    def evaluate(self, **kwargs):
        return study.price(self.frame, self.signal, self.rate, **kwargs)

    def test_hourly_signed_payments_with_millisecond_offsets(self):
        rates = study.hourly(
            [[307, "0.001"], [study.H + 100, "-0.0002"]], 0, study.H * 24
        )
        self.assertAlmostEqual(rates[0, 0], 0.001)
        self.assertAlmostEqual(rates[0, 1], -0.0002)
        self.assertTrue(np.isnan(rates[0, 2:]).all())
        for rows in ([[10, "0"], [11, "0"]], [[1, "0.1"]], [[1, "inf"]], [[1.1, "0"]]):
            with self.assertRaises(ValueError):
                study.hourly(rows, 0, study.H * 24)

    def test_only_held_hours_pay_and_credits_have_opposite_sign(self):
        self.rate[0, :] = 0.01
        self.rate[1, 0] = 0.003
        self.rate[1, 7] = -0.001
        self.rate[2, 0] = -0.002
        self.assertAlmostEqual(self.evaluate(bp=0)["net_pct"], -0.2)
        self.assertAlmostEqual(self.evaluate(bp=0, first_before=True)["net_pct"], 0.3)
        self.assertAlmostEqual(self.evaluate(bp=0, adverse=True)["net_pct"], -0.27)

    def test_missing_rate_blocks_only_exposed_positions(self):
        self.rate[2, 0] = np.nan
        self.assertEqual(self.evaluate(bp=0)["net_pct"], 0)
        with self.assertRaisesRegex(ValueError, "missing funding"):
            self.evaluate(bp=0, first_before=True)
        self.rate[1, 12] = np.nan
        with self.assertRaisesRegex(ValueError, "missing funding"):
            self.evaluate(bp=0)

    def test_terminal_sale_charges_both_legs(self):
        self.signal.iloc[:] = 1.0
        result = self.evaluate(bp=10)
        self.assertAlmostEqual(result["net_pct"], 100 * (0.999 / 1.001 - 1), places=6)

    def test_capture_refuses_wrong_asset_or_replayed_page(self):
        row = {"time": study.START + 307, "coin": "SOL", "fundingRate": "0.012"}
        for page in [[row, row], [dict(row, coin="BTC")]]:
            with (
                patch.object(study, "_post_json", return_value=page),
                self.assertRaisesRegex(ValueError, "scope"),
            ):
                study.capture()

    def test_pinned_replay(self):
        actual = study.run()
        self.assertEqual(
            actual, json.loads((study.RESULTS / "perp_repricing.json").read_text())
        )
        self.assertEqual(actual["observed_hours"], 26615)
        self.assertEqual(actual["missing_utc"], ["2024-08-15 13:00:00+00:00"])
