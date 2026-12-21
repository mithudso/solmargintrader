"""Synthetic closed-session and seam checks. No public network or local archive."""

import hashlib
import json
import unittest
from unittest.mock import MagicMock, mock_open, patch

from eth_perps import bars

TODAY = bars.CUT + 2 * bars.DAY
PAIR = "XXBTZUSD"


def tape():
    return [
        [stamp, "100", "102", "98", "101", "99", "180.12345678", 14]
        for stamp in range(bars.SINCE, TODAY + 1, bars.DAY)
    ]


def payload(rows=None):
    return {
        "error": [],
        "result": {PAIR: tape() if rows is None else rows, "last": TODAY - bars.DAY},
    }


def archive():
    return "".join(
        f"{row[0]},100,102,98,101,180.123456782,14\n" for row in tape()[: bars.OVERLAP]
    ).encode()


class DailyHistoryTests(unittest.TestCase):
    def load(self, reply):
        base = archive()
        pin = (PAIR, "XBTUSD_1440.csv", hashlib.sha256(base).hexdigest())
        with (
            patch.object(bars, "START", bars.SINCE),
            patch.dict(bars.MARKETS, {"BTC": pin}),
            patch.object(bars.Path, "open", mock_open(read_data=base)),
            patch.object(bars, "_read", return_value=reply) as read,
        ):
            result = bars.history("BTC", TODAY + 43_200)
            read.assert_called_once_with(PAIR)
            return result

    def test_ohlcv_seam_and_incomplete_day(self):
        rows = tape()
        # Extreme live prices must never enter the history.
        rows[-1][1:5] = ["100", "9000", "1", "4000"]
        rows[-2][4] = "99.25"
        series = self.load(payload(rows))
        self.assertEqual(
            [b.time for b in series], list(range(bars.SINCE, TODAY, bars.DAY))
        )
        self.assertEqual(
            series[-1], bars.Bar(TODAY - bars.DAY, 100, 102, 98, 99.25, 180.12345678)
        )
        self.assertEqual(series[0].volume, 180.123456782)

    def test_no_wrong_identity_or_stale_last_closed_marker(self):
        for reply in (
            None,
            {"error": ["rate limit"], "result": payload()["result"]},
            {"error": [], "result": {"XETHZUSD": tape(), "last": TODAY - bars.DAY}},
            {"error": [], "result": {**payload()["result"], "SOLUSD": tape()}},
            {"error": [], "result": {PAIR: tape(), "last": TODAY - 2 * bars.DAY}},
        ):
            with self.assertRaises(ValueError):
                self.load(reply)

    def test_missing_duplicate_misaligned_and_future_days(self):
        rows = tape()
        for bad in (
            rows[1:],
            rows[:-1],
            rows[:3] + rows[4:],
            rows[:3] + [rows[2]] + rows[4:],
            rows[:-1] + [[TODAY + bars.DAY, *rows[-1][1:]]],
            rows[:-2] + [[TODAY - bars.DAY + 1, *rows[-2][1:]], rows[-1]],
        ):
            with self.assertRaises(ValueError):
                self.load(payload(bad))

    def test_bad_size_trade_count_nonfinite_or_inverted_price(self):
        for field, value in (
            (1, "103"),
            (1, "1_00"),
            (2, "NaN"),
            (3, "0"),
            (4, False),
            (6, "inf"),
            (6, "0"),
            (7, 0),
            (7, True),
        ):
            rows = tape()
            rows[-2][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.load(payload(rows))

    def test_any_disagreement_in_week_of_overlap_invalidates_history(self):
        for i in range(bars.OVERLAP):
            for field, value in ((4, "100.99"), (6, "180.124")):
                rows = tape()
                rows[i][field] = value
                with self.assertRaisesRegex(ValueError, "disagree"):
                    self.load(payload(rows))

    def test_changed_archive_unknown_symbol_and_expired_seam_never_read_network(self):
        with (
            patch.object(bars.Path, "open", mock_open(read_data=archive())),
            patch.object(bars, "_read") as read,
        ):
            for symbol, now in (
                ("ETH", TODAY),
                ("SOL", TODAY),
                ("BTC", TODAY),
                ("XBT", TODAY),
                ("BTC", bars.SINCE + 720 * bars.DAY),
            ):
                with self.assertRaises(ValueError):
                    bars.history(symbol, now)
            read.assert_not_called()

    def test_fixed_public_get_and_invalid_response_handling(self):
        reply = MagicMock()
        reply.status = 200
        reply.headers.get_content_type.return_value = "application/json"
        reply.read.return_value = json.dumps(payload()).encode()
        with patch.object(bars, "HTTPSConnection") as connection:
            client = connection.return_value
            client.getresponse.return_value.__enter__.return_value = reply
            self.assertEqual(bars._read(PAIR), payload())
            connection.assert_called_once_with("api.kraken.com", timeout=8)
            client.request.assert_called_once_with(
                "GET", f"/0/public/OHLC?pair={PAIR}&interval=1440&since={bars.SINCE}"
            )
            for code, raw in (
                (302, b"{}"),
                (200, b'{"result":{},"result":{}}'),
                (200, b" " * (256 * 1024 + 1)),
            ):
                reply.status, reply.read.return_value = code, raw
                with self.assertRaises(ValueError):
                    bars._read(PAIR)
            self.assertEqual(client.close.call_count, 4)
