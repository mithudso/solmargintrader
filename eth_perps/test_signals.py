"""Synthetic daily bars for the paper signal clock and evidence checks."""

import unittest
from datetime import UTC, datetime

from eth_perps import signals
from eth_perps.bars import DAY, START, Bar, start_for

CUT = (int(datetime(2025, 4, 29, tzinfo=UTC).timestamp()) - START) // DAY


def candle(i, closing=100, *, opening=None, high=None, low=None):
    opening = closing if opening is None else opening
    return Bar(
        START + i * DAY,
        opening,
        max(opening, closing) + 1 if high is None else high,
        min(opening, closing) - 1 if low is None else low,
        closing,
        1,
    )


def run(rows, timeline=None, symbol="ETH"):
    return signals.evaluate(
        symbol, rows, long_bps=0.12, short_bps=0.05, timeline=timeline
    )


class DailySignals(unittest.TestCase):
    def setUp(self):
        self.rows = [candle(i) for i in range(CUT)]

    def test_close_must_break_previous_range_and_pass_short_gate(self):
        for closing in (99, 100, 101):
            self.assertIsNone(run([*self.rows, candle(CUT, closing)])["side"])
        self.assertEqual(run([*self.rows, candle(CUT, 98)])["side"], "short")
        # A prior rally keeps the seven-day average above the baseline.
        for i in range(CUT - 6, CUT):
            self.rows[i] = candle(i, 110)
        self.assertIsNone(run([*self.rows, candle(CUT, 98)])["side"])
        self.assertEqual(run([*self.rows, candle(CUT, 112)])["side"], "long")

    def test_stall_schedules_next_open_and_suppresses_exit_day_reentry(self):
        self.rows.extend([candle(CUT, 110), candle(CUT + 1, 111), candle(CUT + 2, 110)])
        timeline = []
        stall = run(self.rows, timeline)
        self.assertEqual(stall["stall_side"], "long")
        self.assertEqual(stall["by_side"]["long"]["support"], 0)
        self.assertEqual(
            [x["time"] for x in timeline], [START + i * DAY for i in (CUT, CUT + 2)]
        )
        self.rows.append(candle(CUT + 3, 115, opening=113))
        exit_day = run(self.rows)
        self.assertIsNone(exit_day["side"])
        stats = exit_day["by_side"]["long"]
        self.assertEqual(stats["support"], 1)
        self.assertEqual(exit_day["by_side"]["short"]["support"], 0)
        # Entry at the next open, borrow for exactly 48 hours on a timed exit.
        self.assertAlmostEqual(
            stats["net_mean"], 200 / 111 - 0.22 * (1 + 113 / 111) - 48 * 0.0012 - 0.02
        )
        self.assertEqual(timeline[0]["by_side"]["long"]["support"], 0)

    def test_confirmed_reversal_precedes_day_two_stall(self):
        self.rows.extend([candle(CUT, 110), candle(CUT + 1, 111), candle(CUT + 2, 104)])
        self.assertIsNone(run(self.rows)["stall_side"])

    def test_ambiguous_bar_stops_first_and_gap_uses_open(self):
        for symbol, entry, fill in (("BTC", 110, 106.7), ("SOL", 110, 106.7)):
            with self.subTest(symbol=symbol):
                rows = [
                    *self.rows,
                    candle(CUT, 110),
                    candle(CUT + 1, entry, low=101, high=151),
                ]
                score = run(rows, symbol=symbol)["by_side"]["long"]
                self.assertAlmostEqual(
                    score["stress_mean"],
                    100 * (fill / entry - 1)
                    - 1.15 * (1 + fill / entry)
                    - 24 * 0.0024
                    - 0.02,
                )
        rows = [*self.rows, candle(CUT, 90), candle(CUT + 1, 90), candle(CUT + 2, 100)]
        score = run(rows)["by_side"]["short"]
        self.assertAlmostEqual(
            score["stress_mean"], -1000 / 90 - 1.05 * (1 + 100 / 90) - 48 * 0.001 - 0.02
        )

    def test_timeout_closes_after_24_days(self):
        self.rows.extend(candle(i, 110) for i in range(CUT, CUT + 25))
        self.rows[CUT + 2] = candle(CUT + 2, 111)
        self.assertEqual(run(self.rows)["by_side"]["long"]["support"], 0)
        self.rows.append(candle(CUT + 25, 110))
        self.assertAlmostEqual(
            run(self.rows)["by_side"]["long"]["net_mean"],
            -0.44 - 24 * 24 * 0.0012 - 0.02,
        )

    def test_twenty_completed_trials_and_no_future_leakage(self):
        for n in range(20):
            i = 140 + 42 * n
            self.rows[i] = candle(i, 110)
            self.rows[i + 1] = candle(i + 1, 110, high=140)
        # Crossing the boundary flat excludes an unfinished training trade.
        self.rows[-1] = candle(CUT - 1, 110)
        self.rows.append(candle(CUT, 115))
        decision = run(self.rows)
        self.assertEqual(decision["support"], 20)
        self.assertTrue(decision["qualified"])
        self.assertEqual(decision["side"], "long")
        self.assertGreater(decision["stress_ex_two"], 0)
        self.rows.append(candle(CUT + 1, 115, low=104))
        timeline = []
        after = run(self.rows, timeline)
        self.assertEqual(timeline, [decision])
        self.assertFalse(after["qualified"])
        self.assertEqual(after["by_side"]["long"]["support"], 21)

    def test_all_strict_requirements(self):
        def reject(values, rate=0.12):
            stats = signals._summary([(v + 2, v) for v in values])
            return signals._reject(stats, 1, rate, 25.3)

        self.assertIsNone(reject([1] * 20))
        self.assertIn("20", reject([1] * 19))
        self.assertIn("net", reject([-3] * 20))
        self.assertIn("two", reject([0] * 18 + [5, 10]))
        self.assertIn("half", reject([0] * 10 + [1] * 11))
        self.assertIn("margin", reject([0.1] * 19 + [99]))
        self.assertIn("costs", reject([1] * 20, 10))

    def test_late_listing_warms_up_and_retains_minimum_support(self):
        for symbol in ("HYPE", "BNB"):
            start = start_for(symbol)
            rows = [candle(i)._replace(time=start + i * DAY) for i in range(100)]
            cost = {"taker_bps": 3.5, "funding_bps": 0.125}
            self.assertEqual(
                signals.evaluate(symbol, rows, **cost)["reason"], "Training history"
            )
            rows.append(candle(100, 110)._replace(time=start + 100 * DAY))
            result = signals.evaluate(symbol, rows, **cost)
            self.assertEqual(result["side"], "long")
            self.assertFalse(result["qualified"])
            self.assertIn("20", result["reason"])
            with self.assertRaises(ValueError):
                signals.evaluate(symbol, rows[1:], **cost)

    def test_gum_funding_sign_and_no_jlp_conversion(self):
        # 3.5 bp taker + 5 bp slippage each way, two $0.01 network fees.
        self.assertAlmostEqual(
            signals._net(1, 100, 100, 24, 1, False, 3.5), -0.19 - 0.24
        )
        self.assertAlmostEqual(
            signals._net(-1, 100, 100, 24, -1, False, 3.5), -0.19 + 0.24
        )
        self.assertAlmostEqual(signals._net(-1, 100, 100, 24, -1, True, 3.5), -2.12)
        self.assertAlmostEqual(
            signals._net(1, 100, 100, 24, 1, True, 3.5), -2.12 - 0.48
        )
        for symbol in ("HYPE", "ZEC", "NEAR", "JUP", "BNB"):
            with self.assertRaises(ValueError):
                run(self.rows, symbol=symbol)

    def test_invalid_input_cannot_qualify(self):
        for rows in ([], self.rows[1:], [*self.rows, candle(CUT, float("nan"))]):
            with self.assertRaises(ValueError):
                run(rows)
        for value in (-1, None, float("nan"), True):
            with self.assertRaises(ValueError):
                signals.evaluate("ETH", self.rows, long_bps=value, short_bps=0.05)
