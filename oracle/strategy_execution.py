"""Single-position owner ledger and one-shot FOK execution for GUM account zero."""

from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from decimal import Decimal
from pathlib import Path

from .gum_orders import CONTRACTS, GumError, _decimal, gum_account_owner
from .gum_signer import load_signer
from .perps_api import BOOK, HOME, PerpsOrders, _private, policy_at
from .strategy_lab import (
    DAY,
    FOLD,
    STEP,
    VERSION,
    add_signal,
    digest,
    encode,
    entry_amount,
    exit_reason,
)
from .strategy_sources import ROOT, Reads, journal, signal_current

DIRECTORY = ROOT / "perps-agent"
MANDATE = {
    "version": VERSION,
    "venue": "jupiter-gum",
    "account": 0,
    "max_leverage": 10,
    "order_usdc": 10,
    "position_usdc": 20,
    "adds": 1,
    "cumulative_usdc": 100,
    "stop_loss_usdc": 20,
    "isolated": True,
    "existing": "monitor",
}
ANCHOR = "strategy-agent.json"
DB = "ledger.sqlite3"
MICRO = 1_000_000
LEVERAGE = 8


def require(condition, reason):
    if not condition:
        raise GumError(reason)


def get(db, key, default=None):
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, key, value):
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, encode(value)))


