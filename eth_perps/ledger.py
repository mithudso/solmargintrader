"""Fixed-size paper ledger. There is no path from here to a funded position."""

import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from . import VERSION, market

NAME = f"Jupiter ETH daily perps {VERSION} | paper 10x"
TITLE = f"Scalping Line | Jupiter ETH daily perps v{VERSION}"
STRATEGY = f"ethusd-jupiter-perps-v{VERSION}"
MAX_AGE = 120
PROBE_INTERVAL = 1200
STOP = 0.03
TARGET = 0.253
HOLD = 24 * 86400
FIELDS = {
    "strategy",
    "symbol",
    "interval",
    "event",
    "id",
    "side",
    "from",
    "to",
    "timestamp",
    "price",
}
TRANSITIONS = {
    "open_long": ("flat", "long", "buy"),
    "open_short": ("flat", "short", "sell"),
    "close_long": ("long", "flat", "sell"),
    "close_short": ("short", "flat", "buy"),
}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _signal(raw, now, since):
    if not isinstance(raw, str) or len(raw) > 1024:
        return None
    try:
        m = json.loads(raw, object_pairs_hook=_unique)
        if (
            not isinstance(m, dict)
            or m.keys() != FIELDS
            or not all(isinstance(v, str) for v in m.values())
            or m["strategy"] != STRATEGY
            or m["symbol"] != "KRAKEN:ETHUSD"
            or m["interval"] not in ("1D", "D")
            or TRANSITIONS.get(m["event"]) != (m["from"], m["to"], m["side"])
            or not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,8})?", m["price"])
            or float(m["price"]) <= 0
        ):
            return None
        stamp = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=UTC
        )
        at = int(stamp.timestamp())
        if (
            stamp.isoformat().replace("+00:00", "Z") != m["timestamp"]
            or not since < at <= now
            or now - at > MAX_AGE
        ):
            return None
        action, side = m["event"].split("_")
        if action == "open":
            if m["id"] != side.title():
                return None
        elif m["id"] != side.title() + " bracket" and not (
            re.fullmatch(r"Close [ -~]{1,90}", m["id"])
            and ("long" if side == "short" else "short") not in m["id"].lower()
        ):
            return None
        return at, action, side, float(m["price"])
    except (ValueError, RecursionError, OverflowError):
        return None


def _signals(state, messages, now):
    return {
        item
        for raw in messages or []
        if (item := _signal(raw, now, state["started"])) is not None
    }


def initialize(path: Path, layout: str, now: int):
    """Exclusive creation. A missing or unreadable ledger never resets a monitor."""
    if not re.fullmatch("[A-Za-z0-9]{8,32}", layout):
        raise ValueError("invalid TradingView layout")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.stat().st_mode & 0o077:
        raise ValueError("paper directory must be private")
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    state = {
        "version": VERSION,
        "layout": layout,
        "started": now,
        "checked": None,
        "chart_ok": False,
        "entries_used": 0,
        "phase": "waiting",
        "position": None,
        "pending_exit": False,
        "exit_reason": None,
        "signal_at": None,
        "last_probe": None,
        "probes": 0,
        "market_status": "awaiting quote",
        "peak_net_usd": 0.0,
        "max_drawdown_usd": 0.0,
    }
    with closing(_connect(path)) as db, db:
        db.execute(
            "CREATE TABLE paper (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL)"
        )
        db.execute("INSERT INTO paper VALUES(1, ?)", (json.dumps(state),))
        db.execute("CREATE TABLE probes (at INTEGER PRIMARY KEY, data TEXT NOT NULL)")


def _connect(path, mode="rw"):
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("private ledger required")
    return sqlite3.connect(f"{path.absolute().as_uri()}?mode={mode}", uri=True)


def _load(db):
    row = db.execute("SELECT data FROM paper WHERE id=1").fetchone()
    if not row:
        raise ValueError("missing ledger")
    state = json.loads(row[0], object_pairs_hook=_unique)
    if (
        state["version"] != VERSION
        or state["phase"] not in ("waiting", "open", "closed")
        or state["entries_used"] != int(state["phase"] != "waiting")
        or (state["position"] is None) != (state["phase"] == "waiting")
        or (state["exit_reason"] is None) != (state["phase"] != "closed")
    ):
        raise ValueError("inconsistent ledger")
    return state


def _report(state):
    # Neither an alert nor a model quote can certify either independent gate.
    return dict(
        state,
        mode="paper",
        collateral_usd=market.COLLATERAL,
        leverage=market.LEVERAGE,
        size_usd=market.SIZE,
        research_passed=False,
        simulation_passed=False,
        live_enabled=False,
    )


