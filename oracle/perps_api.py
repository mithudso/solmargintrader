"""Isolated GUM execution for one bounded, interactive Perps review.

Only this native process has access to the owner signer. A request is neither
an arbitrary transaction nor permission to sign one. The browser must still
hold the original grant immediately before both signing and publishing.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import struct
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from .gum_orders import (
    CONTRACTS,
    GumAmbiguous,
    GumError,
    GumOrders,
    _decimal,
    _http,
    _integer,
    _text,
    gum_account_owner,
)
from .gum_signer import load_signer

VERSION = "1.1.1"
HOME = Path.home() / ".soltui" / "perps-api"
HOST = "com.mitchhudson.solmargintrader_perps"
SLIPPAGE_BPS = 50
SYMBOL = re.compile("[A-Z][A-Z0-9]{0,11}")
SESSION = re.compile("[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
BOOK = "orders.sqlite3"


def _amount(value: str) -> Decimal:
    if not isinstance(value, str) or not re.fullmatch(r"(0|[1-9]\d?)(\.\d{1,2})?|100(\.00?)?", value):
        raise GumError("gum_invalid_collateral")
    return _decimal(value)


class PerpsOrders(GumOrders):
    """Use the reviewed USDC amount, never a percentage of the wallet."""

    shared_isolated = True

    def __init__(self, policy, symbol, collateral, *, call=None, signer=None):
        if not isinstance(symbol, str) or symbol not in CONTRACTS:
            raise GumError("gum_unsupported_market")
        self.contract = CONTRACTS[symbol]
        self.amount = _amount(collateral)
        super().__init__(
            policy["owner"], policy["account"], policy["subaccount"], leverage=10,
            max_slippage_bps=SLIPPAGE_BPS, signer=signer, call=call,
            max_order_notional_usdc=self.amount * 10,
        )
        self.allocation, self.allocation_basis = self.amount, "fixed_usdc"

    def _binding_fields(self):
        return ("perps-api", self.contract.address, self.contract.base_lot, self.contract.quote_lot)

    def _check_symbol(self, symbol):
        if symbol != self.contract.symbol:
            raise GumError("gum_market_identity_changed")

    def _tighten_cap(self, plan, fresh):
        # The native journal commits only after the final quote. Retain the
        # stricter bound for depth, signing, submission and reconciliation.
        plan.update(price_cap=fresh["price_cap"], price_lots=fresh["price_lots"])

    def _collateral(self, state):
        if self.amount > _decimal(state["free_usdc"], zero=True):
            raise GumError("gum_insufficient_collateral")
        return self.amount

    def _check_orders(self, rows, account_ids):
        super()._check_orders(rows, account_ids)
        for account in account_ids:
            orders = self._get(f"/tradingAccount/{account}/conditionalOrders")
            if not isinstance(orders, list):
                raise GumError("gum_open_orders_or_unavailable")
            if (self._market_rows(rows, orders)
                    or any(o.get("kind") not in ("TakeProfit", "StopLoss") for o in orders)):
                raise GumError("gum_open_orders_or_unavailable")

    def simulate(self, plan):
        """Walk live depth within the committed FOK cap, without a write."""
        book = self._get(f"/orderbook/{self.contract.symbol}?depth=100")
        if (book.get("symbol") != self.contract.symbol
                or abs(time.time() - _integer(book.get("timestamp"))) > 5
                or _decimal(book.get("lastUpdatedMs"), zero=True) > 5000):
            raise GumError("gum_stale_market")
        buy = plan["side"] == "buy"
        cap = _decimal(plan["price_cap"])
        remaining = _decimal(plan["quantity"])
        total = Decimal(0)
        previous = None
        for px, size in book["asks" if buy else "bids"]:
            price, units = _decimal(px), _decimal(size)
            if (price % self.contract.tick or units % self.contract.step
                    or (previous is not None and (price < previous if buy else price > previous))):
                raise GumError("gum_invalid_book")
            previous = price
            if (buy and price > cap) or (not buy and price < cap):
                break
            matched = min(remaining, units)
            total += matched * price
            remaining -= matched
            if not remaining:
                return {"notional": _text(total), "fee": _text(total * _decimal(plan["taker_fee_bps"]) / 10000)}
        raise GumError("gum_insufficient_depth")

    def _account(self, account_id=None):
        rows = super()._account(account_id)
        family = [r for r in rows if r["subaccountId"] == self.subaccount_id]
        if (len({r["pubkey"] for r in rows}) != len(rows)
                or sum(not r["isolated"] for r in family) != 1
                or any(r["isolated"] and not SYMBOL.fullmatch(r.get("market") or "") for r in family)
                or len({r.get("market") for r in family}) != len(family)):
            raise GumError("gum_invalid_account")
        return rows

    def preflight(self):
        self.started = time.monotonic()
        state = super().preflight()
        market = state["market"]
        self.market = market
        if market.get("status") != "active":
            raise GumError("gum_trading_unavailable")
        # A cross parent with no cross positions or orders should have cash
        # behind every cent. Never size off an unrealized profit or rounding.
        state["free_usdc"] = _text(min(Decimal(state["free_usdc"]), Decimal(state["settlement_usdc"])))
        row = self._position_row
        if row:
            state["position"]["entry"] = _text(_decimal(row.get("avgEntryPrice")).normalize())
            state["position"]["size"] = _text(_decimal(row["size"]).normalize())
        return state

    def check_age(self):
        if not 0 <= time.monotonic() - self.started <= 5:
            raise GumError("gum_stale_account")

    def plan(self, symbol, side, account_id=None):
        plan = super().plan(symbol, side, account_id)
        if plan["action"] == "open":
            market = self.market
            limit = market["orderLimitConfig"]["market"]
            size, cap = _decimal(plan["quantity"]), _decimal(plan["notional_cap"])
            fees = 2 * _decimal(market["takerFeeBps"]) + _decimal(market.get("liquidationFeeBps"))
            tier = market["riskTiers"][0]
            if (cap + _decimal(market.get("openInterest"), zero=True) > _decimal(market.get("maxMarketOpenInterest"))
                    or cap >= _decimal(tier["notionalCap"])
                    or fees + _decimal(tier.get("maintenanceMarginRatioBps")) >= 1000
                    or size > _decimal(limit["maxCloseOrderQty"])
                    or cap > _decimal(limit["maxCloseOrderNotional"])):
                raise GumError("gum_order_limit_exceeded")
        return plan

    def position(self):
        row = self._position_row
        if not row:
            return None
        size = _decimal(row["size"]).normalize()
        entry = _decimal(row.get("avgEntryPrice")).normalize()
        cash = _decimal(row["collateral"])
        return {
            "coin": self.contract.symbol, "side": "long" if row["side"] == "Bid" else "short",
            "entry": float(entry), "entryText": _text(entry), "mark": float(_decimal(row.get("markPrice"))),
            "bust": float(_decimal(row.get("liquidationPrice"))), "leverage": float(size * entry / cash),
            "sizeBase": _text(size), "size": f"{_text(size)} {self.contract.symbol}", "sizeUsd": float(size * entry),
            "collateral": _text(cash), "collateralUsd": float(cash),
        }


class BrowserOrders(PerpsOrders):
    """Overlap only independent reads within one browser preflight."""

    def _preflight_views(self, rows, account_ids):
        # The owner and children have already been validated. Each read uses
        # its own HTTP opener. No journal, signer or permit crosses threads.
        with ThreadPoolExecutor(max_workers=4) as pool:
            positions = pool.submit(self._positions, rows)
            orders = [pool.submit(self._check_orders, rows, [key]) for key in account_ids]
            preferences = pool.submit(self._get, f"/tradingAccount/{self.account_id}/leverage")
            balance = pool.submit(self._get, f"/tradingAccount/{self.account_id}/balances")
            position = positions.result()
            for check in orders:
                check.result()
            prefs, cash = preferences.result(), balance.result()
        return self._market_view(), position, prefs, cash

    def preflight(self):
        state = super().preflight()
        self.check_age()
        return state

    def _fit_open_lots(self, plan, fresh):
        # This review fixes collateral. Neither the lots nor the limit price
        # has been signed or journaled yet. Never round up or widen the cap.
        if _decimal(plan["quantity"]) != _integer(plan["base_lots"]) * self.contract.step:
            raise GumError("gum_plan_lots_changed")
        if fresh["collateral_native"] != plan["collateral_native"]:
            raise GumError("gum_plan_budget_changed")
        if fresh["base_lots"] < plan["base_lots"]:
            plan.update(base_lots=fresh["base_lots"], quantity=fresh["quantity"])
        quantity = _decimal(plan["quantity"])
        notional = quantity * _decimal(fresh["risk_price"])
        limits = self.market["orderLimitConfig"]["market"]
        if quantity < _decimal(limits["minOrderQty"]) or notional < _decimal(limits["minOrderNotional"]):
            raise GumError("gum_below_minimum_order")
        plan.update(notional_cap=_text(notional), risk_price=fresh["risk_price"],
                    unit_margin_budget_usdc=fresh["unit_margin_budget_usdc"],
                    estimated_open_fee_usdc=_text(notional * _decimal(fresh["taker_fee_bps"], zero=True) / 10000))


def _leg(req):
    action, side = req["action"], req["side"]
    if action not in ("open", "close") or side not in ("long", "short"):
        raise GumError("gum_invalid_order")
    return action, "buy" if (side == "long") == (action == "open") else "sell"


def _approved_plan(venue, req):
    action, side = _leg(req)
    if req.get("address") != venue.contract.address or req.get("binding") != venue.binding:
        raise GumError("gum_account_changed")
    plan = venue.plan(venue.contract.symbol, side)
    if plan["action"] != action:
        raise GumError("gum_position_changed")
    if action == "close":
        position = plan["position_before"]
        if (position["entry"] != req.get("entry") or position["size"] != req.get("sizeBase")
                or not plan["reduce_only"] or plan["collateral_native"]):
            raise GumError("gum_position_changed")
    if action == "open":
        reference = _decimal(req.get("reference"))
        if abs(_decimal(plan["risk_price"]) / reference - 1) > Decimal(".02"):
            raise GumError("gum_reference_changed")
    return plan


def _book(path):
    db = sqlite3.connect(path, timeout=1)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS attempts(
        client TEXT PRIMARY KEY, session TEXT NOT NULL, symbol TEXT NOT NULL,
        number INTEGER NOT NULL, leg TEXT NOT NULL, plan TEXT NOT NULL, receipt TEXT,
        UNIQUE(session, number, leg))""")
    return db


