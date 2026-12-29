"""Synthetic entry, exit and friction tests on both paper venues."""

import unittest
from unittest.mock import patch

from eth_perps import bars, gum, market, paths
from eth_perps.test_gum import quote as gum_quote
from eth_perps.test_market import quote as jlp_quote


def day(i, opening=100, low=99, high=101):
    return bars.Bar(bars.START + i * bars.DAY, opening, high, low, opening, 40)


def terms(rate=0.125):
    return gum_quote("ZEC", bars.CUT, 600, rate)


class ReplayTests(unittest.TestCase):
    def test_next_open_requires_adjacent_valid_bars_lot_and_liquidity(self):
        candles = [day(0), day(1, 101), day(2, 103, 102, 104)]
        replays = paths.Replay(candles, terms())
        self.assertFalse(replays.allowed(1, 0))
        self.assertTrue(replays.allowed(1, 1))
        self.assertTrue(replays.allowed(1, 2))
        self.assertTrue(replays.allowed(-1, 2))
        for prior, following in (
            (day(0), day(2)),
            (day(0)._replace(close=float("nan")), day(1)),
            (day(0), day(1)._replace(open=0)),
        ):
            self.assertFalse(paths.Replay([prior, following], terms()).allowed(1, 1))
        self.assertFalse(replays.allowed(-1, 3))
        for snap in (
            dict(terms(), step=2),
            terms(None),
            dict(jlp_quote(), long_liquidity_usd=0),
        ):
            p = paths.Replay(candles, snap)
            self.assertFalse(p.allowed(1, 1))
            with self.assertRaises(ValueError):
                p.trade(1, 1, 0.03, 0.06, 1)

    def test_dual_touch_uses_stop_before_target_in_both_directions(self):
        for sign in (-1, 1):
            for snap in (terms(), jlp_quote()):
                dual = [day(0), day(1, low=90, high=110)]
                outcome = paths.Replay(dual, snap).trade(sign, 1, 0.03, 0.06, 2)
                self.assertEqual((outcome[0], outcome[3]), (1, "stop"))
                self.assertLess(outcome[2], outcome[1])
                self.assertLess(outcome[1], -3)
                hit = day(1, low=93) if sign < 0 else day(1, high=107)
                success = paths.Replay([day(0), hit], snap).trade(
                    sign, 1, 0.03, 0.06, 2
                )
                self.assertEqual(success[3], "target")
                self.assertGreater(success[2], 0)

    def test_open_exit_before_extremes_and_unsettled_end(self):
        first = [day(0), day(1)]
        self.assertIsNone(paths.Replay(first, terms()).trade(1, 1, 0.03, 0.1, 1))
        p = paths.Replay([*first, day(2, low=40, high=200)], terms())
        timed = p.trade(1, 1, 0.03, 0.1, 1)
        self.assertEqual(timed[3], "time")
        self.assertEqual(p.trade(1, 1, 0.03, 0.1, 3, 2), (*timed[:3], "signal"))
        self.assertEqual(p.trade(1, 1, 0.03, 0.1, 2)[3], "stop")

    def test_gap_through_stop_or_liquidation_marks_actual_open(self):
        for sign in (-1, 1):
            for snap in (terms(), jlp_quote()):
                for move, reason in (
                    (-5, "stop"),
                    (-15, "liquidation"),
                    (12, "target"),
                ):
                    gap = day(2, 100 + sign * move, 80, 120)
                    p = paths.Replay([day(0), day(1), gap], snap)
                    result = p.trade(sign, 1, 0.03, 0.07, 2)
                    self.assertEqual(result[3], reason)
                    if move < 0:
                        self.assertLess(result[1], -5)
                    else:
                        self.assertGreater(result[1], 10)

    def test_costs_match_venue_and_funding_credits_are_excluded(self):
        for snap, venue in ((terms(-0.5), gum), (jlp_quote(), market)):
            for sign in (-1, 1):
                first = dict(snap, price=100, at=day(1).time, samples=[])
                pos = venue.open_position("long" if sign == 1 else "short", first)
                # Exactly the adjusted fill price makes GUM mark notional
                # equal to initial lot-rounded size.
                close = day(2, pos["entry"])
                expected = venue.mark(pos, dict(first, price=close.open, at=close.time))
                p = paths.Replay([day(0), day(1), close], snap)
                actual = p.trade(sign, 1, 0.03, 0.1, 1)
                self.assertAlmostEqual(actual[1], expected["net_usd"])
                self.assertAlmostEqual(actual[2], expected["stress_net_usd"])
                if venue is gum and sign == 1:
                    self.assertEqual(expected["carry_usd"], 0)
                    self.assertLess(pos["size_usd"], 100)

    def test_stress_liquidation_stays_final_after_recovery(self):
        snap = terms(0)
        pos = gum.open_position("long", dict(snap, price=100))
        between = (pos["liquidation"] + pos["stress_liquidation"]) / 2
        p = paths.Replay([day(0), day(1, low=between), day(2, high=109)], snap)
        result = p.trade(1, 1, 0.12, 0.07, 4)
        self.assertEqual(result[3], "target")
        self.assertLess(result[2], -7)
        self.assertGreater(result[1], 6)

    def test_cache_cannot_cross_simulations_or_change_previous_exit(self):
        candles = [day(0), day(1, low=92), day(5)]
        p = paths.Replay(candles, terms())
        with patch.object(gum, "open_position", wraps=gum.open_position) as enter:
            self.assertTrue(p.allowed(1, 1))
            result = p.trade(1, 1, 0.03, 0.1, 8)
            with patch.object(gum, "_value", side_effect=AssertionError):
                self.assertEqual(p.trade(1, 1, 0.03, 0.1, 8), result)
            self.assertEqual(enter.call_count, 1)
        changed = paths.Replay(candles, terms(1))
        self.assertLess(changed.trade(1, 1, 0.03, 0.1, 8)[1], result[1])
        with self.assertRaises(ValueError):
            p.trade(1, 1, -0.03, 0.1, 8)
