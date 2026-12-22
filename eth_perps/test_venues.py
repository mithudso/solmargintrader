"""Offline public venue and paper payout tests. No wallets or real orders."""

import json
import unittest
from email.utils import formatdate
from unittest.mock import patch

from eth_perps import bars, gum, market, venues
from eth_perps.test_gum import HOUR, row
from eth_perps.test_market import POOL


def listing(symbol="ETH", feed=2, **overrides):
    return {
        "symbol": symbol,
        "feedId": feed,
        "address": "X" * 44,
        "closed": False,
        "closeOnly": False,
        "closesAt": None,
        "maxMarketOi": "400000000000",
        "maxPositionOi": "100000000000",
        "longOi": "0",
        "shortOi": "0",
        **overrides,
    }


def yolo(*markets, **overrides):
    return {
        "markets": list(markets),
        "paused": False,
        "minMargin": "5000000",
        "fees": {"closeFeePpm": 100, "winFeePpm": 30000},
        "winFeeTiers": [
            {"aboveBps": i * 10000, "ppm": r * 10000}
            for i, r in [(3, 4), (5, 5), (7, 6)]
        ],
        "maxWinMultiple": 30,
        "liquidationBufferBps": 2,
        "maxHoldSecs": 86400,
        **overrides,
    }


def ticks(feed=2, at=HOUR, price=100):
    return {
        "data": [
            {
                "price_feed_id": feed,
                "price": price * 10**8,
                "feed_update_timestamp": at * 10**6,
                "exponent": -8,
            }
        ]
    }


def contract(**params):
    with patch.object(market, "_read", return_value=yolo(listing(), **params)):
        return venues._yolo_catalog()["1000x:ETH"]


def snapshot(spec):
    return venues._quoted(
        spec, market._parse_samples(ticks(), HOUR, "ETH", 2), {spec["market"]: spec}
    )


