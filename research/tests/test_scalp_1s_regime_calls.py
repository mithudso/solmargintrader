"""The regime export: slopes that see no later price, and ticks that rebuild each one-second candle."""

from __future__ import annotations

import unittest

import numpy as np

from research import scalp_1s_features as F
from research import scalp_1s_regime_calls as R


class TrailingSlopeTest(unittest.TestCase):
    def test_a_later_price_never_moves_an_earlier_slope(self):
        rng = np.random.default_rng(3)
        lp = np.cumsum(rng.normal(0, 1e-4, 12_000))
        before = R.trailing_slope(lp, 3600)
        later = lp.copy()
        later[9_000:] += 0.25
        after = R.trailing_slope(later, 3600)
        np.testing.assert_array_equal(before[:9_000], after[:9_000])
        self.assertFalse(np.allclose(before[9_000:], after[9_000:]))

    def test_exact_on_a_line_and_undefined_before_a_full_window(self):
        slope = R.trailing_slope(np.arange(5_000) * 3e-6, 3600)
        self.assertTrue(np.isnan(slope[:3599]).all())
        np.testing.assert_allclose(slope[3599:], 3e-6, atol=1e-12)
        self.assertTrue(np.isnan(R.trailing_slope(np.zeros(10), 3600)).all())

    def test_matches_a_direct_least_squares_fit(self):
        rng = np.random.default_rng(4)
        lp = np.cumsum(rng.normal(0, 1e-4, 400))
        slope = R.trailing_slope(lp, 60)
        for t in (59, 200, 399):
            direct = np.polyfit(np.arange(60), lp[t - 59 : t + 1], 1)[0]
            self.assertAlmostEqual(slope[t], direct, places=12)

    def test_coin_slopes_keep_the_last_close_over_a_hole_and_report_bp_per_hour(self):
        t = np.arange(0, 8000)
        close = np.exp(t * 1e-6)
        segs = [{"time": t[:4000], "close": close[:4000]}, {"time": t[4100:], "close": close[4100:]}]
        t0, slopes = R.coin_slopes(segs)
        self.assertEqual(t0, 0)
        self.assertAlmostEqual(slopes["slope1h"][3999], 1e-6 * 3600 * 1e4, places=6)
        self.assertTrue(np.isnan(slopes["slope1d"]).all(), "no full day yet")


class CoverageTest(unittest.TestCase):
    def test_a_slope_over_a_long_hole_is_dropped_when_coverage_is_asked_for(self):
        t = np.r_[np.arange(0, 3000), np.arange(6000, 12_000)]
        segs = [{"time": t, "close": np.exp(t * 1e-6)}]
        _, loose = R.coin_slopes(segs)
        _, strict = R.coin_slopes(segs, min_cover=0.8)
        self.assertTrue(np.isfinite(loose["slope1h"][6500 - 0]))
        self.assertTrue(np.isnan(strict["slope1h"][6500]), "the hour before 6500 was mostly a hole")
        self.assertTrue(np.isfinite(strict["slope1h"][11_000]), "a fully observed hour keeps its slope")
        np.testing.assert_allclose(R.trailing_share(np.array([1, 0, 1, 1], dtype=bool), 2), [np.nan, 0.5, 0.5, 1.0])


class TicksTest(unittest.TestCase):
    def test_the_ticks_rebuild_each_candle(self):
        t = np.arange(1_000, 1_700, dtype=float)
        rng = np.random.default_rng(5)
        close = 100 * np.exp(np.cumsum(rng.normal(0, 2e-4, t.size)))
        high, low = close * 1.0003, close * 0.9997
        times, prices = R.ticks(t, close, high, low)
        self.assertTrue((np.diff(times) > 0).all())
        seg = F.second_bars(times, prices)[0]
        np.testing.assert_allclose(seg["close"], close)
        np.testing.assert_allclose(seg["high"], high)
        np.testing.assert_allclose(seg["low"], low)


if __name__ == "__main__":
    unittest.main()
