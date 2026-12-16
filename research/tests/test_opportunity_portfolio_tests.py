"""Causal portfolio tests on synthetic, UTC, unlevered samples."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import portfolio_tests as pilot
from research.opportunities.breakout_study import timing
from research.opportunities.replay import replay


def bars(n: int, freq: str = "1h", start: str = "2026-01-31 08:00") -> pd.DataFrame:
    index = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    return pd.DataFrame(
        100.0,
        index=index,
        columns=["open", "high", "low", "close", "volume", "btc_close"],
    )


class PortfolioTest(unittest.TestCase):
    def test_regime_only_at_onset_and_next_open_fill(self):
        frame = bars(7)
        signal = pd.Series([1, 1, 0, 1, 1, 0, 1], index=frame.index)
        states = pd.Series(
            [
                "Uncertain",
                "Compression",
                None,
                "Compression",
                "Panic",
                None,
                "Compression",
            ],
            index=frame.index,
        )
        gated = pilot._compression(signal, states)
        self.assertEqual(gated.tolist(), [0, 0, 0, 1, 1, 0, 1])
        # Prices doubled between the signal close and the following open.
        # Entry at that open must not capture any of the gap.
        frame.loc[frame.index[4] :, ["open", "high", "low", "close"]] = 200.0
        path = replay(frame, gated)
        self.assertEqual(path.equity.iloc[3], 1.0)
        self.assertAlmostEqual(path.equity.iloc[-1], 0.9973 / 1.0027)
        self.assertEqual(
            pilot._by_entry_state(path, states)["Compression"]["round_trips"], 1
        )

    def test_trailing_size_never_sees_today_or_tomorrow(self):
        signal = pd.Series([0.0] * 40 + [1.0] * 20 + [0.5] * 5)
        controls = pilot._sol_controls(signal)
        actual = controls["trailing60"]
        self.assertEqual(actual.iloc[59], 1.0)
        self.assertAlmostEqual(actual.iloc[60], 0.5 * 12 / 20)
        self.assertAlmostEqual(actual.iloc[61], 0.5 * 12 / 20.5)
        signal.iloc[61:] = 0.0
        pd.testing.assert_series_equal(
            actual.iloc[:61], pilot._sol_controls(signal)["trailing60"].iloc[:61]
        )
        empty = pd.Series([0.0] * 60 + [1.0])
        self.assertEqual(pilot._sol_controls(empty)["trailing60"].iloc[-1], 1.0)

    def test_cap_equivalence_and_age_charges(self):
        frame = bars(20, "1D", "2026-01-01")
        signal = pd.Series([1.0] * 15 + [0.0] + [0.5] * 4, index=frame.index)
        frame.loc[frame.index[13], ["open", "high"]] = 120.0
        path = replay(frame, pilot._sol_controls(signal)["cap12"])
        pd.testing.assert_series_equal(
            path.equity, replay(frame, signal, policy="time").equity
        )
        ages = pilot._age_attribution(path)
        self.assertEqual(ages["12"]["sales"], 1)
        self.assertEqual(ages["3"]["sales"], 1)
        self.assertAlmostEqual(ages["12"]["net_log_bp"], np.log(1.2 * 0.9973) * 10000)
        self.assertAlmostEqual(
            sum(row["net_log_bp"] for row in ages.values()),
            np.log(path.equity.iloc[-1]) * 10000,
        )
        self.assertTrue(pilot._summary(path, 0)["terminal_liquidation"])

    def test_random_extensions_preserve_execution_month_and_no_new_entries(self):
        frame = bars(36)
        signal = pd.Series(([1.0, 0, 0, 0, 0, 0] * 6), index=frame.index)
        signal.iloc[20] = np.nan
        third = timing(frame, signal, 0, 2)
        months = signal.index.strftime("%Y-%m")

        def budget(target):
            extra = (target.gt(0) & signal.eq(0)).shift(fill_value=False)
            return extra.groupby(months).sum()

        draws = list(pilot._random_extensions(signal, third, 25))
        self.assertGreater(len({tuple(draw) for draw in draws}), 1)
        for draw in draws:
            pd.testing.assert_series_equal(budget(draw), budget(third))
            self.assertFalse((draw.gt(0) & signal.isna()).any())
            self.assertTrue(draw[signal.eq(1)].eq(1).all())
            self.assertFalse((draw.diff().gt(0) & signal.eq(0)).any())
        pd.testing.assert_series_equal(
            draws[0], next(pilot._random_extensions(signal, third, 1))
        )

    def test_calendar_blocks_drop_both_partial_weeks(self):
        frame = bars(240, start="2026-01-04 00:00")
        candidate = frame.assign(equity=np.exp(np.arange(240) * 0.0001))
        self.assertEqual(
            len(samples := pilot._blocks("ZEC", candidate, frame.assign(equity=1.0))), 1
        )
        self.assertAlmostEqual(samples[0], 365 * 24)

    def test_both_pilots_emit_strict_json_and_complete_blocks(self):
        frames = [
            ("coinbase", "ZEC", bars(336, start="2026-01-05")),
            ("coinbase", "ZEC", bars(168, start="2026-02-02")),
            ("perp_proxy", "SOL", bars(120, "1D", "2026-01-01")),
        ]
        samples = {}
        with (
            patch.object(pilot, "histories", return_value=frames),
            patch.object(pilot, "RANDOM_DRAWS", 3),
        ):
            result = pilot.run(samples)
        self.assertEqual(samples, {"regime": [0.0, 0.0], "exposure": [0.0, 0.0]})
        json.dumps(result, allow_nan=False)
        for key in ["ZEC", "SOL"]:
            costs = result[key][0]["costs_bp_per_side"]
            self.assertEqual(set(costs), {"27", "54", "81"})
            self.assertEqual(costs["27"]["cash"]["net_pct"], 0)
            self.assertLess(
                costs["81"]["passive"]["net_pct"], costs["27"]["passive"]["net_pct"]
            )

    def test_reject_gap_missing_reference_and_wrong_cadence(self):
        frame = bars(100)
        with self.assertRaisesRegex(ValueError, "regular UTC"):
            pilot.study("ZEC", frame.drop(frame.index[40]))
        with self.assertRaisesRegex(ValueError, "synchronized BTC"):
            pilot.study("ZEC", frame.assign(btc_close=np.nan))
        with self.assertRaisesRegex(ValueError, "daily SOL"):
            pilot.study("SOL", frame)
