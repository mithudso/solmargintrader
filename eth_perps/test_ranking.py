"""Offline comparisons across both Jupiter venues."""

import unittest

from eth_perps import gum, market, ranking
from eth_perps.bars import DAY, Bar
from eth_perps.test_gum import quote as gum_quote
from eth_perps.test_market import POOL, START, sample


def fixture(symbol="ETH", side="long", distance=0.5, volume=20):
    """Keep the prior 14-day true range constant and vary the breakout in ATRs."""
    width = {
        "BTC": 256,
        "ETH": 8,
        "SOL": 0.5,
        "ZEC": 1,
        "HYPE": 0.125,
        "NEAR": 0.015625,
        "JUP": 1 / 1024,
        "BNB": 2,
    }[symbol]
    base = 256 * width
    today = START - START % DAY
    rows = [
        Bar(today - i * DAY, base, base + width, base - width, base, 10)
        for i in range(32, 1, -1)
    ]
    sign = 1 if side == "long" else -1
    close = base + sign * width * (1 + 2 * distance)
    rows.append(
        Bar(today - DAY, base, max(base, close), min(base, close), close, volume)
    )
    signal = {
        "symbol": symbol,
        "time": rows[-1].time,
        "side": side,
        "qualified": True,
        "reason": "Qualified",
        "support": 20,
        "stress_mean": 3,
        "stress_se": 1,
    }
    if symbol in gum.SYMBOLS:
        snap = gum_quote(symbol, START, close)
    else:
        point = dict(
            sample(price=close), price_feed_id={"BTC": 1, "ETH": 2, "SOL": 6}[symbol]
        )
        snap = market.parse_snapshot(POOL, {"data": [point]}, START, symbol)
    return symbol, rows, signal, snap


def candidate(*args, excluded=(), **kwargs):
    return ranking.assess(*fixture(*args, **kwargs), START, excluded=excluded)


def complete(jlp):
    return [*jlp, *(candidate(s, distance=0) for s in gum.SYMBOLS)]


