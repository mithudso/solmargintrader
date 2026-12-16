import unittest

from research.deposit_replay import RULES, Bar, replay, signals, simulate


class DepositReplayTests(unittest.TestCase):
    def test_equal_payout(self):
        result = replay([-0.2, -0.2, 0.2], "double", 0.2)
        self.assertAlmostEqual(result["net"], 2)
        self.assertAlmostEqual(result["drawdown"], 6)
        self.assertEqual(result["longest_recovery"], 3)
        self.assertEqual(result["required"], 46)

    def test_small_win(self):
        result = replay([-0.2, 0.01], "double", 0.2)
        self.assertEqual(result["wins_after_loss"], 1)
        self.assertEqual(result["cleared_streak"], 0)
        self.assertAlmostEqual(result["net"], -1.8)

    def test_cap_and_stop(self):
        rs = [-0.01] * 5
        self.assertEqual(replay(rs, "double", 0.2)["resets"], 1)
        self.assertEqual(replay(rs, "double", 0.2, cap=False)["n"], 4)
        self.assertEqual(replay(rs, "double", 0.2, bank=20)["n"], 1)

    def test_sizing(self):
        for rule, size in zip(RULES, [10, 20, 15, 30, 10], strict=True):
            self.assertAlmostEqual(replay([-0.2, 0.1], rule, 0.1)["peak_deposit"], size)
        self.assertEqual(replay([0.1, 0.1, -0.1], "reverse", 0.1)["peak_deposit"], 40)

    def test_causal_orders_and_execution(self):
        bars = [
            Bar(i * 600, p, p + 1, p - 1, p)
            for i, p in enumerate(
                list(range(100, 50, -1))
                + list(range(50, 110))
                + list(range(110, 60, -1))
            )
        ]
        for name in ("rsi", "adx", "pivot", "channel"):
            orders = signals(bars, name, 600)
            self.assertEqual(orders[:85], signals(bars[:85], name, 600))
            if name in ("rsi", "adx"):
                fills = simulate(bars, orders, default_qty=1, step_seconds=600)["fills"]
                first = next(i for i, o in enumerate(orders) if o)
                self.assertEqual(fills[0]["timestamp"], bars[first + 1].timestamp)
                self.assertEqual(fills[0]["price"], bars[first + 1].open)
