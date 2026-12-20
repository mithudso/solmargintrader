"""Boundary and causality tests for the paper-only oracle path study."""

import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.jump_reversal import joint_paths, path_stress, replay


def tape(moves=None, sign=1):
    """Positive basis points after the jump favor the reversal trade."""
    times = np.arange(0, 135_000, 500, dtype=np.int64)
    prices = np.where(times < 65_000, 100.0 - sign * 0.06, 100.0)
    for stamp, bp in (moves or {}).items():
        prices[times == stamp] -= sign * bp / 100
    return times, times + 150, prices


def observe(data, observation=3):
    rows = [{"a": "BTC", "e": e, "r": r, "p": p} for e, r, p in zip(*data, strict=True)]
    with patch.object(path_stress, "records", return_value=rows) as reader:
        out = joint_paths.build(Path("unused"), "BTC", "20261220T09", observation)
        reader.assert_called_once_with(Path("unused"), "BTC", "oracle", "20261220T09")
    return out


class JointPathsTests(unittest.TestCase):
    def test_baseline_replay_and_stress_match(self):
        for sign in (-1, 1):
            data = tape({66_000: -2, 67_000: 1, 71_000: -6.6, 87_500: 4}, sign)
            events, _ = replay.build_events(*data)
            df = observe(data)
            self.assertEqual(len(df), 1)
            pd.testing.assert_frame_equal(df[events.columns], events)
            self.assertEqual(df.symbol.iloc[0], "BTC")
            self.assertEqual(df.net_slip.iloc[0], -100)
            self.assertGreater(df.net.iloc[0], 0)

    def test_receipt_cutoffs_and_updated_features(self):
        for observation in (3, 6):
            cutoff = 65_000 + observation * 1000
            before = {cutoff - 1500: -1, cutoff - 1000: -2, cutoff - 500: 1}
            original = observe(tape(before), observation)
            later = observe(tape({**before, cutoff: 4, cutoff + 2500: -8}), observation)
            pd.testing.assert_frame_equal(
                original[replay.FEATURES], later[replay.FEATURES]
            )
            row = later.iloc[0]
            self.assertEqual(row.decision, cutoff + 150)
            self.assertEqual(row.decision_at, cutoff - 500)
            self.assertAlmostEqual(row.progress, -1)
            self.assertAlmostEqual(row.retreat, 3)
            self.assertAlmostEqual(row.last_second, (99.99 / 100.01 - 1) * 10000)
            self.assertEqual(row.entry_at, cutoff + 2500)
            self.assertEqual(row.eligible_close_at, cutoff + 17_500)
            self.assertEqual(row.close_at, cutoff + 19_500)
            self.assertNotEqual(row.net, original.net.iloc[0])

    def test_six_seconds_reprices_fast_base_and_slow_paths(self):
        row = observe(tape({88_500: 1, 90_500: 2, 96_500: 3}), 6).iloc[0]
        self.assertAlmostEqual(row.net_fast, replay.payoff(1))
        self.assertAlmostEqual(row.net, replay.payoff(2))
        self.assertAlmostEqual(row.net_slow, replay.payoff(3))

    def test_first_half_retracement_uses_receipts_and_keeps_prior_hits(self):
        for sign in (-1, 1):
            for stamp, wait, censored in (
                (67_000, 0, False),
                (68_000, 0, False),
                (70_000, 2, False),
                (98_000, 30, False),
                (98_500, 30, True),
                (None, 30, True),
            ):
                data = tape({stamp: 4} if stamp else {}, sign)
                row = observe(data).iloc[0]
                self.assertEqual(row.remaining_sec, wait)
                self.assertEqual(row.censored, censored)
            data = tape({70_000: 4}, sign)
            data[1][data[0] == 70_000] += 300
            self.assertEqual(observe(data).remaining_sec.iloc[0], 2.3)
            self.assertEqual(observe(data, 6).remaining_sec.iloc[0], 0)

    def test_lock_and_delayed_exit_include_their_own_deadlines(self):
        for stamp, early, bust in (
            (85_500, 1, 1),
            (86_000, 0, 1),
            (87_500, 0, 1),
            (88_000, 0, 0),
        ):
            row = observe(tape({stamp: -7, stamp + 500: 400})).iloc[0]
            self.assertEqual(row.early_bust, early)
            self.assertEqual(row.bust, bust)
            self.assertFalse(row.touch_even)
            self.assertEqual(row.mfe_bp, 0)
            if bust:
                self.assertEqual(row.seconds_to_bust, (stamp - 70_500) / 1000)
                self.assertEqual(row.net, -100)
        capped = observe(tape({71_000: 400, 72_000: -9})).iloc[0]
        self.assertEqual(capped.early_bust, 0)
        self.assertEqual(capped.bust, 0)
        self.assertTrue(capped.touch_even)
        self.assertAlmostEqual(capped.mfe_bp, 400)

    def test_strict_break_even_at_scheduled_exit(self):
        for sign in (-1, 1):
            for delta in (-1e-6, 0, 1e-6):
                bp = path_stress.breakeven_bp() + delta
                row = observe(tape({87_500: bp}, sign)).iloc[0]
                self.assertEqual(row.touch_even, delta > 0)
                self.assertAlmostEqual(row.mfe_bp, bp)

    def test_quiet_incomplete_stale_and_invalid_tapes(self):
        times, receipts, prices = tape()
        schema = observe(tape()).columns
        for observation in (3, 6):
            for data in (
                (times, receipts, np.ones_like(prices)),
                (times[:-22], receipts[:-22], prices[:-22]),
            ):
                result = observe(data, observation)
                self.assertTrue(result.empty)
                pd.testing.assert_index_equal(result.columns, schema)
        receipts[times == 70_500] = 71_150
        self.assertEqual(len(observe((times, receipts, prices))), 1)
        self.assertTrue(observe((times, receipts, prices), 6).empty)
        with self.assertRaises(ValueError):
            observe(tape(), 4)
        with self.assertRaises(ValueError):
            observe((times, receipts[::-1], prices))