class RankingTests(unittest.TestCase):
    def test_any_requested_market_can_win_on_either_side(self):
        for s in gum.SYMBOLS:
            for side in ("long", "short"):
                with self.subTest(symbol=s, side=side):
                    panel = [
                        candidate(t, side, distance=1 if t == s else 0.5)
                        for t in ranking.SYMBOLS
                    ]
                    best, _ = ranking.choose(panel)
                    self.assertEqual(
                        (best["symbol"], best["venue"], best["side"]), (s, "GUM", side)
                    )
                    self.assertNotIn("borrow_bps", best)
                    self.assertIn("funding_bps", best)

    def test_more_confirmations_beat_a_larger_breakout(self):
        btc = candidate("BTC", distance=2, volume=10)
        eth = candidate("ETH", "short")
        sol = candidate("SOL", distance=1, volume=8)
        self.assertEqual(btc["confirmations"], 3)
        self.assertFalse(btc["votes"]["volume_above_20d"])
        self.assertEqual(eth["confirmations"], 4)
        for panel in ([btc, eth, sol], [sol, btc, eth]):
            self.assertEqual(ranking.choose(complete(panel))[0], eth)

    def test_tied_votes_compare_atr_then_stressed_margin(self):
        btc = candidate("BTC", distance=0.5)
        eth = candidate("ETH", "short", distance=1)
        sol = candidate("SOL", distance=1.5)
        self.assertEqual(eth["breakout_atr"], 1)
        self.assertEqual(sol["breakout_atr"], 1.5)
        self.assertEqual(ranking.choose(complete([btc, eth, sol]))[0], sol)
        symbol, rows, signal, snap = fixture("BTC", distance=1.5)
        signal["stress_se"] = 0.5
        stronger = ranking.assess(symbol, rows, signal, snap, START)
        self.assertEqual(ranking.choose(complete([sol, eth, stronger]))[0], stronger)

    def test_tied_leaders_and_empty_shortlist_both_stay_flat(self):
        tied = [candidate(symbol) for symbol in ranking.SYMBOLS]
        self.assertEqual(ranking.choose(tied), (None, "tied leaders"))
        flat = [candidate(symbol, distance=0) for symbol in ranking.SYMBOLS]
        self.assertEqual(ranking.choose(flat), (None, "no qualifying signal"))

    def test_low_volume_bounce_against_the_trend_is_weak(self):
        symbol, rows, signal, snap = fixture(volume=5)
        # A much higher earlier plateau keeps the slow EMA above the fast one.
        rows[:11] = [Bar(b.time, 2400, 2408, 2392, 2400, 10) for b in rows[:11]]
        row = ranking.assess(symbol, rows, signal, snap, START)
        self.assertGreater(row["breakout_atr"], 0)
        self.assertLess(row["confirmations"], 3)
        self.assertFalse(row["eligible"])
        self.assertEqual(row["reason"], "weak confirmation")

    def test_complete_same_day_panel_required(self):
        btc, eth, sol = [candidate(symbol) for symbol in market.SYMBOLS]
        old = dict(sol, bar=sol["bar"] - DAY)
        for panel in ([btc, eth], [btc, eth, eth], [btc, eth, old]):
            with self.subTest(panel=panel), self.assertRaises(ValueError):
                ranking.choose(complete(panel))
        with self.assertRaises(ValueError):
            ranking.choose([btc, eth, sol])

    def test_exclude_just_exited_market_even_when_strongest(self):
        excluded = ("ETH",)
        btc = candidate("BTC", excluded=excluded)
        eth = candidate("ETH", distance=2, excluded=excluded)
        sol = candidate("SOL", "short", distance=1, excluded=excluded)
        self.assertFalse(eth["eligible"])
        self.assertEqual(ranking.choose(complete([eth, btc, sol]))[0], sol)

    def test_breakout_must_hold_but_can_extend_beyond_the_signal_close(self):
        for side, factor in (("long", 1.05), ("short", 0.95)):
            symbol, rows, signal, snap = fixture(side=side)
            mark = dict(snap, price=rows[-1].close * factor)
            self.assertTrue(
                ranking.assess(symbol, rows, signal, mark, START)["eligible"]
            )
            mark["price"] = rows[-1].open
            row = ranking.assess(symbol, rows, signal, mark, START)
            self.assertFalse(row["eligible"])
            self.assertIn("reversed", row["reason"])
            for price in (0, -1, float("nan"), float("inf"), True):
                with self.assertRaises(ValueError):
                    ranking.assess(symbol, rows, signal, dict(snap, price=price), START)

    def test_confirmations_never_override_cost_or_evidence_checks(self):
        symbol, rows, signal, snap = fixture(side="short")
        costly = dict(signal, qualified=False, reason="Target below stressed costs")
        row = ranking.assess(symbol, rows, costly, snap, START)
        self.assertEqual(row["confirmations"], 4)
        self.assertFalse(row["eligible"])
        self.assertEqual(row["reason"], costly["reason"])
        for evidence, mark in (
            (dict(signal, support=19), snap),
            (dict(signal, stress_mean=1.96), snap),
            (dict(signal, stress_se=float("nan")), snap),
            (signal, dict(snap, short_liquidity_usd=market.SIZE - 1)),
        ):
            with self.subTest(signal=evidence, snap=mark):
                self.assertFalse(
                    ranking.assess(symbol, rows, evidence, mark, START)["eligible"]
                )

    def test_signal_bound_to_its_own_symbol_and_day(self):
        symbol, rows, signal, snap = fixture()
        for evidence in (
            dict(signal, symbol="BTC"),
            dict(signal, time=signal["time"] - DAY),
        ):
            with self.subTest(signal=evidence), self.assertRaises(ValueError):
                ranking.assess(symbol, rows, evidence, snap, START)

    def test_short_history_stale_day_or_wrong_quote_invalidates_scan(self):
        symbol, rows, signal, snap = fixture()
        for bars, mark in (
            (rows[1:], snap),
            (rows + [rows[-1]._replace(time=rows[-1].time + DAY)], snap),
            (rows, dict(snap, at=START - market.MAX_AGE - 1)),
            (rows, dict(snap, at=START + 1)),
            (rows, dict(snap, symbol="SOL")),
        ):
            with self.subTest(mark=mark), self.assertRaises(ValueError):
                ranking.assess(symbol, bars, signal, mark, START)
