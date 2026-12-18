"""Causal replay checks for depth, on-chain paths and spot takeover."""

import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities import market_signals as ms
from research.opportunities import signal_receipts


def times(n, freq="h"):
    return pd.date_range("2024-01-01", periods=n, freq=freq, tz="UTC")


def book(n=192):
    return pd.DataFrame(
        {
            "size": 1.0,
            "age_s": 0.5,
            "bid": 99.0,
            "ask": 101.0,
            "buy": 101.1,
            "sell_small": 98.8,
            "sell": 98.7,
            "currency": "USDC",
            "high": np.arange(n) + 100.0,
            "close": np.arange(n) + 100.0,
        },
        index=times(n),
    )


class Curvature(unittest.TestCase):
    def test_cost_at_size_and_causal_week(self):
        b = book()
        b.loc[b.index[169], "sell"] = 97
        s = ms.liquidity_gate(b)
        self.assertTrue(s.iloc[:168].isna().all())
        self.assertTrue(s.iloc[168])
        self.assertFalse(s.iloc[169])
        pd.testing.assert_series_equal(s.iloc[:170], ms.liquidity_gate(b.iloc[:170]))

    def test_stale_crossed_wrong_size_and_hole(self):
        for bad in ({"age_s": 11}, {"ask": 98}, {"sell_small": 97}, {"buy": np.nan}):
            b = book()
            for col, value in bad.items():
                b.loc[b.index[165], col] = value
            self.assertTrue(ms.liquidity_gate(b).isna().all())
        b = book()
        self.assertTrue(ms.liquidity_gate(b.drop(b.index[167])).isna().all())
        b.loc[b.index[1], "size"] = 2
        with self.assertRaisesRegex(ValueError, "fixed size"):
            ms.liquidity_gate(b)

    def test_calibration_only_uses_past_breakouts(self):
        b = book()
        b.loc[b.index[169], "sell"] = 96.0
        b.loc[b.index[168], "bid"] = 100.0
        start = b.index[170]
        arm = ms.liquidity_signals(b, start)
        self.assertEqual(arm.attrs["calibration"]["curvature_pass"], 1)
        self.assertEqual(arm.attrs["calibration"]["spread_pass"], 1)
        self.assertFalse(arm.iloc[:170].any().any())
        self.assertTrue(arm.curvature.iloc[170])
        self.assertFalse(arm.spread.iloc[170])
        b.loc[b.index[171] :, "sell"] = 94.0
        changed = ms.liquidity_signals(b, start)
        pd.testing.assert_frame_equal(arm.iloc[:171], changed.iloc[:171])
        self.assertEqual(arm.attrs, changed.attrs)
        with self.assertRaisesRegex(ValueError, "calibration"):
            ms.liquidity_signals(b, b.index[168])


