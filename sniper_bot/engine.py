"""One locked decision at a time. Uncertain sends can only transition through settlement."""

from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import stat
import time
import tomllib
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from http.client import HTTPSConnection
from itertools import pairwise

from . import STRATEGY
from .calendar_risk import MOVES, calendar_risk

D = Decimal
DAY = 86400
MAX_ORDER = D("10")
LOSS_STOP = D("10")
PAPER_FEE = D("0.0082")


class Blocked(Exception):
    """Reasons are fixed strings. Never surface a server reply or configuration value."""


class WaitingForBars(Blocked):
    """No decision made. A paper watcher can await the next closed interval."""


def require(condition, message):
    if not condition:
        raise Blocked(message)


def _finite(raw):
    try:
        value = D(str(raw))
    except InvalidOperation:
        raise Blocked("Invalid amount") from None
    require(value.is_finite(), "Invalid amount")
    return value


def number(raw, *, positive=True):
    value = _finite(raw)
    require(value > 0 if positive else value >= 0, "Invalid amount")
    return value


def private(path):
    directory = path.parent.lstat()
    require(
        stat.S_ISDIR(directory.st_mode)
        and directory.st_uid == os.getuid()
        and directory.st_mode & 0o077 == 0,
        "Unsafe settings directory",
    )
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as stream:
        meta = os.fstat(stream.fileno())
        require(
            stat.S_ISREG(meta.st_mode)
            and meta.st_uid == os.getuid()
            and meta.st_nlink == 1
            and meta.st_mode & 0o077 == 0
            and meta.st_size <= 8192,
            "Unsafe private settings",
        )
        return tomllib.load(stream)


def request(host, path, body=None, headers=None):
    with closing(HTTPSConnection(host, timeout=5)) as conn:
        conn.request(
            "GET" if body is None else "POST",
            path,
            body=body,
            headers={"User-Agent": "Sniper-spot/2", **(headers or {})},
        )
        with conn.getresponse() as reply:
            require(reply.status == 200, "Venue unavailable")
            data = reply.read(1024 * 1024 + 1)
    require(len(data) <= 1024 * 1024, "Oversized venue reply")
    return json.loads(data, parse_float=D)


def ticker(asset, now=time.time):
    start = now()
    data = request("api.exchange.coinbase.com", f"/products/{asset}-USD/ticker")
    stamp = datetime.fromisoformat(data["time"])
    bid, ask = number(data["bid"]), number(data["ask"])
    end = now()
    require(
        stamp.utcoffset() is not None
        and 0 <= end - stamp.timestamp() <= 30
        and 0 <= end - start <= 5
        and bid <= ask <= bid * D("1.005"),
        "Stale or wide reference",
    )
    return bid, ask


@dataclass(frozen=True)
class Scope:
    venue: str
    asset: str
    step: int
    mode: str = "paper"
    usd: Decimal = MAX_ORDER
    control: str | None = None

    def __post_init__(self):
        assets = {
            "jupiter": ("SOL",),
            "kraken": ("SOL", "ETH", "BTC", "LTC", "LINK", "ZEC"),
        }
        if self.control == "calendar":
            require(
                self.mode == "paper"
                and self.step in (300, 3600)
                and self.asset in MOVES,
                "Calendar requires BTC, ETH or SOL paper at 300 or 3600 seconds",
            )
        elif self.control is not None:
            require(
                self.control in ("btc200", "trend", "switch")
                and self.mode == "paper"
                and self.step == DAY,
                "Single-rule controls are daily paper only",
            )
        require(
            self.mode in ("paper", "preview", "live")
            and self.asset in assets.get(self.venue, ())
            and self.step in (300, 3600, DAY)
            and 0 < number(self.usd) <= MAX_ORDER,
            "Unsupported venue, asset, interval or budget",
        )

    @property
    def name(self):
        suffix = f"-{self.asset}-{self.step}" if self.mode == "paper" else ""
        return f"{self.mode}-{self.venue}{suffix}" + (
            f"-{self.control}" if self.control else ""
        )

    def binding(self, account):
        return {
            "strategy": self.control or STRATEGY,
            "venue": self.venue,
            "asset": self.asset,
            "step": self.step,
            "mode": self.mode,
            "account": account,
        }


