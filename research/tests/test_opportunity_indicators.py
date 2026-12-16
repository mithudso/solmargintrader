"""Offline causal and numerical checks with known synthetic point-in-time inputs."""

from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from research.opportunities import indicator_trial
from research.opportunities.indicators import OPTIONAL_FIELDS, indicators


def _example(n: int = 140) -> pd.DataFrame:
    random = np.random.default_rng(82)
    close = 100 * np.exp(random.normal(0, 0.01, n).cumsum())
    volume = random.uniform(1, 20, n)
    return pd.DataFrame(
        {
            "open": close * 0.998,
            "close": close,
            "high": close * 1.01,
            "low": close * 0.99,
            "volume": volume,
            "quote_volume_usd": close * volume,
            "btc_close": 50_000 * np.exp(random.normal(0, 0.015, n).cumsum()),
            "buy_volume": volume * random.uniform(0, 1, n),
            "bid": close - 1,
            "ask": close + 1,
            "bid_size": 3,
            "ask_size": 1,
            "trade_count": 60,
            "bid_refill": 30,
            "ask_refill": 12,
            "funding_rate": np.arange(n) ** 2 * 1e-7,
            "other_funding_rate": -0.0001,
            "open_interest": 5_000,
            "liquidation_usd": 100,
            "market_cap": 100_000,
            "anchor": (np.arange(n) % 20 == 3).astype(float),
            "near_future": close,
            "far_future": 1.02 * close,
            "implied_vol": 0.5,
            "far_iv": 0.55,
            "put_iv": 0.6,
            "call_iv": 0.48,
            "spot_close": close,
            "perp_close": close * 1.005,
            "spot_volume_usd": 1000,
            "perp_volume_usd": 2000,
            "spot_buy_usd": 700,
            "perp_buy_usd": 1050,
        },
        index=pd.date_range("2025-06-01", tz="UTC", freq="min", periods=n),
    )


