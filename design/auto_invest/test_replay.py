"""Accounting, information timing and comparison checks for the offline design."""

from __future__ import annotations

import json
import unittest

import numpy as np
import pandas as pd

from design.auto_invest import replay
from research.opportunities import signal_portfolio


class Arithmetic(unittest.TestCase):
    def setUp(self) -> None:
        self.prices = np.array([[10.0], [20.0], [30.0], [40.0]])
        self.flow = np.array([100.0, 0.0, 0.0, 0.0])
        self.gate = np.array([True, False, False, False])

    def test_no_same_candle_and_delayed_exit(self) -> None:
        for delay in (1, 2):
            book = replay.account(self.prices, self.gate, self.flow, 82, delay)
            ratio = self.prices[delay + 1, 0] / self.prices[delay, 0]
            self.assertAlmostEqual(book.after[-1], 100 * ratio * 0.9918 / 1.0082)
            self.assertTrue((book.after[:delay] == 100).all())

    def test_schedule_and_new_deposits_obey_delay(self) -> None:
        self.flow[1] = 25
        for delay in (1, 2):
            book = replay.account(self.prices, None, self.flow, 110, delay)
            coins = (
                100 / self.prices[delay - 1, 0] + 25 / self.prices[delay, 0]
            ) / 1.011
            self.assertAlmostEqual(book.after[-1], coins * 40 * 0.989)
            self.assertAlmostEqual(book.cost, (125 / 1.011 + 40 * coins) * 0.011)

    def test_no_signal_retains_even_small_deposits(self) -> None:
        self.flow[2] = 0.01
        book = replay.account(self.prices, ~np.ones(4, bool), self.flow, 82, 1)
        np.testing.assert_allclose(book.after, self.flow.cumsum())
        self.assertEqual(book.cost, 0)
        self.assertEqual(replay.drawdown(book, self.flow, 0), 0)

    def test_drawdown_counts_loss_before_external_deposit(self) -> None:
        flows = np.array([100.0, 500.0, 0.0])
        book = replay.Account(np.array([0, 50, 550]), np.array([100, 550, 550]), 0)
        self.assertAlmostEqual(replay.drawdown(book, flows, 0), 0.50)
        self.assertAlmostEqual(replay.drawdown(book, flows, 80), 0.10)

    def test_no_capital_duplicated_in_combination(self) -> None:
        left = replay.account(self.prices, None, self.flow, 82, 1)
        right = replay.account(self.prices, self.gate, self.flow, 82, 1)
        combined = replay.split(left, right)
        half = replay.account(self.prices, None, self.flow / 2, 82, 1)
        other = replay.account(self.prices, self.gate, self.flow / 2, 82, 1)
        np.testing.assert_allclose(combined.after, half.after + other.after)
        self.assertAlmostEqual(combined.cost, half.cost + other.cost)

    def test_missing_price_bad_gate_and_fee_refused(self) -> None:
        for bad in (0, -1, np.inf, np.nan):
            prices = self.prices.copy()
            prices[2] = bad
            with self.assertRaises(ValueError):
                replay.account(prices, self.gate, self.flow, 82, 1)
        for gate, fee, delay in (
            (self.gate.astype(float), 82, 1),
            (self.gate, 0, 1),
            (self.gate, 82, 0),
        ):
            with self.assertRaises(ValueError):
                replay.account(self.prices, gate, self.flow, fee, delay)

    def test_daily_reset_matches_repository_engine(self) -> None:
        index = pd.date_range("2022-01-01", periods=4, tz="UTC")
        prices = pd.DataFrame(np.c_[self.prices, self.prices[::-1]], index=index)
        gate = np.array([True, True, False, False])
        expected = signal_portfolio.path(prices, pd.Series(gate, index=index), 82, 1)[0]
        book = replay.account(prices.to_numpy(), gate, self.flow, 82, 1, rebalance=True)
        self.assertAlmostEqual(book.after[-1], 100 * (1 + expected["net"]))

    def test_later_btc_move_cannot_change_a_prior_decision(self) -> None:
        days = pd.date_range("2019-01-01", periods=900, tz="UTC")
        btc = pd.Series(100 + 12 * np.sin(np.arange(900) / 11), index=days)
        prefix = replay.signals(btc.iloc[:800], days[500:800])
        btc.iloc[800:] *= 0.1
        all_days = replay.signals(btc, days[500:])
        for name, data in prefix.items():
            self.assertTrue(data.any())
            np.testing.assert_array_equal(data, all_days[name][:300])


class DesignData(unittest.TestCase):
    def test_reference_panels_and_stress_bounds(self) -> None:
        html = replay.PREVIEW.read_text(encoding="utf-8")
        data = json.loads(html.split(replay.TAG)[1].split("</script>")[0])
        source = json.loads(replay.signal_transfer.OUTPUT.read_bytes())["daily"]
        for i, (first, _) in enumerate(replay.WINDOWS[1:], start=1):
            daily = data[f"{i}-0-82-1-full"]["daily"]
            expected = replay.START * (1 + source[first]["durability"]["long"])
            self.assertAlmostEqual(daily["value"][-1], expected, delta=0.006)
        for i, months in enumerate((57, 48, 9)):
            for amount in (0, 250):
                prefix = f"{i}-{amount}-"
                stats = data[prefix + "stress"]
                cases = [
                    d
                    for k, d in data.items()
                    if k.startswith(prefix) and not k.endswith("stress")
                ]
                self.assertEqual((len(stats), len(cases)), (8, 8))
                for case in cases:
                    self.assertEqual(case.keys(), stats.keys())
                    for policy, row in case.items():
                        self.assertEqual(len(row["value"]), months)
                        self.assertLessEqual(stats[policy]["minimum"], row["value"][-1])
                        for reserve, dd in row["dd"].items():
                            self.assertLessEqual(dd, stats[policy]["worst"][reserve][0])


if __name__ == "__main__":
    unittest.main()
