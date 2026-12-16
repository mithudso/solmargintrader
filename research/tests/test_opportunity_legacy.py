"""Regression checks for the registry walk-forward study."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from backtester.core.strategies import REGISTRY
from research.opportunities.legacy import SOURCE, _fit, _replay, evaluate


class LegacyTest(unittest.TestCase):
    def test_both_folds_and_archived_cash_replay(self) -> None:
        root = SOURCE.parents[2] / "results"
        replay = pd.read_csv(root / "opportunity_legacy.csv")
        for tag, cut, bars in (("40-70%", 443, 333), ("last-30%", 776, 333)):
            part = replay.loc[replay.window.eq(tag)]
            self.assertEqual(set(part.strategy), set(REGISTRY))
            self.assertTrue(part.strategy.is_unique)
            self.assertTrue(part.train_bars.eq(cut).all())
            self.assertTrue(part.bars.eq(bars).all())
            np.testing.assert_allclose(
                part.filtered_net_pct - part.base_net_pct, part.delta_pp, atol=1.1e-8
            )
        original = pd.read_csv(root / "cash_comparison.csv")
        baseline = original.loc[
            original.asset.eq("SOL")
            & original.case.eq("spot")
            & original.window.eq("last-30%")
        ].set_index("strategy")
        late = replay.loc[replay.window.eq("last-30%")].set_index("strategy")
        for label in ("net_pct", "drawdown_pct"):
            np.testing.assert_array_equal(
                late["base_" + label], baseline.loc[late.index, label]
            )

    def test_future_rewrite_cannot_affect_training_or_prior_fold(self) -> None:
        bars = pd.read_csv(SOURCE)
        names = ("buy_and_hold", "rsi")
        historical = evaluate(bars, names)
        bars.loc[776:, ["open", "high", "low", "close"]] *= np.linspace(0.8, 2.0, 333)[
            :, None
        ]
        changed = evaluate(bars, names)
        pd.testing.assert_frame_equal(historical.iloc[:2], changed.iloc[:2])
        pd.testing.assert_series_equal(historical.suppressed, changed.suppressed)
        self.assertFalse(historical.base_net_pct.equals(changed.base_net_pct))

    def test_ablation_uses_decision_time_and_charges_round_trip(self) -> None:
        bars = pd.read_csv(SOURCE).iloc[:90]
        states = np.full(len(bars), "ok", dtype=object)
        states[:23] = "cut"
        states[23:30] = "few"
        replay = _replay("buy_and_hold", bars, states, ("cut",))
        self.assertEqual(replay.trades[0].bar_index, 24)
        self.assertEqual(replay.trades[0].price, bars.open.iloc[24])
        self.assertTrue(all(t.fee > 0 and t.slippage > 0 for t in replay.trades))
        self.assertEqual(replay.trades[-1].reason, "final")
        blocked, trials = _fit("buy_and_hold", bars, states)
        self.assertEqual(trials, 2)
        self.assertNotIn("few", blocked)
        with self.assertRaises(ValueError):
            _replay("buy_and_hold", bars, states[1:])