def _pending(db, venue):
    row = db.execute("SELECT * FROM attempts WHERE receipt IS NULL").fetchone()
    if not row:
        return None
    if row["symbol"] != venue.contract.symbol:
        raise GumError("gum_pending_order")
    plan = json.loads(row["plan"])
    if plan["binding"] != venue.binding:
        raise GumError("gum_pending_order")
    result = venue.reconcile(plan, row["client"])
    if result["status"] == "filled":
        if row["leg"] == "close":
            if not result["settled"]:
                raise GumError("gum_pending_order")
        else:
            position = result["position"]
            if position["side"] != plan["side"] or _decimal(position["size"]) != _decimal(plan["quantity"]):
                raise GumError("gum_pending_order")
            result["entry"] = venue.position()["entryText"]
    elif result["status"] != "cancelled" or _decimal(result["filled_quantity"], zero=True):
        raise GumError("gum_pending_order")
    with db:
        db.execute("UPDATE attempts SET receipt=? WHERE client=? AND receipt IS NULL",
                   (json.dumps(result), row["client"]))
    return result


def _attempt(db, req, leg):
    return db.execute(
        "SELECT * FROM attempts WHERE session=? AND number=? AND leg=?",
        (req["session"], req["number"], leg),
    ).fetchone()


def _account_view(db, venue, req):
    _pending(db, venue)
    state = venue.preflight()
    position = venue.position()
    leg = req.get("pending")
    if leg:
        if leg not in ("open", "close"):
            raise GumError("gum_invalid_order")
        row = _attempt(db, req, leg)
        if not row:
            raise GumError("gum_missing_intent")
        if not row["receipt"] or json.loads(row["plan"])["binding"] != venue.binding:
            raise GumError("gum_pending_order")
        receipt = json.loads(row["receipt"])
        if receipt["status"] != "filled":
            raise GumError("gum_order_cancelled")
        if leg == "open":
            if (not position or position["entryText"] != receipt["entry"]
                    or _decimal(position["sizeBase"]) != _decimal(receipt["filled_quantity"])
                    or position["side"] != ("long" if receipt["side"] == "buy" else "short")):
                raise GumError("gum_position_changed")
        elif position or receipt.get("settled") is not True:
            raise GumError("gum_position_changed")
    return {"ok": True, "wallet": venue.binding, "balance": float(state["free_usdc"]),
            "position": position, "address": venue.contract.address, "verified": leg}


