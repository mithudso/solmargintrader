"""Closed-bar and transport checks with synthetic Coinbase pages."""

import json
import unittest
from threading import Event
from unittest.mock import patch

import pandas as pd

from research.opportunities import sniper_market as market

END = 20000 * 86400


def page(step=300, size=350):
    # Coinbase sends newest first. Include the still-developing candle.
    return [[END - i * step, 9, 12, 10, 11, i + 1] for i in range(size)]


def hourly(symbol, step, before=None):
    if before is None:
        return page(step, 301)
    offset = (END - before) // step
    return [[before - i * step, 9, 12, 10, 11, offset + i + 1] for i in range(286)]


class MarketTests(unittest.TestCase):
    def setUp(self):
        clock = self.enterContext(patch.object(market, "time"))
        self.now = clock.time
        self.now.return_value = END + 10
        self.fetch = self.enterContext(patch.object(market, "_candles"))
        self.fetch.side_effect = lambda symbol, step, before=None: page(step, 301)

    def test_utc_open_index_and_coinbase_order(self):
        for asset, step, peer in (("SOL", 300, "BTC"), ("BTC", 3600, "ETH")):
            data = market.load_market(asset, step)
            self.assertEqual(list(data), [asset, peer])
            frame = data[asset]
            self.assertEqual(
                frame.iloc[-1].to_dict(),
                {"open": 10, "high": 12, "low": 9, "close": 11, "volume": 2},
            )
            expected = pd.to_datetime(
                range(END - 300 * step, END, step), unit="s", utc=True
            )
            self.assertTrue(frame.index.equals(expected))
            self.assertTrue(frame.index.equals(data[peer].index))

    def test_only_selected_hourly_series_has_four_earlier_pages(self):
        self.fetch.side_effect = hourly
        data = market.load_market("SOL", 3600)
        selected, peer = data["SOL"], data["BTC"]
        expected = pd.to_datetime(
            range(END - 1440 * 3600, END, 3600), unit="s", utc=True
        )
        self.assertTrue(selected.index.equals(expected))
        self.assertTrue(peer.index.equals(expected[-300:]))
        self.assertEqual(selected.volume.tolist(), list(range(1441, 1, -1)))
        self.assertEqual(self.fetch.call_count, 6)
        self.assertEqual(
            {c.args for c in self.fetch.call_args_list if len(c.args) == 3},
            {("SOL", 3600, END - n * 3600) for n in (300, 585, 870, 1155)},
        )

    def test_earlier_timeout_gap_zero_or_conflict_preserves_recent_bars(self):
        def incomplete(symbol, step, before=None):
            rows = hourly(symbol, step, before)
            if before == END - 585 * step:
                if problem == "timeout":
                    raise TimeoutError
                if problem == "conflict":
                    rows[0][4] = 10
                if problem == "gap":
                    del rows[9]
                if problem == "zero":
                    rows[9][-1] = 0
            return rows

        self.fetch.side_effect = incomplete
        for problem, size in (
            ("timeout", 585),
            ("conflict", 585),
            ("gap", 593),
            ("zero", 593),
        ):
            with self.subTest(problem=problem):
                result = market.load_market("SOL", 3600)["SOL"]
                self.assertEqual(len(result), size)
                self.assertEqual(result.iloc[0].volume, size + 1)
                self.assertEqual(result.iloc[-1].volume, 2)

    def test_hourly_budget_does_not_wait_for_slow_older_pages(self):
        release = Event()

        def blocked(symbol, step, before=None):
            if before is not None:
                release.wait(2)
            return hourly(symbol, step, before)

        self.fetch.side_effect = blocked
        try:
            with patch.object(market, "monotonic", side_effect=[0, 1, 2, 14, 14]):
                selected = market.load_market("SOL", 3600)["SOL"]
        finally:
            release.set()
        self.assertEqual(len(selected), 300)

    def test_daily_panel_deduplicates_and_omits_bad_peers(self):
        panel = {"BTC", "ETH", "SOL", "LTC", "LINK"}
        self.assertEqual(set(market.load_market("SOL", 86400)), panel)
        self.assertEqual(self.fetch.call_count, 5)

        def partial(symbol, step):
            if symbol == "ETH":
                raise TimeoutError
            if symbol == "LTC":
                return page(step)[2:]
            return page(step)

        self.fetch.side_effect = partial
        self.assertEqual(
            set(market.load_market("XRP", 86400)), {"XRP", "BTC", "SOL", "LINK"}
        )

    def test_common_tail_stops_at_gaps_and_zero_volume(self):
        selected, peer = page(), page()
        del selected[128]
        peer[102][-1] = 0
        self.fetch.side_effect = lambda symbol, step: (
            selected if symbol == "SOL" else peer
        )
        data = market.load_market("SOL", 300)
        self.assertEqual(len(data["SOL"]), 101)
        self.assertTrue(data["SOL"].index.equals(data["BTC"].index))
        self.assertEqual(data["BTC"].iloc[0].volume, 102)
        peer[100][-1] = 0
        data = market.load_market("SOL", 300)
        self.assertEqual(list(data), ["SOL"])
        self.assertEqual(len(data["SOL"]), 127)

    def test_bad_selected_cannot_fall_back_to_peer_or_previous_close(self):
        for invalid in ([], {}, page()[2:], page(size=100), page() + [page()[1]]):
            self.fetch.side_effect = lambda symbol, step, invalid=invalid: (
                invalid if symbol == "SOL" else page()
            )
            with self.assertRaises(ValueError):
                market.load_market("SOL", 300)
        for field, value in (
            (0, END + 300),
            (0, END - 299),
            (0, 0),
            (1, 11),
            (2, 10),
            (3, True),
            (4, "11"),
            (5, 0),
            (5, -1),
            (5, float("nan")),
            (5, float("inf")),
            (5, 10**400),
        ):
            rows = page()
            rows[1][field] = value
            self.fetch.side_effect = lambda symbol, step, rows=rows: rows
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                market.load_market("SOL", 300)

    def test_invalid_input_never_reaches_transport(self):
        for asset in (None, "btc", "A" * 13, "", "1INCH", "SOL\n", "SOL?x", "SOL/USD"):
            with self.assertRaises(ValueError):
                market.load_market(asset, 300)
        for step in (True, 300.0, 60, "300"):
            with self.assertRaises(ValueError):
                market.load_market("SOL", step)
        self.fetch.assert_not_called()

    def test_rejects_page_that_becomes_stale_during_load(self):
        self.now.side_effect = (END + 299, END + 300)
        with self.assertRaisesRegex(ValueError, "bar closed"):
            market.load_market("SOL", 300)


