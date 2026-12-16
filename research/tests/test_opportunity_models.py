"""Regression tests for the offline opportunity models."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from research.opportunities import model_trial, models
from research.opportunities.models import (
    allocation,
    barrier_outcomes,
    market_state,
    predictions,
    survival,
)


class WalkForwardTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(71)
        self.features = pd.DataFrame(rng.standard_normal((310, 3)))
        self.outcomes = pd.Series(rng.standard_normal(310) / 100)

    def test_purge_and_prefix(self):
        horizon = 4
        entire = predictions(self.features, self.outcomes, horizon)
        self.assertGreater(entire.probability.count(), 50)
        # Close t cannot see labels for j>t-h-1, including at refit times.
        for t in (64, 127, 128, 185, 256, 293):
            past = self.outcomes.iloc[: t + 1].copy()
            past.iloc[t - horizon :] = np.nan
            prefix = predictions(self.features.iloc[: t + 1], past, horizon)
            pd.testing.assert_frame_equal(
                prefix, entire.iloc[: t + 1], check_exact=True
            )

    def test_online_updates_consume_only_settled_outcomes(self):
        entire = predictions(self.features, self.outcomes, 3, model="online")
        self.assertGreater(entire.probability.count(), 0)
        past = self.outcomes.iloc[:201].copy()
        past.iloc[-4:] = np.nan
        early = predictions(self.features.iloc[:201], past, 3, model="online")
        pd.testing.assert_frame_equal(early, entire.iloc[:201], check_exact=True)

    def test_exact_nonoverlapping_calibration(self):
        x = pd.DataFrame({"constant": np.ones(180)})
        y = pd.Series(np.where(np.arange(180) % 2, -0.01, 0.02))
        out = predictions(x, y, horizon=3)
        self.assertTrue(out.probability.iloc[:113].isna().all())
        # First OOS decision at 64. Outcomes 64,67,...,109 mature by t=113.
        self.assertEqual(out.n_calibration.iloc[113], 16)
        self.assertEqual(out.probability.iloc[113], 0.5)
        self.assertAlmostEqual(out.expected_net.iloc[113], 0.005)
        self.assertAlmostEqual(out.q10.iloc[113], -0.01)
        self.assertAlmostEqual(out.q90.iloc[113], 0.02)

    def test_sign_predicts_outcome_in_synthetic_fixture(self):
        x = pd.DataFrame({"direction": np.tile([-1.0, 1.0], 120)})
        out = predictions(x, x.direction / 100)
        last = out.iloc[-2:]
        self.assertLess(last.probability.iloc[0], 0.1)
        self.assertGreater(last.probability.iloc[1], 0.9)
        np.testing.assert_allclose(last.expected_net, [-0.01, 0.01])
        self.assertTrue((last.q10 <= last.q90).all())

    def test_availability_known_at_decision(self):
        mask = pd.Series(True, index=self.features.index)
        mask.iloc[::4] = False
        altered = self.outcomes.mask(~mask, 99.0)
        a = predictions(self.features, self.outcomes, candidates=mask)
        b = predictions(self.features, altered, candidates=mask)
        pd.testing.assert_frame_equal(a, b, check_exact=True)
        self.assertTrue(a.iloc[::4].isna().all().all())
        sparse = self.features.copy()
        sparse.iloc[-1, 0] = np.nan
        self.assertTrue(predictions(sparse, self.outcomes).iloc[-1].isna().all())
        self.assertTrue(
            predictions(self.features, self.outcomes.abs()).isna().all().all()
        )

    def test_reject_unsuitable_inputs(self):
        for horizon in (True, 0, -1, 1.5):
            with self.assertRaises(ValueError):
                predictions(self.features, self.outcomes, horizon)
        with self.assertRaises(ValueError):
            predictions(self.features, self.outcomes.iloc[:-1])
        with self.assertRaises(ValueError):
            predictions(self.features.iloc[::-1], self.outcomes.iloc[::-1])
        with self.assertRaises(ValueError):
            predictions(self.features, self.outcomes, candidates=self.outcomes)

    @unittest.skipUnless(importlib.util.find_spec("torch"), "optional sequence models")
    def test_sequence_models_are_prefix_stable_and_restore_rng(self):
        import torch

        previous = torch.get_num_threads()
        self.addCleanup(torch.set_num_threads, previous)
        torch.set_num_threads(1)
        seed = torch.random.get_rng_state()
        for model in ("tcn", "transformer"):
            with self.subTest(model=model):
                a = predictions(
                    self.features.iloc[:181], self.outcomes.iloc[:181], model=model
                )
                b = predictions(
                    self.features.iloc[:167], self.outcomes.iloc[:167], model=model
                )
                pd.testing.assert_frame_equal(a.iloc[:167], b, check_exact=True)
                self.assertGreater(a.probability.count(), 0)
                self.assertTrue(a[["q10", "q90"]].isna().all().all())
                self.assertTrue(torch.equal(seed, torch.random.get_rng_state()))


class EventTests(unittest.TestCase):
    def test_filters_reset_and_detect_variance_shift(self):
        series = pd.Series([0.0] * 100 + [0.1] * 12 + [np.nan] + [0.0] * 50)
        out = market_state(series)
        self.assertTrue(market_state(series.iloc[:1]).isna().all().all())
        pd.testing.assert_frame_equal(
            out.iloc[:101], market_state(series.iloc[:101]), check_exact=True
        )
        self.assertLess(out.high_vol_probability.iloc[99], 0.1)
        self.assertGreater(out.high_vol_probability.iloc[100], 0.95)
        self.assertGreater(out.change_probability.iloc[100], 0.9)
        self.assertGreater(out.anomaly_z.iloc[100], 5.0)
        self.assertTrue(out.iloc[112:137].isna().all().all())
        self.assertTrue(np.isfinite(out.iloc[-1]).all())

    def test_stop_labels_resolve_opening_gap_but_never_guess_intrabar_order(self):
        bars = pd.DataFrame(
            {
                "open": [100.0, 100.0, 95.0, 100.0, 100.0, 100.0],
                "high": [101.0, 101.0, 105.0, 105.0, 101.0, 101.0],
                "low": [99.0, 99.0, 94.0, 97.0, 99.0, 99.0],
            }
        )
        out = barrier_outcomes(bars, horizon=2)
        np.testing.assert_equal(out.duration.to_numpy(), [2, 1, 1, 2, 1, np.nan])
        np.testing.assert_equal(out.event.to_numpy(), [1, 1, 1, 0, 0, np.nan])
        np.testing.assert_equal(
            out.stop_label.to_numpy(), [1, -1, np.nan, -1, np.nan, np.nan]
        )
        bars.loc[2, "high"] = np.nan
        censored = barrier_outcomes(bars, horizon=2)
        self.assertEqual(censored.event.iloc[0], 0)
        self.assertTrue(np.isnan(censored.stop_label.iloc[0]))
        self.assertTrue(censored.iloc[1].isna().all())

    def test_survival_censors_after_counting_the_risk_set(self):
        observations = pd.DataFrame({"duration": [1, 1, 2, 3], "event": [1, 0, 1, 1]})
        table = survival(observations)
        np.testing.assert_array_equal(table.at_risk, [4, 2, 1])
        np.testing.assert_array_equal(table.censored, [1, 0, 0])
        np.testing.assert_allclose(table.survival, [0.75, 0.375, 0.0])
        with self.assertRaises(ValueError):
            survival(pd.DataFrame({"duration": [1, 2], "event": [1, np.nan]}))


class AllocationTests(unittest.TestCase):
    def test_selected_payoffs_only_and_no_lookahead(self):
        x = pd.DataFrame({"signal": np.tile([-1.0, 1.0, 0.0], 100)})
        rewards = pd.DataFrame({"a": x.signal * 0.03, "b": -x.signal * 0.02})
        available = rewards.notna()
        available.iloc[0] = False
        for policy in ("linucb", "q_learning"):
            with self.subTest(policy=policy):
                choice = allocation(x, rewards, available, policy=policy)
                self.assertEqual(choice.iloc[0], "cash")
                self.assertTrue(choice.iloc[1::2].isna().all())
                self.assertTrue(choice.iloc[::2].notna().all())
                self.assertTrue(choice.isin(["a", "b"]).any())
                changed = rewards.copy()
                for arm in changed.columns:
                    changed.loc[~choice.eq(arm).fillna(False), arm] = np.nan
                changed.iloc[198:] = np.nan
                out = allocation(x, changed, available, policy=policy)
                pd.testing.assert_series_equal(choice.iloc[:200], out.iloc[:200])

    def test_missing_selected_outcome_halts_when_due(self):
        x = pd.DataFrame({"signal": np.ones(10)})
        rewards = pd.DataFrame({"a": np.full(10, np.nan)})
        choice = allocation(x, rewards, rewards.isna(), horizon=2)
        self.assertEqual(choice.iloc[0], "a")
        self.assertTrue(choice.iloc[1:].isna().all())


class ReplayTests(unittest.TestCase):
    def test_next_open_and_full_cash_round_trip(self):
        # Decision-day price is irrelevant. Invest all $1,000 including
        # entry costs, then pay sale costs on the actual exit value.
        values = model_trial.daily_net(pd.Series([200.0, 100.0, 105.0, 105.0]))
        quantity = 1000 / (100 + 0.25 + 0.02)
        self.assertAlmostEqual(values.iloc[0], quantity * 105 * (1 - 0.0027) / 1000 - 1)
        self.assertAlmostEqual(values.iloc[1], (1 - 0.0027) / (1 + 0.0027) - 1)
        self.assertTrue(values.iloc[-2:].isna().all())

    def test_receipt_bound_to_implementation_and_input(self):
        report = json.loads(
            (model_trial.ROOT / "research/results/opportunity_models.json").read_bytes()
        )
        self.assertEqual(
            report["sha256"],
            hashlib.sha256(model_trial.SOURCE.read_bytes()).hexdigest(),
        )
        for module in (model_trial, models):
            path = Path(module.__file__)
            self.assertEqual(
                report["implementation_sha256"][path.name],
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        self.assertEqual(
            set(report["selection"]), {"boost", "online", "tcn", "transformer"}
        )
        self.assertEqual(
            report["daily_round_trips"]["trades"],
            report["bars"] - model_trial.START - 2,
        )
        for data in report["selection"].values():
            self.assertEqual(
                data["calibrated_decisions"], data["covered_unfiltered"]["trades"]
            )
            self.assertLessEqual(
                data["filtered"]["trades"], data["calibrated_decisions"]
            )