def status(path):
    with closing(_connect(path, "ro")) as db:
        return _report(_load(db))


def _probe_due(state, now):
    return not state["last_probe"] or now - state["last_probe"]["at"] >= PROBE_INTERVAL


def needs_quote(state, messages, now):
    return state["phase"] == "open" or (
        state["phase"] == "waiting"
        and (_probe_due(state, now) or bool(_signals(state, messages, now)))
    )


def _probe(db, state, snap):
    # Cost observations use no entry and give no execution simulation credit.
    probe = {"at": snap["at"], "price": snap["price"]}
    for side in ("long", "short"):
        try:
            p = market.open_position(side, snap)
        except ValueError:
            probe[side] = None
        else:
            probe[side] = {
                k: p[k]
                for k in ("net_usd", "stress_net_usd", "borrow_bps", "liquidation")
            }
    db.execute(
        "INSERT INTO probes VALUES(?,?)",
        (snap["at"], json.dumps(probe, allow_nan=False)),
    )
    state.update(last_probe=probe, probes=state["probes"] + 1)


def _advance(
    position,
    snap,
    pending,
    *,
    mark=market.mark,
    stop=STOP,
    target=TARGET,
    hold=HOLD,
    earliest_us=0,
):
    """Stop at the first observed breach, even if the last mark has recovered."""
    direction = 1 if position["side"] == "long" else -1
    end = snap["at"] * 1_000_000
    samples = snap.get("samples") or [[end, snap["price"]]]
    for index, (stamp, price) in enumerate(samples):
        if stamp <= position["observed_us"] or stamp < earliest_us:
            continue
        move = direction * (price / position["entry"] - 1)
        reason = None
        if move <= -stop:
            reason = "stop"
        elif move >= target:
            reason = "target"
        elif stamp // 1_000_000 >= position["opened"] + hold:
            reason = "time"
        if reason:
            # A gap through liquidation cannot be filled at the requested stop.
            partial = dict(
                snap, at=stamp // 1_000_000, price=price, samples=samples[: index + 1]
            )
            marked = mark(position, partial)
            return marked, "liquidation" if marked["liquidated"] else reason
    marked = mark(position, snap)
    if marked["liquidated"]:
        return marked, "liquidation"
    return marked, "signal" if pending and marked["at"] >= pending else None


def _apply(db, state, messages, snap, now):
    if state["phase"] == "closed":
        return
    state.update(checked=now, chart_ok=messages is not None)
    signals = _signals(state, messages, now)
    p = state["position"]
    if p and not state["pending_exit"]:
        closes = [
            at
            for at, action, side, _ in signals
            if action == "close" and side == p["side"] and at >= p["opened"]
        ]
        if closes:
            state.update(pending_exit=True, exit_signal_at=min(closes))
    if not needs_quote(state, messages, now):
        return
    if (
        not snap
        or not 0 <= now - snap["at"] <= market.MAX_AGE
        or (p and snap["at"] < p["at"])
    ):
        state.update(market_status="fresh quote unavailable")
        return
    state.update(market_status="observed", quote_at=snap["at"])
    if p is None:
        if _probe_due(state, snap["at"]):
            _probe(db, state, snap)
        if len(signals) != 1:
            return
        at, action, side, price = signals.pop()
        if action != "open" or snap["at"] < at:
            return
        if abs(snap["price"] / price - 1) > 0.01:
            state.update(market_status="signal basis exceeds 1%")
            return
        if snap[side + "_liquidity_usd"] < market.SIZE:
            state.update(market_status="insufficient JLP liquidity")
            return
        p = market.open_position(side, snap)
        state.update(phase="open", signal_at=at, signal_price=price, entries_used=1)
    else:
        p, reason = _advance(p, snap, state.get("exit_signal_at"))
        if reason:
            state.update(phase="closed", exit_reason=reason, pending_exit=False)
    peak = max(state["peak_net_usd"], p["net_usd"])
    state.update(
        position=p,
        peak_net_usd=peak,
        max_drawdown_usd=max(state["max_drawdown_usd"], peak - p["net_usd"]),
    )


def step(path, messages, snap, now):
    with closing(_connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        state = _load(db)
        if now < (state["checked"] or state["started"]):
            raise ValueError("clock moved backwards")
        _apply(db, state, messages, snap, now)
        db.execute(
            "UPDATE paper SET data=? WHERE id=1", (json.dumps(state, allow_nan=False),)
        )
        return _report(state)