class PublicPageTests(unittest.TestCase):
    @patch.object(market, "HTTPSConnection")
    def test_fixed_public_read_and_response_limits(self, connect):
        conn = connect.return_value
        reply = conn.getresponse.return_value.__enter__.return_value
        reply.status = 200
        reply.read.return_value = json.dumps(page()).encode()
        self.assertEqual(market._candles("SOL", 300), page())
        connect.assert_called_once_with("api.exchange.coinbase.com", timeout=8)
        self.assertEqual(
            conn.request.call_args.args,
            ("GET", "/products/SOL-USD/candles?granularity=300"),
        )
        conn.close.assert_called_once()
        market._candles("SOL", 3600, END)
        self.assertEqual(
            conn.request.call_args.args,
            (
                "GET",
                f"/products/SOL-USD/candles?granularity=3600&start={END - 285 * 3600}&end={END}",
            ),
        )
        for status, body in (
            (302, b"[]"),
            (429, b"[]"),
            (200, b"x"),
            (200, b"[]" + b" " * 2**20),
        ):
            reply.status, reply.read.return_value = status, body
            with self.assertRaisesRegex(
                ValueError, "SOL-USD Coinbase data unavailable"
            ):
                market._page("SOL", 300, END)
        connect.side_effect = TimeoutError("untrusted detail")
        with self.assertRaisesRegex(ValueError, "^SOL-USD Coinbase data unavailable$"):
            market._page("SOL", 300, END)
