"""Causality and catalog checks for daily Kraken built-in signal adapters."""

import json
import unittest
from collections import Counter

import numpy as np

from research.opportunities import kraken_tv_builtins as tv

START = 1640995200


def panel(n):
    rng = np.random.default_rng(42)
    prices = {}
    for coin in tv.TERMS:
        close = 200 * np.exp(np.cumsum(rng.normal(0, 0.025, n)))
        opening = np.r_[200, close[:-1]] * rng.uniform(0.999, 1.001, n)
        high = np.maximum(opening, close) * rng.uniform(1.001, 1.025, n)
        low = np.minimum(opening, close) * rng.uniform(0.975, 0.999, n)
        prices[coin] = np.column_stack(
            [opening, high, low, close, rng.uniform(10, 2000, n)]
        )
    return prices


def by_title(data):
    return {r["title"]: r["target"] for r in tv.signals("BTC", data, START)}


class TradingViewBuiltins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = panel(487)
        cls.rows = list(tv.signals("BTC", cls.panel["BTC"], START, peers=cls.panel))

    def test_coverage(self):
        entries = json.loads(tv.CATALOG.read_bytes())["rows"]
        studies = {r["name"] for r in entries if r["kind"] == "builtin"}
        covered = [name for r in self.rows for name in r["studies"]]
        self.assertEqual(len(covered), len(set(covered)))
        self.assertEqual(
            set(covered),
            studies
            - {
                "Session Volume Profile",
                "Sessions",
                "Volume Profile Fixed Range",
                "Fixed Range",
                "Volume Profile Visible Range",
                "Overlay",
            },
        )
        self.assertEqual(
            Counter(r["basis"] for r in self.rows),
            {"order_port": 8, "article_proxy": 13, "indicator_proxy": 106},
        )
        self.assertEqual(len(self.rows), len({r["id"] for r in self.rows}))
        for row in self.rows:
            self.assertTrue(
                row["rule"] and row["url"].startswith("https://www.tradingview.com/")
            )
            self.assertEqual(row["target"].shape, (487,))
            self.assertTrue(np.isin(row["target"], [0, 1]).all())
            self.assertTrue(row["id"].startswith("tv_builtin_"))
            self.assertEqual(row["kind"], "indicator" if row["studies"] else "strategy")
            if row["refs"]:
                self.assertIn(row["refs"][0], row["url"])

    def test_no_future_input_changes_past_decisions(self):
        full = {r["id"]: r["target"] for r in self.rows}
        for i in (8, 26, 116, 412):
            panel_subset = {coin: v[:i] for coin, v in self.panel.items()}
            prefix = {
                r["id"]: r["target"]
                for r in tv.signals(
                    "BTC", panel_subset["BTC"], START, peers=panel_subset
                )
            }
            self.assertEqual(full.keys(), prefix.keys())
            for key, target in full.items():
                np.testing.assert_array_equal(prefix[key], target[:i], err_msg=key)

    def test_entry_confirmation_precedes_spot_order(self):
        rows = np.tile([100.0, 101.0, 99.0, 100.0, 10.0], (12, 1))
        rows[8] = [100, 110, 99, 109, 20]
        out = by_title(rows)
        # SMA 9 first ready at close 8, market intent filled on 9. The spot
        # account can only act on that direction on 10. Reverse intent at 9.
        np.testing.assert_array_equal(out["MovingAvg Cross"], [0] * 9 + [1, 0, 0])
        np.testing.assert_array_equal(out["Moving Average"], [0] * 8 + [1, 0, 0, 0])

    def test_pivot_extension_is_not_backdated(self):
        bars = np.tile([100.0, 101.0, 99.0, 100.0, 10.0], (11, 1))
        bars[4, 2] = 95
        bars[7, 1] = 105
        positions = by_title(bars)
        np.testing.assert_array_equal(
            positions["Pivot Extension Strategy"], [0] * 6 + [1] * 3 + [0] * 2
        )
        np.testing.assert_array_equal(
            positions["Williams Fractal"], [0] * 6 + [1] * 3 + [0] * 2
        )

    def test_peer_relative_rule_uses_other_coin_for_btc(self):
        expected = self.panel["BTC"][:, 3] / self.panel["ETH"][:, 3]
        target = next(r["target"] for r in self.rows if r["title"] == "Ratio")
        self.assertFalse(target[:19].any())
        for i in range(19, len(target)):
            self.assertEqual(target[i], expected[i] > expected[i - 19 : i + 1].mean())

    def test_inputs_are_validated(self):
        bars = self.panel["BTC"][:24]
        for shape, stamp in [
            (bars, START + 1),
            (bars[:, 1:], START),
            (bars[:0], START),
        ]:
            with self.assertRaises(ValueError):
                list(tv.signals("BTC", shape, stamp))
        for peers in ({}, self.panel):
            with self.assertRaises(ValueError):
                list(tv.signals("BTC", bars, START, peers=peers))

    def test_ratings_wait_for_all_moving_averages(self):
        close = np.arange(100.0, 310.0)
        bars = np.column_stack(
            (close, close + 1, close - 1, close, np.ones(len(close)))
        )
        out = by_title(bars)["Technical Ratings Strategy"]
        self.assertFalse(out[:199].any())
        self.assertTrue(out[199:].all())

    def test_too_little_history_is_not_a_positive_signal(self):
        outputs = by_title(np.array([[100.0, 100.0, 100.0, 100.0, 0.0]]))
        self.assertFalse(any(v.any() for v in outputs.values()))

    def test_fir_and_regression_use_oldest_to_newest(self):
        close = np.arange(1.0, 21.0)
        np.testing.assert_allclose(tv._wma(close, 3)[2:], close[2:] - 2 / 3)
        fitted, slope, error = tv._regression(close, 5)
        np.testing.assert_allclose(fitted[4:], close[4:])
        np.testing.assert_allclose(slope[4:], 1)
        np.testing.assert_allclose(error[4:], 0)