def _strategy_review(db, venue, req):
    """A new slot requires the preceding slot's settled close on this account."""
    repeat = req["source"] == "monitor" and req["entries"] > 1
    prior = db.execute("SELECT * FROM attempts WHERE session=? ORDER BY number, leg DESC",
                       (req["session"],)).fetchall()
    if not repeat:
        if any("review" in json.loads(row["plan"]) for row in prior):
            raise GumError("gum_invalid_order")
        return None
    review = {key: req[key] for key in ("entries", "collateral", "entryDays", "entryDeadline",
                                        "planId", "symbol", "side")}
    number = req["number"]
    if req["action"] == "open":
        end = review["entryDeadline"]
        if not end - review["entryDays"] * 86400000 <= time.time() * 1000 < end or req["expires"] > end:
            raise GumError("gum_disarmed_or_expired")
    expected = [(i, leg) for i in range(1, number) for leg in ("open", "close")]
    if req["action"] == "close":
        expected.append((number, "open"))
    if [(r["number"], r["leg"]) for r in prior] != expected:
        raise GumError("gum_invalid_order")
    for row in prior:
        plan = json.loads(row["plan"])
        receipt = json.loads(row["receipt"] or "{}")
        if (plan.get("review") != review or plan["binding"] != venue.binding
                or receipt.get("status") != "filled"
                or (row["leg"] == "close" and receipt.get("settled") is not True)):
            raise GumError("gum_position_changed")
    return review


