"""Offline Kraken public adapter checks, including inclusive REST cursor behavior."""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from email.utils import formatdate
from unittest.mock import MagicMock, patch

from research.opportunities import kraken_walk_feed as feed

NOW = 1797622615
BAR = NOW // feed.BAR * feed.BAR
SYMBOLS = {"XBTUSD": "XXBTZUSD", "ETHUSD": "XETHZUSD", "SOLUSD": "SOLUSD"}


def tick(n, stamp=NOW - 1):
    return ["100.0", "0.5", stamp, "s", "m", "", n]


def candles():
    return [
        [BAR - i * feed.BAR, "100", "102", "98", "101" if i else "999", "100", "50", 30]
        for i in reversed(range(feed.HISTORY + 1))
    ]


def depth():
    return {
        "bids": [["100.0", "1", NOW - 1], ["99.9", "3", NOW - 300]],
        "asks": [["100.1", "1", NOW - 2]],
    }


class PublicSnapshot(unittest.TestCase):
    def setUp(self):
        self.pages = []
        self.status = "online"
        self.instant = NOW
        self.resync = False
        self.last = str((NOW - 1) * 10**9)
        self.terms = {
            symbol: {
                "altname": pair,
                "ordermin": size,
                "tick_size": "0.1" if pair == "XBTUSD" else "0.01",
                "lot_decimals": 8,
                "cost_decimals": 5,
                "costmin": "0.5",
                "status": "online",
            }
            for (pair, symbol), size in zip(
                SYMBOLS.items(), ("0.00006", "0.002", "0.05"), strict=True
            )
        }
        self.enterContext(patch.object(feed.time, "time", return_value=NOW))
        self.enterContext(patch.object(feed.time, "sleep"))
        self.enterContext(patch.object(feed, "_get", side_effect=self.public))

    def public(self, route, **params):
        if route == "SystemStatus":
            return {
                "status": self.status,
                "timestamp": datetime.fromtimestamp(self.instant, UTC).isoformat(),
            }
        if route == "AssetPairs":
            return self.terms
        symbol = SYMBOLS[params["pair"]]
        if route == "OHLC":
            self.assertEqual(params["interval"], 240)
            return {symbol: candles()}
        if route == "Depth":
            return {symbol: depth()}
        self.assertEqual(route, "Trades")
        self.pages.append(params)
        if "since" in params:
            self.assertEqual(params["since"], self.last)
            rows = (
                [tick(10), tick(11)]
                if not self.resync
                else [tick(i) for i in range(10, 1010)]
            )
        else:
            self.assertEqual(params["count"], 1)
            rows = [tick(1020 if self.resync else 10)]
        return {symbol: rows, "last": self.last}

    def test_cursors_allow_tied_times_and_filter_inclusive_print(self):
        first = feed.fetch({}, signals=True)
        self.assertTrue(first["gap"])
        self.assertEqual(set(first["books"]), {"BTC", "ETH", "SOL"})
        for coin, history in first["closes"].items():
            self.assertEqual(history[-1], [BAR - feed.BAR, 101])
            self.assertEqual(len(history), feed.HISTORY)
            self.assertEqual(first["books"][coin]["asks"], [[100.1, 1.0]])
        again = feed.fetch(first["cursors"], signals=False)
        self.assertFalse(again["gap"])
        self.assertNotIn("closes", again)
        self.assertEqual(again["trades"]["ETH"], [[NOW - 1, 100.0, 0.5, "s", 11]])
        self.assertEqual(again["cursors"]["BTC"], self.last + ":11")
        third = feed.fetch(again["cursors"], signals=False)
        self.assertFalse(third["gap"])
        self.assertEqual(third["trades"]["BTC"], [])
        json.dumps(third, allow_nan=False)

    def test_full_page_discards_stale_backlog_and_reanchors(self):
        start = feed.fetch({}, signals=False)
        self.resync = True
        reset = feed.fetch(start["cursors"], signals=False)
        self.assertTrue(reset["gap"])
        self.assertEqual(reset["cursors"]["SOL"], self.last + ":1020")
        self.assertEqual(len(self.pages), 9)
        self.assertTrue(feed._prints([tick(15)], self.last, 11, NOW)[2])

    def test_offline_stale_or_changed_market(self):
        for status, instant in (
            ("post_only", NOW),
            ("online", NOW - 50),
            ("online", NOW + 1),
        ):
            self.status, self.instant = status, instant
            with self.assertRaises(ValueError):
                feed.fetch({}, signals=False)
        self.status, self.instant = "online", NOW
        self.terms["SOLUSD"]["tick_size"] = "0.1"
        with self.assertRaisesRegex(ValueError, "terms changed"):
            feed.fetch({}, signals=True)

    def test_invalid_or_reversed_trade_data(self):
        for rows in (
            [tick(10, NOW + 2)],
            [tick(9)],
            [tick(11), tick(10)],
            [tick(11), tick(11)],
        ):
            with self.assertRaises(ValueError):
                feed._prints(rows, self.last, 10, NOW)

    def test_candle_hole_rejects_history(self):
        rows = candles()
        rows[15][0] -= feed.BAR
        with self.assertRaisesRegex(ValueError, "discontinuous"):
            feed._closes(rows, BAR)

    def test_reject_bad_books(self):
        for row in ([99, 1, NOW], [110, 0, NOW], ["nan", 1, NOW], [105, 1, NOW + 1]):
            with self.assertRaises(ValueError):
                feed._book(dict(depth(), asks=[row]), NOW)
        with self.assertRaises(ValueError):
            feed._book(depth(), NOW + 60)
        with self.assertRaises(ValueError):
            feed._book(dict(depth(), asks=[]), NOW)


class Transport(unittest.TestCase):
    def test_only_public_gets_fresh_and_no_exchange_error(self):
        with (
            patch.object(feed, "build_opener") as builder,
            patch.object(feed.time, "time", return_value=NOW),
        ):
            api = builder.return_value.open
            response = MagicMock(
                status=200, headers={"Date": formatdate(NOW, usegmt=True)}
            )
            api.return_value.__enter__.return_value = response
            with self.assertRaises(ValueError):
                feed._get("AddOrder")
            api.assert_not_called()
            response.read.return_value = b'{"error": ["EGeneral:Rate limit exceeded"]}'
            with self.assertRaisesRegex(ValueError, "rejected"):
                feed._get("Depth", pair="SOLUSD")
            api.assert_called_once_with(
                "https://api.kraken.com/0/public/Depth?pair=SOLUSD", timeout=8
            )
            response.read.return_value = b'{"error": [], "result": {}}'
            response.headers["Date"] = formatdate(NOW - 120, usegmt=True)
            with self.assertRaisesRegex(ValueError, "stale"):
                feed._get("SystemStatus")
