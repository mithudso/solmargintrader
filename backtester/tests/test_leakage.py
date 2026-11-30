"""Tests for the data firewall, event joins, replay check and forward-only store."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from backtester.core.leakage import (
    ForwardOnlyStore,
    LookaheadError,
    PointInTimeView,
    assert_available_before,
    join_events_to_bars,
    model_cutoff_status,
    replay_check,
    slice_as_of,
)


def causal_momentum(ts: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Decision i: sign of the move from bar i-3 to bar i. Uses only the past."""
    out = np.full(len(x), np.nan)
    out[3:] = np.sign(x[3:] - x[:-3])
    return out


def one_bar_leak(ts: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Decision i: sign of the NEXT bar's move. The classic off-by-one leak."""
    out = np.full(len(x), np.nan)
    out[:-1] = np.sign(x[1:] - x[:-1])
    return out


def centred_filter(ts: np.ndarray, x: np.ndarray) -> np.ndarray:
    """A centred moving average: leaks half its window of the future."""
    out = np.full(len(x), np.nan)
    for i in range(2, len(x) - 2):
        out[i] = x[i - 2:i + 3].mean() - x[i]
    return out


class TestReplayCheck(unittest.TestCase):
    def setUp(self) -> None:
        rng = np.random.default_rng(7)
        self.ts = np.arange(300, dtype="float64") * 60
        self.x = 100 + np.cumsum(rng.normal(0, 0.5, 300))

    def test_a_causal_strategy_passes(self) -> None:
        rep = replay_check(causal_momentum, self.ts, self.x, n_cuts=20, warmup=5)
        self.assertTrue(rep.passed)
        self.assertEqual(rep.cuts_checked, 20)

    def test_a_one_bar_leak_is_caught(self) -> None:
        rep = replay_check(one_bar_leak, self.ts, self.x, n_cuts=20)
        self.assertFalse(rep.passed)
        with self.assertRaises(LookaheadError):
            rep.raise_if_failed()

    def test_the_leak_is_caught_on_the_bar_just_before_the_cut(self) -> None:
        rep = replay_check(one_bar_leak, self.ts, self.x, cuts=[150])
        self.assertEqual(rep.first_changed_index[150], 149)

    def test_a_centred_filter_is_caught(self) -> None:
        self.assertFalse(replay_check(centred_filter, self.ts, self.x, n_cuts=20).passed)

    def test_it_is_deterministic_for_a_seed(self) -> None:
        a = replay_check(one_bar_leak, self.ts, self.x, seed=3)
        b = replay_check(one_bar_leak, self.ts, self.x, seed=3)
        self.assertEqual(a.failures, b.failures)

    def test_bad_inputs_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            replay_check(causal_momentum, self.ts[:3], self.x[:3])
        with self.assertRaises(ValueError):
            replay_check(causal_momentum, self.ts, self.x, cuts=[0])
        with self.assertRaises(ValueError):
            replay_check(lambda t, v: np.zeros(5), self.ts, self.x)


class TestFirewall(unittest.TestCase):
    def test_slice_as_of_keeps_rows_up_to_and_including_the_cut(self) -> None:
        ts, v = slice_as_of([1, 2, 3, 4], [10, 20, 30, 40], 3)
        self.assertEqual(list(ts), [1, 2, 3])
        self.assertEqual(list(v), [10, 20, 30])

    def test_unsorted_timestamps_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            slice_as_of([1, 3, 2], [1, 2, 3], 3)

    def test_the_view_refuses_the_future(self) -> None:
        view = PointInTimeView([1, 2, 3, 4], [10, 20, 30, 40], as_of=3)
        self.assertEqual(view.at(2.5), 20)
        with self.assertRaises(LookaheadError):
            view.at(4)
        ts, _ = view.visible()
        self.assertEqual(list(ts), [1, 2, 3])

    def test_the_view_returns_copies(self) -> None:
        view = PointInTimeView([1, 2], [10, 20], as_of=2)
        _, values = view.visible()
        values[0] = -1
        self.assertEqual(view.visible()[1][0], 10)

    def test_assert_available_before(self) -> None:
        assert_available_before(5, 5)
        with self.assertRaises(LookaheadError):
            assert_available_before(6, 5, what="headline")


class TestEventJoin(unittest.TestCase):
    OPENS = np.array([0, 60, 120, 180], dtype="float64")

    def test_an_event_trades_the_first_bar_that_opens_strictly_after_it(self) -> None:
        idx = join_events_to_bars([30, 60, 61, 179], self.OPENS)
        self.assertEqual(list(idx), [1, 2, 2, 3])

    def test_an_event_at_the_exact_open_does_not_trade_that_open(self) -> None:
        self.assertEqual(int(join_events_to_bars([60], self.OPENS)[0]), 2)

    def test_an_event_after_the_last_open_has_no_tradable_bar(self) -> None:
        self.assertEqual(int(join_events_to_bars([500], self.OPENS)[0]), len(self.OPENS))

    def test_calendar_date_joining_would_trade_a_bar_that_already_opened(self) -> None:
        # The bug this guards: an after-close headline joined to its calendar day's bar.
        day_open, event = 0, 17 * 3600          # 17:00 headline, bar opened at 00:00
        self.assertGreater(event, day_open)
        self.assertEqual(int(join_events_to_bars([event], np.array([day_open, 86400.0]))[0]), 1)

    def test_non_increasing_bar_times_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            join_events_to_bars([1], [0, 60, 60])


class TestForwardOnlyStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = [1000.0]
        self.store = ForwardOnlyStore(Path(self.tmp.name) / "labels.jsonl", clock=lambda: self.now[0])

    def test_labels_append_in_order(self) -> None:
        self.store.append("SOL", 900, {"score": 0.2})
        self.now[0] = 1100
        self.store.append("SOL", 1050, {"score": -0.1})
        self.assertEqual(len(self.store.known_at("SOL", 5000)), 2)

    def test_backfilling_an_earlier_as_of_is_refused(self) -> None:
        self.store.append("SOL", 900, 1)
        with self.assertRaises(LookaheadError):
            self.store.append("SOL", 800, 2)
        with self.assertRaises(LookaheadError):
            self.store.append("SOL", 900, 2)     # not strictly after

    def test_a_label_dated_in_the_future_is_refused(self) -> None:
        with self.assertRaises(LookaheadError):
            self.store.append("SOL", 2000, 1)

    def test_known_at_hides_labels_written_later(self) -> None:
        self.store.append("SOL", 900, "early")
        self.now[0] = 2000
        self.store.append("SOL", 1900, "late")
        self.assertEqual([r["value"] for r in self.store.known_at("SOL", 1500)], ["early"])

    def test_keys_are_independent(self) -> None:
        self.store.append("SOL", 900, 1)
        self.store.append("ZEC", 800, 1)         # earlier as_of is fine on another key
        self.assertEqual(len(self.store.known_at("ZEC", 5000)), 1)


class TestStoreConcurrency(unittest.TestCase):
    def test_two_writers_cannot_both_pass_the_no_backfill_check(self) -> None:
        import threading

        with tempfile.TemporaryDirectory() as tmp:
            store = ForwardOnlyStore(Path(tmp) / "labels.jsonl", clock=lambda: 1000.0)
            real_read = store._read

            def slow_read():                      # a big file: widen the check-to-write window
                rows = real_read()
                threading.Event().wait(0.05)
                return rows

            store._read = slow_read               # type: ignore[method-assign]
            outcomes: list[str] = []

            def write() -> None:
                try:
                    store.append("k", 5.0, 1)
                    outcomes.append("ok")
                except LookaheadError:
                    outcomes.append("refused")

            threads = [threading.Thread(target=write) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(sorted(outcomes), ["ok", "refused"])
            self.assertEqual(len(real_read()), 1)


class TestCutoff(unittest.TestCase):
    def test_status(self) -> None:
        self.assertEqual(model_cutoff_status(200, 100), "after_cutoff")
        self.assertEqual(model_cutoff_status(50, 100), "overlaps_training")
        self.assertEqual(model_cutoff_status(50, None), "unknown")


if __name__ == "__main__":
    unittest.main()