def _dispatch(db, venue, req, permit, enabled):
    action, _ = _leg(req)
    deadline = _integer(req.get("expires")) / 1000
    if not enabled() or not 0 < deadline - time.time() <= 12:
        raise GumError("gum_disarmed_or_expired")
    _pending(db, venue)
    if _attempt(db, req, action):
        raise GumError("gum_duplicate_intent")
    review = _strategy_review(db, venue, req)
    plan = _approved_plan(venue, req)
    if action == "close":
        opening = _attempt(db, req, "open")
        if not opening or not opening["receipt"] or json.loads(opening["plan"])["binding"] != venue.binding:
            raise GumError("gum_position_changed")
        receipt = json.loads(opening["receipt"])
        if (receipt["status"] != "filled" or receipt["entry"] != req["entry"]
                or _decimal(receipt["filled_quantity"]) != _decimal(req["sizeBase"])
                or receipt["side"] != plan["position_before"]["side"]):
            raise GumError("gum_position_changed")
    key = f"{venue.binding}:{req['session']}:{req['number']}:{action}"
    client = str(int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "little"))
    transport = venue.call

    def record_once(method, path, owner, body):
        if method == "POST":
            if path != "/order/create" or not enabled() or time.time() >= deadline:
                raise GumError("gum_disarmed_or_expired")
            venue.check_age()
            # Commit before the only network write. After any interruption the
            # sole permitted operation on this row is read-only reconciliation.
            with db:
                recorded = {**plan, "review": review} if review else plan
                db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?,NULL)",
                           (client, req["session"], req["symbol"], req["number"], action, json.dumps(recorded)))
            if not enabled() or time.time() >= deadline:
                raise GumError("gum_disarmed_or_expired")
        return transport(method, path, owner, body)

    def approve(fresh):
        if fresh["taker_fee_bps"] != plan["taker_fee_bps"]:
            raise GumError("gum_fee_changed")
        if action == "open" and abs(_decimal(fresh["risk_price"]) / _decimal(req["reference"]) - 1) > Decimal(".02"):
            raise GumError("gum_reference_changed")
        if "depth" not in plan:
            plan["depth"] = venue.simulate(plan)
        venue.check_age()
        granted = permit()
        venue.check_age()
        return granted

    venue.call = record_once
    try:
        venue.submit_leg(plan, client, enabled=enabled, deadline=deadline, approve_fresh=approve)
    finally:
        venue.call = transport
    return {"ok": True, "pending": True}


def _private(path, directory=False):
    info = path.lstat()
    if (info.st_uid != os.getuid() or info.st_mode & 0o077
            or not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)):
        raise GumError("gum_private_state_required")


