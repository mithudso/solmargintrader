"""Close-time BTC gates and entry schedules. Synthetic prices only."""

import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import btc_rules as rules
from research.opportunities import spot_repricing
from research.opportunities.replay import replay
from research.tests.test_opportunity_timing_replication import fixture


def forced_trend(bars, btc, peers, levels):
    """Isolate the gate state machines from rule 15's indicator warmup."""
    trend = pd.DataFrame({rules.STRATEGIES[14]: levels}, index=bars.index)
    with patch.object(rules, "exposure", return_value=trend):
        return rules.decisions(bars, btc, peers)


class BtcRules(unittest.TestCase):
    def test_exact_prior_parity_with_earlier_btc_history(self):
        full = fixture(900)
        full.index = pd.date_range("2020-11-01", periods=len(full), tz="UTC")
        bars = full.iloc[245:]
        btc = full.close[::-1].set_axis(full.index)
        got = rules.decisions(bars, btc, full.close.to_frame("ETH"))
        prior = spot_repricing._daily(bars, btc)
        for key, original in [
            ("trend", "original"),
            ("both", "btc"),
            ("trailing", "btc_control"),
        ]:
            expected = prior[original]
            self.assertGreater(expected.sum(), 0)
            np.testing.assert_array_equal(got.loc[expected.index, key], expected)
        live = got.trend.gt(0)
        np.testing.assert_array_equal(got.trend[live], got.sigma[live])
        np.testing.assert_array_equal(got.btc_sigma, got.sigma * got.btc_plain)
        self.assertTrue(got.btc_plain.iloc[:199].any())

    def test_prefix_invariance_and_warmup(self):
        bars = fixture()
        btc = bars.close[::-1].set_axis(bars.index)
        peers = pd.DataFrame({"A": bars.close, "B": 1 / btc})
        got = rules.decisions(bars, btc, peers)
        self.assertTrue(got.passive.eq(1).all())
        self.assertTrue(got.sigma.iloc[:20].eq(0).all())
        self.assertTrue(got.btc_plain.iloc[:199].eq(0).all())
        self.assertTrue(got.trailing.iloc[:179].eq(0).all())
        self.assertTrue(((got >= 0) & (got <= 1)).all().all())
        earlier = rules.decisions(bars.iloc[:420], btc.iloc[:420], peers.iloc[:420])
        pd.testing.assert_frame_equal(got.iloc[:420], earlier, check_exact=True)

    def test_local_onset_veto_and_buffered_reentry(self):
        bars = fixture(211)
        btc = pd.Series(100.0, index=bars.index)
        btc.iloc[200:] = [101, 103, 101, 99, 101, 104, 101, 99, 103, 103, 101]
        levels = [0.5, 0.4, 0.3, 0.2, 0.5, 0.6, 0, 0.2, 0.1, 0, 0.7]
        got = forced_trend(bars, btc, btc.to_frame("A"), [0] * 200 + levels).iloc[200:]
        np.testing.assert_array_equal(got.entry, levels[:6] + [0, 0, 0, 0, 0.7])
        np.testing.assert_array_equal(got.veto, levels[:3] + [0] * 7 + [0.7])
        np.testing.assert_array_equal(
            got.clearance, [0, 0.4, 0.3, 0, 0, 0.6, 0, 0, 0.1, 0, 0]
        )
        np.testing.assert_array_equal(
            got.both, [0.5, 0.4, 0.3, 0, 0.5, 0.6, 0, 0, 0.1, 0, 0.7]
        )

    def test_weekday_schedules_recheck_after_exit_and_fill_next_open(self):
        bars = fixture(223)
        btc = pd.Series(np.arange(1, 224), index=bars.index)
        btc.iloc[210] = 1
        levels = np.linspace(0.01, 0.9, len(bars))
        levels[219] = 0
        got = forced_trend(bars, btc, btc.to_frame("A"), levels)
        for day in range(7):
            signal = got[f"weekday_{day}"]
            first = next(i for i in range(199, 206) if bars.index[i].day_of_week == day)
            self.assertTrue(signal.iloc[:first].eq(0).all())
            np.testing.assert_array_equal(signal.iloc[first:210], levels[first:210])
            self.assertEqual(signal.iloc[210], 0)
            self.assertEqual(signal.iloc[219], 0)
            for start, end in [(211, 219), (220, 223)]:
                for i in range(start, end):
                    is_open = day in bars.index[start : i + 1].day_of_week
                    self.assertEqual(signal.iloc[i], levels[i] if is_open else 0)
            path = replay(bars, signal, settle=False)
            np.testing.assert_array_equal(
                path.weight.gt(0), signal.shift(fill_value=0).gt(0)
            )

    def test_breadth_waits_for_all_peers_and_rejects_tie(self):
        full = fixture(208)
        btc = pd.Series(100.0, index=full.index)
        rising = pd.Series(np.arange(1.0, 209.0), index=full.index)
        peers = pd.DataFrame(
            {"A": rising, "B": rising, "C": 1 / rising, "D": rising.shift(6)}
        )
        peers.loc[full.index[-1], "B"] = 1.0
        got = forced_trend(full.iloc[-4:], btc, peers, 0.4)
        np.testing.assert_array_equal(got.breadth, [0, 0.4, 0.4, 0])
        self.assertTrue(got.btc_plain.eq(0).all())

    def test_exception_needs_both_local_checks_when_btc_flat(self):
        bars = fixture(205)
        close = np.full(len(bars), 100.0)
        close[110:114] = [90, 110, 90, 110]
        close[200:] = [105, 105, 95, 95, 95]
        for key in ("open", "high", "low", "close"):
            bars[key] = close
        btc = pd.Series(100.0, index=bars.index)
        btc.iloc[-1] = 110
        got = forced_trend(bars, btc, btc.to_frame("A"), 0.5).iloc[200:]
        np.testing.assert_array_equal(got.own, [0.5, 0.5, 0, 0, 0])
        np.testing.assert_array_equal(got.exception, [0.5, 0, 0, 0, 0.5])

    def test_staged_entry_waits_for_peer_returns_and_resets(self):
        bars = fixture(212)
        btc = pd.Series(100.0, index=bars.index)
        btc.iloc[200:] = [110] * 7 + [90] + [110] * 4
        peers = pd.DataFrame(100.0, index=bars.index, columns=["A", "B", "C"])
        peers.loc[: bars.index[200], "C"] = np.nan
        # Positive A and B alone cannot add a tranche before C has two quotes.
        peers.iloc[200:] = [
            [101, 101, np.nan],
            [102, 102, 100],
            [103, 103, 99],
            [104, 102, 98],
            [105, 102, 97],
            [106, 103, 96],
            [107, 104, 97],
            [108, 105, 98],
            [109, 106, 99],
            [107, 105, 98],
            [108, 106, 99],
            [109, 107, 100],
        ]
        got = rules.decisions(bars, btc, peers).iloc[200:]
        np.testing.assert_array_equal(
            got.ramp * 3, [1, 2, 3, 3, 3, 3, 3, 0, 1, 2, 3, 3]
        )
        np.testing.assert_array_equal(
            got.confirm * 3, [1, 1, 2, 2, 2, 3, 3, 0, 1, 1, 2, 3]
        )

    def test_weekly_sunday_selection_and_immediate_btc_exit(self):
        bars = fixture(230)
        bars.index = pd.date_range("2017-08-20", periods=len(bars), tz="UTC")
        days = np.arange(len(bars))
        btc = pd.Series(
            100 * np.exp(0.002 * days + 0.001 * (days % 2)), index=bars.index
        )
        btc.iloc[213] = 90
        prices = 100 * np.exp(0.01 * days)
        prices[219:] *= 0.5
        for key in ("open", "high", "low", "close"):
            bars[key] = prices
        got = rules.decisions(bars, btc, bars.close.to_frame("A"))
        # Wednesday exit waits until Sunday to re-enter. A Tuesday momentum
        # reversal by itself is acted on at the following Sunday close.
        for key in ["weekly_raw", "weekly_residual"]:
            np.testing.assert_array_equal(
                got[key].iloc[210:224], [1] * 3 + [0] * 4 + [1] * 7
            )
        self.assertEqual(got.weekly_raw.iloc[224], 0)
        self.assertTrue(got.btc_plain.iloc[214:].eq(1).all())

    def test_weekly_beta_excludes_decision_day_and_cannot_see_future(self):
        bars = fixture(230)
        bars.index = pd.date_range("2017-08-20", periods=len(bars), tz="UTC")
        market = np.full(len(bars), 0.002)
        market[::2] += 0.001
        asset = market.copy()
        t = 210  # Sunday
        market[t], asset[t] = 0.10, 0.20
        btc = pd.Series(100 * np.exp(market.cumsum()), index=bars.index)
        for key in ("open", "high", "low", "close"):
            bars[key] = 100 * np.exp(asset.cumsum())
        # The previous 90 returns imply beta 1. Including Sunday's jump
        # in the regression flips the sign of residual momentum.
        x, y = market[t - 89 : t + 1], asset[t - 89 : t + 1]
        biased = np.cov(x, y)[0, 1] / np.var(x, ddof=1)
        self.assertLess(y[-20:].sum() - biased * x[-20:].sum(), 0)
        peers = btc.to_frame("A")
        got = rules.decisions(bars, btc, peers)
        self.assertTrue(got.weekly_residual.iloc[:t].eq(0).all())
        self.assertEqual(got.weekly_residual.iloc[t], 1)
        bars.iloc[t + 1 :] *= 0.02
        btc.iloc[t + 1 :] *= 3
        peers.iloc[t + 1 :] *= 0.5
        changed = rules.decisions(bars, btc, peers)
        pd.testing.assert_frame_equal(
            got.iloc[: t + 1], changed.iloc[: t + 1], check_exact=True
        )

    def test_weekly_residual_requires_history_variance_and_distinct_momentum(self):
        bars = fixture(225)
        bars.index = pd.date_range("2017-08-20", periods=len(bars), tz="UTC")
        btc = pd.Series(100.0, index=bars.index)
        btc.iloc[210:] = 110
        prices = np.arange(1, len(bars) + 1, dtype=float)
        for key in ("open", "high", "low", "close"):
            bars[key] = prices
        peers = btc.to_frame("A")
        for start in (0, 175):
            got = rules.decisions(bars.iloc[start:], btc, peers)
            self.assertEqual(got.weekly_raw.iloc[210 - start], 1)
            self.assertEqual(got.weekly_residual.iloc[210 - start], 0)
            # Next Sunday has market variance. Only the full asset history is warm.
            self.assertEqual(got.weekly_residual.iloc[217 - start], float(start == 0))
        btc = bars.close.copy()
        got = rules.decisions(bars, btc, peers)
        self.assertTrue(got.weekly_raw.eq(1).any())
        self.assertTrue(got.weekly_residual.eq(0).all())

    def test_missing_or_invalid_quotes_are_never_filled(self):
        bars = fixture()
        btc = bars.close
        peers = btc.to_frame("A")
        for bad_btc in (
            btc.iloc[1:],
            btc.drop(btc.index[42]),
            btc * 0,
            btc.astype("Float64").shift(),
        ):
            with self.assertRaises(ValueError):
                rules.decisions(bars, bad_btc, peers)
        for bad_panel in (
            peers.mask(peers.index.to_series().eq(peers.index[100]), axis=0),
            peers.rename(columns={"A": "BTC"}),
            peers.iloc[::2],
            peers * np.inf,
        ):
            with self.assertRaises(ValueError):
                rules.decisions(bars, btc, bad_panel)


if __name__ == "__main__":
    unittest.main()
