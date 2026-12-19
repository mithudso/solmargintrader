"""Daily Kraken fees, causality and partial-fill checks on synthetic bars."""

from __future__ import annotations

import json
import unittest

import numpy as np

from research.opportunities import kraken_turnover as k
from research.opportunities import kraken_tv_fees as tv


def bars(n: int) -> np.ndarray:
    return np.tile([100.0, 102.0, 98.0, 100.0, 1_000_000.0], (n, 1))


class DailyKraken(unittest.TestCase):
    def test_close_signal_first_executes_next_day(self):
        tape = bars(3)
        tape[0, :4] *= 1.5
        for mode in ("app", "taker", "maker", "stress"):
            row = tv.simulate("SOL", tape, [0, 0, 1], 0, mode)
            self.assertEqual((row["equity"], row["fills"]), (2500, 0))
            a = tv.simulate("SOL", tape, [0, 1, 0], 0, mode)
            # A change to the execution day's close or decision cannot alter
            # the already scheduled fill. Only the inventory mark changes.
            other = tape.copy()
            other[-1, 3] = 101
            b = tv.simulate("SOL", other, [0, 1, 1], 0, mode)
            self.assertEqual((a["buys"], a["sells"]), (1, 0))
            for key in ("fees", "cash", "turnover", "fills", "peak_tier"):
                self.assertEqual(a[key], b[key])
            self.assertAlmostEqual(b["inventory"], a["inventory"] * 1.01)
            self.assertAlmostEqual(a["equity"], a["cash"] + a["inventory"])
            self.assertAlmostEqual(a["gross_pct"] - a["ret_pct"], a["fees"] / 25)
            json.dumps(a, allow_nan=False)

    def test_taker_spread_double_sided_cost_and_pre_fill_tier(self):
        result = tv.simulate("SOL", bars(3), [1, 0, 0], 0, "taker")
        qty = int((2500 - 0.0002) * k.LOTS / (100.05 * 1.008))
        buy, entry = k.book(qty, 100.05, 80)
        sell, exit_fee = k.book(qty, 99.95, 80)
        self.assertEqual(result["fees"], (entry + exit_fee) / k.SCALE)
        self.assertEqual(result["turnover"], (buy + sell) / k.SCALE)
        self.assertAlmostEqual(
            result["equity"], 2500 + (sell - buy - entry - exit_fee) / k.SCALE
        )
        self.assertEqual((result["peak_tier"], result["end_tier"]), (1, 2))
        next_buy = tv.simulate("SOL", bars(4), [1, 0, 1, 0], 0, "taker")
        self.assertEqual(next_buy["peak_tier"], 2)
        self.assertAlmostEqual(
            next_buy["fees"] - result["fees"],
            0.006 * (next_buy["turnover"] - result["turnover"]),
            delta=0.00006,
        )

    def test_tier_boundaries_and_volume_expiry(self):
        for i, ((volume, _), held) in enumerate(zip(k.KRAKEN, k.ASSETS, strict=True)):
            for v in (volume, max(0, volume - 0.0001)):
                for a in (held or 0, max(0, (held or 0) - 0.0001)):
                    self.assertEqual(tv._tier(v, a), k.level(v, a), i)
        # The fill on day one expires at the start of day 31.
        for n, tier in ((30, 2), (31, 1), (32, 1)):
            result = tv.simulate("SOL", bars(n), [1] + [0] * (n - 1), 0, "taker")
            self.assertEqual(result["end_tier"], tier)
            if n == 32:
                self.assertEqual(result["end_volume"], 0)

    def test_asset_qualification_uses_previous_mark(self):
        tape = bars(4)
        tape[2:, :4] *= 10
        tape[3, :4] /= 10
        before = tv.simulate("SOL", tape, [1, 0, 0, 0], 0, "taker")
        after = tv.simulate("SOL", tape, [1, 1, 0, 0], 0, "taker")
        self.assertEqual(before["peak_tier"], 1)
        self.assertEqual(after["peak_tier"], 3)

    def test_maker_gap_rejections_and_retries_both_sides(self):
        tape = bars(5)
        tape[1, 0] = 99.85
        tape[3, 0] = 100.15
        row = tv.simulate("SOL", tape, [1, 1, 0, 0, 0], 0, "maker")
        self.assertEqual((row["rejects"], row["buys"], row["sells"]), (2, 1, 1))
        self.assertEqual(row["inventory"], 0)
        self.assertGreater(row["gross_pct"], 0)
        self.assertLess(row["ret_pct"], 0)
        self.assertAlmostEqual(row["fees"], row["turnover"] * 0.004, delta=0.00012)

    def test_limit_requires_strict_penetration_and_rounds_outward(self):
        tape = bars(2)
        tape[0] = [200, 201, 199, 200.31, 10000]
        # 200.31 * 0.9985 floors to 200.00 on a one-cent tick.
        for model, low in (("maker", 199.9), ("stress", 199.6)):
            tape[1] = [201, 205, low, 202, 100000]
            missed = tv.simulate("SOL", tape, [1, 1], 0, model)
            self.assertEqual((missed["misses"], missed["fills"]), (1, 0))
            tape[1, 2] -= 0.01
            filled = tv.simulate("SOL", tape, [1, 1], 0, model)
            self.assertEqual(filled["fills"], 1)
            self.assertAlmostEqual(
                filled["inventory"] * 200 / 202, filled["turnover"], delta=0.000051
            )

    def test_missed_exit_keeps_inventory_and_drawdown(self):
        tape = bars(3)
        tape[2] = [100, 100.20, 45, 50, 10000]
        row = tv.simulate("SOL", tape, [1, 0, 0], 0, "maker")
        self.assertEqual((row["sells"], row["misses"]), (0, 1))
        self.assertGreater(row["inventory"], 1200)
        self.assertAlmostEqual(row["max_dd_pct"], -row["ret_pct"])
        self.assertGreater(row["max_dd_pct"], 50)

    def test_partial_volume_and_original_order_limits(self):
        thin = bars(2)
        thin[1, 4] = 100
        for model, units in (("maker", 1), ("stress", 0.1)):
            row = tv.simulate("SOL", thin, [1, 1], 0, model)
            self.assertEqual(row["partials"], 1)
            self.assertAlmostEqual(row["inventory"], units * 100)
        partial = tv.simulate("SOL", bars(2), [1, 1], 0, "stress")
        whole = tv.simulate("SOL", bars(3), [1, 1, 1], 0, "stress")
        self.assertAlmostEqual(
            partial["inventory"] * 2, whole["inventory"], delta=0.00001
        )
        round_trip = tv.simulate("SOL", bars(5), [1, 1, 0, 0, 0], 0, "stress")
        self.assertEqual((round_trip["buys"], round_trip["sells"]), (2, 2))
        self.assertEqual(round_trip["inventory"], 0)

    def test_subscription_allowance_and_monthly_reset(self):
        signals = [1, 0, 1, 0, 1, 0, 0]
        row = tv.simulate("SOL", bars(7), signals, 0, "app")
        self.assertGreater(row["turnover"], 10000)
        self.assertAlmostEqual(
            row["fees"], (row["turnover"] - 10000) * 0.01, delta=0.00011
        )
        self.assertIsNone(row["peak_tier"])
        self.assertIsNone(row["end_tier"])
        self.assertIsNone(row["end_volume"])
        reset = tv.simulate("SOL", bars(7), signals, 27 * tv.DAY, "app")
        self.assertEqual(reset["fees"], 0)
        self.assertAlmostEqual(
            reset["equity"], 2500 * (0.995 / 1.005) ** 3, delta=0.001
        )
        self.assertEqual(tv._app_budget(50 * tv.USD, 10000 * tv.USD), 48 * tv.USD)
        self.assertEqual(tv._app_budget(51 * tv.USD, 9975 * tv.USD), 50 * tv.USD)

    def test_minimum_size_and_invalid_inputs(self):
        rich = bars(2)
        rich[:, :4] *= 10
        self.assertEqual(tv.simulate("ADA", rich, [1, 1], 0, "maker")["fills"], 0)
        for target in ([1], [1, -1], [0, np.nan], [0.5, 1], [[1], [0]]):
            with self.assertRaises(ValueError):
                tv.simulate("BTC", bars(2), target, 0, "maker")
        for col, value in ((0, 100.01), (1, 99), (2, 101), (3, np.nan), (4, 0)):
            tape = bars(2)
            tape[1, col] = value
            with self.assertRaises(ValueError):
                tv.simulate("BTC", tape, [1, 1], 0, "maker")
        for coin, start, model in (
            ("BTC", 1, "app"),
            ("BTC", 0, "live"),
            ("XXX", 0, "maker"),
        ):
            with self.assertRaises(ValueError):
                tv.simulate(coin, bars(2), [1, 1], start, model)
