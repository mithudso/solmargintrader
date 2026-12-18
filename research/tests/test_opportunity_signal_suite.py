"""Offline chronology, portfolio accounting and frozen outcome checks."""

import hashlib
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import signal_portfolio as pf
from research.opportunities import signal_suite as suite


class Portfolio(unittest.TestCase):
    def replay(self, prices, decisions, fee=0, lag=1):
        clock = pd.date_range("2022-02-01", periods=len(prices), freq="h", tz="UTC")
        return pf.path(
            pd.DataFrame(prices, index=clock),
            pd.Series(decisions, index=clock),
            fee,
            lag,
        )[0]

    def test_delay_and_forced_sale(self):
        # No return on the signal bar or after a sale.
        marks = [10, 100, 120, 60, 30]
        decisions = [True, False, False, False, False]
        self.assertAlmostEqual(
            self.replay(marks, decisions, 100)["net"], 1.2 * 0.99 / 1.01 - 1
        )
        self.assertAlmostEqual(self.replay(marks, decisions, lag=2)["net"], -0.5)
        self.assertAlmostEqual(
            self.replay(marks, [1] * 5, 100)["net"], 0.3 * 0.99 / 1.01 - 1
        )

    def test_rebalanced_portfolio(self):
        prices = [[1, 1], [1, 1], [2, 1], [1, 1]]
        row = self.replay(prices, [1] * 4, fee=100)
        # Two legs drift to 2/3 and 1/3. Trading one third restores balance.
        self.assertAlmostEqual(
            row["net"], 1.5 * 0.75 * 0.99 / 1.01 * (1 - 0.01 / 3) - 1
        )
        self.assertAlmostEqual(row["turnover"], 1 / 1.01 + 1 / 3 + 1)
        self.assertAlmostEqual(row["without_best"], 0.0)

    def test_gap_cannot_fill_or_rebalance(self):
        self.assertEqual(self.replay([10, np.nan, 9, 12], [1, 0, 0, 0])["trades"], 0)
        row = self.replay(
            [[1, 1], [1, 1], [2, np.nan], [3, 2], [4, 2]], [1, 0, 0, 0, 0]
        )
        self.assertAlmostEqual(row["net"], 1.5)
        self.assertEqual(row["deferred_switches"], 1)
        with self.assertRaises(ValueError):
            self.replay([1, 1, np.nan], [1, 1, 0])

    def test_remove_best_of_losers(self):
        row = self.replay([1, 1, 0.5, 1, 0.8, 1], [1, 0, 1, 0, 0, 0])
        self.assertAlmostEqual(row["best_spell"], -0.2)
        self.assertAlmostEqual(row["without_best"], -0.5)

    def test_invalid_prices_and_targets(self):
        for val in (0, -1, np.inf):
            with self.assertRaises(ValueError):
                self.replay([1, val, 2], [1, 1, 0])
        with self.assertRaises(ValueError):
            self.replay([1, 2, 3], [1, np.nan, 0])

    def test_constant_daily_difference_and_no_support(self):
        self.assertIsNone(pf.intervals(np.zeros(180)))
        self.assertIsNone(pf.intervals(np.ones(55)))
        np.testing.assert_allclose(pf.intervals(np.full(90, 0.0001)), [365.25, 365.25])


class Combination(unittest.TestCase):
    def setUp(self):
        days = pd.date_range("2024-02-01", periods=10, tz="UTC")
        self.daily = pd.DataFrame({"durable": 1, "leaders": [1] + [0] * 9}, index=days)
        self.hour = pd.DataFrame(
            0.0,
            index=pd.date_range(days[0], periods=240, freq="h"),
            columns=["round_trip", "defense_shock", "defense_trigger"],
        )
        self.clock = self.hour.index + pd.Timedelta(hours=1)
        self.live = pd.Series(True, index=self.clock, dtype="boolean")

    def test_close_boundary_and_unavailable_gate(self):
        self.hour.iloc[22, 0] = 1
        self.hour.iloc[24, 0] = 1
        arms, coverage = pf.combine(self.hour, self.daily, None)
        self.assertFalse(arms.combined.any())
        self.assertFalse(arms.without_book.iloc[22])
        self.assertTrue(arms.without_book.iloc[24])
        self.assertEqual(coverage["missing_gate"], 1)
        self.live.iloc[24] = pd.NA
        self.assertFalse(pf.combine(self.hour, self.daily, self.live)[0].combined.any())

    def test_at_close_and_two_defensive_events_in_position(self):
        self.hour.iloc[23:30, 0] = 1
        self.hour.iloc[[22, 24, 25], 1:] = 1
        both, _ = pf.combine(self.hour, self.daily, self.live)
        self.assertEqual(np.flatnonzero(both.combined).tolist(), [23, 24])
        self.assertTrue(both.combined.equals(both.without_book))

    def test_expired_leadership_and_exit_without_book(self):
        self.daily.iloc[1, 0] = 0
        self.hour.iloc[[23, 215], 0] = 1
        self.live.iloc[24:200] = pd.NA
        both, _ = pf.combine(self.hour, self.daily, self.live)
        self.assertTrue(both.combined.iloc[46])
        self.assertFalse(both.combined.iloc[47:].any())

    def test_unknown_quote_does_not_become_a_pass(self):
        with self.assertRaises(ValueError):
            pf.combine(self.hour, self.daily, self.live.astype(str))


class Limits(unittest.TestCase):
    def test_five_minute_lag_and_four_hour_hold(self):
        clock = pd.date_range("2024-01-01", periods=65, freq="5min", tz="UTC")
        panel = pd.DataFrame(
            {"spot": 100.0, "perp": 100.0, "oi": 10.0},
            index=clock + pd.Timedelta(minutes=5),
        )
        panel.iloc[3] = [100, 103, 11]
        panel.iloc[4:] = [103, 103, 11]
        opens = pd.DataFrame({"open": 10.0}, index=clock)
        opens.iloc[5] = 100
        opens.iloc[54] = 11
        with patch.object(suite, "binance_inputs", return_value=(panel, opens)):
            data = suite.takeover(None)
        self.assertAlmostEqual(data["portfolio"]["arms"]["takeover"]["gross"], 0.1)

    def test_inputs_and_zero_control_support_are_explicit(self):
        record = json.loads(suite.OUTPUT.read_bytes())
        for name, digest in record["inventories"].items():
            self.assertEqual(
                hashlib.sha256(suite.OUTPUT.with_name(name).read_bytes()).hexdigest(),
                digest,
            )
        for run in record["kraken"].values():
            self.assertEqual(run["combination"]["candidates"], 0)
            self.assertNotIn("combined", run["hourly"]["arms"])
            self.assertEqual(run["day_events"]["breadth"]["rotation"], 0)
            self.assertEqual(
                run["daily"]["arms"]["persist"], run["daily"]["arms"]["six"]
            )
        paired = record["binance_2024"]["portfolio"]["arms"]
        self.assertEqual(paired["takeover"], paired["momentum"])
        self.assertEqual(record["receipt_sample"]["events"]["takeover"], 0)
