"""Synthetic intraday paths for the daily entry timing comparison."""

import json
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from eth_perps import bars, paths, study
from research.opportunities import daily_wait as wait

DAY = bars.DAY
T = bars.START


def tape(prices, *, times=None, highs=None, lows=None):
    if times is None:
        times = np.arange(len(prices)) * 300
    return wait.Tape(
        T + np.array(times),
        np.array(prices, float),
        np.array(highs or prices, float),
        np.array(lows or prices, float),
        300,
    )


class EntryTest(unittest.TestCase):
    def test_close_must_already_be_known_and_signal_loss_waits_for_close(self):
        rows = [bars.Bar(T + i * DAY, 100, 102, 98, 100, 10) for i in range(100)]
        # First signal at the close of day 59. Direction disappears on day 60.
        target = [int(i in (59, 78)) for i in range(len(rows))]
        train = {"a": {"target": target[:60]}}
        full = {"a": {"target": target}}
        plans = {
            "a": {
                "entry": study.ENTRIES[0],
                "stop": 0.03,
                "target": 0.09,
                "side": "long",
                "days": 12,
                "on_flat": True,
            }
        }
        (event,) = wait.events(rows, 60, plans, train, full)
        self.assertEqual(
            (event.day, event.close, event.cancel), (T + 60 * DAY, 100, T + 61 * DAY)
        )
        # The second event lacks the common 25-day exit buffer.
        target[44] = 1
        with self.assertRaisesRegex(ValueError, "training signals"):
            list(wait.events(rows, 60, plans, train, full))

    def test_inclusive_endpoints_and_no_lookahead_to_lows(self):
        data = tape([103, 102, 101, 99], lows=[99, 100, 100, 98])
        self.assertEqual(
            wait.entries(data, T, 0, 1, 100, None, 0)[2], (0, 2, None, 1, 2)
        )
        for mark in (99, 101):
            self.assertEqual(
                wait.entries(tape([mark]), T, 0, 1, 100, None, 0)[2], (0,) * 5
            )
        self.assertEqual(
            wait.entries(data, T, 0, 1, 100, None, 1)[2], (1, 3, None, 2, 3)
        )

    def test_breakout_rechecked_for_each_quote_and_expiry_excludes_midnight(self):
        data = tape([99, 102, 99, 100, 101], times=[0, 300, 600, 900, DAY])
        self.assertEqual(
            wait.entries(data, T, 0, 1, 100, 100, 0)[2], (1, None, None, 1, None)
        )
        self.assertIsNone(wait.entries(data, T, 12, 1, 100, None, 0))
        self.assertEqual(wait.entries(data, T, 0, -1, 100, 100, 0)[2], (0,) * 5)

    def test_chase_only_is_directional(self):
        data = tape([97, 99])
        self.assertEqual(
            wait.entries(data, T, 0, 1, 100, None, 0)[2], (0, 1, None, 1, 0)
        )
        self.assertEqual(
            wait.entries(data, T, 0, -1, 100, None, 0)[2], (0, 1, None, 1, 1)
        )


