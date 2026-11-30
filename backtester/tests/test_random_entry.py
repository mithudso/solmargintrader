"""Tests for the random-entry null."""

from __future__ import annotations

import unittest
from collections import Counter

import numpy as np

from backtester.core.random_entry import _random_starts, extract_trades, random_entry_null


class TestExtractTrades(unittest.TestCase):
    def test_runs_of_constant_position_are_trades(self) -> None:
        t = extract_trades(np.array([0, 1, 1, 0, -1, -1, -1, 1]))
        self.assertEqual([(x.side, x.length, x.start) for x in t],
                         [(1, 2, 1), (-1, 3, 4), (1, 1, 7)])

    def test_a_direct_flip_is_two_trades(self) -> None:
        self.assertEqual(len(extract_trades(np.array([1, 1, -1, -1]))), 2)

    def test_position_size_is_ignored(self) -> None:
        self.assertEqual(len(extract_trades(np.array([0.5, 2.0, 0.0]))), 1)

    def test_nan_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            extract_trades(np.array([1.0, float("nan")]))


class TestPlacement(unittest.TestCase):
    def test_placements_never_overlap_and_stay_in_range(self) -> None:
        rng = np.random.default_rng(1)
        lengths = np.array([5, 1, 9, 3])
        for _ in range(500):
            starts = _random_starts(60, lengths, rng)
            self.assertTrue(np.all(starts >= 0))
            self.assertTrue(np.all(starts + lengths <= 60))
            self.assertTrue(np.all(starts[1:] >= starts[:-1] + lengths[:-1]))

    def test_every_arrangement_is_equally_likely(self) -> None:
        # n=5, two one-bar trades: C(5,2) = 10 arrangements, each should be ~10%.
        rng = np.random.default_rng(2)
        counts = Counter()
        draws = 20000
        for _ in range(draws):
            counts[tuple(_random_starts(5, np.array([1, 1]), rng))] += 1
        self.assertEqual(len(counts), 10)
        for c in counts.values():
            self.assertAlmostEqual(c / draws, 0.1, delta=0.015)

    def test_a_full_series_has_one_arrangement(self) -> None:
        starts = _random_starts(10, np.array([4, 6]), np.random.default_rng(0))
        self.assertEqual(list(starts), [0, 4])


class TestNull(unittest.TestCase):
    def setUp(self) -> None:
        rng = np.random.default_rng(11)
        self.r = rng.normal(0.0, 0.01, 2000)

    def test_a_rule_with_foresight_beats_random_timing(self) -> None:
        pos = np.where(self.r > 0, 1.0, 0.0)           # long exactly on the up bars
        res = random_entry_null(self.r, pos, n_sim=500, seed=1)
        self.assertLess(res.p_value, 0.01)
        self.assertGreater(res.observed, res.null_quantiles["q95"])

    def test_a_rule_with_no_timing_skill_does_not(self) -> None:
        rng = np.random.default_rng(5)
        pos = (rng.random(2000) < 0.5).astype(float)
        res = random_entry_null(self.r, pos, n_sim=500, seed=1)
        self.assertGreater(res.p_value, 0.05)

    def test_the_null_is_centred_on_the_trades_own_drift(self) -> None:
        # In a strong uptrend every placement of long trades wins; the null mean is high
        # and a rule that was merely long is not special.
        up = np.full(1000, 0.001)
        pos = np.zeros(1000)
        pos[100:900] = 1.0
        res = random_entry_null(up, pos, n_sim=200, seed=0)
        self.assertAlmostEqual(res.observed, res.null_mean, places=9)
        self.assertGreater(res.p_value, 0.99)

    def test_costs_lower_the_observed_and_the_null_equally(self) -> None:
        pos = np.where(self.r > 0, 1.0, 0.0)
        free = random_entry_null(self.r, pos, n_sim=200, seed=3)
        costly = random_entry_null(self.r, pos, cost_per_trade=0.001, n_sim=200, seed=3)
        trades = free.n_trades
        self.assertAlmostEqual(free.observed - costly.observed, 0.001 * trades)
        self.assertAlmostEqual(free.null_mean - costly.null_mean, 0.001 * trades)
        self.assertAlmostEqual(free.p_value, costly.p_value)

    def test_it_is_deterministic_for_a_seed(self) -> None:
        pos = np.where(self.r > 0, 1.0, 0.0)
        a = random_entry_null(self.r, pos, n_sim=200, seed=9)
        b = random_entry_null(self.r, pos, n_sim=200, seed=9)
        self.assertEqual(a.to_dict(), b.to_dict())

    def test_short_trades_gain_when_the_asset_falls(self) -> None:
        down = np.full(500, -0.002)
        pos = np.zeros(500)
        pos[50:150] = -1.0
        res = random_entry_null(down, pos, n_sim=100, seed=0)
        self.assertAlmostEqual(res.observed, 100 * 0.002)

    def test_bad_inputs_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            random_entry_null(self.r, np.zeros(2000))                  # no trades
        with self.assertRaises(ValueError):
            random_entry_null(self.r, np.ones(10))                     # shape mismatch
        with self.assertRaises(ValueError):
            random_entry_null(self.r, np.ones(2000), n_sim=10)
        with self.assertRaises(ValueError):
            random_entry_null(self.r, np.ones(2000), cost_per_trade=-1)


if __name__ == "__main__":
    unittest.main()