def _check_checkpoint(state, event, scope):
    """Never treat a broken intent as an idle, tradable ledger."""
    reason = "Invalid ledger checkpoint. Reconcile before continuing"
    require(
        isinstance(state, dict)
        and isinstance(state.get("binding"), dict)
        and event in ("intent", "received", "filled", "no-fill", "hold", "validated")
        and type(state.get("bar")) is int
        and state["bar"] >= 0
        and state["bar"] % scope.step == 0
        and type(state.get("day")) is int
        # A recovery may settle a prior day's intent. A day older than the
        # decision would reset the loss stop again on the next tick.
        and state["day"] >= state["bar"] // DAY
        and "pending" in state,
        reason,
    )
    qty = number(state.get("qty"), positive=False)
    basis = number(state.get("basis"), positive=False)
    number(state.get("loss"), positive=False)
    _finite(state.get("pnl"))
    require(qty.is_zero() == basis.is_zero(), reason)
    pending = state["pending"]
    require((event in ("intent", "received")) == (pending is not None), reason)
    if pending is not None:
        require(
            isinstance(pending, dict)
            and isinstance(pending.get("id"), str)
            and pending["id"]
            and pending.get("bar") == state["bar"]
            and isinstance(pending.get("plan"), dict)
            and pending.get("side") == ("sell" if qty else "buy"),
            reason,
        )
        size = number(pending.get("size"))
        require(size == qty if qty else size <= MAX_ORDER, reason)


@contextmanager
def journal(root, scope):
    root.mkdir(mode=0o700, exist_ok=True)
    meta = root.lstat()
    require(
        stat.S_ISDIR(meta.st_mode)
        and meta.st_uid == os.getuid()
        and meta.st_mode & 0o077 == 0,
        "Unsafe state directory",
    )

    @contextmanager
    def private_file(path):
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
        fd = os.open(path, flags, 0o600)
        try:
            info = os.fstat(fd)
            require(
                stat.S_ISREG(info.st_mode)
                and info.st_nlink == 1
                and info.st_mode & 0o077 == 0
                and info.st_uid == os.getuid(),
                "Unsafe ledger or lock",
            )
            yield fd
        finally:
            os.close(fd)

    # On macOS, flock on the database conflicts with SQLite's own byte-range locks.
    path = root / (scope.name + ".sqlite")
    # Preview and live may use the same account and Kraken nonce sequence.
    lock_name = scope.name if scope.mode == "paper" else scope.venue
    with private_file(root / (lock_name + ".lock")) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with private_file(path):
            pass  # Create or validate the database before letting SQLite open it.
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS events(at REAL, event TEXT, state TEXT)"
            )
            if scope.mode == "paper":
                # Keep the trailing fill query independent of the number of
                # hold rows. Only settlements occupy the partial index.
                db.execute(
                    "CREATE INDEX IF NOT EXISTS paper_fills ON events(event) "
                    "WHERE event='filled'"
                )
            row = db.execute(
                "SELECT state, event FROM events ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            state = (
                json.loads(row[0])
                if row
                else {
                    "bar": 0,
                    "qty": "0",
                    "basis": "0",
                    "pnl": "0",
                    "loss": "0",
                    "day": 0,
                    "pending": None,
                    "binding": None,
                }
            )

            if row:
                _check_checkpoint(state, row[1], scope)

            def record(event):
                with db:
                    db.execute(
                        "INSERT INTO events VALUES (?, ?, ?)",
                        (time.time(), event, json.dumps(state, allow_nan=False)),
                    )

            yield state, record


