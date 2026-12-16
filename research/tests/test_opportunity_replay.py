"""Offline accounting, chronology, selection and guard regression checks."""

import unittest

import numpy as np
import pandas as pd

from research.opportunities.__main__ import compare, histories, independent_weights
from research.opportunities.decisions import explain
from research.opportunities.indicator_trial import _load
from research.opportunities.indicators import indicators
from research.opportunities.replay import (
    EXITS,
    Costs,
    estimate,
    exit_inputs,
    portfolio,
    replay,
)
from research.opportunities.signals import STRATEGIES, regimes
from research.opportunities.validation import metrics, selection


class PaperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = _load("SOL").iloc[:365]
        cls.long = pd.Series(1.0, cls.f.index)

    def test_trip(self):
        f = self.f.iloc[:4]
        for delay in (1, 2):
            p = replay(f, self.long.iloc[:4], delay=delay)
            self.assertEqual(p.weight.iloc[:delay].sum(), 0)
            self.assertAlmostEqual(
                p.equity.iloc[-1],
                f.close.iloc[-1] / f.open.iloc[delay] * 0.9973 / 1.0027,
            )
            self.assertEqual(metrics(p)["episodes"], 1)
            self.assertAlmostEqual(p.weight.iloc[-1], 0)

    def test_prior_state_attribution(self):
        ix = self.f.index[:5]
        path = pd.DataFrame(
            {"equity": [1, 1.1, 1.05, 1.15, 1.2], "weight": 1.0}, index=ix
        )
        states = pd.Series(["Weak uptrend", "Panic", "Sideways", None, "Panic"], ix)
        stats = metrics(path, states)
        for regime, change in zip(
            ("bull", "bear", "sideways", "other"), (10, -5, 10, 5), strict=True
        ):
            self.assertAlmostEqual(stats[f"{regime}_pp"], change)
        self.assertEqual(stats["other_bars"], 2)
        with self.assertRaises(ValueError):
            metrics(path, states.iloc[1:])

    def test_fractional_costs(self):
        f = self.f.iloc[:4].copy()
        f.loc[:, ["open", "high", "low", "close"]] = 10.0
        w = pd.Series([0.5, 0.5, 0, np.nan], f.index)
        p = replay(f, w)
        self.assertAlmostEqual(p.weight.iloc[1], 0.5)
        self.assertAlmostEqual(p.turnover.iloc[2], 0.0)
        self.assertAlmostEqual(
            p.equity.iloc[-1], (1 - 0.5 * 0.0027) / (1 + 0.5 * 0.0027)
        )

    def test_invalid(self):
        for f in (
            self.f.drop(self.f.index[4]),
            self.f.assign(volume=0),
            self.f.assign(high=1),
        ):
            with self.assertRaises(ValueError):
                replay(f, self.long.reindex(f.index))
        for v in [np.inf, -1.0, 1.01]:
            with self.assertRaises(ValueError):
                replay(self.f, self.long * v)
        with self.assertRaises(ValueError):
            replay(self.f, self.long, costs=Costs(np.nan))
        with self.assertRaises(ValueError):
            replay(self.f, self.long, delay=0)

    def test_no_zero_volume_executions(self):
        samples = [
            f
            for src, a, f in histories()
            if src == "coinbase" and a == "HYPE" and len(f) > 300
        ]
        self.assertEqual(len(samples), 2)
        self.assertEqual(sum(len(f) for f in samples), 7056)
        for f in samples:
            self.assertTrue(f.volume.gt(0).all())

    def test_exit_prefix(self):
        f = self.f
        x = exit_inputs(f, indicators(f), regimes(f))
        t = pd.Series((np.arange(len(f)) % 22 < 18).astype(float), f.index)
        for policy in EXITS:
            with self.subTest(policy=policy):
                p = replay(f, t, policy=policy, inputs=x, settle=False)
                q = replay(
                    f.iloc[:180],
                    t.iloc[:180],
                    inputs=x.iloc[:180],
                    policy=policy,
                    settle=False,
                )
                pd.testing.assert_frame_equal(p.iloc[:180], q)
                self.assertTrue(p.weight.between(0, 1 + 1e-12).all())

    def test_time_lock_and_gap(self):
        p = replay(self.f, self.long, policy="time")
        self.assertEqual(metrics(p)["episodes"], 1)
        self.assertEqual(p.weight.gt(0).sum(), 12)
        missing = self.long.copy()
        missing.iloc[5] = np.nan
        self.assertEqual(replay(self.f, missing).weight.iloc[6], 0.0)

    def test_matured(self):
        result = estimate(self.f, self.long, minimum=1)
        self.assertTrue(result.iloc[:2].isna().all())
        self.assertAlmostEqual(
            result.iloc[2], self.f.open.iloc[2] / self.f.open.iloc[1] - 1
        )
        self.assertEqual(
            replay(self.f, self.long, min_ratio=2).decision.iloc[:21].sum(), 0.0
        )

    def test_portfolio(self):
        weights = pd.DataFrame({"one": self.long, "two": self.long * 0})
        panel = {"one": self.f, "two": self.f}
        p = portfolio(panel, weights)
        np.testing.assert_allclose(p.equity, replay(self.f, self.long).equity)
        self.assertGreaterEqual(
            portfolio(panel, weights, guarded=True).equity.min(), 0.01
        )
        panel["one"] = self.f.assign(ask_depth=0.0)
        self.assertTrue(portfolio(panel, weights, guarded=True).equity.eq(1).all())
        with self.assertRaises(ValueError):
            portfolio(panel, weights + 1.0)

    def test_purge_insufficient(self):
        paths = {
            "a": replay(self.f.iloc[:80], self.long.iloc[:80]),
            "b": replay(self.f.iloc[:80], self.long.iloc[:80] * 0.5),
        }
        out = selection(paths, purge=20)
        self.assertEqual(out["purged_pairs"], 0)
        self.assertIsNone(out["purged_positive"])
        self.assertEqual(selection(paths, purge=1)["purged_pairs"], 15)

    def test_explain(self):
        full = explain(self.f, STRATEGIES[14])
        early = explain(self.f.iloc[:265], STRATEGIES[14])
        pd.testing.assert_frame_equal(early, full.iloc[:265])
        self.assertTrue(full.loc[full.probability.isna(), "weight"].eq(0).all())

    def test_allocation(self):
        streams = pd.DataFrame({"a": self.f.close.pct_change() + 0.1})
        streams["duplicate"] = streams.a
        weights = independent_weights(streams)
        self.assertTrue(weights.iloc[:120].eq(0).all().all())
        self.assertTrue(weights.iloc[120:].sum(axis=1).eq(1).all())
        self.assertFalse((weights > 0).all(axis=1).any())

    def test_missing_inputs(self):
        rows = list(compare(self.f.iloc[:80], "test", "SOL"))
        self.assertEqual(len({r["strategy"] for r in rows} & set(STRATEGIES)), 25)
        self.assertTrue(
            all(
                "net_pct" not in r
                for r in rows
                if r["case"]
                in {"missing_inputs_or_warmup", "wrong_cadence", "no_entry"}
            )
        )
