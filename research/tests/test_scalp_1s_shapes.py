"""The 1s chart-shape tally: labels from the study's detector, scored over the next window."""

from __future__ import annotations

import unittest

import numpy as np

from research import scalp_1s_shapes as H


def frame(close: np.ndarray) -> dict:
    return {
        "time": np.arange(close.size, dtype=np.int64) + 1_000_000,
        "close": close,
        "high": close,
        "low": close,
    }


class Labels(unittest.TestCase):
    def test_a_steady_rise_is_a_trend_up_at_every_window(self) -> None:
        close = 100 * (1 + 1e-4 * np.arange(200) + 1e-5 * np.sin(np.arange(200) * 1.7))
        for window in H.WINDOWS:
            labels = H.labels(frame(close), window)
            self.assertTrue((labels[:window] == "unknown").all(), window)
            self.assertEqual(labels[-1], "trend_up", window)


class Tally(unittest.TestCase):
    def test_what_followed_each_shape(self) -> None:
        rise = 100 * (1 + 1e-4 * np.arange(400) + 1e-5 * np.sin(np.arange(400) * 1.7))
        out = H.tally([(0, frame(rise))], 10)
        self.assertEqual(set(out), {"trend_up"})
        row = out["trend_up"]
        self.assertEqual(row["up"], 1.0)
        self.assertGreater(row["bp"], 0)
        self.assertAlmostEqual(row["share"], 1.0)
        self.assertGreaterEqual(row["independent"], 12)

    def test_the_slice_keeps_the_outcome_inside(self) -> None:
        rise = 100 * (1 + 1e-4 * np.arange(400) + 1e-5 * np.sin(np.arange(400) * 1.7))
        fr = frame(rise)
        span = (int(fr["time"][0]), int(fr["time"][-1]))
        whole = H.tally([(0, fr)], 10, 0.0, 1.0, span)["trend_up"]["n"]
        first = H.tally([(0, fr)], 10, 0.0, 0.5, span)["trend_up"]["n"]
        self.assertLess(first, whole)


if __name__ == "__main__":
    unittest.main()