class Paper:
    """Forward observations at the public touch. Model 82 bp each side, no credentials."""

    account = "paper"

    @staticmethod
    def _fill(side, size, price):
        units = size / (price * (1 + PAPER_FEE)) if side == "buy" else size
        cash = units * price
        return [str(units), str(cash), str(cash * PAPER_FEE)]

    def reconcile(self, qty, pending):
        if pending:
            # A legacy paper intent could be written before the final risk
            # check. Its quoted fill alone cannot establish acceptance.
            require(
                pending.get("paper_admitted") is True,
                "Unconfirmed paper intent. Ledger preserved without booking a fill",
            )
            # A buy budget and fee alone cannot prove the number of units.
            # Never infer the original touch from a fill or a later quote.
            plan = pending["plan"]
            require(
                isinstance(plan.get("price"), str),
                "Missing paper execution price. Ledger preserved without booking a fill",
            )
            size, price = number(pending["size"]), number(plan["price"])
            fill = self._fill(pending["side"], size, price)
            require(
                pending["side"] == ("sell" if qty else "buy")
                and (size == qty if qty else size <= MAX_ORDER)
                and plan.get("fill") == fill,
                "Inconsistent simulated fill. Ledger preserved",
            )
            return fill

    def plan(self, scope, side, size, clock):
        bid, ask = ticker(scope.asset, clock)
        price = ask if side == "buy" else bid
        return {"price": str(price), "fill": self._fill(side, size, price)}

    def send(self, pending, live, admit):
        require(not live, "Paper adapter is isolated")
        admit()
        pending["paper_admitted"] = True


def settle(state, fill, record):
    require(fill is not None, "Unresolved order. No resubmission")
    units, cash, fee = [number(v, positive=False) for v in fill]
    qty, basis, pnl, loss = (D(state[k]) for k in ("qty", "basis", "pnl", "loss"))
    pending = state["pending"]
    require((units > 0) == (cash > 0), "Incomplete fill")
    change = -fee
    if pending["side"] == "buy":
        require(qty == 0 and cash <= D(pending["size"]), "Unexpected purchase")
        qty, basis = units, cash
    elif units:
        require(0 < units <= qty, "Sale exceeds owned quantity")
        used = basis if units == qty else basis * units / qty
        qty, basis = qty - units, basis - used
        change += cash - used
    state.update(
        qty=str(qty),
        basis=str(basis),
        pnl=str(pnl + change),
        loss=str(loss + max(-change, D(0))),
        pending=None,
        last={
            "id": pending["id"],
            "side": pending["side"],
            "units": str(units),
            "cash": str(cash),
            "fee": str(fee),
        },
    )
    record("filled" if units else "no-fill")
    return "filled" if units else "no-fill"


def read_signal(asset, step):
    from research.opportunities.sniper import current_scan
    from research.opportunities.sniper_market import CandleGap

    try:
        return current_scan(asset, step, signal_only=True)["v2"]
    except CandleGap as exc:
        raise WaitingForBars(str(exc)) from None