@patch.object(venues.time, "time", return_value=HOUR)
class CatalogTests(unittest.TestCase):
    def test_separate_tickers_and_market_failure_isolation(self, _clock):
        listings = [
            dict(row(), symbol="ETH", pubkey="A" * 43),
            dict(row(), symbol="SNDK", pubkey="B" * 43),
            dict(row(), symbol="BNB", status="paused", pubkey="C" * 43),
            dict(row(), symbol="BTC", pubkey="D" * 43),
            dict(row(), symbol="BTC", pubkey="E" * 43),
            dict(row(), symbol="../invalid", pubkey="E" * 43),
        ]
        data = yolo(
            listing(),
            listing("SPY", 1398, closed=True),
            listing("ANT", 4040, closeOnly=True),
            listing("NVDA", 1314, closesAt=HOUR),
            listing("SOL", 6),
            listing("SOL", 999),
            listing("ALT", True),
        )
        with (
            patch.object(gum, "_read", return_value=listings),
            patch.object(market, "_read", return_value=data),
        ):
            catalog = venues.catalog()
        self.assertEqual(
            set(catalog),
            {
                "JLP:SOL",
                "JLP:BTC",
                "JLP:ETH",
                "GUM:ETH",
                "GUM:SNDK",
                "GUM:BNB",
                "1000x:ETH",
                "1000x:ANT",
                "1000x:SPY",
                "1000x:NVDA",
            },
        )
        for key in ("JLP:ETH", "GUM:ETH", "1000x:ETH"):
            self.assertEqual(catalog[key]["symbol"], "ETH")
            self.assertTrue(catalog[key]["tradable"])
        for key in ("1000x:ANT", "1000x:SPY", "1000x:NVDA", "GUM:BNB"):
            self.assertFalse(catalog[key]["tradable"])
        with (
            patch.object(gum, "_read", side_effect=ValueError),
            patch.object(market, "_read", return_value=data),
        ):
            self.assertIn("1000x:SPY", venues.catalog())
        with (
            patch.object(gum, "_read", return_value=listings),
            patch.object(market, "_read", side_effect=ValueError),
        ):
            self.assertIn("GUM:SNDK", venues.catalog())

    def test_single_venue_read_and_identity_checks(self, _clock):
        listings = [dict(row(), symbol=s, pubkey="A" * 43) for s in ("ETH", "SOL")]
        data = yolo(listing(), listing("NEAR", 27))

        def read(path, *, yolo):
            self.assertTrue(yolo)
            if path == "/markets":
                return data
            self.assertTrue(path.startswith("/pyth/fixed_rate%40200ms/prices?feedId="))
            return ticks()  # deliberately incorrect for NEAR

        with (
            patch.object(gum, "_read", return_value=listings) as gum_read,
            patch.object(
                gum, "_funding", side_effect=lambda s: (0, HOUR) if s == "SOL" else None
            ),
            patch.object(market, "_read", side_effect=read) as yolo_read,
            patch.object(
                market,
                "snapshot",
                return_value=market.parse_snapshot(POOL, ticks(), HOUR),
            ),
        ):
            catalog = venues.catalog()
            gum_read.reset_mock()
            yolo_read.reset_mock()
            quotes = venues.quotes(catalog)
            gum_read.assert_called_once_with("markets")
            self.assertEqual(
                sum(c.args[0] == "/markets" for c in yolo_read.call_args_list), 1
            )
            self.assertEqual(
                set(quotes), {"JLP:ETH", "GUM:ETH", "GUM:SOL", "1000x:ETH"}
            )
            with self.assertRaises(ValueError):
                venues.open_position(catalog["GUM:ETH"], "long", quotes["GUM:ETH"])
            for key in ("GUM:SOL", "JLP:ETH", "1000x:ETH"):
                spec = catalog[key]
                p = venues.open_position(spec, "long", quotes[key])
                self.assertTrue(venues.valid_position(spec, p))
                self.assertFalse(venues.valid_position(spec, dict(p, size_usd=100000)))
                with self.assertRaises(ValueError):
                    venues.mark(spec, p, quotes["GUM:ETH"])
            with self.assertRaises(ValueError):
                venues.quote(dict(catalog["1000x:ETH"], address="B" * 44))
            with self.assertRaises(ValueError):
                venues.quote(dict(catalog["GUM:SOL"], address="B" * 44))

    def test_yolo_get_is_bounded_and_has_no_private_headers(self, _clock):
        with patch.object(market, "HTTPSConnection") as https:
            response = (
                https.return_value.getresponse.return_value.__enter__.return_value
            )
            response.status = 200
            response.headers.get_content_type.return_value = "application/json"
            response.getheader.return_value = formatdate(HOUR, usegmt=True)
            response.read.return_value = json.dumps(yolo(listing())).encode()
            self.assertTrue(venues._yolo_catalog()["1000x:ETH"]["tradable"])
            https.assert_called_once_with("yolo-api.jup.ag", timeout=5)
            request = https.return_value.request.call_args
            self.assertEqual(request.args, ("GET", "/markets"))
            self.assertEqual(
                set(request.kwargs["headers"]), {"Cache-Control", "User-Agent"}
            )
            response.read.assert_called_once_with(65537)
            response.status = 302
            with self.assertRaises(ValueError):
                venues._yolo_catalog()

    def test_stale_marks_and_malformed_terms_fail(self, _clock):
        spec = contract()
        for data in (
            ticks(at=HOUR - 13),
            ticks(at=HOUR + 1),
            ticks(price=0),
            ticks(feed=1),
        ):
            with (
                patch.object(market, "_read", return_value=data),
                self.assertRaises(ValueError),
            ):
                venues._ticks(spec["feed"], spec["symbol"])
        for bad in (
            {"fees": {}},
            {"fees": {"winFeePpm": True, "closeFeePpm": 100}},
            {"winFeeTiers": [{"aboveBps": 2, "ppm": 50}, {"aboveBps": 1, "ppm": 60}]},
            {"liquidationBufferBps": -1},
            {"maxWinMultiple": None},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                contract(**bad)


@patch.object(venues.time, "time", return_value=HOUR)
class HistoryTests(unittest.TestCase):
    def test_oracle_clock_volume_and_feed_service(self, _clock):
        spec = contract()
        data = {
            "s": "ok",
            "t": [HOUR - 60, HOUR],
            "o": [100, 110],
            "h": [110, 111],
            "l": [90, 90],
            "c": [105, 110],
        }
        with patch.object(market, "_read", return_value=dict(data)) as read:
            rows, interval = venues.history(spec)
            self.assertTrue(read.call_args.kwargs["yolo"])
            self.assertEqual(interval, 60)
            self.assertEqual(rows, [bars.Bar(HOUR - 60, 100, 110, 90, 105, 0)])
        with patch.object(
            market, "_read", return_value=dict(data, t=[HOUR - 3600, HOUR], v=[40, 0])
        ) as read:
            rows, interval = venues.history(venues._spec("JLP", "ETH"))
            self.assertFalse(read.call_args.kwargs["yolo"])
            self.assertEqual(interval, 3600)
            self.assertEqual(rows, [bars.Bar(HOUR - 3600, 100, 110, 90, 105, 40)])
        for bad in (
            {"s": "error"},
            {"t": [HOUR - 59, HOUR]},
            {"t": [HOUR - 60] * 2},
            {"c": [1]},
            {"c": [111, 110]},
            {"h": [float("nan"), 100]},
            {"v": [True, 2]},
        ):
            with (
                patch.object(market, "_read", return_value={**data, **bad}),
                self.assertRaises(ValueError),
            ):
                venues.history(spec)

    def test_gum_closed_bars_only_and_no_gap_filling(self, _clock):
        spec = venues._spec("GUM", "NVDA", address="A" * 43)

        def bar(at):
            return {
                "s": "NVDA",
                "i": "1h",
                "t": at * 1000,
                "T": (at + 3600) * 1000,
                "o": 30,
                "h": 35,
                "l": 29,
                "c": 34,
                "v": 350,
            }

        with patch.object(
            gum, "_read", return_value=[bar(HOUR - 10800), bar(HOUR - 3600), bar(HOUR)]
        ):
            rows, step = venues.history(spec)
            self.assertEqual(step, 3600)
            self.assertEqual([r.time for r in rows], [HOUR - 10800, HOUR - 3600])
        for bad in ({"s": "BTC"}, {"i": "1m"}, {"T": HOUR}, {"v": -1}, {"o": False}):
            with (
                patch.object(gum, "_read", return_value=[{**bar(HOUR - 3600), **bad}]),
                self.assertRaises(ValueError),
            ):
                venues.history(spec)
        with patch.object(gum, "_read") as read, self.assertRaises(ValueError):
            venues.history(dict(spec, symbol="X/../../", market="GUM:X/../../"))
        read.assert_not_called()


@patch.object(venues.time, "time", return_value=HOUR)
class PayoutTests(unittest.TestCase):
    def test_refresh_and_validate_fee_schedule_without_resetting_holds(self, _clock):
        spec = contract()
        snap = snapshot(spec)
        p = venues.open_position(spec, "short", snap)
        updated = snapshot(
            contract(
                fees={"closeFeePpm": 20, "winFeePpm": 30_000},
                winFeeTiers=[{"above": "10000000", "ppm": 40_000}],
            )
        )
        self.assertAlmostEqual(venues.mark(spec, p, updated)["net_usd"], -0.1)
        for bad in (
            {"close_fee_ppm": True},
            {"fee_brackets": [[10, 500]]},
            {"fee_brackets": [[None, -1]]},
            {"buffer_bps": float("inf")},
        ):
            terms = {**spec["terms"], **bad}
            self.assertFalse(venues.valid_position(dict(spec, terms=terms), p))
            with self.assertRaises(ValueError):
                venues.mark(spec, p, dict(updated, terms=terms))

    def test_current_fee_tiers_caps_and_minimum_hold(self, _clock):
        spec = contract()
        snap = snapshot(spec)
        for side, price in (("long", 120), ("short", 80)):
            p = venues.open_position(spec, side, snap)
            self.assertEqual(
                (p["size_usd"], p["leverage"], p["collateral_usd"]), (5000, 500, 10)
            )
            self.assertFalse(p["can_close"])
            self.assertEqual(p["net_usd"], -0.5)
            self.assertEqual(p["stress_net_usd"], -1)
            for sec in (14, 15):
                m = venues.mark(
                    spec, p, dict(snap, samples=[], at=HOUR + sec, price=price)
                )
                self.assertEqual(m["can_close"], sec >= 15)
                # $300 cap less $0.90 + 0.80 + 1 + 13.80 win fees and $0.50 close.
                self.assertEqual(m["net_usd"], 283.0)
                self.assertEqual(m["stress_net_usd"], 282.5)
                self.assertEqual(m["max_hold_s"], 86400)

    def test_liquidation_buffer_touch_during_recovery_and_gap(self, _clock):
        spec = contract()
        snap = snapshot(spec)
        for side, sign in (("long", -1), ("short", 1)):
            p = venues.open_position(spec, side, snap)
            self.assertAlmostEqual(p["liquidation"], 100 + sign * 0.17)
            m = venues.mark(
                spec, p, dict(snap, price=100 + sign * 0.16, at=HOUR + 1, samples=[])
            )
            self.assertTrue(m["stress_liquidated"])
            self.assertFalse(m["liquidated"])
            ticks = [
                [(HOUR + 1) * 10**6 + 200000, 100 + sign * 0.17],
                [(HOUR + 2) * 10**6, 100],
            ]
            m = venues.mark(spec, m, dict(snap, samples=ticks, at=HOUR + 2))
            self.assertTrue(m["liquidated"])
            self.assertTrue(m["can_close"])
            m = venues.mark(
                spec, json.loads(json.dumps(m)), dict(snap, at=HOUR + 33, samples=[])
            )
            self.assertEqual(m["net_usd"], -10)
            self.assertEqual(m["stress_net_usd"], -10)
            self.assertEqual(m["gap_s"], 31)
            with self.assertRaises(ValueError):
                venues.mark(spec, m, snap)

    def test_limits_pause_delisting_and_saved_position(self, _clock):
        spec = contract()
        snap = snapshot(spec)
        p = venues.open_position(spec, "long", snap)
        for k, v in (
            ("side", "none"),
            ("gap_s", -1),
            ("observed_us", 0),
            ("entry", float("nan")),
            ("leverage", 1000),
            ("size_usd", 10000),
            ("feed", 7),
            ("symbol", "ANT"),
            ("address", "Z" * 44),
            ("opened_us", 1),
        ):
            self.assertFalse(venues.valid_position(spec, dict(p, **{k: v})))
        for params in ({"paused": True}, {"minMargin": "11000000"}):
            with self.assertRaises(ValueError):
                venues.open_position(spec, "long", snapshot(contract(**params)))
        with patch.object(
            market, "_read", return_value=yolo(listing(longOi="400000000000"))
        ):
            full = venues._yolo_catalog()["1000x:ETH"]
            with self.assertRaises(ValueError):
                venues.open_position(full, "long", snapshot(full))
            self.assertEqual(
                venues.open_position(full, "short", snapshot(full))["side"], "short"
            )
        delisted = venues._quoted(
            spec, market._parse_samples(ticks(), HOUR, "ETH", 2), {}
        )
        with self.assertRaises(ValueError):
            venues.open_position(spec, "short", delisted)
        self.assertEqual(venues.mark(spec, p, delisted)["at"], HOUR)
