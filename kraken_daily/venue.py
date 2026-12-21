"""Kraken CLI 0.6.0 spot adapter. The caller owns the durable one-entry reservation."""

import hashlib
import json
import os
import pwd
import re
import subprocess
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
KRAKEN = HOME / ".cargo/bin/kraken"
CAP = Decimal(10)
ROUNDING = Decimal("0.01")  # Leave room for charges rounded per partial fill.
PAIR = "ETHUSD"
TXID = re.compile(r"O[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{6}")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def amount(value):
    # Decimal prints tiny balances (including exact zero) in exponent notation.
    if isinstance(value, Decimal):
        require(
            value.is_finite()
            and 0 <= value < 10**15
            and value.as_tuple().exponent >= -16,
            "invalid amount",
        )
        return value
    require(
        re.fullmatch(r"[0-9]{1,15}(?:\.[0-9]{1,16})?", str(value)), "invalid amount"
    )
    return Decimal(value)


def _unique(items):
    obj = dict(items)
    require(len(items) == len(obj), "duplicate field")
    return obj


def _cli(*args):
    # Do not inherit URL, key, proxy or workspace overrides. No response logging.
    try:
        result = subprocess.run(
            [str(KRAKEN), "--no-update-check", "-o", "json", *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"HOME": str(HOME), "PATH": "/usr/bin:/bin"},
            cwd=HOME,
            timeout=12,
            check=True,
        )
        reply = json.loads(
            result.stdout, parse_float=Decimal, object_pairs_hook=_unique
        )
        require(isinstance(reply, dict) and "error" not in reply, "invalid reply")
        return reply
    except (ValueError, OSError, subprocess.SubprocessError, RecursionError):
        raise RuntimeError("Kraken command failed") from None


def _inventory(side, owned, baseline):
    """Protect ETH already held before this one entry, including on partial exits."""
    balances = _cli("extended-balance")
    # The CLI normalizes Kraken's legacy asset codes. Reject an ambiguous layout.
    require("XETH" not in balances, "unexpected ETH balance format")
    eth = balances.get("ETH", {"balance": 0, "hold_trade": 0})
    total = amount(eth["balance"])
    available = total - amount(eth["hold_trade"])
    require(amount(eth.get("credit_used", 0)) == 0, "ETH credit in use")
    if side == "buy":
        usd = balances["USD"]
        require(
            amount(usd["balance"]) - amount(usd["hold_trade"]) >= CAP
            and amount(usd.get("credit_used", 0)) == 0,
            "insufficient unencumbered spot balance",
        )
        require(
            available == total and (baseline is None or baseline == total),
            "ETH held or changed before entry",
        )
        return total
    require(baseline is not None, "missing ETH baseline")
    baseline = amount(baseline)
    require(available >= baseline + owned, "ETH inventory below protected baseline")
    return baseline


@dataclass(frozen=True)
class Plan:
    side: str
    price: Decimal
    units: Decimal
    identity: str
    stamp: float
    baseline: Decimal


