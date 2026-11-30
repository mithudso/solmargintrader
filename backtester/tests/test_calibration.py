"""Tests for forecast scoring, reliability tables and skill against the base rate."""

from __future__ import annotations

import math
import unittest

import numpy as np

from backtester.core.calibration import (
    CalibrationError,
    brier_score,
    climatology,
    directional_skill,
    log_score,
    ranked_probability_score,
    reliability_table,
    skill_score,
)


def simulate(rng: np.random.Generator, n: int, skill: float) -> tuple[np.ndarray, np.ndarray]:
    """Three-class (down, flat, up) outcomes with a forecaster that knows `skill` of the truth."""
    base = np.array([0.35, 0.30, 0.35])
    y = rng.choice(3, size=n, p=base)
    onehot = np.eye(3)[y]
    p = (1 - skill) * base + skill * onehot
    return p / p.sum(axis=1, keepdims=True), y


class TestScores(unittest.TestCase):
    def test_brier_known_values(self) -> None:
        # Certain and right: 0. Certain and wrong: 2 (two classes each off by 1).
        self.assertEqual(brier_score([[1, 0, 0], [1, 0, 0]], [0, 0]), 0.0)
        self.assertEqual(brier_score([[1, 0, 0], [1, 0, 0]], [1, 1]), 2.0)
        # Uniform over 3 classes: (2/3)^2 + 2*(1/3)^2 = 2/3.
        self.assertAlmostEqual(brier_score([[1 / 3] * 3, [1 / 3] * 3], [0, 2]), 2 / 3)

    def test_rps_punishes_a_far_miss_more_than_a_near_one(self) -> None:
        near = ranked_probability_score([[0, 1, 0], [0, 1, 0]], [0, 0])      # said flat, was down
        far = ranked_probability_score([[0, 0, 1], [0, 0, 1]], [0, 0])       # said up, was down
        self.assertLess(near, far)
        self.assertAlmostEqual(far, 1.0)
        self.assertAlmostEqual(near, 0.5)

    def test_rps_is_zero_for_a_perfect_forecast(self) -> None:
        self.assertEqual(ranked_probability_score([[0, 0, 1], [1, 0, 0]], [2, 0]), 0.0)

    def test_log_score_is_ln_of_the_class_count_for_a_uniform_forecast(self) -> None:
        self.assertAlmostEqual(log_score([[0.25] * 4, [0.25] * 4], [1, 3]), math.log(4))

    def test_log_score_clips_a_zero_probability(self) -> None:
        self.assertTrue(math.isfinite(log_score([[1.0, 0.0], [1.0, 0.0]], [1, 1])))

    def test_proper_scoring_prefers_the_honest_probability(self) -> None:
        rng = np.random.default_rng(1)
        y = (rng.random(20000) < 0.7).astype(int)                 # event happens 70% of the time
        honest = np.tile([0.3, 0.7], (len(y), 1))
        overconfident = np.tile([0.05, 0.95], (len(y), 1))
        for score in (brier_score, log_score):
            self.assertLess(score(honest, y), score(overconfident, y))

    def test_bad_inputs_are_refused(self) -> None:
        with self.assertRaises(CalibrationError):
            brier_score([[0.5, 0.6]], [0])                       # does not sum to 1
        with self.assertRaises(CalibrationError):
            brier_score([[0.5, 0.5], [0.5, 0.5]], [0, 2])        # class out of range
        with self.assertRaises(CalibrationError):
            brier_score([[0.5, 0.5], [0.5, 0.5]], [0.0, 1.0])    # not integer classes
        with self.assertRaises(CalibrationError):
            brier_score([[0.5, 0.5]], [0])                       # one forecast
        with self.assertRaises(CalibrationError):
            brier_score([[-0.5, 1.5], [0.5, 0.5]], [0, 1])


class TestClimatology(unittest.TestCase):
    def test_it_is_the_class_frequencies(self) -> None:
        np.testing.assert_allclose(climatology([0, 0, 1, 2], 3), [0.5, 0.25, 0.25])

    def test_supplied_base_rates_are_checked(self) -> None:
        np.testing.assert_allclose(climatology([0, 1], 3, [0.2, 0.3, 0.5]), [0.2, 0.3, 0.5])
        with self.assertRaises(CalibrationError):
            climatology([0, 1], 3, [0.2, 0.3, 0.6])


class TestSkill(unittest.TestCase):
    def test_a_forecast_with_real_information_has_positive_skill(self) -> None:
        p, y = simulate(np.random.default_rng(2), 3000, skill=0.3)
        res = skill_score(p, y, n_boot=400, seed=1)
        self.assertGreater(res.skill, 0.1)
        self.assertTrue(res.useful)
        self.assertLess(res.p_value, 0.01)

    def test_the_base_rate_forecast_has_zero_skill_and_is_not_useful(self) -> None:
        rng = np.random.default_rng(3)
        y = rng.choice(3, size=3000, p=[0.35, 0.30, 0.35])
        p = np.tile([0.35, 0.30, 0.35], (3000, 1))
        res = skill_score(p, y, n_boot=400, base_rates=[0.35, 0.30, 0.35], seed=1)
        self.assertAlmostEqual(res.skill, -0.0, delta=0.01)
        self.assertFalse(res.useful)

    def test_an_overconfident_forecast_with_no_information_has_negative_skill(self) -> None:
        rng = np.random.default_rng(4)
        y = rng.choice(3, size=3000, p=[0.35, 0.30, 0.35])
        guess = rng.choice(3, size=3000)
        p = 0.1 * np.ones((3000, 3)) / 3 + 0.9 * np.eye(3)[guess]
        res = skill_score(p, y, n_boot=400, seed=1)
        self.assertLess(res.skill, -0.5)
        self.assertLess(res.ci[1], 0.0)

    def test_every_score_family_gives_a_skill(self) -> None:
        p, y = simulate(np.random.default_rng(5), 2000, skill=0.25)
        for name in ("brier", "rps", "log"):
            self.assertGreater(skill_score(p, y, score=name, n_boot=300).skill, 0.0)

    def test_skill_is_deterministic_for_a_seed(self) -> None:
        p, y = simulate(np.random.default_rng(6), 800, skill=0.2)
        self.assertEqual(skill_score(p, y, n_boot=300, seed=7), skill_score(p, y, n_boot=300, seed=7))

    def test_unknown_score_and_small_bootstrap_are_refused(self) -> None:
        p, y = simulate(np.random.default_rng(7), 100, skill=0.2)
        with self.assertRaises(CalibrationError):
            skill_score(p, y, score="mse")
        with self.assertRaises(CalibrationError):
            skill_score(p, y, n_boot=10)


