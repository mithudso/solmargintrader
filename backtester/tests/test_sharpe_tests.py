"""Tests for the Sharpe-difference tests (Memmel z, Ledoit-Wolf block bootstrap)."""

from __future__ import annotations

import math
import unittest

import numpy as np

from backtester.core.resample import (
    circular_block_indices,
    default_block_length,
    stationary_bootstrap_indices,
)
from backtester.core.sharpe_tests import (
    SharpeTestError,
    compare_to_hold,
    ledoit_wolf_test,
    memmel_test,
    sharpe,
)


def correlated_pair(rng: np.random.Generator, n: int, rho: float, mu_a: float, mu_b: float,
                    sd: float = 0.01) -> tuple[np.ndarray, np.ndarray]:
    z = rng.normal(size=(n, 2))
    a = mu_a + sd * z[:, 0]
    b = mu_b + sd * (rho * z[:, 0] + math.sqrt(1 - rho**2) * z[:, 1])
    return a, b


class TestMemmel(unittest.TestCase):
    def test_it_matches_the_closed_form_by_hand(self) -> None:
        rng = np.random.default_rng(1)
        a, b = correlated_pair(rng, 400, 0.6, 0.0006, 0.0002)
        res = memmel_test(a, b)
        sa, sb = sharpe(a), sharpe(b)
        rho = np.corrcoef(a, b)[0, 1]
        var = (2 * (1 - rho) + 0.5 * (sa**2 + sb**2 - 2 * sa * sb * rho**2)) / 400
        self.assertAlmostEqual(res.z, (sa - sb) / math.sqrt(var))
        self.assertAlmostEqual(res.difference, sa - sb)

    def test_uncorrelated_equal_sharpe_has_the_textbook_variance(self) -> None:
        # rho = 0 and SR_a = SR_b = SR: Var = (2 + SR^2 / 1 ... ) / T by the formula above.
        rng = np.random.default_rng(2)
        a, b = correlated_pair(rng, 300, 0.0, 0.0, 0.0)
        res = memmel_test(a, b)
        sa, sb = sharpe(a), sharpe(b)
        rho = res.correlation
        expected = (2 * (1 - rho) + 0.5 * (sa**2 + sb**2 - 2 * sa * sb * rho**2)) / 300
        self.assertAlmostEqual((sa - sb) / res.z, math.sqrt(expected), places=9)

    def test_higher_correlation_makes_the_same_gap_more_significant(self) -> None:
        rng = np.random.default_rng(3)
        z = rng.normal(size=(500, 2))
        sd = 0.01
        a = 0.0008 + sd * z[:, 0]
        loose = 0.0002 + sd * z[:, 1]
        tight = 0.0002 + sd * (0.95 * z[:, 0] + math.sqrt(1 - 0.95**2) * z[:, 1])
        self.assertGreater(abs(memmel_test(a, tight).z), abs(memmel_test(a, loose).z))

    def test_a_series_against_itself_is_refused(self) -> None:
        r = np.random.default_rng(4).normal(0, 0.01, 100)
        with self.assertRaises(SharpeTestError):
            memmel_test(r, r)

    def test_bad_inputs_are_refused(self) -> None:
        r = np.random.default_rng(5).normal(0, 0.01, 100)
        with self.assertRaises(SharpeTestError):
            memmel_test(r, r[:-1])
        with self.assertRaises(SharpeTestError):
            memmel_test(r[:10], r[:10] + 0.01)
        bad = r.copy()
        bad[3] = float("nan")
        with self.assertRaises(SharpeTestError):
            memmel_test(bad, r)
        with self.assertRaises(SharpeTestError):
            memmel_test(np.zeros(100), r)


class TestLedoitWolf(unittest.TestCase):
    def test_a_large_true_difference_is_detected(self) -> None:
        rng = np.random.default_rng(6)
        a, b = correlated_pair(rng, 600, 0.3, 0.0020, 0.0, sd=0.01)   # SR_a ~ 0.2/bar
        res = ledoit_wolf_test(a, b, n_boot=400, seed=1)
        self.assertLess(res.p_value, 0.01)
        self.assertGreater(res.ci95[0], 0.0)

    def test_the_bootstrap_se_agrees_with_the_closed_form_for_iid_normal_data(self) -> None:
        rng = np.random.default_rng(7)
        a, b = correlated_pair(rng, 2000, 0.5, 0.0005, 0.0003)
        lw = ledoit_wolf_test(a, b, n_boot=300, seed=2)
        mem = memmel_test(a, b)
        analytic_se = abs(mem.difference / mem.z)
        self.assertAlmostEqual(lw.se / analytic_se, 1.0, delta=0.2)

    def test_it_is_deterministic_for_a_seed(self) -> None:
        rng = np.random.default_rng(8)
        a, b = correlated_pair(rng, 300, 0.4, 0.0004, 0.0002)
        self.assertEqual(ledoit_wolf_test(a, b, n_boot=300, seed=5),
                         ledoit_wolf_test(a, b, n_boot=300, seed=5))

    def test_the_interval_contains_the_estimate(self) -> None:
        rng = np.random.default_rng(9)
        a, b = correlated_pair(rng, 400, 0.4, 0.0004, 0.0002)
        res = ledoit_wolf_test(a, b, n_boot=300, seed=1)
        self.assertLess(res.ci95[0], res.difference)
        self.assertGreater(res.ci95[1], res.difference)

    def test_under_the_null_it_rejects_about_five_percent_of_the_time(self) -> None:
        rng = np.random.default_rng(10)
        rejections, reps = 0, 120
        for i in range(reps):
            a, b = correlated_pair(rng, 250, 0.5, 0.0004, 0.0004)
            if ledoit_wolf_test(a, b, n_boot=200, seed=i).p_value < 0.05:
                rejections += 1
        self.assertLessEqual(rejections / reps, 0.14)      # not wildly oversized

    def test_memmel_is_not_wildly_oversized_on_normal_data(self) -> None:
        rng = np.random.default_rng(11)
        rejections, reps = 0, 400
        for _ in range(reps):
            a, b = correlated_pair(rng, 250, 0.5, 0.0004, 0.0004)
            if memmel_test(a, b).p_two_sided < 0.05:
                rejections += 1
        self.assertAlmostEqual(rejections / reps, 0.05, delta=0.035)

    def test_bad_parameters_are_refused(self) -> None:
        r = np.random.default_rng(12).normal(0, 0.01, 100)
        with self.assertRaises(SharpeTestError):
            ledoit_wolf_test(r, r + np.random.default_rng(1).normal(0, 0.001, 100), n_boot=10)


