"""Offline GUM paper checks against synthetic public market responses."""

import json
import unittest
from unittest.mock import patch

from eth_perps import gum

HOUR = 1_800_000_000


def row(symbol="ZEC", at=HOUR, price=600):
    step, maintenance, leverage = {
        "ZEC": (0.001, 100, 50),
        "HYPE": (0.01, 200, 25),
        "NEAR": (0.1, 100, 50),
        "JUP": (0.1, 250, 20),
        "BNB": (0.01, 100, 50),
    }[symbol]
    return {
        "symbol": symbol,
        "status": "active",
        "timestamp": at,
        "markPrice": price,
        "takerFeeBps": 3.5,
        "liquidationFeeBps": 75,
        "maxLeverage": leverage,
        "stepSize": step,
        "maxAccountPositionNotional": 50_000,
        "openInterest": 5000,
        "maxMarketOpenInterest": 1_000_000,
        "riskTiers": [
            {
                "notionalCap": 10000,
                "maintenanceMarginRatioBps": maintenance,
                "maxLeverage": leverage,
            }
        ],
        "orderLimitConfig": {
            "market": {
                "minOrderNotional": 5,
                "minOrderQty": step,
                "maxOpenOrderNotional": 5000,
                "maxOpenOrderQty": 20000,
                "maxCloseOrderNotional": 5000,
                "maxCloseOrderQty": 20000,
            }
        },
    }


def quote(symbol, at, price, funding_bps=0.125):
    funding = None if funding_bps is None else (funding_bps, at)
    return gum._parse(symbol, [row(symbol, at, price)], funding, at)