class IndicatorTests(unittest.TestCase):
    def test_full_coverage_and_prefix_invariance(self):
        frame = _example()
        source = frame.copy()
        out = indicators(frame)
        pd.testing.assert_frame_equal(frame, source)
        self.assertTrue(out.index.equals(frame.index))
        self.assertTrue(out.columns.is_unique)
        self.assertEqual(len(out.columns), 83)
        self.assertEqual(out.columns[out.isna().all()].tolist(), [])
        self.assertFalse(np.isinf(out.to_numpy()).any())
        for n in (1, 2, 20, 64, 65, 90, len(frame) - 1):
            with self.subTest(n=n):
                pd.testing.assert_frame_equal(out.iloc[:n], indicators(frame.iloc[:n]))

    def test_missing_observations_remain_unknown(self):
        frame = _example()
        bare = indicators(frame.drop(columns=list(OPTIONAL_FIELDS)))
        self.assertTrue(
            bare[
                [
                    "microprice",
                    "vwap",
                    "cvd",
                    "open_interest_change",
                    "cointegration_residual",
                    "implied_realized_ratio",
                    "funding_dispersion",
                    "rolling_beta",
                    "trade_arrival_per_second",
                ]
            ]
            .isna()
            .all()
            .all()
        )
        self.assertTrue(np.isfinite(bare.typical_price_vwap.iloc[-1]))
        frame.loc[frame.index[10], ["open_interest", "buy_volume", "anchor"]] = np.nan
        frame.loc[frame.index[40], "bid"] = 10_000
        frame.loc[frame.index[45], "buy_volume"] = 1000
        frame.loc[frame.index[50], "quote_volume_usd"] = 0.0
        frame.loc[frame.index[70], "btc_close"] = np.nan
        result = indicators(frame)
        self.assertTrue(result.open_interest_change.iloc[10:12].isna().all())
        self.assertTrue(result.anchored_vwap.iloc[10:23].isna().all())
        self.assertAlmostEqual(result.anchored_vwap.iloc[23], frame.close.iloc[23])
        self.assertAlmostEqual(
            result.cvd.iloc[11], 2 * frame.buy_volume.iloc[11] - frame.volume.iloc[11]
        )
        self.assertTrue(np.isnan(result.microprice.iloc[40]))
        self.assertTrue(result.order_flow_imbalance.iloc[40:42].isna().all())
        self.assertTrue(np.isnan(result.aggressor_buy_ratio.iloc[45]))
        self.assertTrue(result.vwap.iloc[50:70].isna().all())
        self.assertTrue(result.rolling_beta.iloc[70:135].isna().all())
        self.assertTrue(np.isfinite(result.rolling_beta.iloc[135]))

    def test_microstructure_and_derivatives(self):
        f = _example()
        out = indicators(f)
        last = out.iloc[-1]
        self.assertAlmostEqual(last.microprice, f.close.iloc[-1] + 0.5)
        self.assertAlmostEqual(last.book_imbalance, 0.5)
        self.assertAlmostEqual(
            last.order_flow_imbalance, 4 * np.sign(f.close.diff().iloc[-1])
        )
        self.assertAlmostEqual(last.bid_replenishment_per_second, 0.5)
        self.assertAlmostEqual(last.trade_arrival_per_second, 1.0)
        self.assertAlmostEqual(last.cvd, (2 * f.buy_volume - f.volume).sum())
        self.assertAlmostEqual(
            last.vwap, np.average(f.close.iloc[-20:], weights=f.volume.iloc[-20:])
        )
        self.assertAlmostEqual(
            last.anchored_vwap,
            np.average(f.close.iloc[-17:], weights=f.volume.iloc[-17:]),
        )
        self.assertAlmostEqual(last.funding_acceleration, 2e-7)
        self.assertAlmostEqual(last.funding_percentile, 1)
        self.assertAlmostEqual(last.oi_to_market_cap, 0.05)
        self.assertAlmostEqual(last.perpetual_premium, 0.005)
        self.assertAlmostEqual(last.futures_term_spread, 0.02)
        self.assertAlmostEqual(last.put_call_skew, 0.12)
        self.assertAlmostEqual(last.liquidation_to_oi, 0.02)
        self.assertAlmostEqual(last.spot_perp_cvd_divergence, 300 * len(f))

    def test_price_and_risk_estimators(self):
        f = _example()
        out = indicators(f)
        last = out.iloc[-1]
        r = np.diff(np.log(f.close))
        btc = np.diff(np.log(f.btc_close))
        volatility = np.sqrt(np.mean(r[-20:] ** 2))
        self.assertAlmostEqual(last.realized_vol, volatility)
        self.assertAlmostEqual(
            last.implied_realized_ratio, 0.5 / (volatility * np.sqrt(365 * 1440))
        )
        self.assertAlmostEqual(
            last.parkinson_vol, np.log(1.01 / 0.99) / np.sqrt(4 * np.log(2))
        )
        self.assertAlmostEqual(
            last.maximum_adverse_excursion,
            f.low.iloc[-20:].min() / f.open.iloc[-20] - 1,
        )
        self.assertAlmostEqual(
            last.maximum_favorable_excursion,
            f.high.iloc[-20:].max() / f.open.iloc[-20] - 1,
        )
        self.assertAlmostEqual(last.rolling_beta, np.polyfit(btc[-64:], r[-64:], 1)[0])
        self.assertAlmostEqual(
            last.btc_lead_4_correlation, np.corrcoef(btc[-68:-4], r[-64:])[0, 1]
        )
        self.assertAlmostEqual(
            last.log_trend_slope,
            np.polyfit(np.arange(20), np.log(f.close.iloc[-20:]), 1)[0],
        )
        tail = np.sort(r[-64:])
        self.assertAlmostEqual(
            last.expected_shortfall_95, -(tail[:3].sum() + 0.2 * tail[3]) / 3.2
        )
        x, y = np.log(f.btc_close.iloc[-64:]), np.log(f.close.iloc[-64:])
        self.assertAlmostEqual(
            last.cointegration_residual,
            y.iloc[-1] - np.polyval(np.polyfit(x, y, 1), x.iloc[-1]),
        )

    def test_alternating_returns_and_degenerate_windows(self):
        f = _example().drop(columns=list(OPTIONAL_FIELDS))
        for key in ("open", "high", "low", "close"):
            f[key] = np.resize([100.0, 101.0], len(f))
        last = indicators(f).iloc[-1]
        self.assertAlmostEqual(last.shannon_entropy, 1)
        self.assertAlmostEqual(last.mutual_information, 1)
        self.assertAlmostEqual(last.conditional_mutual_information, 0)
        self.assertAlmostEqual(last.permutation_entropy, 1)
        self.assertAlmostEqual(last.sample_entropy, 0)
        f.loc[:, ["open", "high", "low", "close"]] = 100.0
        f["volume"] = 0.0
        out = indicators(f)
        self.assertFalse(np.isinf(out.to_numpy()).any())
        self.assertTrue(
            out[
                [
                    "volume_profile_price",
                    "price_zscore",
                    "log_price_ou_half_life",
                    "efficiency_ratio",
                    "variance_ratio",
                ]
            ]
            .isna()
            .all()
            .all()
        )
        self.assertEqual(out.realized_vol.iloc[-1], 0.0)
        self.assertEqual(out.shannon_entropy.iloc[-1], 0.0)

    def test_constant_returns_do_not_correlate_with_rounding_error(self):
        f = _example()
        for key in ("open", "high", "low", "close", "btc_close"):
            f[key] = np.exp(np.arange(len(f)) * 0.001)
        out = indicators(f)
        self.assertTrue(
            out[
                [
                    "autocorrelation",
                    "partial_autocorrelation_lag2",
                    "dynamic_correlation",
                    "btc_lead_1_correlation",
                    "rolling_beta",
                ]
            ]
            .isna()
            .all()
            .all()
        )
        self.assertAlmostEqual(out.trend_r2.iloc[-1], 1)
        self.assertAlmostEqual(out.efficiency_ratio.iloc[-1], 1)
        self.assertAlmostEqual(out.aroon_oscillator.iloc[-1], 100)

    def test_bad_inputs_are_rejected(self):
        f = _example()
        for bad in [
            f.iloc[:0],
            f.iloc[::-1],
            f.drop(index=f.index[24]),
            f.tz_localize(None),
            f.assign(high=f.low),
            f.assign(volume=-1),
            f.assign(close=np.nan),
            f.drop(columns="close"),
            f.set_axis(f.index + pd.Timedelta(milliseconds=1)),
        ]:
            with self.assertRaises(ValueError):
                indicators(bad)


