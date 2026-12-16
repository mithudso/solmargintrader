"""Lifecycle, invalidation and historical controls for hourly ZEC."""

import json
import unittest

import pandas as pd

from research.opportunities.breakout_study import run, timing


class BreakoutStudyTests(unittest.TestCase):
    def test_entry_cancel_and_exit_recovery(self):
        signal = pd.Series([1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 1, 1, 1, None])
        frame = pd.DataFrame({"high": [10] * len(signal)})
        expected = [0, 0, 0, 0, 1, 1, 1, 1, 1, 0, 0, 0, 1, 0]
        self.assertEqual(timing(frame, signal, 2, 2).tolist(), expected)
        for n in range(1, len(signal)):
            prefix = timing(frame.iloc[:n], signal.iloc[:n], 2, 2)
            self.assertEqual(prefix.tolist(), expected[:n])

    def test_retest_uses_original_ceiling_and_a_later_bar(self):
        frame = pd.DataFrame(
            {
                "high": [10] * 12 + [13, 13, 13, 13],
                "low": [9] * 12 + [9, 11, 9, 10],
                "close": [10] * 12 + [12, 12, 10, 11],
            }
        )
        signal = pd.Series([0] * 12 + [1] * 4)
        self.assertEqual(
            timing(frame, signal, 0, 0, retest=True).tolist(), [0] * 15 + [1]
        )

    def test_invalid_inputs(self):
        frame = pd.DataFrame({"high": [1, 2]})
        with self.assertRaises(ValueError):
            timing(frame, pd.Series([1]), 0, 0)
        with self.assertRaises(ValueError):
            timing(frame, pd.Series([1, 0]), -1, 0)

    def test_historical_controls_and_full_grid(self):
        result = run()
        json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["segments"]), 2)
        for segment, base, old in zip(
            result["segments"], (21.967120, 14.907195), (23.815007, 30.171208)
        ):
            rows = segment["timing"]
            self.assertEqual(len(rows), 16)
            for i, row in enumerate(rows):
                self.assertEqual((row["entry_extra"], row["exit_extra"]), divmod(i, 4))
                self.assertEqual([r["one_way_bp"] for r in row["costs"]], [27, 54, 81])
            self.assertAlmostEqual(rows[0]["costs"][0]["net_pct"], base, places=5)
            self.assertAlmostEqual(
                segment["uncancelled_shift_two_extra"][0]["net_pct"], old, places=5
            )