class SeparatePools(unittest.TestCase):
    def setUp(self):
        self.ref = book(25)
        self.ref["high"] = 100.0
        self.time = self.ref.index[-1]
        self.ref.loc[self.time, ["high", "sell"]] = [102.0, 101.0]
        self.routes = pd.DataFrame(
            {
                "label": ["A", "B"],
                "size": 1.0,
                "currency": "USDC",
                "age_s": 0.0,
                "sell": [101.0, 102.0],
                "pools": [["1", "2"], ["3", "4"]],
            },
            index=self.time + pd.to_timedelta([1, 10], unit="s"),
        )

    def test_all_hops_matter(self):
        sig = ms.route_signals(self.ref, self.routes)
        self.assertEqual(sig.index[-1], self.time + pd.Timedelta(seconds=10))
        self.assertTrue(sig.iloc[-1].all())
        self.assertFalse(sig.iloc[:-1].any().any())
        for invalid in (["5", "2"], ["3", ""], [], None, "34"):
            self.routes.iat[1, self.routes.columns.get_loc("pools")] = invalid
            row = ms.route_signals(self.ref, self.routes).iloc[-1]
            self.assertTrue(row.labels)
            self.assertFalse(row.disjoint)

    def test_fail_closed_on_unmatched_routes(self):
        for col, value in (
            ("size", 2),
            ("age_s", 12),
            ("currency", "USD"),
            ("sell", 100),
            ("label", "A"),
        ):
            routes = self.routes.copy()
            routes.loc[routes.index[1], col] = value
            row = ms.route_signals(self.ref, routes).iloc[-1]
            self.assertTrue(row.breakout)
            self.assertFalse(row.labels or row.disjoint)

    def test_market_binding_and_unknown_identity(self):
        self.routes.loc[self.routes.index[1], "pools"] = ["unknown"]
        arms = ms.route_signals(self.ref, self.routes)
        self.assertFalse(arms.disjoint.iat[-1])
        with self.assertRaisesRegex(ValueError, "replay must match"):
            ms.replay(
                arms,
                book(3).assign(size=10.0),
                hours=4,
                size=10.0,
                currency="USDC",
                fee_bp=10,
            )

    def test_late_update_not_evidence(self):
        late = self.routes.copy()
        late.index += pd.Timedelta(seconds=1)
        self.assertFalse(ms.route_signals(self.ref, late).labels.iat[-1])
        self.assertFalse(ms.route_signals(self.ref, late.iloc[:0]).labels.iat[-1])
        invalid = self.ref.drop(self.ref.index[4])
        self.assertFalse(ms.route_signals(invalid, self.routes).breakout.iat[-1])


def jump():
    x = pd.DataFrame(
        {"spot": 100.0, "perp": 100.0, "oi": 10.0}, index=times(65, "5min")
    )
    x.loc[x.index[3] :, ["perp", "oi"]] = [102.0, 11.0]
    x.loc[x.index[5] :, "spot"] = 102.0
    return x


class Takeover(unittest.TestCase):
    def test_premium_paths_and_first_decision(self):
        panel = jump()
        a = ms.premium_signals(panel)
        self.assertTrue(a.jump.iat[3])
        self.assertTrue(a.takeover.iat[5] and a.momentum.iat[5])
        self.assertEqual(a.compression.sum(), 1)
        self.assertFalse(a.retreat.any())
        before = ms.premium_signals(panel.iloc[:5])
        pd.testing.assert_frame_equal(before, a.iloc[:5])
        panel.iloc[4, panel.columns.get_loc("perp")] = 99.0
        b = ms.premium_signals(panel)
        self.assertTrue(b.retreat.iat[4])
        self.assertFalse(b.takeover.any())
        panel.iloc[4, panel.columns.get_loc("spot")] = 101.0
        c = ms.premium_signals(panel)
        self.assertTrue(c.momentum.iat[4])
        self.assertFalse(c.takeover.any())

    def test_no_oi_increase_or_widening(self):
        panel = jump()
        self.assertFalse(ms.premium_signals(panel.assign(oi=10.0)).jump.any())
        self.assertFalse(ms.premium_signals(panel.assign(spot=panel.perp)).jump.any())

    def test_missing_cut_resets(self):
        panel = jump()
        self.assertFalse(
            ms.premium_signals(panel.drop(panel.index[4])).compression.any()
        )
        panel.loc[panel.index[4], "oi"] = np.nan
        self.assertFalse(ms.premium_signals(panel).compression.any())

    def test_hour_boundary_and_cooldown(self):
        panel = jump()
        panel.loc[: panel.index[14], "spot"] = 100.0
        self.assertTrue(ms.premium_signals(panel).takeover.iat[15])
        panel.loc[panel.index[15], "spot"] = 100.0
        self.assertFalse(ms.premium_signals(panel).takeover.any())
        panel = jump()
        panel.iloc[10:18] = jump().iloc[:8].to_numpy()
        self.assertEqual(ms.premium_signals(panel).jump.sum(), 1)