class TestReviewRegressions(unittest.TestCase):
    def test_a_mostly_flat_strategy_does_not_abort_the_bootstrap(self) -> None:
        # An all-flat resample has zero variance; it used to raise out of the whole test.
        rng = np.random.default_rng(40)
        a = np.zeros(100)
        a[[10, 50, 90]] = [0.02, -0.01, 0.03]
        b = rng.normal(0.0, 0.01, 100)
        res = ledoit_wolf_test(a, b, n_boot=500, seed=1)
        self.assertTrue(0 < res.p_value <= 1)

    def test_compare_to_hold_difference_is_the_difference_of_the_reported_sharpes(self) -> None:
        rng = np.random.default_rng(41)
        a, b = correlated_pair(rng, 30, 0.3, 0.0008, 0.0002)
        res = compare_to_hold(a, b, n_boot=200)
        self.assertAlmostEqual(res.difference, res.sharpe_strategy - res.sharpe_benchmark)


class TestCompareToHold(unittest.TestCase):
    def test_a_strategy_that_is_mostly_cash_in_a_rising_market_loses_to_hold(self) -> None:
        rng = np.random.default_rng(13)
        hold = rng.normal(0.0012, 0.01, 800)
        strategy = np.where(rng.random(800) < 0.3, hold, 0.0)       # in the market 30% of bars
        res = compare_to_hold(strategy, hold, periods_per_year=8760, n_boot=300)
        self.assertLess(res.sharpe_strategy_annual, res.sharpe_benchmark_annual)
        self.assertLess(res.total_return_strategy, res.total_return_benchmark)

    def test_a_small_sample_gap_is_not_declared_a_difference(self) -> None:
        rng = np.random.default_rng(14)
        a, b = correlated_pair(rng, 150, 0.2, 0.0005, 0.0002)
        res = compare_to_hold(a, b, n_boot=300)
        self.assertEqual(res.verdict, "no_detectable_difference")

    def test_verdict_names_the_better_side(self) -> None:
        rng = np.random.default_rng(15)
        a, b = correlated_pair(rng, 800, 0.3, 0.0030, 0.0, sd=0.01)
        self.assertEqual(compare_to_hold(a, b, n_boot=300).verdict, "strategy_better")
        self.assertEqual(compare_to_hold(b, a, n_boot=300).verdict, "benchmark_better")

    def test_annualised_figures_scale_by_the_root_of_periods(self) -> None:
        rng = np.random.default_rng(16)
        a, b = correlated_pair(rng, 300, 0.3, 0.0005, 0.0002)
        res = compare_to_hold(a, b, periods_per_year=365, n_boot=200)
        self.assertAlmostEqual(res.sharpe_strategy_annual, res.sharpe_strategy * math.sqrt(365))
        plain = compare_to_hold(a, b, n_boot=200)
        self.assertIsNone(plain.sharpe_strategy_annual)

    def test_it_serialises(self) -> None:
        rng = np.random.default_rng(17)
        a, b = correlated_pair(rng, 300, 0.3, 0.0005, 0.0002)
        d = compare_to_hold(a, b, n_boot=200).to_dict()
        self.assertIn("p_value", d["ledoit_wolf"])
        self.assertIn("p_two_sided", d["memmel"])


class TestResample(unittest.TestCase):
    def test_circular_blocks_are_contiguous_and_wrap(self) -> None:
        idx = circular_block_indices(10, 4, np.random.default_rng(0))
        self.assertEqual(len(idx), 10)
        for start in range(0, 8, 4):
            chunk = idx[start:start + 4]
            self.assertTrue(np.all(np.diff(chunk) % 10 == 1))

    def test_stationary_indices_are_in_range_and_start_anywhere(self) -> None:
        idx = stationary_bootstrap_indices(50, 5.0, np.random.default_rng(1))
        self.assertEqual(len(idx), 50)
        self.assertTrue(np.all((idx >= 0) & (idx < 50)))

    def test_stationary_mean_block_length_is_about_right(self) -> None:
        rng = np.random.default_rng(2)
        runs = []
        for _ in range(200):
            idx = stationary_bootstrap_indices(400, 8.0, rng)
            breaks = np.sum((np.diff(idx) % 400) != 1) + 1
            runs.append(400 / breaks)
        self.assertAlmostEqual(float(np.mean(runs)), 8.0, delta=1.5)

    def test_default_block_length(self) -> None:
        self.assertEqual(default_block_length(1000), 10)
        self.assertEqual(default_block_length(1), 1)

    def test_bad_arguments_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            circular_block_indices(0, 3, np.random.default_rng(0))
        with self.assertRaises(ValueError):
            stationary_bootstrap_indices(10, 0.5, np.random.default_rng(0))


if __name__ == "__main__":
    unittest.main()