class TestReliability(unittest.TestCase):
    def test_a_calibrated_forecast_has_a_small_ece(self) -> None:
        rng = np.random.default_rng(8)
        f = rng.random(20000)
        h = (rng.random(20000) < f).astype(int)                    # event happens with probability f
        table = reliability_table(f, h, n_bins=10)
        self.assertLess(table["ece"], 0.02)
        for row in table["rows"]:
            self.assertAlmostEqual(row["mean_forecast"], row["observed_frequency"], delta=0.06)

    def test_an_overconfident_forecast_shows_a_large_gap(self) -> None:
        rng = np.random.default_rng(9)
        f = np.where(rng.random(10000) < 0.5, 0.9, 0.1)
        h = (rng.random(10000) < 0.5).astype(int)                  # truly a coin flip
        self.assertGreater(reliability_table(f, h, n_bins=2, strategy="uniform")["ece"], 0.3)

    def test_counts_add_up(self) -> None:
        rng = np.random.default_rng(10)
        f = rng.random(500)
        table = reliability_table(f, (f > 0.5).astype(int), n_bins=5)
        self.assertEqual(sum(r["n"] for r in table["rows"]), 500)

    def test_bad_inputs_are_refused(self) -> None:
        with self.assertRaises(CalibrationError):
            reliability_table([0.1, 1.2] * 10, [0, 1] * 10)
        with self.assertRaises(CalibrationError):
            reliability_table([0.1, 0.2] * 10, [0, 2] * 10)
        with self.assertRaises(CalibrationError):
            reliability_table([0.1, 0.2] * 10, [0, 1] * 10, strategy="odd")


class TestReviewRegressions(unittest.TestCase):
    def test_a_constant_forecast_is_not_reported_as_perfectly_calibrated(self) -> None:
        table = reliability_table(np.full(50, 0.5), np.ones(50, dtype=int))
        self.assertEqual(len(table["rows"]), 1)
        self.assertAlmostEqual(table["ece"], 0.5)
        self.assertEqual(table["rows"][0]["n"], 50)


class TestDirectionalSkill(unittest.TestCase):
    def test_calls_with_real_information_beat_the_majority_baseline(self) -> None:
        rng = np.random.default_rng(11)
        outcome = rng.choice([-1, 0, 1], size=3000, p=[0.4, 0.2, 0.4])
        informed = np.where(rng.random(3000) < 0.3, outcome, rng.choice([-1, 1], size=3000))
        informed = np.where(informed == 0, 1, informed)
        res = directional_skill(informed, outcome, n_boot=400, seed=1)
        self.assertGreater(res.edge, 0.05)
        self.assertTrue(res.useful)

    def test_random_calls_do_not(self) -> None:
        rng = np.random.default_rng(12)
        outcome = rng.choice([-1, 0, 1], size=3000, p=[0.4, 0.2, 0.4])
        calls = rng.choice([-1, 1], size=3000)
        res = directional_skill(calls, outcome, n_boot=400, seed=1)
        self.assertLess(res.edge, 0.01)
        self.assertFalse(res.useful)

    def test_a_trend_following_call_in_a_drifting_market_is_not_credited_for_the_drift(self) -> None:
        rng = np.random.default_rng(13)
        outcome = rng.choice([-1, 1], size=3000, p=[0.3, 0.7])         # a rising market
        always_up = np.ones(3000, dtype=int)
        res = directional_skill(always_up, outcome, n_boot=400, seed=1)
        self.assertAlmostEqual(res.hit_rate, res.baseline_hit_rate)    # same as the baseline
        self.assertAlmostEqual(res.edge, 0.0, places=9)
        self.assertFalse(res.useful)

    def test_flat_calls_are_skipped_and_flat_outcomes_are_misses(self) -> None:
        d = np.array([1, 0, -1, 1] * 10)
        o = np.array([1, 0, 0, -1] * 10)
        res = directional_skill(d, o, n_boot=200)
        self.assertEqual(res.n_calls, 30)
        self.assertAlmostEqual(res.hit_rate, 10 / 30)

    def test_bad_inputs_are_refused(self) -> None:
        with self.assertRaises(CalibrationError):
            directional_skill([1, 2] * 20, [1, 0] * 20)
        with self.assertRaises(CalibrationError):
            directional_skill([1] * 5, [1] * 5)
        with self.assertRaises(CalibrationError):
            directional_skill([1, -1] * 20, [1, -1] * 19)


if __name__ == "__main__":
    unittest.main()
