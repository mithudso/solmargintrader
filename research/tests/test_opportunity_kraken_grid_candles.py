"""Offline checks of the public-only grid candle adapter."""

from __future__ import annotations

import json
import unittest
from email.utils import formatdate
from unittest.mock import MagicMock, call, patch

from research.opportunities import kraken_grid_candles as feed

H = feed.HOUR
NOW = 1_797_667_200


def candle(stamp: int) -> list:
    return [stamp, "2.29", "2.34", "2.25", "2.31", "2.30", "0.00000019", 2]


def page(symbol: str = "BCHUSD") -> dict:
    return {
        symbol: [candle(NOW - 2 * H), candle(NOW - H), candle(NOW)],
        "last": NOW - H,
    }


class PublicGridFeed(unittest.TestCase):
    def test_final_bar_is_dropped_and_exact_units_preserved(self):
        raw = page()
        raw["BCHUSD"][-1][1:] = [None] * 7
        self.assertEqual(
            feed._closed("BCH", raw, NOW),
            {NOW - 2 * H: [229, 234, 225, 231, 19], NOW - H: [229, 234, 225, 231, 19]},
        )

    def test_gaps_and_zero_trade_hours_are_absent(self):
        raw = page()
        raw["BCHUSD"].insert(0, candle(NOW - 4 * H))
        raw["BCHUSD"][1][6:] = ["0", 0]
        self.assertEqual(list(feed._closed("BCH", raw, NOW)), [NOW - 4 * H, NOW - H])

    def test_pair_cursor_and_final_hour_must_agree(self):
        for raw in (
            page("XLTCZUSD"),
            page() | {"last": NOW},
            page() | {"XLTCZUSD": []},
            page() | {"BCHUSD": []},
            page() | {"last": float(NOW - H)},
        ):
            with self.subTest(keys=raw.keys()), self.assertRaises(ValueError):
                feed._closed("BCH", raw, NOW)
        for current in (NOW - H, NOW + H):
            with self.subTest(current=current), self.assertRaises(ValueError):
                feed._closed("BCH", page(), current)

    def test_bad_bar_rejects_whole_snapshot(self):
        for index, value in (
            (0, NOW - 2 * H),
            (0, NOW - 3 * H),
            (0, NOW - 1),
            (0, True),
            (0, float(NOW - H)),
            (1, "NaN"),
            (1, "2.291"),
            (1, 2.29),
            (1, "-1"),
            (2, "2.30"),
            (3, "0"),
            (3, "2.30"),
            (4, "2.35"),
            (4, "Infinity"),
            (6, "0.000000001"),
            (6, "1000000000000000000"),
            (6, "0"),
            (7, 0),
            (7, -1),
            (7, True),
        ):
            raw = page()
            raw["BCHUSD"][1][index] = value
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                feed._closed("BCH", raw, NOW)

    def test_only_fixed_public_urls_and_server_time(self):
        now = NOW + 55
        requests = []

        def request(url: str, timeout: int):
            requests.append((url, timeout))
            result = (
                page()
                if "BCHUSD" in url
                else page("XLTCZUSD")
                if "LTCUSD" in url
                else {"unixtime": now}
            )
            response = MagicMock(
                status=200, headers={"Date": formatdate(now, usegmt=True)}
            )
            response.__enter__.return_value = response
            response.read.return_value = json.dumps(
                {"error": [], "result": result}
            ).encode()
            return response

        with (
            patch.object(feed, "build_opener") as opener,
            patch.object(feed.time, "time", return_value=now),
            patch.object(feed.time, "sleep") as sleep,
        ):
            opener.return_value.open.side_effect = request
            actual = feed.fetch()
        self.assertEqual(
            requests,
            [
                ("https://api.kraken.com/0/public/OHLC?pair=BCHUSD&interval=60", 8),
                ("https://api.kraken.com/0/public/OHLC?pair=LTCUSD&interval=60", 8),
                ("https://api.kraken.com/0/public/Time", 8),
            ],
        )
        self.assertEqual(sleep.call_args_list, [call(1), call(1)])
        self.assertEqual(set(actual), {"BCH", "LTC"})
        self.assertEqual(actual["BCH"], actual["LTC"])

    def test_stale_clock_or_missing_server_time_rejects_entire_read(self):
        for clock in (
            {},
            {"unixtime": NOW - 60},
            {"unixtime": True},
            {"unixtime": NOW + 60},
        ):
            with (
                self.subTest(clock=clock),
                patch.object(
                    feed, "_read", side_effect=[page(), page("XLTCZUSD"), clock]
                ),
                patch.object(feed.time, "time", return_value=NOW),
                patch.object(feed.time, "sleep"),
                self.assertRaisesRegex(ValueError, "server clock"),
            ):
                feed.fetch()

    def test_throttle_aborts_without_retry(self):
        with (
            patch.object(feed, "build_opener") as opener,
            patch.object(feed.time, "time", return_value=NOW),
        ):
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.headers = {"Date": formatdate(NOW, usegmt=True)}
            response.read.return_value = b'{"error":["EAPI:Rate limit exceeded"]}'
            with self.assertRaisesRegex(ValueError, "rejected"):
                feed.fetch()
            opener.return_value.open.assert_called_once()
