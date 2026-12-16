"""Causal BTC gates, self-financing controls and synchronized placebos."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import timing_replication as study
from research.opportunities.replay import Costs, replay


def fixture(n=500):
    rng = np.random.default_rng(289)
    c = 100 * np.exp(rng.normal(0.001, 0.03, n).cumsum())
    op = c * np.exp(rng.normal(0, 0.012, n))
    return pd.DataFrame(
        {
            "open": op,
            "high": np.maximum(op, c),
            "low": np.minimum(op, c),
            "close": c,
            "volume": 100,
        },
        index=pd.date_range("2017-08-17", periods=n, tz="UTC"),
    )


class TimingReplication(unittest.TestCase):
    def test_inventory_and_listing_gaps(self):
        table = json.loads(study.SOURCE.read_text())
        self.assertEqual(list(table), list(study.inventory()))
        self.assertEqual(sum(v is not None for v in table.values()), 109)
        table[next(iter(table))] = None
        with self.assertRaisesRegex(ValueError, "listing"):
            study.history(table, "BTC")
        with (
            patch.object(study, "acquire", side_effect=TimeoutError),
            self.assertRaises(TimeoutError),
        ):
            study._fetch("x")

    def test_exclude_unavailable_btc_and_delayed_warmup(self):
        bars = fixture()
        with self.assertRaisesRegex(ValueError, "BTC benchmark"):
            study.decisions(bars, bars.close.drop(bars.index[35]))
        with self.assertRaisesRegex(ValueError, "incomplete warmup"):
            study.study({"BTC": bars}, "2018-04-01", "2018-08-31")
        signals = study.decisions(bars, bars.close)
        self.assertTrue(signals.gate.iloc[:199].isna().all())
        self.assertTrue(signals.trailing.iloc[:378].isna().all())
        self.assertTrue(signals.trailing.iloc[378:].notna().all())

    def test_completed_closes_only(self):
        bars = fixture()
        btc = bars.close.copy()
        btc.iloc[430:] *= 200
        changed = bars.copy()
        changed.iloc[430:] *= 0.01
        allowed = study.decisions(bars.iloc[:430], bars.close.iloc[:430])
        pd.testing.assert_frame_equal(study.decisions(changed, btc).iloc[:430], allowed)
        expected = (bars.close > bars.close.rolling(200).mean()).iloc[199:430]
        np.testing.assert_array_equal(allowed.gate.iloc[199:], expected)

    def test_formula_matches_replay_with_gap_cost_and_terminal_sale(self):
        bars = fixture(101)
        w = np.random.default_rng(22).choice([0.0, 0.1, 0.7, 1.0], size=(10, 100))
        w[:, -1] = 1
        for rate in study.RATES:
            factors, turnover = study.paths(bars.iloc[1:], w, rate)
            self.assertTrue((turnover > 0).all())
            for target, gross in zip(w, factors, strict=True):
                signal = pd.Series(np.r_[target, 0], index=bars.index)
                expected = replay(bars, signal, costs=Costs(rate - 2, 2))
                np.testing.assert_allclose(
                    gross.cumprod(), expected.equity.iloc[1:], rtol=1e-11
                )
        with self.assertRaises(ValueError):
            study.paths(bars.iloc[1:], w * 2, 12)
        with self.assertRaises(ValueError):
            study.paths(bars.iloc[1:], w, -1)

    def test_one_round_trip_break_even(self):
        bars = fixture(2)
        bars.loc[:, ["open", "high", "close", "low"]] = 100.0
        self.assertIsNone(study.break_even(bars, np.ones(2)))
        bars.loc[bars.index[1], ["high", "close"]] = 110.0
        self.assertAlmostEqual(
            study.break_even(bars, np.ones(2)), 10000 * 10 / 210, places=4
        )
        factors, turnover = study.paths(bars, np.ones(2), 27)
        self.assertAlmostEqual(factors.prod(), 1.1 * 0.9973 / 1.0027)
        self.assertAlmostEqual(turnover[0], (1 + 1 / 1.0027) * 365 / 2)

    def test_risk_match_is_capped_and_unlevered(self):
        bars = fixture()
        w = np.arange(len(bars)) % 2
        report = study.matched(
            bars, np.vstack([w, w * 0.74, np.ones(len(w)) * 0.25]), 12
        )
        self.assertTrue(all(0 <= x <= 1 for x in report["scales"]))
        self.assertLessEqual(max(report["annual_turnover"]), 12)
        self.assertAlmostEqual(max(report["annual_turnover"]), 12, places=5)
        self.assertLess(np.ptp(report["annual_vol_pct"]), 1e-5)
        self.assertAlmostEqual(report["net_pct"][0], report["net_pct"][1], places=5)
        self.assertIsNone(study.matched(bars, np.vstack([w, w * 0]), 12))

    def test_all_cyclic_offsets_and_equal_exposure(self):
        bars = fixture(71)
        gate = (np.arange(71) % 5 == 0).astype(float)
        w = np.linspace(0, 1, len(gate))
        diffs = study.rotations(bars, w, gate, 12)
        self.assertEqual(len(diffs), len(gate))
        for i in [0, 1, 64, 70]:
            x = w * np.roll(gate, i)
            ref = w * (x.sum() / w.sum())
            self.assertAlmostEqual(x.sum(), ref.sum())
            gross, _ = study.paths(bars, [x, ref], 12)
            self.assertAlmostEqual(diffs[i], 1e4 * np.log(gross[0] / gross[1]).mean())
        ties = study.rank(study.rotations(bars, w, np.ones_like(gate), 12))
        self.assertEqual(ties["rotations"], ties["shifts_matching_or_beating"])