def _paper_evidence(root, scope, quantity):
    """Describe recent closed paper cycles only, without updating the journal."""
    window, minimum = 30, 20
    report = {"status": "wait", "window": window, "minimum": minimum}
    # Paper buys once and sells the whole position. Read the most recent
    # fills under the existing journal lock, omitting any still-open buy.
    try:
        uri = (root / (scope.name + ".sqlite")).absolute().as_uri() + "?mode=ro"
        open_buy = number(quantity, positive=False) > 0
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
            fills = [
                json.loads(raw)
                for (raw,) in db.execute(
                    "SELECT state FROM events WHERE event='filled' "
                    "ORDER BY rowid DESC LIMIT ?",
                    (2 * window + int(open_buy),),
                )
            ]
        binding = scope.binding("paper")
        seen = set()
        for row in fills:
            last = row["last"]
            trade_id = last["id"]
            cash = number(last["cash"])
            _finite(row["pnl"])
            if (
                row["binding"] != binding
                or row["pending"] is not None
                or number(last["fee"]) != cash * PAPER_FEE
                or number(row["basis"], positive=False)
                != (cash if last["side"] == "buy" else 0)
                or not isinstance(trade_id, str)
                or not trade_id
                or trade_id in seen
            ):
                raise ValueError
            seen.add(trade_id)
        # Read newest first. Fees are realized at the fill, cost basis on sale.
        # Compare the saved totals before trusting any reconstructed outcome.
        for current, previous in pairwise(fills):
            last = current["last"]
            delta = -D(last["fee"])
            if last["side"] == "sell":
                delta += D(last["cash"]) - D(previous["basis"])
            if D(current["pnl"]) != D(previous["pnl"]) + delta:
                raise ValueError
        if open_buy:
            current = fills.pop(0)
            if number(current["qty"]) != D(quantity):
                raise ValueError
            entry = current["last"]
            if entry["side"] != "buy" or number(entry["units"]) != D(quantity):
                raise ValueError
        profits = []
        for i in range(0, len(fills), 2):
            sale, buy = fills[i]["last"], fills[i + 1]["last"]
            if (
                sale["side"] != "sell"
                or buy["side"] != "buy"
                or number(buy["units"]) != number(sale["units"])
                or D(fills[i]["qty"]) != 0
                or D(fills[i + 1]["qty"]) != number(buy["units"])
            ):
                raise ValueError
            profits.append(
                number(sale["cash"])
                - number(buy["cash"])
                - number(buy["fee"], positive=False)
                - number(sale["fee"], positive=False)
            )
        profits.sort(reverse=True)
        for n, key in enumerate(
            ("net_usd_after_fees", "without_best_usd", "without_two_best_usd")
        ):
            report[key] = str(sum(profits[n:])) if len(profits) > n else None
        report.update(closed_round_trips=len(profits), open_excluded=open_buy)
        if len(profits) >= minimum:
            report["status"] = (
                "nonpositive"
                if sum(profits) <= 0
                else "winner_dependent"
                if sum(profits[2:]) <= 0
                else "positive_after_exclusions"
            )
        return report
    except (
        Blocked,
        OSError,
        RecursionError,
        sqlite3.Error,
        ArithmeticError,
        ValueError,
        TypeError,
        LookupError,
    ):
        # Reporting must never invalidate a settled paper order or infer a
        # return from missing, partial or incompatible fills.
        return {"status": "unavailable"}