class IndicatorTrialTests(unittest.TestCase):
    def test_rank_past_only_and_returns_start_at_next_open(self):
        values = pd.DataFrame({"level": np.arange(100, dtype=float), "flat": 42})
        ranks = indicator_trial.trailing_ranks(values)
        self.assertTrue(ranks.iloc[:16].isna().all().all())
        self.assertAlmostEqual(ranks.level.iloc[16], 16.5 / 17)
        self.assertAlmostEqual(ranks.level.iloc[-1], 63.5 / 64)
        self.assertTrue(ranks.flat.iloc[16:].eq(0.5).all())
        pd.testing.assert_frame_equal(
            ranks.iloc[:-1], indicator_trial.trailing_ranks(values.iloc[:-1])
        )
        opens = pd.Series(np.arange(10, 50, dtype=float))
        for h in indicator_trial.HORIZONS:
            moves = indicator_trial.forward_moves(opens, h)
            self.assertAlmostEqual(moves.iloc[0], 100 * h / 11)
            self.assertAlmostEqual(moves.iloc[6], 100 * h / 17)
            self.assertEqual(moves.isna().sum(), h + 1)

    def test_sparse_and_missing_observations_cannot_gain_bands(self):
        score = pd.Series(np.tile([0.0, 1.0], 150))
        moves = pd.Series(np.arange(len(score), dtype=float))
        sparse, effect = indicator_trial._contrast(score, moves, len(score))
        self.assertEqual(sparse["status"], "sparse")
        self.assertEqual(sparse["spread_pp"], 1.0)
        self.assertIsNone(effect)
        constant, _ = indicator_trial._contrast(score * 0, moves, len(score))
        self.assertEqual(constant["status"], "missing_tail")
        self.assertNotIn("spread_pp", constant)
        absent, _ = indicator_trial._contrast(score * np.nan, moves, 0)
        self.assertEqual(absent["status"], "unavailable")

    def test_joint_resampling_preserves_duplicate_series_and_scale(self):
        base = np.random.default_rng(42).normal(size=420)
        base -= base.mean()
        effects = pd.DataFrame({"base": base, "scaled": base * -2, "flat": 0.0})
        widths = indicator_trial._bands(effects)
        self.assertTrue(np.isnan(widths["flat"]))
        self.assertGreater(widths["base"], 0)
        self.assertAlmostEqual(2 * widths["base"], widths["scaled"])
        self.assertAlmostEqual(
            widths["base"], indicator_trial._bands(effects[["base"]])["base"]
        )

    def test_replay_of_every_recorded_contrast(self):
        results = indicator_trial.trial()
        fields = ["asset", "indicator", "days"]
        self.assertEqual(len(results), 83 * 4 * 3)
        self.assertFalse(results.duplicated(fields).any())
        self.assertTrue((results["matured"] >= results.observed).all())
        self.assertTrue((results.observed >= results.ranked).all())
        self.assertTrue((results.ranked >= results.upper_n + results.lower_n).all())
        self.assertTrue(
            (
                results.simultaneous_low_pp.notna() == results.status.eq("descriptive")
            ).all()
        )
        recorded = (
            Path(__file__).resolve().parents[1] / "results/opportunity_indicators.csv"
        )
        pd.testing.assert_frame_equal(
            results, pd.read_csv(recorded), check_exact=False, atol=1e-7, rtol=1e-7
        )
