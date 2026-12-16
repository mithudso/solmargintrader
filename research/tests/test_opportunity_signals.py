"""Synthetic fixtures test arithmetic and causality, never trading performance."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from research.opportunities.lag_trial import _matches, evaluate
from research.opportunities.signals import (
    HEDGED,
    STRATEGIES,
    TIMEFRAMES,
    composites,
    exposure,
    failed_breakout_sides,
    hedged_positions,
    hedged_returns,
    lead_lag,
    lead_lag_network,
    participation,
    regimes,
    residual_reversion,
    rotation_weights,
    signal_decay,
    signals,
)


def sample(freq: str = "1h", rows: int = 220, seed: int = 51) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    index = pd.date_range("2020-01-01", freq=freq, periods=rows, tz="UTC")
    c = 100 * np.exp(np.cumsum(rng.normal(0.002, 0.018, rows)))
    v = rng.uniform(2, 20, rows)
    o = np.roll(c, 1)
    o[0] = c[0]
    return pd.DataFrame(
        {
            "open": o,
            "high": np.maximum(c, o) * 1.001,
            "low": np.minimum(c, o) * 0.999,
            "close": c,
            "volume": v,
            "buy_volume": v * rng.random(rows),
            "bid_refill": rng.random(rows),
            "btc_close": 500
            * np.exp(np.cumsum(np.random.default_rng(10).normal(0.001, 0.015, rows))),
            "peer_close": c + rng.random(rows),
            "venue_close": c + rng.random(rows),
            "spot_close": c,
            "spot_open": o,
            "perp_close": c + rng.random(rows),
            "perp_open": o + 0.5,
            "liquidation_usd": rng.random(rows) * 1e5,
            "open_interest": rng.uniform(1e6, 1e7, rows),
            "funding_rate": rng.uniform(-0.005, 0.005, rows),
            "realized_funding": 0.001,
            "ask_depth": rng.uniform(5e4, 1e6, rows),
            "spread_bps": rng.uniform(1, 4, rows),
            "implied_vol": 0.1,
            "stablecoin_flow": rng.normal(0, 1e6, rows),
            "roundtrip_cost": 0.001,
            "borrow_cost": 0.0001,
            "expected_edge": 0.005,
            "straddle_delta_open": 0.25,
            "straddle_ask_open": 4,
            "straddle_bid_close": 5,
            "breadth": rng.random(rows),
            "strength_rank": rng.integers(1, 8, rows),
            "sector_rank": rng.integers(1, 5, rows),
            "eligible": 1,
            "sector": "a",
            "event_score": rng.uniform(-1, 1, rows),
            "unlock_fraction": rng.random(rows) * 0.02,
        },
        index=index,
    )


class SignalTests(unittest.TestCase):
    def test_closed_prefix_across_all_supported_horizons(self) -> None:
        # Include a partial current UTC day to catch daily look-ahead.
        observed = set()
        for cadence, rows in (("5min", 440), ("1h", 1565), ("4h", 556), ("1D", 300)):
            data = sample(cadence, rows)
            out = signals(data)
            self.assertEqual(tuple(out), STRATEGIES)
            self.assertEqual(len(set(STRATEGIES)), 25)
            self.assertEqual(out.shape, (rows, 25))
            self.assertTrue((out.isna() | out.isin([0.0, 1.0])).all().all())
            for name, (low, high) in TIMEFRAMES.items():
                if not pd.Timedelta(low) <= pd.Timedelta(cadence) <= pd.Timedelta(high):
                    self.assertTrue(out[name].isna().all(), name)
            observed.update(out.dropna(axis=1, how="all").columns)
            pd.testing.assert_frame_equal(signals(data.iloc[:-1]), out.iloc[:-1])
            pd.testing.assert_frame_equal(signals(data.iloc[:-13]), out.iloc[:-13])
        self.assertEqual(observed, set(STRATEGIES))

    def test_independent_features_are_prefix_invariant(self) -> None:
        frame = sample("1D")
        for f in (
            regimes,
            lead_lag,
            residual_reversion,
            composites,
            exposure,
            hedged_returns,
        ):
            with self.subTest(f=f):
                full = f(frame)
                short = f(frame.iloc[:151])
                if isinstance(full, pd.Series):
                    pd.testing.assert_series_equal(short, full.iloc[:151])
                else:
                    pd.testing.assert_frame_equal(short, full.iloc[:151])
        scores = composites(frame)
        self.assertTrue(scores.notna().any().all())
        self.assertTrue(scores["opportunity_to_cost"].eq(5).all())
        bounded = scores.drop(columns=["opportunity_to_cost"]).dropna()
        self.assertTrue(((bounded >= 0) & (bounded <= 1)).all().all())

    def test_unavailable_inputs_never_make_trades_or_cash_readings(self) -> None:
        base = ["open", "high", "low", "close", "volume"]
        for freq in ("5min", "1h", "4h", "1D"):
            data = sample(freq)
            out = signals(data[base])
            for rank in (2, 3, 4, 5, 6, 9, 11, 12, 13, 14, 16, 18, 20, 21, 22, 23, 24):
                self.assertTrue(out[STRATEGIES[rank - 1]].isna().all(), rank)
            self.assertTrue(hedged_returns(data[base]).isna().all().all())
        data.loc[
            data.index[-1], ["strength_rank", "event_score", "unlock_fraction"]
        ] = [0, 9, -1]
        out = signals(data)
        for rank in (5, 20, 21):
            self.assertTrue(np.isnan(out.iloc[-1, rank - 1]))

    def test_reject_bad_bars_and_gaps(self) -> None:
        data = sample()
        for invalid in (
            data.iloc[::-1],
            data.drop(data.index[10]),
            data.tz_localize(None),
            data.assign(volume=-1),
            data.assign(high=0),
            data.assign(open=np.nan),
        ):
            with self.assertRaises(ValueError):
                signals(invalid)
        self.assertTrue(signals(data.iloc[:1]).isna().all().all())

    def test_next_open_cost_and_hedge_signs(self) -> None:
        df = sample("1D")
        i, j = df.index[-2:]
        df.loc[i, ["funding_rate", "spot_close", "perp_close"]] = [0.01, 100, 101]
        df.loc[
            j, ["funding_rate", "spot_open", "perp_open", "spot_close", "perp_close"]
        ] = [-0.01, 101, 103, 104, 104]
        self.assertTrue(hedged_positions(df).loc[j].eq(1).all())
        out = hedged_returns(df)
        self.assertAlmostEqual(out.at[j, HEDGED[0]], (3 - 1 + 0.103) / 204 - 0.0011)
        self.assertAlmostEqual(
            out.at[j, HEDGED[1]], (5 - 4 - 0.25 * 3) / (4 + 0.25 * 101) - 0.0011
        )
        df.loc[j, ["realized_funding", "straddle_bid_close"]] = np.nan
        self.assertTrue(hedged_returns(df).loc[j].isna().all())

    def test_expiry_uses_entry_cost_and_realization_time(self) -> None:
        frame = sample("5min")
        entries = pd.Series(0.0, index=frame.index)
        entries.iloc[3] = 1.0
        frame.loc[frame.index[3], "roundtrip_cost"] = 0.002
        realized = signal_decay(frame, entries)
        self.assertNotIn("1min", realized)
        self.assertEqual(list(np.where(realized["15min"].notna())[0]), [6])
        self.assertAlmostEqual(
            realized["15min"].iloc[6],
            frame.close.iloc[6] / frame.open.iloc[4] - 1 - 0.002,
        )

    def test_participation_rotation_and_stale_members(self) -> None:
        panel = {
            symbol: sample("1D", rows=160, seed=i) for i, symbol in enumerate("ABCDE")
        }
        for k, df in panel.items():
            df["sector"] = "majors" if k < "C" else "other"
        panel["E"].loc[panel["E"].index[-20:], "eligible"] = 0
        panel["E"].loc[panel["E"].index[-20:], "close"] = np.nan
        breadth = participation(panel)
        self.assertTrue((breadth > 0.5).any())
        for top, inverse, sector in (
            (1, False, False),
            (3, True, False),
            (5, False, False),
            (1, True, True),
        ):
            weights = rotation_weights(panel, top, inverse, sector)
            pd.testing.assert_frame_equal(
                rotation_weights(
                    {k: f.iloc[:-10] for k, f in panel.items()}, top, inverse, sector
                ),
                weights.iloc[:-10],
            )
            self.assertTrue(weights.iloc[:49].isna().all().all())
            self.assertTrue(weights["E"].iloc[-20:].eq(0).all())
            self.assertTrue(weights.loc[breadth <= 0.5].eq(0).all().all())
            np.testing.assert_allclose(weights.loc[breadth > 0.5].sum(axis=1), 1.0)
            if not sector:
                self.assertTrue((weights.gt(0).sum(axis=1) <= top).all())
        with self.assertRaises(ValueError):
            rotation_weights({"a": sample("1D").drop(columns=["eligible"])})

    def test_each_strategy_can_enter_and_abstain(self) -> None:
        # Rare events get purpose-built observations below. Other signals
        # should have both states across these deterministic noisy paths.
        rare = {STRATEGIES[i - 1] for i in (2, 3, 7)}
        trials = pd.concat(
            [signals(sample(freq, 3000)) for freq in ("5min", "1h", "4h", "1D")]
        )
        for name in set(STRATEGIES) - rare:
            self.assertTrue(trials[name].eq(1).any(), name)
        frame = sample("1h")
        prices = ["open", "high", "low", "close", "volume"]
        frame.loc[frame.index[-24:], prices] = [100, 100.2, 99.8, 100, 5]
        frame.loc[frame.index[-1], prices] = [100, 105, 99.9, 104, 16]
        frame.loc[frame.index[-1], "btc_close"] = frame.btc_close.iloc[-21] * 1.10
        self.assertEqual(signals(frame).iloc[-1, 1], 1)
        frame.loc[frame.index[-1], "volume"] = 5
        self.assertEqual(signals(frame).iloc[-1, 1], 0)

        frame.loc[frame.index[-32:], prices] = [100, 102, 99, 100, 5]
        frame.loc[frame.index[-2], prices] = [100, 102, 98, 100, 16]
        frame.loc[frame.index[-1], prices] = [100, 101, 99.2, 101, 5]
        self.assertEqual(signals(frame).iloc[-1, 6], 1)
        frame.loc[frame.index[-1], "low"] = 98
        self.assertEqual(signals(frame).iloc[-1, 6], 0)

        frame.loc[frame.index[-6:], "buy_volume"] = 1
        frame.loc[frame.index[-3:], prices] = [
            [100, 101, 80, 81, 80],
            [81, 81, 79, 80, 80],
            [80, 103, 80, 102, 80],
        ]
        frame.loc[frame.index[-1], "buy_volume"] = 75
        frame.loc[frame.index[-4:], "open_interest"] = [1e6, 7e5, 7e5, 7e5]
        frame.loc[frame.index[-3], "liquidation_usd"] = 5e5
        self.assertEqual(signals(frame).iloc[-1, 2], 1)
        frame.loc[frame.index[-2], "buy_volume"] = 75
        self.assertEqual(signals(frame).iloc[-1, 2], 0)

    def test_market_relationships_and_short_counterpart(self) -> None:
        f = sample()
        panel = {"XYZ": f, "ABC": sample(seed=19), "DEF": sample(seed=99)}
        network = lead_lag_network(panel)
        self.assertEqual(network.shape, (len(f), 6))
        pd.testing.assert_series_equal(
            network["ABC", "XYZ"],
            lead_lag(f.assign(btc_close=panel["ABC"].close)),
            check_names=False,
        )
        with self.assertRaises(ValueError):
            lead_lag_network({"XYZ": f, "BTC": sample(rows=150)})
        prices = ["open", "high", "low", "close", "volume"]
        f.loc[f.index[-32:], prices] = [100, 102, 99, 100, 5]
        f.loc[f.index[-2], prices] = [100, 105, 99, 101, 16]
        f.loc[f.index[-1], prices] = [101, 101.9, 99, 100, 5]
        sides = failed_breakout_sides(f)
        self.assertEqual(sides.iloc[-1].tolist(), [0, 1])
        pd.testing.assert_series_equal(
            sides.long, signals(f).iloc[:, 6], check_names=False
        )

    def test_match_requires_matured_prior_comparison(self) -> None:
        events = pd.DataFrame(
            {
                "signal": [0, 1, 1, 1, 0, 1, 1, 1],
                "eligible": [1] * 8,
                "shock": [2.2, 2.1, 2.3, 2.2, 2.3, 2.8, 2.4, 2.1],
            }
        )
        valid = pd.Series([True] * 8)
        matched = _matches(events, valid)
        self.assertTrue(matched.iloc[:3].isna().all())
        self.assertEqual(matched.iloc[3], 0)
        self.assertTrue(pd.isna(matched.iloc[5]))
        self.assertEqual(matched.iloc[6], 0)
        self.assertEqual(matched.iloc[7], 4)
        valid.iloc[4] = False
        self.assertEqual(_matches(events, valid).iloc[7], 0)

    def test_lag_study_reproducibility_and_costs(self) -> None:
        from pathlib import Path

        path = Path(__file__).resolve().parents[1] / "results/opportunity_lag.csv"
        actual = evaluate()
        pd.testing.assert_frame_equal(actual, pd.read_csv(path), atol=1e-8, rtol=0)
        self.assertEqual(len(actual), 12)
        self.assertTrue((actual.ready < actual.bars).all())
        self.assertTrue(
            (actual.matched <= actual.signals - actual.missing_outcome).all()
        )
        np.testing.assert_allclose(
            actual.paired_delta_bp, actual.matched_net_bp - actual.control_net_bp
        )
        np.testing.assert_allclose(
            1 + actual.all_net_bp / 10000,
            (1 + actual.all_gross_bp / 10000) * 0.9998 * 0.9975 / (1.0002 * 1.0025),
        )

    def test_ou_residual_is_invariant_to_reference_quote_units(self) -> None:
        frame = sample("1D", 3000)
        plain = residual_reversion(frame)
        scaled = residual_reversion(frame.assign(btc_close=frame.btc_close * 1e-5))
        self.assertTrue(plain.eq(1.0).any())
        pd.testing.assert_series_equal(plain, scaled)