class Venue:
    def __init__(self, allowed=lambda: False):
        self.allowed = allowed
        self._planned = self._validated = None

    def identity(self, *, entry=False) -> str:
        auth = _cli("auth", "show")
        key = auth["sign_in_key"]
        require(
            auth["active_spot_source"] == "browser sign-in"
            and auth["active_spot_key"] == "sign-in"
            and auth["overridden"] is False
            and key["present"] is True
            and key["expired"] is False
            and isinstance(key["name"], str)
            and key["name"].strip()
            and (
                datetime.fromisoformat(key["valid_until"]) - datetime.now(UTC)
            ).total_seconds()
            > (25 * 86400 if entry else 0),
            "active Kraken browser sign-in required",
        )
        return hashlib.sha256(
            (key["name"] + "\0" + key["valid_until"]).encode()
        ).hexdigest()

    def plan(
        self,
        side: str,
        signal: Decimal,
        owned: Decimal,
        *,
        baseline: Decimal | None = None,
    ) -> Plan:
        self._planned = self._validated = None
        signal, owned = amount(signal), amount(owned)
        buy = side == "buy"
        require(
            signal > 0 and ((buy and not owned) or (side == "sell" and owned)),
            "invalid transition",
        )
        # The pinned Trend strategy can hold for 24 days. Leave a day for its next-open exit.
        identity = self.identity(entry=buy)
        meta = _cli("pairs", "--pair", PAIR)["ETH/USD"]
        require(
            meta["status"] == "online"
            and meta["aclass_base"] == meta["aclass_quote"] == "currency"
            and meta["lot_multiplier"] == 1
            and meta["lot_decimals"] == 8
            and meta["fee_volume_currency"] == "USD",
            "unexpected ETH/USD market",
        )
        (fee,) = _cli("fees", "ETH/USD")["pairs"]
        rate = amount(fee["taker_pct"]) / 100
        require(
            fee["pair"] == "ETH/USD" and rate <= Decimal("0.01"), "unverified spot fee"
        )
        orders = _cli("open-orders")
        require(not orders.get("cursor"), "incomplete open orders")
        for row in orders["open"].values():
            require(
                row["descr"]["pair"] and "ETH" not in row["descr"]["pair"].upper(),
                "open ETH order",
            )
        for row in _cli("positions").values():
            require(
                row["pair"] and "ETH" not in row["pair"].upper(),
                "open ETH margin position",
            )
        baseline = _inventory(side, owned, baseline)

        stamp = time.time()
        book = _cli("orderbook", PAIR, "--count", "1")
        bid, ask = book["bids"][0], book["asks"][0]
        quote = ask if buy else bid
        bid_price, ask_price = amount(bid["price"]), amount(ask["price"])
        price = ask_price if buy else bid_price
        tick = amount(meta["tick_size"])
        require(
            all(
                0 <= time.time() - float(amount(row["timestamp"])) <= 30
                for row in (bid, ask)
            )
            and 0 < bid_price < ask_price <= bid_price * Decimal("1.01")
            and abs(price - signal) <= signal * Decimal("0.01")
            and tick > 0
            and price % tick == 0,
            "stale or divergent Kraken book",
        )
        # Reserve 1% for fees even when the verified live rate is lower.
        # Validation below independently checks the CLI's actual quoted cost.
        units = (CAP - ROUNDING) / (price * Decimal("1.01")) if buy else owned
        units = units.quantize(Decimal("0.00000001"), rounding=ROUND_DOWN)
        require(
            0 < amount(meta["ordermin"]) <= units <= amount(quote["volume"])
            and 0 < amount(meta["costmin"]) <= units * price
            and (
                units * price * (1 + rate) <= CAP - ROUNDING if buy else units == owned
            ),
            "minimum, quantity or depth veto",
        )
        self._planned = Plan(side, price, units, identity, stamp, baseline)
        return self._planned

    def _order(self, plan, client_id, *, validate):
        require(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,17}", client_id),
            "invalid client ID",
        )
        if not validate:
            _inventory(plan.side, plan.units, plan.baseline)
        require(self.identity() == plan.identity, "Kraken sign-in changed")
        now = time.time()
        require(0 <= now - plan.stamp < 10, "quote expired")
        deadline = datetime.fromtimestamp(now + 5, UTC).isoformat(
            timespec="milliseconds"
        )
        if not validate:
            require(self.allowed() is True, "order disarmed")
        # CLI AddOrder uses single delivery when the validate-only flag is absent.
        reply = _cli(
            "order",
            plan.side,
            PAIR,
            format(plan.units, "f"),
            "--type",
            "limit",
            "--price",
            format(plan.price, "f"),
            "--timeinforce",
            "IOC",
            "--oflags",
            "fciq",
            "--cl-ord-id",
            client_id,
            "--deadline",
            deadline.replace("+00:00", "Z"),
            "--validate" if validate else "--yes",
        )
        description = reply["venue"]["descr"]["order"]
        require(
            reply["mode"] == "live"
            and reply["pair"] == PAIR
            and reply["type"] == "limit"
            and reply["side"] == plan.side
            and amount(reply["price"]) == plan.price
            and amount(reply["volume"]) == plan.units
            and isinstance(description, str)
            and description.lower().startswith(plan.side + " ")
            and not re.search(
                r"leverage|margin|close|settle|\d+:\d+", description, re.IGNORECASE
            )
            and not reply["venue"]["descr"].get("close"),
            "unexpected order receipt",
        )
        return reply

    def validate(self, plan: Plan, client_id: str):
        require(plan is self._planned and plan is not None, "unplanned order")
        self._planned = None
        result = self._order(plan, client_id, validate=True)
        cost = result["cost"]
        total = amount(cost["total_if_taker"])
        fee = amount(cost["fee_if_taker"])
        expected = plan.units * plan.price + (fee if plan.side == "buy" else -fee)
        require(
            result["status"] == "validated"
            and not result.get("order_id")
            and not result["venue"].get("txid")
            and cost["fee_currency"] == cost["total_currency"] == "USD"
            and amount(cost["price"]) == plan.price
            and cost["price_source"] == "limit"
            and total > 0
            and abs(total - expected) <= Decimal("0.0001")
            and (plan.side == "sell" or total <= CAP - ROUNDING),
            "invalid validation or fee estimate",
        )
        self._validated = (plan, client_id)

    def submit(self, plan: Plan, client_id: str) -> str:
        require(
            self._validated is not None
            and self._validated[0] is plan
            and self._validated[1] == client_id,
            "unvalidated order",
        )
        self._validated = None  # Never replay an ambiguous submission.
        result = self._order(plan, client_id, validate=False)
        txid = result["order_id"]
        require(
            result["status"] == "submitted"
            and TXID.fullmatch(txid)
            and result["venue"]["txid"] == [txid],
            "ambiguous order ID",
        )
        return txid

    def filled(self, txid: str, plan: Plan, client_id: str) -> Decimal:
        require(
            TXID.fullmatch(txid) and self.identity() == plan.identity, "unbound receipt"
        )
        row = _cli("query-orders", txid)[txid]
        desc = row["descr"]
        quantity = amount(row["volume_executed"])
        cost, fee, average = (
            amount(row["cost"]),
            amount(row["fee"]),
            amount(row["price"]),
        )
        require(
            row["order_id"] == txid
            and row["cl_ord_id"] == client_id
            and row["status"] in ("closed", "canceled", "expired")
            and row["time_in_force"] == "ioc"
            and row["order_type"] == desc["ordertype"] == "limit"
            and desc["pair"] in (PAIR, "ETH/USD", "XETHZUSD")
            and desc["side"] == plan.side
            and desc["leverage"] == "none"
            and not desc["close"]
            and row.get("margin", False) is False
            and amount(desc["price"]) == plan.price
            and amount(row["volume"]) == plan.units
            and quantity <= plan.units
            and (row["status"] != "closed" or quantity == plan.units),
            "unverified Kraken fill",
        )
        if quantity:
            flags = row["oflags"].split(",")
            require(
                "fciq" in flags
                and "fcib" not in flags
                and cost > 0
                and abs(cost - average * quantity) <= ROUNDING
                and (
                    0 < average <= plan.price
                    if plan.side == "buy"
                    else average >= plan.price
                )
                and (plan.side == "sell" or cost + fee <= CAP),
                "unverified Kraken price or charges",
            )
        else:
            require(cost == fee == 0, "unexpected charge on unfilled order")
        return quantity