class GumTests(unittest.TestCase):
    def test_catalog_expansion_is_separate_from_daily_symbols(self):
        raw = dict(row(), symbol="ETH")
        for listed in [False, True]:
            with self.assertRaises(ValueError):
                gum._parse("ETH", [row()], (0, HOUR), HOUR, listed=listed)
        with self.assertRaises(ValueError):
            gum._parse("ETH", [raw], (0, HOUR), HOUR)
        snap = gum._parse("ETH", [raw], (0, HOUR), HOUR, listed=True)
        self.assertEqual(snap["market"], "GUM:ETH")
        p = gum.open_position("short", snap)
        self.assertTrue(gum.valid_position(p))
        self.assertFalse(gum.valid_position(dict(p, venue="JLP")))
        self.assertFalse(gum.valid_position(dict(p, market="GUM:SOL")))
        paused = gum._parse(
            "ETH", [dict(raw, status="paused")], None, HOUR, listed=True
        )
        self.assertFalse(gum.can_open("long", paused))
        self.assertTrue(gum.mark(p, paused)["funding_missing"])

    def test_invalid_symbol_never_becomes_a_funding_path(self):
        with patch.object(gum, "_read") as read:
            for bad in ("", "../orders", "BTC?x", "X\n", "A" * 13, True):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    gum._funding(bad)
            read.assert_not_called()

    @patch.object(gum.time, "time", return_value=HOUR)
    def test_shared_catalog_and_per_market_failure_isolation(self, _clock):
        def read(resource):
            if resource == "markets":
                return [row(s) for s in gum.SYMBOLS]
            symbol = resource.split("/")[1]
            if symbol == "HYPE":
                raise ValueError("offline")
            return {
                "symbol": "ZEC" if symbol == "BNB" else symbol,
                "rateBps1h": -0.5,
                "fundingUpdateTimestamp": HOUR - 301 if symbol == "NEAR" else HOUR,
            }

        with patch.object(gum, "_read", side_effect=read) as request:
            result = gum.snapshots()
            self.assertEqual(set(result), {"JUP", "ZEC"})
            self.assertEqual(result["JUP"]["funding_bps"], -0.5)
            self.assertCountEqual(
                [c.args[0] for c in request.call_args_list],
                ["markets", *("fundingRate/" + s for s in gum.SYMBOLS)],
            )
            held = gum.snapshot("HYPE")
            self.assertIsNone(held["funding_bps"])
            self.assertFalse(gum.can_open("short", held))
            request.reset_mock()
            with self.assertRaises(ValueError):
                gum.snapshot("ETH")
            request.assert_not_called()

    def test_public_resource_rejects_redirects_and_oversized_reads(self):
        with patch.object(gum, "HTTPSConnection") as https:
            response = (
                https.return_value.getresponse.return_value.__enter__.return_value
            )
            response.status = 200
            response.headers.get_content_type.return_value = "application/json"
            response.read.return_value = json.dumps([row()]).encode()
            self.assertEqual(gum._read("markets"), [row()])
            https.assert_called_once_with("api.gum.ag", timeout=4)
            https.return_value.request.assert_called_once_with(
                "GET", "/app/perps/markets", headers={"Cache-Control": "no-cache"}
            )
            response.read.assert_called_once_with(65537)
            response.status = 302
            with self.assertRaises(ValueError):
                gum._read("markets")
            response.status = 200
            for raw in (b" " * 65537, b'{"symbol":"ETH","symbol":"ZEC"}'):
                response.read.return_value = raw
                with self.assertRaises(ValueError):
                    gum._read("markets")

    def test_missing_ambiguous_stale_or_malformed_market(self):
        for rows in (
            [],
            [row("BNB")],
            [row(), row()],
            [dict(row(), status="closed")],
            [row(at=HOUR - 13)],
            [row(at=HOUR + 1)],
            [dict(row(), takerFeeBps=True)],
            [dict(row(), riskTiers=[])],
            [row(price=float("nan"))],
            [dict(row(), orderLimitConfig={})],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                gum._parse("ZEC", rows, (0, HOUR), HOUR)
        for rate in (True, float("inf"), 10000):
            with self.assertRaises(ValueError):
                gum._parse("ZEC", [row()], (rate, HOUR), HOUR)

    def test_size_market_tier_and_round_trip_fees(self):
        prices = {"BNB": 441, "NEAR": 2.2, "HYPE": 65, "JUP": 0.19, "ZEC": 619}
        self.assertEqual(gum.SYMBOLS, ("ZEC", "HYPE", "NEAR", "JUP", "BNB"))
        for symbol, price in prices.items():
            snap = quote(symbol, HOUR, price)
            for side in ("long", "short"):
                with self.subTest(symbol=symbol, side=side):
                    self.assertTrue(gum.can_open(side, snap))
                    p = gum.open_position(side, snap)
                    self.assertTrue(gum.valid_position(p))
                    self.assertLessEqual(p["size_usd"], 100)
                    self.assertLessEqual(p["collateral_usd"], 10)
                    self.assertAlmostEqual(p["collateral_usd"] * 10, p["size_usd"])
                    self.assertGreater(p["size_usd"] + p["entry"] * snap["step"], 100)
                    lots = p["units"] / snap["step"]
                    self.assertAlmostEqual(lots, round(lots))
                    self.assertAlmostEqual(
                        p["net_usd"], -price * p["units"] * 0.0017 - 0.02
                    )
                    self.assertAlmostEqual(
                        p["stress_net_usd"], -price * p["units"] * 0.021 - 0.02
                    )
                    self.assertFalse(p["liquidated"])

    def test_rejects_excessive_size_or_missing_terms(self):
        snap = quote("NEAR", HOUR, 2)
        for key, value in [
            ("funding_bps", None),
            ("tier_cap", 101),
            ("taker_bps", 101),
            ("max_leverage", 9),
            ("max_units", 10),
            ("min_units", 100),
            ("min_usd", 105),
            ("max_usd", 40),
            ("oi_room", 50),
        ]:
            with self.subTest(key=key):
                self.assertFalse(gum.can_open("short", dict(snap, **{key: value})))

    def test_signed_funding_applies_once_at_hour_boundary(self):
        for side, direction in [("long", 1), ("short", -1)]:
            for rate in (-0.5, 0.5):
                start = quote("HYPE", HOUR - 3, 65, rate)
                p = gum.open_position(side, start)
                p["signal_bar"] = HOUR - 86400
                before = gum.mark(p, quote("HYPE", HOUR - 1, 66, rate))
                self.assertEqual(before["carry_usd"], 0)
                after = gum.mark(
                    json.loads(json.dumps(before)), quote("HYPE", HOUR, 66, rate)
                )
                charge = direction * rate * 66 * p["units"] / 10000
                self.assertAlmostEqual(after["carry_usd"], charge)
                self.assertAlmostEqual(after["stress_carry_usd"], 2 * max(0, charge))
                self.assertAlmostEqual(after["net_usd"], before["net_usd"] - charge)
                self.assertEqual(after["signal_bar"], p["signal_bar"])
                same = gum.mark(after, quote("HYPE", HOUR + 1, 66, rate))
                self.assertEqual(same["carry_usd"], after["carry_usd"])

    def test_recovery_after_missing_rate_does_not_credit_stale_funding(self):
        p = gum.open_position("long", quote("ZEC", HOUR - 5, 600, -0.5))
        p = gum.mark(p, quote("ZEC", HOUR - 1, 601, None))
        self.assertTrue(p["funding_missing"])
        p = gum.mark(p, quote("ZEC", HOUR + 1, 602, -0.05))
        self.assertFalse(p["funding_missing"])
        self.assertEqual(p["carry_usd"], 0)

    def test_preserve_position_identity_and_reject_invalid_ledger(self):
        start = quote("BNB", HOUR, 450)
        p = gum.open_position("short", start)
        for key, value in (
            ("symbol", "JUP"),
            ("size_usd", 101),
            ("collateral_usd", 11),
            ("funding_bps", None),
            ("units", 0),
            ("observed_us", 1),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                gum.mark(dict(p, **{key: value}), start)
        with self.assertRaises(ValueError):
            gum.mark(p, quote("BNB", HOUR - 1, 450))

    def test_outage_does_not_hide_liquidation_or_credit_missing_funding(self):
        p = gum.open_position("long", quote("JUP", HOUR - 1, 0.2, -0.5))
        stressed = gum.mark(p, quote("JUP", HOUR + 1, 0.19, None))
        self.assertFalse(stressed["liquidated"])
        self.assertTrue(stressed["stress_liquidated"])
        self.assertEqual(stressed["funding_gap_s"], 2)
        self.assertEqual(stressed["carry_usd"], 0)
        recovered = gum.mark(stressed, quote("JUP", HOUR + 5, 0.2))
        self.assertEqual(recovered["stress_net_usd"], stressed["stress_net_usd"])
        done = gum.mark(recovered, quote("JUP", HOUR + 45, 0.16, None))
        self.assertTrue(done["liquidated"])
        self.assertEqual(done["gap_s"], 40)
        self.assertEqual(done["net_usd"], -p["collateral_usd"])