def tick(root, scope, adapter, *, exit_only=False, read=read_signal, clock=time.time):
    live = scope.mode == "live"
    require(
        (scope.mode == "paper") == isinstance(adapter, Paper), "Adapter mode mismatch"
    )
    with journal(root, scope) as (state, record):
        binding = scope.binding(adapter.account)
        require(state["binding"] in (None, binding), "Ledger is bound to another scope")
        state["binding"] = binding
        qty = number(state["qty"], positive=False)
        now = int(clock())
        require(
            state["day"] <= now // DAY and state["bar"] <= now, "Clock moved backwards"
        )

        def result(action, signal=None):
            output = {
                "action": action,
                "venue": scope.venue,
                "mode": scope.mode,
                "asset": scope.asset,
                "strategy": binding["strategy"],
                "units": state["qty"],
                "realized_less_fees": state["pnl"],
                "signal": signal,
            }
            if scope.mode == "paper":
                output["paper_evidence"] = _paper_evidence(root, scope, state["qty"])
            return output

        # Read-only recovery takes precedence over market data, even after disarming.
        fill = adapter.reconcile(qty, state["pending"])
        # Reconciliation can cross midnight. Base both the decision bar and
        # loss accounting on the same observation, after checking for rollback.
        after = int(clock())
        require(after >= now, "Clock moved backwards")
        if state["day"] < after // DAY:
            state.update(day=after // DAY, loss="0")
        if state["pending"]:
            action = settle(state, fill, record)
            return {
                **result("reconciled-" + action),
                "settlement": state["last"],
                "new_order": False,
                "exit_still_needed": exit_only and D(state["qty"]) > 0,
            }
        bar = after // scope.step * scope.step
        if not exit_only and state["bar"] >= bar:
            return result("already-processed", state.get("reading"))
        signal = None if exit_only else read(scope.asset, scope.step)
        weight = D(0)
        stake = D(1)
        if not exit_only:
            require(bar <= clock() < bar + scope.step, "Expired decision")
            require(
                signal
                and signal["version"] == 2
                and signal["asset"] == scope.asset
                and signal["step"] == scope.step
                and signal["as_of"] == bar
                and signal["status"] in ("long", "cash"),
                "Missing or stale signal",
            )
            weight = number(signal["weight"], positive=False)
            require(
                weight <= 1 and (weight > 0) == (signal["status"] == "long"),
                "Invalid weight",
            )
            if scope.control == "calendar":
                stake, context = calendar_risk(scope.asset, bar)
                signal = {
                    **signal,
                    "calendar": {
                        **context,
                        "stake": float(stake),
                        "new_entry_weight": float(weight * stake),
                    },
                }
            elif scope.control == "btc200":
                gap = D(str(signal["metrics"]["gap"]))
                require(gap.is_finite(), "Invalid BTC gap")
                weight = D(int(gap > 0))
                signal = {
                    **signal,
                    "weight": int(weight),
                    "status": "long" if weight else "cash",
                    "reason": "Daily BTC above SMA 200"
                    if weight
                    else "Daily BTC at or below SMA 200",
                }
            elif scope.control:
                active = signal[scope.control]
                require(type(active) is bool, "Missing rule reading")
                cap = min(D(1), D(30) / number(signal["metrics"]["volatility"]))
                weight = (cap if scope.control == "trend" else D(1)) if active else D(0)
                signal = {
                    **signal,
                    "weight": float(weight),
                    "status": "long" if active else "cash",
                    "reason": f"Daily {scope.control} control",
                }
        state["reading"] = signal
        # Only the original rule or an explicit exit can sell. A zero calendar
        # stake pauses fresh entries, even if the base signal is still long.
        side = "sell" if exit_only or not weight else "buy"
        if (side == "sell" and not qty) or (side == "buy" and (qty or not stake)):
            state["bar"] = bar
            record("hold")
            return result("hold" if qty else "flat", signal)
        size = (
            qty
            if side == "sell"
            else (scope.usd * weight * stake).quantize(
                D("0.000001"), rounding=ROUND_DOWN
            )
        )
        require(size > 0, "Below precision")

        def admit():
            stamp = clock()
            require(bar <= stamp < bar + scope.step, "Expired decision")
            if live:
                policy = private(root / f"live-{scope.venue}.toml")
                require(
                    all(policy.get(k) == v for k, v in binding.items())
                    and number(policy["order_usd"]) == scope.usd,
                    "Approval scope changed",
                )
                if side == "buy":
                    require(
                        policy.get("research_approved") is True
                        and type(policy.get("valid_until")) is int
                        and stamp < policy["valid_until"],
                        "No current research approval",
                    )
            if side == "buy":
                require(
                    not os.path.lexists(root / "KILL") and D(state["loss"]) < LOSS_STOP,
                    "Entries stopped",
                )

        admit()
        plan = adapter.plan(scope, side, size, clock)
        admit()
        pending = {
            "id": str(uuid.uuid4()),
            "side": side,
            "size": str(size),
            "plan": plan,
            "bar": bar,
        }
        if not live:
            adapter.send(pending, False, admit)
            if scope.mode == "preview":
                record("validated")
                return result("validated", signal)
        # A paper intent already contains a recoverable simulated fill. Persist
        # it only after final admission. Real sends must always journal first.
        state.update(pending=pending, bar=bar)
        record("intent")
        if live:
            admit()
            receipt = adapter.send(pending, live, admit)
            if receipt:
                pending["receipt"] = receipt
                record("received")
        action = settle(state, adapter.reconcile(qty, pending), record)
        return {**result(action, signal), "settlement": state["last"]}
