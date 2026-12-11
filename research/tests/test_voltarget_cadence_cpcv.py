from __future__ import annotations

import unittest

import numpy as np

from research import voltarget_cadence_cpcv as study


def arrays(ts):
    ts = np.asarray(ts, dtype="int64")
    close = 100.0 + np.arange(len(ts), dtype="float64")
    return {"ts": ts, "open": close, "high": close, "low": close, "close": close,
            "volume": np.ones(len(ts))}


class LongestRegularRunTests(unittest.TestCase):
    def test_picks_the_longest_gap_free_stretch(self):
        h = study.HOUR
        ts = np.concatenate([np.arange(3) * h, 10 * h + np.arange(5) * h, 30 * h + np.arange(2) * h])
        self.assertEqual(study.longest_regular_run(ts, h), (3, 8))

    def test_empty_and_single_bar(self):
        self.assertEqual(study.longest_regular_run(np.array([], dtype="int64"), 3600), (0, 0))
        self.assertEqual(study.longest_regular_run(np.array([5]), 3600), (0, 1))


class SelectWindowTests(unittest.TestCase):
    def test_default_window_is_the_longest_run_for_every_array(self):
        h = study.HOUR
        data = arrays(np.concatenate([np.arange(2) * h, 9 * h + np.arange(4) * h]))
        window = study.select_window(data, None, None)
        np.testing.assert_array_equal(window["ts"], 9 * h + np.arange(4) * h)
        self.assertEqual(len(window["close"]), 4)

    def test_explicit_bounds_spanning_a_gap_are_refused(self):
        h = study.HOUR
        data = arrays(np.concatenate([np.arange(2) * h, 9 * h + np.arange(4) * h]))
        with self.assertRaises(SystemExit):
            study.select_window(data, 0, 12 * h)

    def test_bounds_with_no_bars_are_refused(self):
        data = arrays(np.arange(4) * study.HOUR)
        with self.assertRaises(SystemExit):
            study.select_window(data, 10 * study.HOUR, 20 * study.HOUR)


if __name__ == "__main__":
    unittest.main()
