"""No network, real keys or browser profiles in native host tests."""
from __future__ import annotations

import io
import json
import struct
import tempfile
import time
import unittest
import uuid
import zipfile
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from oracle.gum_orders import CONTRACTS, GumAmbiguous, GumError, GumOrders, b58encode
from oracle.install_perps_api import install
from oracle.perps_api import (
    BOOK,
    HOST,
    VERSION,
    BrowserOrders,
    PerpsOrders,
    _account_view,
    _book,
    _dispatch,
    process,
    receive,
    send,
    serve,
)
from oracle.tests.test_gum_orders import ACCOUNT, BLOCKHASH, ISOLATED, Provider


class Market(Provider):
    def __init__(self):
        super().__init__()
        self.market.update(symbol="BNB", status="active", pubkey=CONTRACTS["BNB"].address,
                           baseLotSize=10000, quoteLotSize=100, stepSize=0.01,
                           markPrice=500, bestBid=499.99, bestAsk=500,
                           maxMarketOpenInterest=100000, openInterest=1000, liquidationFeeBps=75)
        self.market["riskTiers"][0]["maintenanceMarginRatioBps"] = 100
        self.conditions = []
        self.posts = []
        self.depth = 12
        self.improve = False

    def __call__(self, method, path, owner, body=None):
        if method == "POST":
            self.posts.append(body)
            if self.response_error:
                raise OSError("test: lost response")
            return {"clientOrderId": body["clientOrderId"], "symbol": "BNB"}
        if path.endswith("/conditionalOrders"):
            return self.conditions
        if path == "/market/BNB":
            response = super().__call__(method, "/market/ZEC", owner)
            if self.improve:
                self.market.update(bestAsk=499.90, bestBid=499.89)
            return response
        if path.startswith("/orderbook/BNB"):
            return {"symbol": "BNB", "timestamp": int(time.time()), "lastUpdatedMs": 1,
                    "asks": [[500, self.depth]], "bids": [[499.90, self.depth]]}
        return super().__call__(method, path, owner, body)

    def fill(self, body):
        close = body["reduceOnly"]
        qty = str(body["quantity"])
        self.history.append({
            "orderId": str(len(self.posts)), "clientOrderId": body["clientOrderId"], "symbol": "BNB",
            "side": body["side"], "isolated": True, "reduceOnly": close, "orderType": "market",
            "timeInForce": "fok", "originalSize": qty, "filledSize": qty, "status": "filled",
            "initialCollateral": str(Decimal(body["collateralAmount"]) / 1000000),
            "executedCollateral": "-9" if close else "10",
            "transactions": [{"type": "fill", "signature": BLOCKHASH, "timestamp": int(time.time()),
                              "price": "500", "size": qty, "fee": "0.01"}],
        })
        if close:
            self.positions = []
            self.balance.update(freeBalance="99", availableToTrade="99", tokenBalance=99000000)
        else:
            self.position(size=qty)
            self.account_rows[-1]["market"] = "BNB"
            self.positions[0].update(symbol="BNB", avgEntryPrice="500.00", liquidationPrice="451",
                                     markPrice="501", collateral="9.99")
            self.balance.update(freeBalance="90", availableToTrade="90", tokenBalance=90000000)


class PerpsApiTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = self.enterContext(closing(_book(":memory:")))
        self.key = Ed25519PrivateKey.generate()
        self.policy = {"owner": b58encode(self.key.public_key().public_bytes_raw()), "account": ACCOUNT,
                       "subaccount": 2, "key_file": str(self.home / "absent"), "reviewed_orders": False,
                       "origin": "chrome-extension://" + "a" * 32 + "/"}
        self.market = Market()
        self.venue = BrowserOrders(self.policy, "BNB", "10", call=self.market, signer=self.key.sign)
        self.request = {"version": VERSION, "session": str(uuid.uuid4()), "number": 1, "entries": 1,
                        "symbol": "BNB", "address": CONTRACTS["BNB"].address, "source": "monitor",
                        "binding": self.venue.binding, "action": "open", "side": "long", "reference": 500,
                        "expires": int(time.time() * 1000) + 11000, "collateral": "10"}

    def submit(self, permit=lambda: True, **changes):
        return _dispatch(self.db, self.venue, {**self.request, **changes}, permit, lambda: True)

    def read(self, leg):
        return _account_view(self.db, self.venue, {**self.request, "pending": leg})

    def test_exact_open_and_exit_receipts_no_adoption_or_pyramiding(self):
        approvals = []
        self.assertTrue(self.submit(lambda: approvals.append(1) is None)["pending"])
        self.assertEqual(len(approvals), 2)
        order, = self.market.posts
        self.assertEqual((order["symbol"], order["price"], order["quantity"], order["collateralAmount"]),
                         ("BNB", 502.5, 0.18, 10000000))
        self.assertEqual((order["side"], order["timeInForce"], order["reduceOnly"]), ("Bid", "FillOrKill", False))
        self.market.fill(order)
        position = self.read("open")["position"]
        self.assertEqual((position["entryText"], position["sizeBase"]), ("500", "0.18"))
        with self.assertRaisesRegex(GumError, "duplicate_intent"):
            self.submit()
        for mismatch in ({"entry": "501"}, {"sizeBase": "0.17"}, {"session": str(uuid.uuid4())}):
            with self.assertRaisesRegex(GumError, "position_changed"):
                self.submit(**{"action": "close", "entry": "500", "sizeBase": "0.18", **mismatch})
        self.submit(action="close", entry="500", sizeBase="0.18")
        first, close = self.market.posts
        self.assertEqual((close["side"], close["quantity"], close["reduceOnly"], close["collateralAmount"]),
                         ("Ask", first["quantity"], True, 0))
        self.market.fill(close)
        self.assertIsNone(self.read("close")["position"])
        self.assertEqual(len(self.market.posts), 2)

    def test_repeat_budget_requires_authorized_window_and_legacy_keeps_single_entry(self):
        # process() is called directly, outside main()'s private umask.
        (self.home / BOOK).touch(mode=0o600, exist_ok=False)
        read = {**self.request, "action": "read"}

        def check(**patch):
            return process(self.home, self.policy, {**read, **patch}, lambda: False, call=self.market)

        self.assertTrue(check(version="1.0.0")["ok"])
        self.assertTrue(check(version="1.1.0")["ok"])
        repeat = {"entries": 10, "planId": "b" * 32, "entryDays": 30,
                  "entryDeadline": int(time.time() * 1000) + 86400000}
        self.assertTrue(check(**repeat)["ok"])
        for patch in ({"version": "1.0.0"}, {"entries": 11}, {"entryDays": 2}, {"entries": 1},
                      {"entryDeadline": False}, {"planId": "bad"}, {"collateral": "10.01", "entries": 2}):
            with self.assertRaises(GumError):
                check(**{**repeat, **patch})
        self.assertEqual(self.market.posts, [])

    def test_legacy_monitor_can_close_on_updated_host(self):
        # A still-running browser may have loaded the previous client.
        self.policy["reviewed_orders"] = True
        install(self.home, self.home / "manifests", self.policy)
        (self.home / BOOK).touch(mode=0o600, exist_ok=False)

        def legacy(action, **extra):
            request = {**self.request, "version": "1.0.0", "action": action, **extra}
            return process(self.home, self.policy, request, lambda: True,
                           call=self.market, signer=self.key.sign)

        with mock.patch.object(Path, "home", return_value=self.home):
            self.assertTrue(legacy("open")["pending"])
            self.market.fill(self.market.posts[-1])
            position = legacy("read", pending="open")["position"]
            self.assertTrue(legacy("close", entry=position["entryText"], sizeBase=position["sizeBase"])["pending"])
            self.market.fill(self.market.posts[-1])
            self.assertIsNone(legacy("read", pending="close")["position"])
        self.assertEqual([order["reduceOnly"] for order in self.market.posts], [False, True])

    def test_repeat_requires_exact_review_and_settled_previous_exit(self):
        self.request.update(entries=2, planId="c" * 32, entryDays=7,
                            entryDeadline=int(time.time() * 1000) + 86400000)
        with self.assertRaisesRegex(GumError, "expired"):
            self.submit(entryDeadline=int(time.time() * 1000) - 1)
        with self.assertRaisesRegex(GumError, "invalid_order"):
            self.submit(number=2)
        self.submit()
        self.market.fill(self.market.posts[-1])
        self.read("open")
        with self.assertRaisesRegex(GumError, "invalid_order"):
            self.submit(number=2)
        self.submit(action="close", entry="500", sizeBase="0.18")
        self.market.fill(self.market.posts[-1])
        self.read("close")
        for change in ({"entries": 3}, {"planId": "d" * 32}, {"entryDays": 30}, {"side": "short"},
                       {"collateral": "9"}, {"source": "dashboard"}):
            with self.assertRaises(GumError):
                self.submit(number=2, **change)
        self.assertEqual(len(self.market.posts), 2)
        self.submit(number=2)
        self.assertEqual(len(self.market.posts), 3)
        self.assertNotEqual(self.market.posts[0]["clientOrderId"], self.market.posts[2]["clientOrderId"])

    def test_missing_and_ambiguous_responses_cannot_resend(self):
        self.market.response_error = True
        with self.assertRaises(GumAmbiguous):
            self.submit()
        with self.assertRaisesRegex(GumError, "pending_order"):
            self.submit()
        self.market.fill(self.market.posts[0])
        self.assertEqual(self.read("open")["verified"], "open")
        self.assertEqual(len(self.market.posts), 1)

    def test_recheck_tightens_price_and_records_actual_lots_before_post(self):
        self.market.improve = True
        self.submit()
        self.assertEqual(self.market.posts[0]["price"], 502.39)
        row = self.db.execute("SELECT plan FROM attempts").fetchone()
        self.assertEqual(json.loads(row[0])["price_lots"], 50239)
        self.assertNotIn("signature", row[0])

    def reprice(self, **changes):
        def quotes(method, path, owner, body=None):
            result = self.market(method, path, owner, body)
            if path == "/market/BNB":
                self.market.market.update(changes)
            return result
        self.venue.call = quotes

    def test_final_quote_can_only_reduce_unsigned_lots_within_both_caps(self):
        self.reprice(bestAsk=500.25, bestBid=500.24, markPrice=496.9)
        approvals = []
        self.submit(lambda: approvals.append(True) is None)
        self.assertEqual(len(approvals), 2)
        order, = self.market.posts
        self.assertEqual((order["quantity"], order["price"], order["collateralAmount"]), (0.17, 502.5, 10000000))
        plan = json.loads(self.db.execute("SELECT plan FROM attempts").fetchone()[0])
        self.assertEqual((plan["base_lots"], plan["price_lots"], plan["depth"]["notional"]), (17, 50250, "85.00"))
        self.market.fill(order)
        self.assertEqual(self.read("open")["position"]["sizeBase"], "0.17")

    def test_improved_budget_never_increases_quantity(self):
        self.market.market.update(markPrice=496.9)
        self.reprice(markPrice=500)
        self.submit()
        self.assertEqual(self.market.posts[0]["quantity"], 0.17)

    def test_price_and_fee_change_depth_and_slow_permissions_still_fail_closed(self):
        self.venue.signer = mock.Mock(side_effect=AssertionError("unexpected signature"))
        self.reprice(bestAsk=511, bestBid=510.99, markPrice=511)
        with self.assertRaisesRegex(GumError, "reference_changed"):
            self.submit()
        self.market.market.update(bestAsk=500, bestBid=499.99, markPrice=500)
        self.reprice(takerFeeBps=4)
        with self.assertRaisesRegex(GumError, "fee_changed"):
            self.submit()
        self.market.depth = 0.01
        with self.assertRaisesRegex(GumError, "insufficient_depth"):
            self.submit()
        self.market.depth = 12
        clock = [100]

        def delayed():
            clock[0] += 6
            return True

        with (
            mock.patch("oracle.perps_api.time.monotonic", side_effect=lambda: clock[0]),
            self.assertRaisesRegex(GumError, "stale_account"),
        ):
            self.submit(delayed)
        self.venue.signer.assert_not_called()
        self.assertEqual(self.market.posts, [])
        self.assertIsNone(self.db.execute("SELECT plan FROM attempts").fetchone())

    def test_unjournaled_close_cannot_claim_a_flat_account(self):
        with self.assertRaisesRegex(GumError, "missing_intent"):
            self.read("close")
        self.assertEqual(self.market.posts, [])

    def test_market_identity_ambiguity_and_depth_refuse_before_signing(self):
        for changes in ({"address": ISOLATED}, {"binding": "unknown"}, {"expires": 1},
                        {"action": "close"}, {"reference": 440}):
            with self.assertRaises(GumError):
                self.submit(**changes)
        self.market.conditions = [{"symbol": "BNB", "kind": "StopLoss", "isolated": True}]
        with self.assertRaisesRegex(GumError, "gum_open_orders"):
            self.submit()
        self.market.conditions = []
        self.market.depth = 0.01
        with self.assertRaises(GumError):
            self.submit()
        self.market.market["baseLotSize"] = 1
        with self.assertRaisesRegex(GumError, "lot_identity"):
            self.submit()
        self.assertEqual(self.market.posts, [])

    def test_separate_isolated_protection_does_not_block_bnb(self):
        self.market.position()
        self.market.conditions = [{"symbol": "ZEC", "isolated": True, "kind": "TakeProfit"}]
        self.market.orders = [{"symbol": "ZEC", "isolated": True, "reduceOnly": True}]
        self.assertEqual(self.venue.plan("BNB", "buy")["action"], "open")
        self.market.orders[0]["reduceOnly"] = False
        with self.assertRaises(GumError):
            self.submit()
        self.market.orders.clear()
        self.market.direct_positions = []
        with self.assertRaisesRegex(GumError, "inconsistent"):
            self.submit()

    def test_stopping_at_either_permit_prevents_publication(self):
        for stages in ([False], [True, False]):
            with self.assertRaisesRegex(GumError, "approval|refused"):
                self.submit(iter(stages).__next__)
        self.assertEqual(self.market.posts, [])
        self.assertEqual(self.db.execute("SELECT count(*) FROM attempts").fetchone()[0], 0)

    def test_native_host_restricts_origin_limits_and_policy(self):
        path = install(self.home, self.home / "manifests", self.policy)
        policy_file = self.home / "policy.json"
        before = policy_file.stat()
        install(self.home, self.home / "manifests", self.policy)
        self.assertEqual(before.st_ino, policy_file.stat().st_ino)
        manifest = json.loads((self.home / "manifests" / (HOST + ".json")).read_text())
        self.assertEqual(manifest["allowed_origins"], [self.policy["origin"]])
        with zipfile.ZipFile(path) as bundle:
            self.assertEqual(len(bundle.namelist()), 5)
        for args in ({}, {"collateral": "11"}, {"number": 2}, {"symbol": "SOL"}):
            with self.assertRaises(GumError):
                process(self.home, self.policy, {**self.request, **args}, lambda: True, call=self.market)
        for origin in ["", "https://jup.ag/", self.policy["origin"]]:
            source, destination = io.BytesIO(), io.BytesIO()
            send(source, {"action": "ping", "version": VERSION})
            source.seek(0)
            serve(self.home, origin, source, destination)
            destination.seek(0)
            self.assertEqual(receive(destination)["ok"], origin == self.policy["origin"])
        with self.assertRaises(GumError):
            receive(io.BytesIO(struct.pack("<I", 4097)))

    def test_baseline_webhook_remains_zec_only(self):
        with self.assertRaisesRegex(GumError, "zec_only"):
            GumOrders(self.policy["owner"], ACCOUNT, 2, leverage=2).plan("BNB", "buy")
        for symbol in CONTRACTS:
            venue = PerpsOrders(self.policy, symbol, "10")
            if symbol != "BNB":
                self.assertNotEqual(venue.binding, self.venue.binding)
        with self.assertRaisesRegex(GumError, "unsupported"):
            PerpsOrders(self.policy, "SOL", "10")