class Replay(unittest.TestCase):
    def setUp(self):
        t = times(7)
        self.signals = pd.DataFrame(
            {"base": [True, True, True], "strict": [False, True, True]},
            index=t[[0, 1, 5]],
        )
        self.q = book(3)
        self.q.index = t[[0, 4, 5]] + pd.Timedelta(seconds=1)
        self.q.loc[self.q.index[1], ["bid", "ask", "sell", "buy"]] = [
            111.0,
            112.0,
            110.0,
            113.0,
        ]
        self.opts = {"hours": 4, "size": 1.0, "currency": "USDC", "fee_bp": 10}

    def test_full_size_paid_once_per_leg_and_unresolved(self):
        r = ms.replay(self.signals, self.q, **self.opts)
        self.assertEqual(r["overlaps"], 1)
        x = r["arms"]["base"]
        expected = (110 * 0.999 / (101.1 * 1.001) - 1) * 10000
        self.assertAlmostEqual(x["mean_per_fill_bp"], expected)
        self.assertAlmostEqual(x["lower_per_opportunity_bp"], (expected - 10000) / 2)
        self.assertEqual(x["unresolved_exit"], 1)
        self.assertEqual(r["arms"]["strict"]["skipped_winners"], 1)
        self.assertAlmostEqual(
            x["mean_exit_cost_bp"], (1 - 110 * 0.999 / 111.5) * 10000
        )
        json.dumps(r, allow_nan=False)

    def test_no_forward_fill_or_old_quote(self):
        self.q.iloc[0, self.q.columns.get_loc("age_s")] = 1.0
        r = ms.replay(self.signals, self.q, **self.opts)
        self.assertEqual(r["arms"]["base"]["missed_entry"], 1)
        q = self.q.shift(freq="-1s")
        self.assertEqual(
            ms.replay(self.signals, q, **self.opts)["arms"]["base"]["missed_entry"], 2
        )

    def test_invalid_inputs(self):
        for q in (
            self.q.assign(size=3),
            self.q.assign(currency="USD"),
            self.q.tz_localize(None),
            self.q.iloc[::-1],
        ):
            with self.assertRaises(ValueError):
                ms.replay(self.signals, q, **self.opts)
        with self.assertRaises(ValueError):
            ms.replay(self.signals, self.q, **(self.opts | {"fee_bp": np.nan}))


class ReceiptPanel(unittest.TestCase):
    def test_clocks_staleness_size_and_mark(self):
        start = np.arange(7, dtype=np.int64) * 300_000_000
        received = start + 299_000_000
        data = pd.DataFrame(
            {
                "open_us": start,
                "ticker_receipt_us": received,
                "ticker_event_us": received - 1,
                "book_max_event_us": received - 1,
                "book_received_us": received,
                "book_quality": "ok",
                "bid": 100.0,
                "ask": 102.0,
                "bid_qty": 1.0,
                "ask_qty": 1.0,
                "mark_price": 105.0,
                "oi_contracts": 17.0,
            }
        )
        data.loc[1, "ticker_receipt_us"] += 1_000_001
        data.loc[2, "book_max_event_us"] -= 10_000_000
        data.loc[3, "book_quality"] = "snapshot_reset"
        data.loc[4, "ask_qty"] = 0.9
        data.loc[5, "bid_qty"] = 0.9
        data.loc[6, "ticker_event_us"] += 1_000_002
        panel, q = signal_receipts.prepare(data)
        self.assertEqual(panel.index[0], pd.Timestamp("1970-01-01 00:05:00+00:00"))
        self.assertEqual(panel.iloc[0].to_list(), [101.0, 105.0, 17.0])
        self.assertTrue(panel.perp.iloc[[1, 6]].isna().all())
        self.assertTrue(panel.spot.iloc[[2, 3]].isna().all())
        self.assertTrue(pd.isna(q.buy.iloc[4]))
        self.assertTrue(pd.isna(q.sell.iloc[5]))
        self.assertEqual(q.sell.iloc[4], 100.0)
        self.assertEqual(q.buy.iloc[5], 102.0)

    def test_receipt_input_hash_before_loading(self):
        with self.assertRaisesRegex(ValueError, "changed SOLUSDT"):
            signal_receipts.run(__file__)