def policy_at(home):
    _private(home, True)
    path = home / "policy.json"
    _private(path)
    policy = json.loads(path.read_text())
    if (not isinstance(policy, dict)
            or not re.fullmatch(r"chrome-extension://[a-p]{32}/", policy.get("origin", ""))
            or type(policy.get("reviewed_orders")) is not bool):
        raise GumError("gum_policy_unavailable")
    return policy


def process(home, policy, req, permit, *, call=_http, signer=None):
    # Loaded clients keep their existing reviews and exits across a host update.
    if req.get("version") not in ("1.0.0", "1.1.0", VERSION):
        raise GumError("gum_host_version")
    if req["action"] == "ping":
        return {"ok": True, "version": VERSION, "reviewed": policy["reviewed_orders"]}
    if not SESSION.fullmatch(req["session"]):
        raise GumError("gum_invalid_order")
    entries = _integer(req["entries"], maximum=10)
    _integer(req["number"], maximum=entries)
    amount = _amount(req["collateral"])
    if (amount * entries > 100 or (req["source"] == "monitor" and amount > 10)
            or req["source"] not in ("monitor", "dashboard")):
        raise GumError("gum_invalid_collateral")
    if req["source"] == "monitor" and entries > 1:
        if (req["version"] == "1.0.0" or not isinstance(req.get("planId"), str)
                or not re.fullmatch("[a-f0-9]{32}", req["planId"])
                or _integer(req.get("entryDays")) not in (1, 7, 30)):
            raise GumError("gum_invalid_order")
        _integer(req.get("entryDeadline"))
    elif any(key in req for key in ("planId", "entryDays", "entryDeadline")):
        raise GumError("gum_invalid_order")
    venue = BrowserOrders(policy, req["symbol"], req["collateral"], call=call, signer=signer)
    book = home / BOOK
    if os.path.lexists(book):
        _private(book)

    def enabled():
        return (policy["reviewed_orders"] is True and not os.path.lexists(home / "KILL")
                and policy == policy_at(home))

    if req["action"] == "read":
        with closing(_book(book)) as db:
            return _account_view(db, venue, req)
    if not enabled():
        raise GumError("gum_disarmed_or_expired")
    if signer is None:
        def sign(message):
            return load_signer(Path(policy["key_file"]), policy["owner"])(message)
        venue.signer = sign
    with gum_account_owner(venue, "perps-api", book), closing(_book(book)) as db:
        return _dispatch(db, venue, req, permit, enabled)


def receive(stream):
    length, = struct.unpack("<I", stream.read(4))
    if not 1 <= length <= 4096:
        raise GumError("gum_invalid_request")
    payload = stream.read(length)
    if len(payload) != length:
        raise GumError("gum_invalid_request")
    value = json.loads(payload)
    if not isinstance(value, dict):
        raise GumError("gum_invalid_request")
    return value


def send(stream, value):
    data = json.dumps(value, allow_nan=False).encode()
    stream.write(struct.pack("<I", len(data)) + data)
    stream.flush()


def serve(home, origin, source, target):
    # One native port per read or leg. No general signing or transaction RPC.
    def permit():
        nonce = os.urandom(16).hex()
        send(target, {"authorize": nonce})
        return receive(source) == {"permit": nonce}

    try:
        policy = policy_at(home)
        if origin != policy["origin"]:
            raise GumError("gum_invalid_origin")
        result = process(home, policy, receive(source), permit)
    except GumAmbiguous:
        result = {"ok": False, "error": "gum_submission_requires_reconciliation"}
    except GumError as exc:
        result = {"ok": False, "error": str(exc)}
    except Exception:  # noqa: BLE001 - no exception details or signing paths cross this boundary
        result = {"ok": False, "error": "gum_host_unavailable"}
    send(target, result)


def main():
    os.umask(0o077)
    if len(sys.argv) == 2 and sys.argv[1] == "--check":
        policy = policy_at(HOME)
        venue = PerpsOrders(policy, "BNB", "1")
        state = venue.preflight()
        print(json.dumps({"version": VERSION, "market": venue.contract.symbol,
                          "flat": state["position"]["side"] is None, "ordersClear": True,
                          "reviewed": policy["reviewed_orders"], "freeUSDC": state["free_usdc"]}))
        return
    if len(sys.argv) == 2:
        serve(HOME, sys.argv[1], sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
