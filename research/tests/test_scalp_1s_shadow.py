"""The signal shadow's streak counting and signed moves."""

from __future__ import annotations

import unittest

import numpy as np

from research import scalp_1s_shadow as H


class Onsets(unittest.TestCase):
    def test_streak_positions_and_resets(self) -> None:
        d = np.zeros(400)
        d[10:13] = 1  # onset 1 (up)
        d[50] = 1  # onset 2: same way, within the gap
        d[60:62] = -1  # a strong call the other way: a new streak of its own
        d[70] = 1  # up again: number 1, the streak was broken
        d[180] = 1  # 110 s after the last up onset: 2
        d[330] = 1  # 150 s later: too far, a new streak
        self.assertEqual(
            H.onsets(d),
            [(10, 1, 1), (50, 1, 2), (60, -1, 1), (70, 1, 1), (180, 1, 2), (330, 1, 1)],
        )

    def test_a_run_is_one_onset(self) -> None:
        d = np.zeros(20)
        d[0:15] = -1
        self.assertEqual(H.onsets(d), [(0, -1, 1)])

    def test_bucket(self) -> None:
        self.assertEqual(
            [H.bucket(k) for k in (1, 2, 3, 4, 5, 9)], ["1", "2", "3", "4", "5+", "5+"]
        )


class Moves(unittest.TestCase):
    def test_signed_by_the_call_from_the_entry(self) -> None:
        close = np.full(400, 100.0)
        close[6:] = 100.0 + 0.01  # one basis point up from second 6
        up = H.signed_moves(close, 0, 1, 0)
        self.assertAlmostEqual(up[1], 0.0)
        self.assertAlmostEqual(up[10], 1.0)
        self.assertAlmostEqual(H.signed_moves(close, 0, -1, 0)[10], -1.0)
        # From the entry (5 s later) the move after the sixth second is already in the price.
        self.assertAlmostEqual(H.signed_moves(close, 1, 1, H.ENTRY_DELAY_S)[10], 0.0)
        self.assertNotIn(
            300, H.signed_moves(close, 200, 1, 0), "a lag past the end is left out"
        )

    def test_summary_finds_the_last_clear_lag(self) -> None:
        curve = [
            {"lag_s": 1, "with_call": 0.60, "se": 0.01, "mean_bp": 0.2},
            {"lag_s": 5, "with_call": 0.53, "se": 0.01, "mean_bp": 0.5},
            {"lag_s": 10, "with_call": 0.51, "se": 0.01, "mean_bp": 0.4},
            {"lag_s": 30, "n": 3},
        ]
        self.assertEqual(
            H.summarize(curve),
            {
                "peak_mean_bp": 0.5,
                "peak_lag_s": 5,
                "clear_until_s": 5,
                "above_half_until_s": 10,
            },
        )


if __name__ == "__main__":
    unittest.main()
