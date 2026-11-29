"""The Blitz study's payout, its use of only past seconds, and its trade picking."""

from __future__ import annotations

import unittest

import numpy as np

from oracle_leverage.exit50 import quote_position
from research import blitz_15s_study as B


def bars(close):
    close = np.asarray(close, dtype=float)
    return {
        "time": np.arange(len(close)) + 1_800_000_000,
        "close": close,
        "high": close,
        "low": close,
    }


class Payout(unittest.TestCase):
    def test_matches_the_program_arithmetic(self) -> None:
        # The program's own integer arithmetic (exact on Jupiter's settlements) at 500x and 1,000x.
        entry = 100_000_000_000_000
        for lev in B.LEVERAGES:
            for bp in (-25, -9, -3, -0.1, 0, 0.1, 0.25, 1, 3, 8, 15, 40, 300):
                mark = entry + int(entry * bp / 1e4)
                q = quote_position(10_000_000, 10_000_000 * lev, entry, mark, "LONG")
                want = (q["payout"] - 10_000_000) / 10_000_000 * 100
                favour = (mark - entry) / entry
                got = float(
                    B.blitz_net_pct(
                        np.array([favour]), np.array([max(-favour, 0)]), lev
                    )[0]
                )
                self.assertAlmostEqual(got, want, delta=1e-3, msg=f"{lev}x {bp} bp")

    def test_liquidated_on_the_path_even_if_it_closes_ahead(self) -> None:
        net = B.blitz_net_pct(np.array([0.001]), np.array([0.0025]), 500)
        self.assertEqual(float(net[0]), -100.0)
        self.assertGreater(
            float(B.blitz_net_pct(np.array([0.001]), np.array([0.0015]), 500)[0]), 0
        )


class Causality(unittest.TestCase):
    def test_readings_do_not_see_later_seconds(self) -> None:
        rng = np.random.default_rng(3)
        close = 100 * np.exp(np.cumsum(rng.normal(0, 2e-4, 2000)))
        a = B.features(bars(close))
        changed = close.copy()
        changed[1500:] *= 1.05
        b = B.features(bars(changed))
        for key in a:
            np.testing.assert_array_equal(
                np.nan_to_num(a[key][:1500], nan=-1),
                np.nan_to_num(b[key][:1500], nan=-1),
                err_msg=key,
            )

    def test_targets_start_at_the_fill(self) -> None:
        close = np.r_[np.full(10, 100.0), np.full(30, 101.0)]
        t = B.targets(bars(close), 0)
        self.assertAlmostEqual(t["move"][9], np.log(101 / 100) * 1e4)
        self.assertEqual(t["move"][10], 0)
        late = B.targets(bars(close), 5)
        self.assertEqual(
            late["move"][9], 0, "a fill 5 s later has already missed the step"
        )
        self.assertTrue(np.isnan(t["move"][-1]))


class Straddle(unittest.TestCase):
    def test_a_big_move_pays_both_ways_and_a_small_one_loses(self) -> None:
        big = B.straddle_stats(np.array([25.0]), np.array([0.0025]), np.array([0.0]))
        self.assertGreater(
            big["straddle_1000x_net_pct"],
            0,
            "the short is liquidated; the long pays more than its collateral",
        )
        small = B.straddle_stats(np.array([3.0]), np.array([0.0003]), np.array([0.0]))
        self.assertLess(small["straddle_500x_net_pct"], 0)
        # A spike that liquidates the short and comes back leaves the long with nothing to show.
        whipsaw = B.straddle_stats(np.array([0.0]), np.array([0.0012]), np.array([0.0]))
        self.assertLess(whipsaw["straddle_1000x_net_pct"], -50)


class Trades(unittest.TestCase):
    def test_one_trade_per_onset_and_a_gap(self) -> None:
        sig = np.zeros(100)
        sig[10:20] = 1
        sig[22] = -1
        sig[50] = 1
        sig[60] = -1
        np.testing.assert_array_equal(B.take_trades(sig, 15), [10, 50])
        np.testing.assert_array_equal(B.take_trades(np.zeros(5), 15), [])


if __name__ == "__main__":
    unittest.main()
