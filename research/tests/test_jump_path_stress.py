"""Execution stress, first-touch and replay provenance tests."""

import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.jump_reversal import path_stress, replay


def fixture(side=1, moves=None):
    """A jump at 65 s. The 150 ms receipt lag places base entry at 70.5 s."""
    times = np.arange(0, 135_000, 500, dtype=np.int64)
    prices = np.where(times < 65_000, 100.0 + side * 0.05, 100.0)
    for stamp, bp in (moves or {}).items():
        prices[times == stamp] += side * bp / 100
    received = times + 150
    events, _ = replay.build_events(times, received, prices)
    events.index = pd.Index([41], name="event")
    events["symbol"] = "BTC"
    rows = [
        {"a": "BTC", "e": e, "r": r, "p": p}
        for e, r, p in zip(times, received, prices, strict=True)
    ]
    return events, rows


def run(events, rows):
    with patch.object(path_stress, "records", return_value=rows):
        return path_stress.augment(Path("unused"), "BTC", events, "20261220T09")


class StressTests(unittest.TestCase):
    def test_exact_zero_and_touch_at_exit(self):
        threshold = path_stress.breakeven_bp()
        self.assertAlmostEqual(float(replay.payoff(threshold)), 0)
        for side in (1, -1):
            for delta in (-1e-6, 0.0, 1e-6):
                out = run(*fixture(side, {87_500: threshold + delta})).iloc[0]
                self.assertEqual(out.touch_even, delta >= 0)
                self.assertAlmostEqual(out.mfe_bp, threshold + delta)
                self.assertTrue(np.isnan(out.seconds_to_bust))

    def test_delays_shift_entry_and_exit_relative_to_actual_fill(self):
        moves = {69_500: 1, 73_500: -1, 85_500: 5, 87_500: 3, 93_500: 4}
        for side in (1, -1):
            events, rows = fixture(side, moves)
            before = events.copy()
            out = run(events, rows)
            pd.testing.assert_frame_equal(before, events)
            pd.testing.assert_index_equal(out.index, events.index)
            self.assertFalse(set(out.columns) & set(events.columns))
            self.assertAlmostEqual(
                out.net_fast.iloc[0], replay.payoff(4 / (1 + side * 0.0001))
            )
            self.assertAlmostEqual(
                out.net_slow.iloc[0], replay.payoff(5 / (1 - side * 0.0001))
            )
            self.assertAlmostEqual(out.mae_bp.iloc[0], 1)
            self.assertAlmostEqual(out.mfe_bp.iloc[0], 5)
            self.assertAlmostEqual(out.net_gross.iloc[0], 30)
            self.assertAlmostEqual(out.net_cost.iloc[0], replay.payoff(3) - 1)
            self.assertAlmostEqual(out.net_no_flat.iloc[0], replay.payoff(3) + 10)

    def test_bust_censors_recovery_and_external_cost_survives(self):
        for side in (1, -1):
            out = run(
                *fixture(side, {71_000: 1, 72_000: -7, 73_000: 400, 74_000: -90})
            ).iloc[0]
            self.assertEqual(out.seconds_to_bust, 1.5)
            self.assertFalse(out.touch_even)
            self.assertAlmostEqual(out.mfe_bp, 1)
            self.assertAlmostEqual(out.mae_bp, 7)
            self.assertEqual(out.net_cost, -101)
            self.assertEqual(out.net_no_flat, -100)
            self.assertEqual(out.net_gross, -100)

    def test_cap_censors_later_bust(self):
        out = run(*fixture(1, {71_000: 400, 74_000: -12})).iloc[0]
        self.assertAlmostEqual(out.mfe_bp, 400)
        self.assertEqual(out.mae_bp, 0)
        self.assertTrue(out.touch_even)
        self.assertTrue(np.isnan(out.seconds_to_bust))
        self.assertEqual(out.net_no_flat, 2835)
        self.assertEqual(out.net_gross, 3000)

    def test_slip_changes_barriers_for_both_sides(self):
        for side in (1, -1):
            for moves in ({71_000: -6.6, 87_500: 4}, {87_500: -6.15}):
                out = run(*fixture(side, moves)).iloc[0]
                self.assertTrue(np.isnan(out.seconds_to_bust))
                self.assertEqual(out.net_slip, -100)
            out = run(*fixture(side)).iloc[0]
            self.assertAlmostEqual(
                out.net_slip, replay.payoff(-1 / (1 + side * 0.00005))
            )
            self.assertAlmostEqual(out.net_no_flat, 0)
            self.assertAlmostEqual(out.net_gross, 0)

    def test_fail_closed_on_changed_event_or_missing_mark_window(self):
        events, rows = fixture()
        for name in (
            "at",
            "received",
            "decision",
            "entry_at",
            "close_at",
            "entry",
            "exit_mark",
            "mark_bp",
            "net",
            "bust",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                run(events.assign(**{name: events[name] + 1}), rows)
        with self.assertRaises(ValueError):
            run(events, [row for row in rows if not 72_000 <= row["e"] <= 73_000])
        with self.assertRaises(ValueError):
            run(events.assign(symbol="ZEC"), rows)
        with self.assertRaises(ValueError):
            run(events, rows[:-40])

    def test_empty_input_has_the_same_output_schema(self):
        events, rows = fixture()
        empty = run(events.iloc[:0], [])
        self.assertTrue(empty.empty)
        self.assertEqual(list(empty.columns), list(run(events, rows).columns))
