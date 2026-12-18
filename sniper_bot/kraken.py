"""Kraken USD spot. Only IOC limit orders, no margin and no retry path."""

import base64
import hashlib
import hmac
import time
from datetime import UTC, datetime
from decimal import ROUND_DOWN
from urllib.parse import urlencode

from .engine import D, number, private, request, require, ticker

HOST = "api.kraken.com"


def sign(secret, path, nonce, body):
    digest = hashlib.sha256(str(nonce).encode() + body).digest()
    signature = hmac.digest(
        base64.b64decode(secret, validate=True), path.encode() + digest, "sha512"
    )
    return base64.b64encode(signature).decode()


class Kraken:
    def __init__(self, root, scope):
        self.scope = scope
        self.path = root / "kraken.toml"
        self.keys = private(self.path)
        self.account = hashlib.sha256(self.keys["api_key"].encode()).hexdigest()
        self.pair = ("XBT" if scope.asset == "BTC" else scope.asset) + "USD"
        self.nonce = 0

    def call(self, route, **params):
        if route in {"Depth", "AssetPairs"}:
            reply = request(HOST, "/0/public/" + route + "?" + urlencode(params))
        else:
            path = "/0/private/" + route
            self.nonce = max(time.time_ns() // 1000, self.nonce + 1)
            body = urlencode({"nonce": self.nonce, **params}).encode()
            headers = {
                "Content-Type": "application/x-www-form-urlencoded",
                "API-Key": self.keys["api_key"],
                "API-Sign": sign(self.keys["secret"], path, self.nonce, body),
            }
            reply = request(HOST, path, body, headers)
        require(
            reply["error"] == [] and isinstance(reply["result"], dict),
            "Kraken request refused",
        )
        return reply["result"]

    def reconcile(self, qty, pending):
        if pending:
            txid = pending.get("receipt")
            if txid:
                row = self.call("QueryOrders", txid=txid).get(txid)
            else:
                # A response can be lost after acceptance. An absent match is never a rejection.
                closed = self.call("ClosedOrders")["closed"]
                matches = [
                    item
                    for item in closed.values()
                    if item.get("cl_ord_id") == pending["id"]
                ]
                row = matches[0] if len(matches) == 1 else None
            plan = pending["plan"]
            require(
                row
                and row.get("cl_ord_id") == pending["id"]
                and row["status"] in ("closed", "canceled", "expired")
                and row["descr"]["pair"] == self.pair
                and row["descr"]["type"] == pending["side"]
                and row["descr"]["ordertype"] == "limit"
                and number(row["descr"]["price"]) == D(plan["price"])
                and number(row["vol"]) == D(plan["volume"]),
                "Unresolved Kraken order",
            )
            units, cost, fee = [
                number(row[k], positive=False) for k in ("vol_exec", "cost", "fee")
            ]
            require(
                units <= D(plan["volume"])
                and (not units or "fciq" in row["oflags"].split(",")),
                "Unverified Kraken fill or fee currency",
            )
            return units, cost, fee

        require(self.call("OpenOrders")["open"] == {}, "Outstanding Kraken orders")
        pairs = self.call("AssetPairs", pair=self.pair)
        require(len(pairs) == 1, "Ambiguous Kraken market")
        self.symbol, self.meta = next(iter(pairs.items()))
        require(
            self.meta["altname"] == self.pair
            and self.meta["status"] == "online"
            and self.meta["quote"] == "ZUSD"
            and self.meta["lot_multiplier"] == 1,
            "Invalid Kraken instrument",
        )
        balances = self.call("BalanceEx")

        def free(code):
            row = balances[code]
            return number(row["balance"], positive=False) - number(
                row["hold_trade"], positive=False
            )

        base = self.meta["base"]
        available = free(base) if base in balances else D(0)
        require(available == qty, "Dedicated Kraken spot inventory differs from ledger")
        self.usd = free("ZUSD") if "ZUSD" in balances else D(0)

    def plan(self, scope, side, size, clock):
        require(scope == self.scope, "Unexpected Kraken scope")
        schedule = self.call("TradeVolume", pair=self.pair)["fees"][self.symbol]
        rate = number(schedule["fee"], positive=False) / 100
        require(rate <= D("0.0082"), "Fee exceeds cost stress")
        stamp = clock()
        ref_bid, ref_ask = ticker(scope.asset, clock)
        book = self.call("Depth", pair=self.pair, count=1)[self.symbol]
        bid, ask = (number(book[key][0][0]) for key in ("bids", "asks"))
        end = clock()
        require(
            0 <= end - stamp <= 5
            and all(
                0 <= end - float(book[key][0][2]) <= 30 for key in ("bids", "asks")
            ),
            "Stale Kraken depth",
        )
        require(
            bid < ask <= bid * D("1.005")
            and bid >= ref_bid * D("0.99")
            and ask <= ref_ask * D("1.01"),
            "Kraken spread or price disagreement",
        )
        buy = side == "buy"
        price = ask if buy else bid
        depth = book["asks" if buy else "bids"][0]
        decimals = self.meta["lot_decimals"]
        require(
            type(decimals) is int
            and 0 <= decimals <= 12
            and price % number(self.meta["tick_size"]) == 0,
            "Invalid market precision",
        )
        qty = size / (price * (1 + rate)) if buy else size
        qty = qty.quantize(D(1).scaleb(-decimals), rounding=ROUND_DOWN)
        require(
            number(self.meta["ordermin"]) <= qty <= number(depth[1])
            and qty * price >= number(self.meta["costmin"])
            and (size <= self.usd if buy else qty == size),
            "Balance, depth or minimum order constraint",
        )
        return {
            "price": format(price, "f"),
            "volume": format(qty, "f"),
            "stamp": stamp,
            "fee_rate": str(rate),
        }

    def send(self, pending, live, admit):
        plan = pending["plan"]
        require(
            live == (self.scope.mode == "live") and private(self.path) == self.keys,
            "Kraken credentials or mode changed",
        )
        now = time.time()
        require(0 <= now - plan["stamp"] <= 5, "Expired order book")
        params = {
            "pair": self.pair,
            "type": pending["side"],
            "ordertype": "limit",
            "price": plan["price"],
            "volume": plan["volume"],
            "timeinforce": "IOC",
            "oflags": "fciq",
            "cl_ord_id": pending["id"],
            "validate": "false" if live else "true",
            "deadline": datetime.fromtimestamp(now + 5, UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
        }
        admit()
        result = self.call("AddOrder", **params)
        if not live:
            require(
                not result.get("txid") and result.get("descr"),
                "Unexpected validation reply",
            )
            return None
        ids = result.get("txid")
        require(
            isinstance(ids, list)
            and len(ids) == 1
            and isinstance(ids[0], str)
            and ids[0],
            "Missing Kraken receipt",
        )
        return ids[0]
