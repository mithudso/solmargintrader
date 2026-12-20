"""Check the Oracle confirmation clock and a self-financing spot replay."""

import unittest
from unittest.mock import Mock

import numpy as np
import pandas as pd
from research.zec_tui_metrics import closed_swing

from research.paper_validation import swing_candles as study


def minutes(start, count):
    first = (start - study.EPOCH).days * 86400
    rows = pd.DataFrame(100.0, index=range(count), columns=study.FIELDS)
    rows["timestamp"] = first + 60 * np.arange(count)
    return rows


class SwingCandles(unittest.TestCase):
    def test_clock_and_price_integrity(self):
        raw = minutes(study.START, 3)
        source = Mock()
        source.read_bytes.return_value = raw.to_csv(index=False).encode()
        _, manifest = study.read_minutes(source)
        self.assertEqual(manifest["sha256"], study.digest(source.read_bytes()))
        for field, value in [
            ("timestamp", raw.timestamp[0]),
            ("timestamp", raw.timestamp[1] + 1),
            ("timestamp", raw.timestamp[2] + 60),
            ("close", 0),
            ("high", 99),
            ("volume", -1),
            ("open", float("inf")),
        ]:
            bad = raw.copy()
            bad.loc[1, field] = value
            source.read_bytes.return_value = bad.to_csv(index=False).encode()
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                study.read_minutes(source)

    def test_incomplete_day_never_bridged_or_filled(self):
        raw = minutes(study.START, 2 * study.DAY).drop(1)
        op, cl, cov = study.sessions(raw, study.START, study.SPLIT)
        self.assertEqual(op.shape, cl.shape)
        self.assertEqual(op.shape, (1, 1440))
        self.assertEqual(cov["included_utc"], ["2025-11-08"])
        self.assertEqual(cov["missing_minutes"], 290 * 1440 + 1)
        with self.assertRaises(ValueError):
            study.sessions(raw, study.SPLIT, study.END)

    def test_partitions_exclude_future_observations(self):
        first = study.SPLIT - study.timedelta(days=1)
        raw = minutes(first, 2 * study.DAY)
        raw.loc[study.DAY :, "close"] = 99
        _, early, _ = study.sessions(raw, study.START, study.SPLIT)
        _, late, _ = study.sessions(raw, study.SPLIT, study.END)
        self.assertEqual(early.shape, late.shape)
        self.assertTrue((early == 100).all())
        self.assertTrue((late == 99).all())

    def test_production_confirmations_at_every_prefix(self):
        close = np.array([103, 102, 102, 104, 105, 103, 104, 102, 104, 101.0])
        ts = np.arange(len(close)) * 60
        self.assertEqual(study.SWING_BP, 3)
        all_events = list(study.turns(close, 3))
        for n in range(1, len(ts) + 1):
            prefix = list(study.turns(close[:n], 3))
            self.assertEqual(prefix, [x for x in all_events if x[0] < n])
            state = closed_swing({"ts": ts[:n], "close": close[:n]}, 60, n * 60)
            if not prefix:
                self.assertIsNone(state)
                continue
            i, side, _ = prefix[-1]
            self.assertEqual(state["kind"], "low" if side == 1 else "high")
            self.assertEqual(state["confirmed_at"], (i + 1) * 60)

    def test_strict_higher_low_and_lower_high(self):
        close = np.array([100, 110, 103, 108, 103, 108, 90.0])
        events = list(study.turns(close, 3))
        self.assertEqual([i for i, _, ok in events if ok], [3, 4])
        self.assertEqual(
            list(study.orders(events, "higher_low", "opposite", 7)), [(4, 5)]
        )
        self.assertEqual(
            list(study.orders(events, "lower_high", "opposite", 7)), [(5, 6)]
        )

    def test_next_open_opposite_and_scheduled_exit(self):
        events = [(2, 1, False), (4, -1, False), (6, 1, True)]
        self.assertEqual(
            list(study.orders(events, "low", "opposite", 8)), [(3, 5), (7, 8)]
        )
        self.assertEqual(list(study.orders(events, "high", "opposite", 8)), [(5, 7)])

    def test_three_bars_suppresses_overlap_and_late_entry(self):
        events = [(i, 1 if i % 2 else -1, False) for i in range(1, 12)]
        self.assertEqual(
            list(study.orders(events, "low", "three_bars", 12)), [(2, 5), (6, 9)]
        )

    def test_bucket_close_only_no_future_day_state(self):
        close = np.full((2, 1440), 100.0)
        close[0, 0] = 109  # Informative intrabar price, invisible on a 5m chart.
        close[0, 9] = 110
        close[1, 1380:] = 111
        entry, rule, change = next(study.schedule(close, 5, 3))
        self.assertEqual((entry, rule), ("low", "opposite"))
        self.assertEqual(np.flatnonzero(change[0]).tolist(), [10, 15])
        self.assertFalse(change[1].any())

    def test_unleveraged_cost_compounding_and_drawdown(self):
        price = np.array([[100, 50, 110], [500, 500, 500.0]])
        actions = np.array([[1, 0, -1], [1, 0, -1]])
        results = list(study.score(price, actions))
        self.assertAlmostEqual(results[0]["max_drawdown_pct"], 50)
        self.assertAlmostEqual(results[0]["ending_usd"], 2750)
        for row in results:
            c = row["cost_bp_per_side"] / 10000
            self.assertAlmostEqual(row["ending_usd"], 2750 * ((1 - c) / (1 + c)) ** 2)
            self.assertEqual(row["trades"], 2)
            self.assertEqual(row["wins"], 1)
        for bad in ([1, 1, -1], [1, 0, 0], [-1, 0, 1]):
            with self.assertRaises(ValueError):
                list(study.score(price[:1], np.array([bad])))

    def test_equal_market_and_calendar_controls(self):
        day = minutes(study.START, study.DAY)
        report = study.evaluate(day, study.START, study.SPLIT)
        self.assertEqual(len(report["rules"]), 4 * 4 * 4 * 2 * 7)
        self.assertTrue(
            all(r["trades"] == 0 and r["excess_cash_usd"] == 0 for r in report["rules"])
        )
        self.assertEqual(report["session_hold"][0]["ending_usd"], study.CAPITAL)
        self.assertLess(report["session_hold"][-1]["ending_usd"], study.CAPITAL)