def ledger(directory=DIRECTORY, home=HOME, *, initialize=False):
    _private(directory, True)
    path = directory / DB
    if os.path.lexists(path):
        _private(path)
    else:
        require(initialize and not os.path.lexists(home / ANCHOR), "missing_ledger")
        path.touch(mode=0o600, exist_ok=False)
    db = sqlite3.connect(path, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA synchronous=FULL")
    if initialize:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS orders(client TEXT PRIMARY KEY, ticket TEXT UNIQUE NOT NULL,
              paid INTEGER NOT NULL, decision TEXT NOT NULL, plan TEXT NOT NULL, receipt TEXT);
            CREATE TABLE IF NOT EXISTS cycles(slot INTEGER PRIMARY KEY, at INTEGER NOT NULL,
              summary TEXT NOT NULL, decisions BLOB);
            CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, hour INTEGER, value BLOB);
            CREATE TABLE IF NOT EXISTS paper(key TEXT PRIMARY KEY, state BLOB);
        """)
    return db


def binding(policy):
    require(type(policy["subaccount"]) is int and policy["subaccount"] == 0, "outside_mandate")
    return {"mandate": MANDATE, "binding": digest(policy)}


def arm(db, policy, home=HOME):
    """Pair once. Losing either half never silently starts a fresh budget."""
    token = binding(policy)
    require(
        policy["reviewed_orders"] is True
        and policy_at(home) == policy
        and not os.path.lexists(home / "KILL"),
        "host_disabled",
    )
    previous = get(db, "authorization")
    if previous is None:
        require(not os.path.lexists(home / ANCHOR) and not spent(db), "missing_authorization")
        with db:
            put(db, "authorization", token)
    require(get(db, "authorization") == token, "binding_changed")
    path = home / ANCHOR
    if not os.path.lexists(path):
        require(not db.execute("SELECT 1 FROM orders").fetchone(), "missing_anchor")
        with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w") as stream:
            stream.write(encode(token))
            stream.flush()
            os.fsync(stream.fileno())
    _private(path)
    require(json.loads(path.read_text()) == token, "binding_changed")


def enabled(db, policy, reducing=False, directory=DIRECTORY, home=HOME):
    anchor = home / ANCHOR
    if (
        not get(db, "authorization")
        or policy.get("reviewed_orders") is not True
        or any(os.path.lexists(p / "KILL") for p in (home, directory))
        or (not reducing and (os.path.lexists(directory / "PAUSE") or get(db, "halt")))
    ):
        return False
    _private(anchor)
    return (
        binding(policy) == get(db, "authorization") == json.loads(anchor.read_text())
        and policy_at(home) == policy
    )


def spent(db):
    total, count = db.execute("SELECT coalesce(sum(paid),0),count(*) FROM orders").fetchone()
    require(
        [total, count] == get(db, "reserved", [0, 0]) and 0 <= total <= 100 * MICRO, "corrupt_reservations"
    )
    return total


def pending(db):
    rows = db.execute("SELECT * FROM orders WHERE receipt IS NULL").fetchall()
    require(len(rows) <= 1, "pending_conflict")
    return rows[0] if rows else None


def risk(db, amount, active, open_loss=0):
    """Amounts are collateral. Risk budget never recycles, even on cancellation."""
    require(not pending(db), "unknown_outcome")
    require(type(amount) is int and 0 < amount <= MANDATE["order_usdc"], "per_order")
    require(spent(db) + amount * MICRO <= MANDATE["cumulative_usdc"] * MICRO, "cumulative")
    paid = 0
    if active:
        require(active["adds"] == 0 and active["rule"]["mode"] == "reverse_add", "add_forbidden")
        paid = active["paid"]
        require(type(paid) is int and 0 < paid <= 10, "invalid_paid")
    require(paid + amount <= MANDATE["position_usdc"], "position_limit")
    closed = [
        json.loads(row[0])
        for row in db.execute("SELECT receipt FROM orders WHERE paid=0 AND receipt IS NOT NULL")
    ]
    booked = sum(r["net_micro"] for r in closed if r["status"] == "filled")
    require(type(booked) is int and booked == get(db, "realized_micro", 0), "loss_budget_inconsistent")
    loss = max(0, -booked)
    require(type(loss) is int and type(open_loss) is int and open_loss >= 0, "invalid_loss")
    require(
        not get(db, "halt")
        and loss + open_loss < MANDATE["stop_loss_usdc"] * MICRO
        and loss + (paid + amount) * MICRO <= MANDATE["stop_loss_usdc"] * MICRO,
        "loss_budget",
    )


def position_loss(row, active, fee_bps):
    """Isolated equity is net of booked fees/funding. Reserve payable and exit cost."""
    quantity = _decimal(row["size"])
    price, entry = _decimal(row["markPrice"]), _decimal(row["avgEntryPrice"])
    equity = _decimal(row["collateral"]) + active["sign"] * quantity * (price - entry)
    equity -= _decimal(row["pendingFundingPayable"], zero=True)
    equity -= quantity * price * (_decimal(fee_bps) + 50) / 10000
    return math.ceil(max(Decimal(0), active["paid"] - equity) * MICRO)


class AgentOrders(PerpsOrders):
    """Only this subclass can request a single same-side increase."""

    def __init__(self, policy, symbol, amount, reads, *, active=None, add=False, signer=None):
        binding(policy)
        super().__init__(policy, symbol, str(amount), call=reads, signer=signer)
        self.leverage = Decimal(LEVERAGE)
        self.max_order_notional_usdc = self.amount * self.leverage
        self.active, self.add = active, add
        self.executed = {}

    def _order_history(self):
        for r in super()._order_history():
            self.executed[r["clientOrderId"]] = r.get("executedCollateral")
            yield r

    def _increase_owned(self, state):
        if not self.add:
            return False
        a = self.active
        require(
            a
            and a["adds"] == 0
            and a["rule"]["mode"] == "reverse_add"
            and a["position"] == state["position"]
            and a["rule"]["symbol"] == self.contract.symbol
            and a["paid"] + self.amount <= 20
            and self.amount <= 10,
            "not_owned",
        )
        require(_decimal(state["idle_isolated_usdc"], zero=True) <= a["paid"], "unexpected_collateral")
        return True

    def plan(self, symbol, side, account_id=None):
        plan = super().plan(symbol, side, account_id)
        if self.active:
            require(
                self.active["position"] == plan["position_before"]
                and self.active["rule"]["symbol"] == symbol,
                "ownership_changed",
            )
        else:
            require(plan["position_before"]["side"] is None, "already_held")
        if self.add:
            require(plan["action"] == "open" and self.active, "invalid_add")
            size = _decimal(plan["quantity"]) + _decimal(plan["position_before"]["size"])
            total = _decimal(plan["risk_price"]) * size
            tier = self.market["riskTiers"][0]
            limits = self.market["orderLimitConfig"]["market"]
            cash = _decimal(self._position_row["collateral"])
            entry = _decimal(self._position_row["avgEntryPrice"])
            price = _decimal(self.market["markPrice"])
            pnl = self.active["sign"] * (price - entry) * _decimal(plan["position_before"]["size"])
            available = cash + pnl - _decimal(self._position_row["pendingFundingPayable"], zero=True)
            require(
                total < _decimal(tier["notionalCap"])
                and total
                <= min(
                    _decimal(limits["maxCloseOrderNotional"]),
                    _decimal(self.market["maxAccountPositionNotional"]),
                )
                and size <= _decimal(limits["maxCloseOrderQty"])
                and available > 0
                and total <= 10 * (available + self.amount - total * Decimal("0.01")),
                "combined_exposure",
            )
        return plan


def history(db):
    return [
        (json.loads(p), json.loads(r))
        for p, r in db.execute("SELECT plan,receipt FROM orders WHERE receipt IS NOT NULL")
    ]


def reconcile(db, policy, reads):
    """Never post from recovery. Any uncertainty leaves the reservation in place."""
    row = pending(db)
    if not row:
        return
    decision, plan = map(json.loads, (row["decision"], row["plan"]))
    v = AgentOrders(policy, plan["symbol"], plan["allocation"], reads)
    receipt = v.reconcile(plan, row["client"])
    old = get(db, "active")
    require(old == decision["before"], "changed_before_settlement")
    if receipt["status"] == "cancelled" and _decimal(receipt["filled_quantity"], zero=True) == 0:
        require(sorted(map(list, v.filled_order_identifiers())) == decision["prior"], "unexpected_fill")
        active = old
    elif receipt["status"] != "filled":
        raise GumError("unknown_outcome")
    else:
        ids = sorted(decision["prior"] + [[receipt["order_id"], row["client"]]])
        require(sorted(map(list, v.filled_order_identifiers())) == ids, "foreign_fill")
        if plan["reduce_only"]:
            require(old and receipt["settled"] and receipt["position"]["side"] is None, "not_settled")
            returned = _decimal(-Decimal(v.executed[row["client"]]), zero=True)
            receipt["net_micro"] = math.floor(returned * MICRO) - old["paid"] * MICRO
            active = None
        else:
            position = v.preflight()["position"]
            expected = _decimal(plan["position_before"]["size"], zero=True) + _decimal(plan["quantity"])
            require(
                position["side"] == plan["side"] and _decimal(position["size"]) == expected,
                "fill_not_matched",
            )
            active = (
                dict(old)
                if old
                else {
                    "rule": decision["rule"],
                    "sign": decision["sign"],
                    "opened": decision["at"],
                    "paid": 0,
                    "adds": 0,
                    "key": decision["key"],
                    "bar": decision["bar"],
                }
            )
            active.update(
                position=position,
                paid=active["paid"] + decision["amount"],
                adds=active["adds"] + int(bool(old)),
                fills=ids,
            )
            require(active["adds"] <= 1 and active["paid"] <= 20, "unexpected_increase")
    with db:
        if "net_micro" in receipt:
            net = receipt["net_micro"]
            cumulative = get(db, "realized_micro", 0) + net
            put(db, "realized_micro", cumulative)
            if cumulative <= -20 * MICRO:
                put(db, "halt", "realized_loss")
            perf = get(db, "performance", {})
            perf.setdefault(old["key"], []).append(net)
            put(db, "performance", perf)
        put(db, "active", active)
        db.execute(
            "UPDATE orders SET receipt=? WHERE client=? AND receipt IS NULL", (encode(receipt), row["client"])
        )


def validated(record, now):
    rule = record["rule"]
    require(
        record["key"] == digest(rule)
        and rule["version"] == VERSION
        and rule["symbol"] in CONTRACTS
        and record["market"] == "GUM:" + rule["symbol"]
        and record["outcome"] in ("promote", "hold", "resize", "roll_back")
        and record["reason"] == "eligible"
        and 0 < record["score"] < math.inf
        and 0 <= now - record["at"] < 90
        and record["at"] // STEP == now // STEP
        and record["interval"] in (3600, 86400)
        and record["bar"] == now // record["interval"] * record["interval"]
        and 0 < record["since"] <= now // DAY * DAY - 2 * FOLD
        and all(record["paper"][k][0] >= 20 and record["paper"][k][1] > 0 for k in ("normal", "stress"))
        and record["training_net"] > 0
        and record["training_n"] >= 10
        and rule["mode"] in ("hold", "reverse_add", "double_after_loss", "early_exit")
        and 0 < rule["stop"] < 1
        and 0 < rule["target"] <= 10
        and 0 < rule["hold"] <= 90 * 86400,
        "invalid_decision",
    )
    encode(record)


def submit(db, policy, reads, action, reason, record=None, *, directory=DIRECTORY, home=HOME, signer=None):
    """Called only inside the shared account fence. One journal commit per intent."""
    reducing, adding = action == "exit", action == "resize"
    active = get(db, "active")
    now = int(time.time())
    require(action in ("enter", "resize", "exit") and not pending(db), "blocked_action")
    require((active is not None) == (adding or reducing), "wrong_position")
    require(enabled(db, policy, reducing, directory, home), "disarmed")
    if not reducing:
        journal(home / BOOK)
    if reducing:
        rule, key, bar, sign, amount = (active[k] for k in ("rule", "key", "bar", "sign", "paid"))
        require(
            key == digest(rule)
            and sign in (-1, 1)
            and reason
            in ("stop", "target", "timeout", "signal_lost", "early_exit", "loss_stop", "leverage_stop"),
            "invalid_exit",
        )
        amount = min(10, amount)
    else:
        validated(record, now)
        key, rule, bar = record["key"], record["rule"], record["bar"]
        require(get(db, "selected") == key and get(db, "intent") == digest(record), "decision_changed")
        performance = get(db, "performance", {}).get(key, [])
        amount = (
            10
            if adding or (len(performance) >= 3 and min(performance[-3:]) > 0)
            else entry_amount(
                rule,
                bool(performance and performance[-1] < 0),
                reversal=record["quote"].get("turn") == record["signal"],
            )
        )
        if adding:
            require(
                record["add_now"] is True and key == active["key"] and rule == active["rule"],
                "different_strategy",
            )
            sign = active["sign"]
        else:
            sign = record["signal"]
            require(
                record["entry_now"] is True
                and type(sign) is int
                and sign in (-1, 1)
                and signal_current(record),
                "signal_lost",
            )
        require(0 < record["quote"]["delay"] <= 15, "execution_lag")
        risk(db, amount, active)
    sym = rule["symbol"]
    v = AgentOrders(
        policy,
        sym,
        amount,
        reads,
        active=active,
        add=adding,
        signer=signer or (lambda message: load_signer(Path(policy["key_file"]), policy["owner"])(message)),
    )
    prior = sorted(map(list, v.filled_order_identifiers()))
    require(not active or active["fills"] == prior, "foreign_fill")
    side = "buy" if (sign == 1) != reducing else "sell"
    plan = v.plan(sym, side)
    require(
        plan["action"] == ("close" if reducing else "open")
        and plan["reduce_only"] is reducing
        and plan["isolated"] is True
        and _decimal(plan["leverage"]) <= 10,
        "unexpected_leg",
    )
    deadline = time.time() + 12
    # Repeated entries for the same strategy and same signal are impossible.
    # A positively cancelled, zero-fill exit can be reconsidered on a later
    # guard tick. A missing or disputed result always stays pending.
    ticket = digest([key, bar, action, active["opened"] if active else None, now // 20 if reducing else None])
    client = str(int(ticket[:16], 16) or 1)
    require(not db.execute("SELECT 1 FROM orders WHERE ticket=?", (ticket,)).fetchone(), "used_signal")

    def permit():
        return time.time() < deadline and enabled(db, policy, reducing, directory, home)

    def approve(fresh):
        if fresh["taker_fee_bps"] != plan["taker_fee_bps"]:
            return False
        if not reducing:
            validated(record, int(time.time()))
            q = record["quote"]
            if (
                float(fresh["taker_fee_bps"]) != q["fee"]
                or not 0 <= time.time() - q["funding_at"] <= 300
                or not -5 <= time.time() - q["stamp"] <= 90
            ):
                return False
            if adding:
                snap = dict(q, mark=float(v.market["markPrice"]))
                pos = dict(active, entry=float(active["position"]["entry"]))
                if not add_signal(pos, snap) or exit_reason(pos, snap["mark"], time.time()):
                    return False
                risk(db, amount, active, position_loss(v._position_row, active, fresh["taker_fee_bps"]))
        if "depth" not in plan:
            plan["depth"] = v.simulate(plan)
        return permit()

    def once(method, path, owner, body=None):
        if method != "POST":
            return reads(method, path, owner, body)
        require(
            path == "/order/create"
            and permit()
            and body["clientOrderId"] == client
            and body["subaccountId"] == 0
            and body["isIsolated"] is True
            and body["reduceOnly"] is reducing
            and not pending(db),
            "invalid_write",
        )
        paid = 0 if reducing else amount * MICRO
        if not reducing:
            risk(db, amount, active)
            require(
                0 < body["collateralAmount"] == paid and int(time.time()) // STEP == now // STEP,
                "size_changed",
            )
        else:
            require(body["collateralAmount"] == 0, "unexpected_close_cost")
        decision = {
            "at": now,
            "cycle": now // STEP,
            "version": VERSION,
            "key": key,
            "rule": rule,
            "bar": bar,
            "action": action,
            "reason": reason,
            "before": active,
            "prior": prior,
            "sign": sign,
            "amount": 0 if reducing else amount,
            "units": plan["quantity"],
            "fee_usdc": plan["depth"]["fee"],
            "evidence": record,
        }
        reads.take()
        with db:
            total = spent(db)
            db.execute(
                "INSERT INTO orders VALUES(?,?,?,?,?,NULL)",
                (client, ticket, paid, encode(decision), encode(plan)),
            )
            put(db, "reserved", [total + paid, get(db, "reserved", [0, 0])[1] + 1])
        require(permit(), "expired_after_reserve")
        return reads.call(method, path, owner, body)

    v.call = once
    v.submit_leg(plan, client, enabled=permit, deadline=deadline, approve_fresh=approve)
    reconcile(db, policy, reads)


def protect(db, policy, reads=None, *, directory=DIRECTORY, home=HOME, lost=False):
    """Runs independently of discovery. Never take over a foreign position."""
    reads = reads or Reads(96)
    active = get(db, "active")
    if not active and not pending(db):
        return "idle"
    fence = AgentOrders(policy, "BNB", 5, reads)
    with gum_account_owner(fence, "perps-api", home / BOOK):
        reconcile(db, policy, reads)
        active = get(db, "active")
        if not active:
            return "settled"
        sym = active["rule"]["symbol"]
        v = AgentOrders(policy, sym, 5, reads, active=active)
        state = v.preflight()
        require(
            state["position"] == active["position"]
            and sorted(map(list, v.filled_order_identifiers())) == active["fills"],
            "ownership_changed",
        )
        p = v.position()
        loss = position_loss(v._position_row, active, v.market["takerFeeBps"])
        reason = exit_reason(dict(active, entry=p["entry"]), p["mark"], time.time(), lost)
        if p["leverage"] > MANDATE["max_leverage"]:
            reason = "leverage_stop"
        with db:
            put(db, "guard", {"at": int(time.time()), "loss_micro": loss, "mark": p["mark"], "symbol": sym})
            if loss - get(db, "realized_micro", 0) >= MANDATE["stop_loss_usdc"] * MICRO:
                put(db, "halt", "open_loss")
                reason = "loss_stop"
        if reason:
            submit(db, policy, reads, "exit", reason, directory=directory, home=home)
            return reason
        return "hold"
