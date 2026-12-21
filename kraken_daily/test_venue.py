"""Synthetic CLI responses. Never opens a session or contacts Kraken."""

import json
import subprocess
import time
import unittest
from dataclasses import replace
from decimal import Decimal as D
from unittest.mock import patch

from . import venue

CLIENT = "eth_daily_1"
ORDER = "OABCDE-12345-ABCDEF"


class SpotTests(unittest.TestCase):
    def setUp(self):
        self.run_cli = self.enterContext(
            patch.object(venue.subprocess, "run", side_effect=self.reply)
        )
        self.adapter = venue.Venue(allowed=lambda: True)
        self.auth = {
            "active_spot_source": "browser sign-in",
            "active_spot_key": "sign-in",
            "overridden": False,
            "sign_in_key": {
                "present": True,
                "expired": False,
                "name": "test",
                "valid_until": "2099-01-01T00:00:00Z",
            },
        }
        self.fees = {"pair": "ETH/USD", "taker_pct": "0.8000"}
        self.data = {
            "auth": self.auth,
            "pairs": {
                "ETH/USD": {
                    "status": "online",
                    "aclass_base": "currency",
                    "aclass_quote": "currency",
                    "lot_multiplier": 1,
                    "lot_decimals": 8,
                    "tick_size": "0.01",
                    "ordermin": "0.002",
                    "costmin": "0.50",
                    "fee_volume_currency": "USD",
                }
            },
            "fees": {"pairs": [self.fees]},
            "open-orders": {"open": {}},
            "positions": {},
            "extended-balance": {
                "USD": {"balance": 10, "hold_trade": "0.0000"},
                "ETH": {"balance": "1.00", "hold_trade": 0},
            },
            "orderbook": {
                k: [{"price": p, "volume": 1, "timestamp": int(time.time())}]
                for k, p in (("asks", "1500.01"), ("bids", "1500"))
            },
        }
        self.orders = []

    def reply(self, command, **kwargs):
        self.assertEqual(
            command[:4], [str(venue.KRAKEN), "--no-update-check", "-o", "json"]
        )
        self.assertEqual(set(kwargs["env"]), {"HOME", "PATH"})
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        args = command[4:]
        if args[0] != "order":
            return subprocess.CompletedProcess(
                command, 0, json.dumps(self.data[args[0]])
            )
        self.orders.append(args)
        side, pair, volume = args[1:4]
        price = args[args.index("--price") + 1]
        self.assertEqual(pair, "ETHUSD")
        for flag, value in [
            ("--timeinforce", "IOC"),
            ("--oflags", "fciq"),
            ("--type", "limit"),
            ("--cl-ord-id", CLIENT),
        ]:
            self.assertEqual(args[args.index(flag) + 1], value)
        self.assertNotIn("--leverage", args)
        self.assertIn("--deadline", args)
        result = {
            "mode": "live",
            "pair": pair,
            "side": side,
            "type": "limit",
            "volume": volume,
            "price": price,
            "venue": {
                "descr": {
                    "order": self.data.get(
                        "description", f"{side} {volume} ETHUSD @ limit {price}"
                    )
                }
            },
        }
        if "--validate" in args:
            cost = D(price) * D(volume)
            fee = (cost * D("0.008")).quantize(D("0.0001"))
            result["status"] = "validated"
            result["cost"] = {
                "fee_currency": "USD",
                "total_currency": "USD",
                "price": price,
                "price_source": "limit",
                "fee_if_taker": str(fee),
                "total_if_taker": str(cost + fee if side == "buy" else cost - fee),
            }
            result["cost"].update(self.data.get("override", {}))
        else:
            self.assertIn("--yes", args)
            result.update(status="submitted", order_id=ORDER)
            result["venue"]["txid"] = self.data.get("txid", [ORDER])
        return subprocess.CompletedProcess(command, 0, json.dumps(result))

    def buy_plan(self):
        return self.adapter.plan("buy", D(1500), D(0))

    def test_buy_sell(self):
        def execute(plan):
            self.adapter.validate(plan, CLIENT)
            txid = self.adapter.submit(plan, CLIENT)
            self.data["query-orders"] = {txid: self.fill(plan)}
            return self.adapter.filled(txid, plan, CLIENT)

        buy = self.buy_plan()
        self.assertEqual(buy.price, D("1500.01"))
        self.assertLessEqual(buy.units * buy.price * D("1.01"), D("9.99"))
        self.assertGreater(buy.units * buy.price, D("9.80"))
        owned = execute(buy)
        self.assertEqual(owned, buy.units)
        self.assertEqual(buy.baseline, D(1))
        self.data["extended-balance"]["ETH"]["balance"] = str(buy.baseline + owned)
        sell = self.adapter.plan("sell", D(1500), owned, baseline=buy.baseline)
        self.assertEqual(sell.baseline, buy.baseline)
        self.assertEqual(execute(sell), owned)
        self.assertEqual(sell.price, D(1500))
        self.assertEqual(sell.units, buy.units)
        self.assertEqual(len(self.orders), 4)

    def test_absent_eth_starts_flat_and_new_deposits_do_not_increase_exit(self):
        wallet = self.data["extended-balance"]
        del wallet["ETH"]
        buy = self.buy_plan()
        self.assertEqual(buy.baseline, D(0))
        wallet["ETH"] = {"balance": "1.25", "hold_trade": 0}
        sell = self.adapter.plan("sell", D(1500), buy.units, baseline=buy.baseline)
        self.assertEqual(sell.units, buy.units)
        self.assertEqual(sell.baseline, D(0))

    def test_exit_protects_prior_holdings(self):
        eth = self.data["extended-balance"]["ETH"]
        owned = D("0.005")
        with self.assertRaises(ValueError):
            self.adapter.plan("sell", D(1500), owned)
        with self.assertRaises(ValueError):
            self.adapter.plan("sell", D(1500), owned, baseline=D(1))
        eth["balance"] = "1.005"
        for field in ("hold_trade", "credit_used"):
            with patch.dict(eth, {field: "0.000001"}), self.assertRaises(ValueError):
                self.adapter.plan("sell", D(1500), owned, baseline=D(1))
        sell = self.adapter.plan("sell", D(1500), owned, baseline=D(1))
        self.adapter.validate(sell, CLIENT)
        eth["balance"] = "1.00499"
        with self.assertRaises(ValueError):
            self.adapter.submit(sell, CLIENT)
        self.assertEqual(len(self.orders), 1)

    def test_entry_protects_balance_at_submission(self):
        buy = self.buy_plan()
        self.adapter.validate(buy, CLIENT)
        self.data["extended-balance"]["ETH"]["balance"] = "2"
        with self.assertRaises(ValueError):
            self.adapter.submit(buy, CLIENT)
        self.assertEqual(len(self.orders), 1)

    def test_side_and_available_amounts(self):
        for side, signal, owned in [
            ("short", 1500, 0),
            ("buy", 1500, 1),
            ("buy", 1800, 0),
            ("sell", 1500, 0),
            ("sell", 1500, 2),
            ("sell", 1500, "0.001"),
        ]:
            with self.subTest(side=side, owned=owned), self.assertRaises(ValueError):
                self.adapter.plan(
                    side, D(signal), D(owned), baseline=D(0) if side == "sell" else None
                )
        self.data["extended-balance"]["USD"]["hold_trade"] = "0.01"
        with self.assertRaises(ValueError):
            self.buy_plan()
        self.assertFalse(self.orders)

    def test_read_vetoes(self):
        for target, override in [
            (self.data["orderbook"]["asks"][0], {"timestamp": 0}),
            (self.data["orderbook"]["bids"][0], {"price": 1501}),
            (self.data["pairs"]["ETH/USD"], {"status": "post_only"}),
            (self.data["pairs"]["ETH/USD"], {"ordermin": 1}),
            (self.fees, {"taker_pct": "-0.1"}),
            (self.fees, {"taker_pct": "1.1"}),
            (self.data["open-orders"]["open"], {"1": {"descr": {"pair": "ETHUSD"}}}),
            (self.data["open-orders"], {"cursor": "more"}),
            (self.data["positions"], {"2": {"pair": "XETHZUSD"}}),
            (self.data["extended-balance"]["ETH"], {"credit_used": "0.001"}),
            (self.data["extended-balance"]["USD"], {"credit_used": "0.5"}),
            (self.data["extended-balance"]["ETH"], {"hold_trade": "0.001"}),
            (
                self.data["extended-balance"],
                {"XETH": {"balance": "1", "hold_trade": 0}},
            ),
            (self.auth, {"overridden": True}),
            (self.auth["sign_in_key"], {"expired": True}),
            (self.auth["sign_in_key"], {"valid_until": "2020-10-11T00:00:00Z"}),
            (self.auth, {"active_spot_source": "environment variable"}),
        ]:
            with (
                self.subTest(override=override),
                patch.dict(target, override),
                self.assertRaises(ValueError),
            ):
                self.buy_plan()
        self.assertFalse(self.orders)

    def test_bound_to_validation_and_account(self):
        plan = self.buy_plan()
        with self.assertRaises(ValueError):
            self.adapter.submit(plan, CLIENT)
        self.adapter.validate(plan, CLIENT)
        with self.assertRaises(ValueError):
            self.adapter.submit(replace(plan, units=D(1)), CLIENT)
        with self.assertRaises(ValueError):
            self.adapter.submit(plan, "another")
        self.auth["sign_in_key"]["name"] = "different"
        with self.assertRaises(ValueError):
            self.adapter.submit(plan, CLIENT)
        self.assertEqual(len(self.orders), 1)

    def test_cost_expiry_and_kill(self):
        for fields in ({"total_if_taker": "10.01"}, {"fee_currency": "ETH"}):
            with (
                patch.dict(self.data, {"override": fields}),
                self.assertRaises(ValueError),
            ):
                self.adapter.validate(self.buy_plan(), CLIENT)
        plan = self.buy_plan()
        with (
            patch.object(time, "time", return_value=plan.stamp + 11),
            self.assertRaises(ValueError),
        ):
            self.adapter.validate(plan, CLIENT)
        self.adapter = venue.Venue()
        plan = self.buy_plan()
        self.adapter.validate(plan, CLIENT)
        with self.assertRaises(ValueError):
            self.adapter.submit(plan, CLIENT)
        self.assertTrue(all("--validate" in order for order in self.orders))

    def test_ambiguous_order_not_replayed(self):
        plan = self.buy_plan()
        self.adapter.validate(plan, CLIENT)
        self.data["txid"] = []
        with self.assertRaises(ValueError):
            self.adapter.submit(plan, CLIENT)
        with self.assertRaises(ValueError):
            self.adapter.submit(plan, CLIENT)
        self.assertEqual(len(self.orders), 2)

    def test_validate_rejects_non_spot_description(self):
        for text in (
            "buy 1 ETHUSD @ limit 1 with 2:1 leverage",
            "sell 1 ETHUSD @ market",
        ):
            self.data["description"] = text
            with self.assertRaises(ValueError):
                self.adapter.validate(self.buy_plan(), CLIENT)
        self.assertTrue(all("--validate" in order for order in self.orders))

    def test_subprocess_is_single_call_and_errors_redacted(self):
        self.run_cli.side_effect = subprocess.CalledProcessError(1, ["private-detail"])
        with self.assertRaisesRegex(RuntimeError, "^Kraken command failed$"):
            self.buy_plan()
        self.assertEqual(self.run_cli.call_count, 1)

    @staticmethod
    def fill(plan):
        return {
            "order_id": ORDER,
            "cl_ord_id": CLIENT,
            "status": "closed",
            "time_in_force": "ioc",
            "order_type": "limit",
            "volume_executed": str(plan.units),
            "volume": str(plan.units),
            "cost": "9.89",
            "fee": "0.08",
            "price": str(plan.price),
            "oflags": "fciq",
            "descr": {
                "pair": "ETHUSD",
                "side": plan.side,
                "ordertype": "limit",
                "leverage": "none",
                "close": "",
                "price": str(plan.price),
            },
        }

    def test_terminal_partial_and_zero_fills(self):
        plan = self.buy_plan()
        row = self.fill(plan)
        self.data["query-orders"] = {ORDER: row}
        for fields in (
            {"cost": "3"},
            {"fee": "0.20"},
            {"price": "1500.02"},
            {"oflags": "fcib"},
        ):
            with patch.dict(row, fields), self.assertRaises(ValueError):
                self.adapter.filled(ORDER, plan, CLIENT)
        row.update(status="canceled", volume_executed="0.001", cost="1.50", fee="0.012")
        self.assertEqual(self.adapter.filled(ORDER, plan, CLIENT), D("0.001"))
        row.update(volume_executed="0", cost=0, fee=0, price=0)
        self.assertEqual(self.adapter.filled(ORDER, plan, CLIENT), 0)
        for override in (
            {"status": "open"},
            {"cl_ord_id": "different"},
            {"fee": "1"},
            {"margin": True},
            {"volume_executed": "1"},
        ):
            with patch.dict(row, override), self.assertRaises(ValueError):
                self.adapter.filled(ORDER, plan, CLIENT)
