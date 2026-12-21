"""Offline checks for public JLP inputs and hypothetical position valuation."""

import json
import math
import unittest
from email.utils import formatdate
from unittest.mock import MagicMock, patch

from eth_perps import market

START = 1_798_890_000
POOL = {
    "longAvailableLiquidity": "20000000.00",
    "shortAvailableLiquidity": "20000000.00",
    "longBorrowRatePercent": "0.0012",
    "shortBorrowRatePercent": "0.0005",
    "openFeePercent": "0.06",
    "maxPriceImpactFeePercent": "0.94",
}


def sample(seconds=0, price=2000):
    return {
        "price_feed_id": 2,
        "feed_update_timestamp": START * 1_000_000 + round(seconds * 1_000_000),
        "price": round(price * 1e8),
        "exponent": -8,
    }


def quote(seconds=0, price=2000, *history):
    rows = [sample(seconds, price), *history]
    return market.parse_snapshot(POOL, {"data": rows}, START + int(seconds))


class PublicMarketTests(unittest.TestCase):
    @patch.object(market.time, "time", return_value=START + 1)
    @patch.object(market, "HTTPSConnection")
    def test_only_two_bounded_public_gets(self, https, _time):
        response = https.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.headers.get_content_type.return_value = "application/json"
        response.getheader.return_value = formatdate(START, usegmt=True)
        response.read.side_effect = [
            json.dumps(POOL).encode(),
            json.dumps({"data": [sample()]}).encode(),
        ]
        snap = market.snapshot()
        self.assertEqual(snap["symbol"], "ETH")
        self.assertEqual(snap["at"], START)
        self.assertEqual(snap["price"], 2000)
        self.assertEqual(snap["long_borrow_bps"], 0.12)
        self.assertEqual(snap["short_borrow_bps"], 0.05)
        self.assertEqual(https.call_count, 2)
        for call in https.call_args_list:
            self.assertEqual(call.args, ("perps-api.jup.ag",))
            self.assertLessEqual(call.kwargs["timeout"], 5)
        calls = https.return_value.request.call_args_list
        self.assertEqual([call.args[0] for call in calls], ["GET", "GET"])
        self.assertEqual(
            calls[0].args[1],
            "/v1/pool-info?mint=7vfCXTUXx5WJV5JADk17DUJ4ksgau7utNKj4b963voxs",
        )
        self.assertEqual(
            calls[1].args[1],
            f"/v1/pyth/fixed_rate%40200ms/prices?feedId=2&fromMs={(START - 10) * 1000}&toMs={START * 1000}",
        )
        self.assertEqual(https.return_value.close.call_count, 2)
        for call in response.read.call_args_list:
            self.assertLessEqual(call.args[0], 65_537)

    @patch.object(market.time, "time", return_value=START + 1)
    def test_jlp_only_mints_and_feeds(self, _time):
        self.assertEqual(market.SYMBOLS, ("BTC", "ETH", "SOL"))
        for symbol, feed, mint in [
            ("BTC", 1, "3NZ9JMVBmGAqocybic2c7LQCJScmgsAZ6vQqTDzcqmJh"),
            ("ETH", 2, "7vfCXTUXx5WJV5JADk17DUJ4ksgau7utNKj4b963voxs"),
            ("SOL", 6, "So11111111111111111111111111111111111111112"),
        ]:
            row = {**sample(), "price_feed_id": feed}
            with (
                self.subTest(symbol=symbol),
                patch.object(
                    market, "_read", side_effect=[POOL, {"data": [row]}]
                ) as read,
            ):
                snap = market.snapshot(symbol)
                self.assertEqual(snap["symbol"], symbol)
                self.assertEqual(
                    read.call_args_list[0].args[0], f"/v1/pool-info?mint={mint}"
                )
                self.assertIn(f"?feedId={feed}&", read.call_args_list[1].args[0])
                wrong = {**sample(-1), "price_feed_id": 1 if feed != 1 else 2}
                with self.assertRaises(ValueError):
                    market.parse_snapshot(POOL, {"data": [wrong, row]}, START, symbol)
                with self.assertRaises(ValueError):
                    market.parse_snapshot(
                        {**POOL, "mint": "wrong"}, {"data": [row]}, START, symbol
                    )

    @patch.object(market, "_read")
    def test_unsupported_markets_never_fetch_or_open(self, read):
        for symbol in ("ZEC", "HYPE", "eth", "", None, []):
            with self.subTest(symbol=symbol):
                with self.assertRaises(ValueError):
                    market.snapshot(symbol)
                with self.assertRaises(ValueError):
                    market.open_position("short", {**quote(), "symbol": symbol})
        read.assert_not_called()

    def test_response_rejections(self):
        for status, age, data in [
            (302, 0, b"{}"),
            (200, 60, b"{}"),
            (200, -60, b"{}"),
            (200, 0, b'{"a":1,"a":2}'),
            (200, 0, b"{}" + b" " * 65536),
        ]:
            with self.subTest(status=status, age=age, size=len(data)):
                response = MagicMock()
                response.status = status
                response.getheader.return_value = formatdate(START - age, usegmt=True)
                response.headers.get_content_type.return_value = "application/json"
                response.read.return_value = data
                with (
                    patch.object(market, "HTTPSConnection") as https,
                    patch.object(market.time, "time", return_value=START),
                ):
                    https.return_value.getresponse.return_value.__enter__.return_value = response
                    with self.assertRaises(ValueError):
                        market.snapshot()
                    https.return_value.close.assert_called_once()

    def test_oracle_and_fee_validation(self):
        for rows in [
            [],
            [sample(-13)],
            [sample(1)],
            [sample(price=0)],
            [sample()] * 151,
            [sample(), sample(price=2001)],
            [{**sample(), "price_feed_id": 1}],
            [{**sample(), "exponent": -100}],
            [{**sample(), "price": True}],
        ]:
            with self.subTest(row=rows[:1]), self.assertRaises(ValueError):
                market.parse_snapshot(POOL, {"data": rows}, START)
        for field, bad in [
            ("openFeePercent", "0.05"),
            ("maxPriceImpactFeePercent", "0.95"),
            ("shortBorrowRatePercent", -1),
            ("shortBorrowRatePercent", "NaN"),
            ("longAvailableLiquidity", math.inf),
            ("longBorrowRatePercent", None),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                market.parse_snapshot({**POOL, field: bad}, {"data": [sample()]}, START)


class PositionTests(unittest.TestCase):
    def test_all_markets_both_sides_and_cross_symbol_rejection(self):
        for symbol, feed, price in [
            ("BTC", 1, 45_000),
            ("ETH", 2, 1500),
            ("SOL", 6, 60),
        ]:
            row = {**sample(price=price), "price_feed_id": feed}
            start = market.parse_snapshot(POOL, {"data": [row]}, START, symbol)
            for side, sign in (("long", 1), ("short", -1)):
                with self.subTest(symbol=symbol, side=side):
                    opened = market.open_position(side, start)
                    self.assertEqual(opened["symbol"], symbol)
                    # Each market pays the 1 bp minimum on $100. Only longs
                    # convert USDC into the underlying, reducing their margin.
                    distance = 0.0965 if side == "long" else 0.0966
                    self.assertAlmostEqual(
                        opened["liquidation"], opened["entry"] * (1 - sign * distance)
                    )
                    tick = {
                        **sample(5, price * (1 + sign * 0.01)),
                        "price_feed_id": feed,
                    }
                    next_quote = market.parse_snapshot(
                        POOL, {"data": [tick]}, START + 5, symbol
                    )
                    marked = market.mark(opened, next_quote)
                    self.assertEqual(marked["symbol"], symbol)
                    self.assertGreater(marked["net_usd"], 0)
                    for other in market.SYMBOLS:
                        if other != symbol:
                            with self.assertRaisesRegex(ValueError, "symbols differ"):
                                market.mark(opened, {**next_quote, "symbol": other})

    def test_legacy_untagged_positions_are_eth_only(self):
        old = quote()
        del old["symbol"]
        opened = market.open_position("long", old)
        self.assertEqual(opened.pop("symbol"), "ETH")
        self.assertEqual(market.mark(opened, quote(5))["symbol"], "ETH")
        with self.assertRaisesRegex(ValueError, "symbols differ"):
            market.mark(opened, {**quote(5), "symbol": "BTC"})

    def test_flat_price_costs_and_liquidation_distances(self):
        long = market.open_position("long", quote())
        short = market.open_position("short", quote())
        for position in (long, short):
            self.assertEqual(position["leverage"], 10)
            self.assertEqual(position["size_usd"], 100)
            self.assertEqual(position["collateral_usd"], 10)
            self.assertFalse(position["liquidated"])
            self.assertFalse(position["stress_liquidated"])
            self.assertLess(position["stress_net_usd"], position["net_usd"])
        self.assertAlmostEqual(long["entry"], 2001)
        self.assertAlmostEqual(short["entry"], 1999)
        self.assertAlmostEqual(long["exit"], 1999)
        self.assertAlmostEqual(short["exit"], 2001)
        # $0.07 × 2 base + linear, $0.02 network, $0.20 maintenance.
        # Long converts $10 in and the remaining collateral plus PnL out.
        self.assertAlmostEqual(
            long["net_usd"], (9.99 - 0.14 - 200 / 2001) * 0.999 - 10.02
        )
        self.assertAlmostEqual(short["net_usd"], -0.16 - 200 / 1999)
        self.assertAlmostEqual(short["stress_net_usd"], -2.02 - 200 / 1999)
        self.assertAlmostEqual(long["liquidation"], 2001 * (1 - 0.0965))
        self.assertAlmostEqual(short["liquidation"], 1999 * (1 + 0.0966))

    def test_sides_and_persistence(self):
        for side, winning, losing in [("long", 2100, 1900), ("short", 1900, 2100)]:
            original = market.open_position(side, quote())
            position = json.loads(json.dumps(original, allow_nan=False))
            self.assertGreater(market.mark(position, quote(5, winning))["net_usd"], 0)
            self.assertLess(market.mark(position, quote(5, losing))["net_usd"], 0)
            self.assertEqual(position, original)

    def test_time_weighted_carry_and_gap(self):
        start = market.open_position("short", quote())
        changed = market.mark(start, {**quote(30), "short_borrow_bps": 0.25})
        after = market.mark(changed, quote(40))
        self.assertEqual(after["gap_s"], 0)
        carry = 100 * 0.0001 * (30 * 0.05 + 10 * 0.25) / 3600
        self.assertAlmostEqual(after["carry_usd"], carry)
        self.assertAlmostEqual(start["net_usd"] - after["net_usd"], carry)
        self.assertAlmostEqual(
            start["stress_net_usd"] - after["stress_net_usd"], 2 * carry
        )
        self.assertLess(after["liquidation"], start["liquidation"])
        gap = market.mark(after, {**quote(3640), "short_borrow_bps": 0.3})
        self.assertEqual(gap["gap_s"], 3600)
        self.assertEqual(gap["worst_gap_s"], 3600)
        self.assertAlmostEqual(gap["carry_usd"], carry + 0.003)
        self.assertEqual(market.mark(gap, quote(3645))["gap_s"], 3600)

    def test_intraperiod_liquidation_is_permanent(self):
        for side, crash in [("long", 1800), ("short", 2200)]:
            pos = market.open_position(side, quote(0.4, 2000, sample(0.2, crash)))
            safe = market.mark(pos, quote(1, 2000, sample(0.2, crash)))
            self.assertFalse(safe["liquidated"])
            failed = market.mark(safe, quote(5.8, 2000, sample(5.4, crash)))
            self.assertTrue(failed["liquidated"])
            self.assertTrue(failed["stress_liquidated"])
            self.assertAlmostEqual(failed["net_usd"], -10.01)
            self.assertEqual(failed["exit"], failed["liquidation"])
            recovered = market.mark(failed, quote(10))
            self.assertTrue(recovered["liquidated"])
            self.assertEqual(recovered["net_usd"], failed["net_usd"])

    def test_stress_can_breach_before_baseline(self):
        for side, stressed in [("long", 1820), ("short", 2180)]:
            pos = market.open_position(side, quote())
            after = market.mark(pos, quote(5, stressed))
            self.assertTrue(after["stress_liquidated"])
            self.assertFalse(after["liquidated"])
            self.assertTrue(market.mark(after, quote(10))["stress_liquidated"])

    def test_rejects_inconsistent_position_or_quote(self):
        pos = market.open_position("long", quote())
        for field, value in [
            ("size_usd", 11),
            ("leverage", 1.1),
            ("side", "buy"),
            ("entry", math.nan),
            ("carry_usd", -1),
            ("borrow_bps", 1e9),
            ("liquidated", 1),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                market.mark({**pos, field: value}, quote(5))
        for bad in [
            quote(-1),
            {**quote(5), "price": 2001},
            {**quote(5), "samples": [[1, False]]},
        ]:
            with self.assertRaises(ValueError):
                market.mark(pos, bad)
        with self.assertRaises(ValueError):
            market.open_position("long", {**quote(), "long_liquidity_usd": 99})
        with self.assertRaises(ValueError):
            market.open_position("flat", quote())