class PathTest(unittest.TestCase):
    quotes = json.loads(wait.MANIFEST.read_text())["quotes"]

    def test_pre_change_study_reproduces_the_old_training_filter_only(self):
        daily = [bars.Bar(T + i * DAY, p, p, p, p, 1) for i, p in enumerate([500, 515])]
        terms = self.quotes["BNB"]
        self.assertTrue(paths.Replay(daily, terms).allowed(1, 1))
        self.assertFalse(wait.HistoricalReplay(daily, terms).allowed(1, 1))

    def test_opening_gap_both_hit_and_final_candle(self):
        gap = tape([100, 94, 101], highs=[101, 110, 110], lows=[99, 93, 90])
        self.assertEqual(wait.bracket(gap, 0, T + 600, 1, 97, 106), (1, T + 300, 94))
        both = tape([100, 100], highs=[107, 100], lows=[93, 100])
        self.assertEqual(wait.bracket(both, 0, T + 300, -1, 103, 94), (0, T + 300, 103))
        self.assertEqual(wait.bracket(both, 0, T + 300, 1, 97, 106), (0, T + 300, 97))
        last = tape([100, 101], highs=[100, 110], lows=[100, 90])
        self.assertEqual(wait.bracket(last, 0, T + 300, 1, 97, 106), (1, T + 300, 101))
        with self.assertRaisesRegex(ValueError, "unresolved"):
            wait.bracket(last, 0, T + 600, 1, 97, 106)

    def test_venue_fee_and_carry_parity_for_flat_one_day_paths(self):
        daily = [bars.Bar(T + i * DAY, 500, 500, 500, 500, 1) for i in (-1, 0, 1)]
        data = tape([500, 500], times=[0, DAY])
        for symbol in ("BNB", "ETH"):
            for sign in (-1, 1):
                terms = self.quotes[symbol]
                expected = paths.Replay(daily, terms).trade(sign, 1, 0.03, 0.09, 1)
                result = wait.trade(data, terms, 0, sign, 0.03, 0.09, 1, None)
                np.testing.assert_allclose(result[:2], expected[1:3])
                self.assertLess(result[1], result[0])
                self.assertLess(result[0], 0)
                self.assertEqual(result[3], T + DAY)

    def test_expired_entry_earns_zero_and_a_late_fill_has_its_own_clock(self):
        data = tape([510, 505, 500, 500], times=[0, DAY - 300, DAY, DAY * 2 - 300])
        signal = wait.Signal(T, "rule", 1, 500, None, 0.03, 0.09, 1, None)
        frame = wait.replay(data, self.quotes["BNB"], [signal], hours=[0])
        self.assertEqual(frame.iloc[0].wait_exit, T + 2 * DAY - 300)
        self.assertEqual(frame.iloc[0].now_exit, T + DAY)
        self.assertEqual(frame.iloc[0].skip, 0)
        frame = wait.replay(
            data, self.quotes["BNB"], [signal._replace(close=480)], hours=[0]
        )
        self.assertTrue(frame.iloc[0].expired)
        self.assertEqual(frame.iloc[0].wait, 0)
        self.assertLess(frame.iloc[0].now, 0)

    def test_dupes_cannot_outvote_another_day_or_stack_positions(self):
        frame = pd.DataFrame(
            {
                "day": [T, T, T + DAY, T + 2 * DAY, T + 3 * DAY],
                "now": [-1, -1, 5, 6, 2],
                "wait": [0, 0, 5, 6, 2],
                "now_exit": [T + 2 * DAY] * 3 + [T + 3 * DAY, T + 4 * DAY],
                "top": [True, False, True, True, True],
                "expired": False,
                "outside": False,
                "skip": 0,
                "wide": 0,
                "chase": 0,
            }
        )
        self.assertEqual(wait.metrics(frame)["delta"], 0.25)
        self.assertEqual(
            wait.sequential(frame, "now"), {"net": 1, "trades": 2, "drawdown": 1}
        )

    def test_input_pin_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "changed input"):
            wait.checked(Path(__file__), "0" * 64)

    def test_expiry_can_free_the_next_signal_and_changes_the_sequence(self):
        frame = pd.DataFrame(
            {
                "day": [T, T + DAY, T + 2 * DAY],
                "hour": 12,
                "strategy": "a",
                "now": [1, 4, 5],
                "now_exit": [T + 2 * DAY, T + DAY, T + 2 * DAY],
                "wait": [0, 4, 5],
                "wait_exit": [0, T + DAY, T + 2 * DAY],
                "outside": [True, False, False],
            }
        )
        self.assertEqual(
            wait.fixed_plans(frame), {"wins": 1, "losses": 0, "ties": 0, "median": 8}
        )

    def test_earlier_liquidation_cannot_recover(self):
        # At day 14 the high crosses stress liquidation (~1.011), while
        # base liquidation (~1.047) and the stop (~1.049) remain above it.
        data = tape([1, 1, 0.95], times=[0, 14 * DAY, 24 * DAY], highs=[1, 1.04, 0.95])
        result = wait.trade(data, self.quotes["JUP"], 0, -1, 0.05, 0.20, 24, None)
        calm = wait.trade(
            data._replace(high=data.price),
            self.quotes["JUP"],
            0,
            -1,
            0.05,
            0.20,
            24,
            None,
        )
        self.assertFalse(result[2])
        self.assertEqual(result[3], T + 24 * DAY)
        self.assertEqual(result[0], calm[0])
        self.assertGreater(result[0], 0)
        self.assertLess(result[1], -9.9)
        self.assertGreater(calm[1], result[1])
