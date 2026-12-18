"""Prospective paper walk. Public Kraken observations, local virtual wallets only."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import http.client
import json
import os
import signal
import sqlite3
import sys
import threading
import time
import zlib
from contextlib import closing, contextmanager
from pathlib import Path

import pandas as pd

from . import kraken_walk_execution as ex
from . import kraken_walk_feed as feed
from . import kraken_walk_report as report
from . import kraken_walk_rules as rules
from .kraken_turnover import COINS

HOME = Path.home() / ".local/share/solmargintrader/kraken-forward"
DATABASE = "walk.sqlite3"
INTERVAL = 45
MAX_GAP = 120
DECISION_WINDOW = 180


def roster():
    """Every path gets an independent policy, balance, fee tier and quantity budget."""
    out = {"cash": ("cash", "cash")}
    for name in rules.RULES:
        out[name] = (name, "pro")
        if not name.startswith("turnover:") and name not in (
            "passive:hold",
            "passive:immediate",
        ):
            out["strict/" + name] = (name, "strict")
    for name in ex.k.kraken_allowance.RULES:
        rule = "turnover:" + name
        if rule not in out:
            raise ValueError("missing Kraken+ comparison")
        out["app/" + name] = (rule, "app")
    return out


def manifest():
    # A new research protocol must never silently inherit an older track record.
    modules = (
        "kraken_walk",
        "kraken_walk_rules",
        "kraken_walk_execution",
        "kraken_walk_feed",
        "kraken_maker_study",
        "kraken_passive",
        "kraken_turnover",
        "kraken_allowance",
        "kraken_plus",
        "venue_repricing",
    )
    return {
        "schema": 1,
        "accounts": roster(),
        "start_usd": ex.k.START,
        "numpy": ex.np.__version__,
        "pandas": pd.__version__,
        "code": {
            m: hashlib.sha256(
                Path(__file__).with_name(m + ".py").read_bytes()
            ).hexdigest()
            for m in modules
        },
    }


def encode(value):
    def scalar(obj):
        if isinstance(obj, ex.np.generic):
            return obj.item()
        raise TypeError(f"unsupported state type: {type(obj).__name__}")

    return json.dumps(
        value, allow_nan=False, sort_keys=True, separators=(",", ":"), default=scalar
    )


def pack(value):
    return zlib.compress(encode(value).encode(), 3)


def unpack(raw):
    return json.loads(zlib.decompress(raw))


@contextmanager
def ownership(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        directory.is_symlink()
        or directory.stat().st_uid != os.getuid()
        or directory.stat().st_mode & 0o022
    ):
        raise ValueError("unsafe paper directory")
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as err:
            raise RuntimeError("another paper walk owns this directory") from err
        yield
    finally:
        os.close(fd)


def initialize(db, configuration):
    with db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS walk(id INTEGER PRIMARY KEY CHECK(id=1),
          manifest TEXT NOT NULL, state BLOB NOT NULL, status BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS observations(seq INTEGER PRIMARY KEY, at INTEGER NOT NULL,
          decision INTEGER UNIQUE, tape BLOB NOT NULL, summary BLOB);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, observation INTEGER,
          account TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS account_events ON events(account,seq);
        CREATE TABLE IF NOT EXISTS failures(at INTEGER PRIMARY KEY, reason TEXT NOT NULL);
        """)
        initial = {
            "at": 0,
            "decision": None,
            "started": 0,
            "observations": 0,
            "decisions": 0,
            "gaps": 0,
            "skipped": 0,
            "cursors": {},
            "suspended": False,
            "accounts": {},
        }
        stored = db.execute("SELECT manifest FROM walk").fetchone()
        if stored is None:
            if db.execute("SELECT 1 FROM observations LIMIT 1").fetchone():
                raise ValueError("missing walk checkpoint")
            db.execute(
                "INSERT INTO walk VALUES(1,?,?,?)",
                (encode(configuration), pack(initial), pack({})),
            )
        elif stored[0] != encode(configuration):
            raise ValueError(
                "paper protocol changed; preserve this run and use a separate state directory"
            )


def read(db):
    state, status = db.execute("SELECT state,status FROM walk WHERE id=1").fetchone()
    return unpack(state), unpack(status)


def _record(db, seq, events):
    db.executemany(
        "INSERT INTO events(observation,account,kind,detail) VALUES(?,?,?,?)",
        ((seq, name, event["kind"], encode(event)) for name, event in events),
    )


def _commit(db, state, status):
    db.execute(
        "UPDATE walk SET state=?,status=? WHERE id=1", (pack(state), pack(status))
    )


def interrupt(db, at, reason):
    """Discard uncertainty. Never infer a fill or clear the coins after a failed poll."""
    state, status = read(db)
    reason = str(reason)[:240]
    if not state["suspended"]:
        state["gaps"] += 1
    state.update(suspended=True, cursors={}, buffer=[])
    cancelled = []
    for name, row in state["accounts"].items():
        events = []
        ex.cancel(row, at, events, "gap_cancel")
        cancelled.extend((name, e) for e in events)
        status["accounts"][name]["resting"] = 0
    status.update(error=reason, error_at=at, suspended=True, gaps=state["gaps"])
    with db:
        db.execute("INSERT OR REPLACE INTO failures VALUES(?,?)", (at, reason))
        _record(db, None, cancelled)
        _commit(db, state, status)
    return status


def step(db, snap, *, now=None):
    """Evaluate all paths and commit their results and the feed cursor atomically."""
    state, previous = read(db)
    at = snap["at"]
    placed = max(float(snap["received_at"]), float(now or at))
    bar = at // ex.BAR * ex.BAR
    if at <= state["at"] or placed - at > 12 or int(placed) // ex.BAR * ex.BAR != bar:
        raise ValueError("duplicate, late or out-of-order observation")
    marks = ex.midpoints(snap["books"])
    first = not state["at"]
    through = snap.get("through", placed)
    fresh = [
        (t, i, p, q, side, tid)
        for i, c in enumerate(COINS)
        for t, p, q, side, tid in snap["trades"][c]
    ]
    if not state.get("through", 0) < through <= placed or any(
        t > placed for t, *_ in fresh
    ):
        raise ValueError("invalid public time range")
    gap = not first and (
        state["suspended"]
        or snap["gap"]
        or at - state["at"] > MAX_GAP
        or any(t <= state["through"] for t, *_ in fresh)
    )
    if gap and not state["suspended"]:
        state["gaps"] += 1
    due = state["decision"] != bar
    # The initial decision is made at launch using already completed candles.
    # Later missed slots stay empty. No catch-up trade at a historical price.
    decide = due and (
        first or (not gap and through >= bar and at - bar <= DECISION_WINDOW)
    )
    if decide:
        inputs = rules.prepare(snap["closes"], bar)
        state["decisions"] += 1
    if due and (decide or at - bar > DECISION_WINDOW):
        if state["decision"] is not None:
            state["skipped"] += max(0, (bar - state["decision"]) // ex.BAR - 1)
        state["skipped"] += int(not decide)
        state["decision"] = bar
    if first:
        state["started"] = at
    combined = [] if first or gap else state["buffer"] + fresh
    prints = sorted(
        (r for r in combined if r[0] <= through), key=lambda r: (r[0], r[1], r[5])
    )
    state["buffer"] = [r for r in combined if r[0] > through]
    state["through"] = through
    specs = roster()
    if not first and set(state["accounts"]) != set(specs):
        raise ValueError("incomplete paper checkpoint")
    result = {}
    journal = []
    for name, (rule, mode) in specs.items():
        row = state["accounts"].setdefault(name, {"policy": {}, "app": mode == "app"})
        account = ex.wallet(row)
        events = []
        if gap:
            ex.cancel(row, at, events, "gap_cancel")
        elif row.get("open"):
            ex.match(account, row, prints, marks, events, mode == "strict")
            if row["open"] and row["open"][0]["end"] <= through:
                ex.cancel(row, at, events, "expired")
        slip = 20 if rule.startswith(("calendar:", "unwind:")) else ex.SLIP
        if decide and mode != "cash":
            if not rule.startswith("turnover:"):
                account.pool_residuals(marks)
            batch = rules.orders(rule, row["policy"], account, bar, inputs, marks)
            ex.submit(
                account, row, batch, snap["books"], marks, placed, bar, events, slip
            )
        account.volume.prior(through / 3600)
        result[name] = ex.value(account, row, snap["books"], marks, placed, slip)
        ex.save(row, account)
        journal.extend((name, e) for e in events)
    # Compare corresponding UTC decision slots only. A partial startup
    # interval and missing anchors must not create artificial daily returns.
    for days in (1, 7, 30):
        field = f"delta_{days}d"
        if decide:
            baseline = db.execute(
                "SELECT summary FROM observations WHERE decision=? AND at-decision<=?",
                (bar - days * 86400, DECISION_WINDOW),
            ).fetchone()
            anchor = unpack(baseline[0])["accounts"] if baseline else {}
        for name, values in result.items():
            if decide:
                values[field] = (
                    round(values["nav"] - anchor[name]["nav"], 4) if anchor else None
                )
            else:
                values[field] = previous["accounts"][name][field]
    state.update(
        at=at,
        cursors=snap["cursors"],
        observations=state["observations"] + 1,
        suspended=False,
    )
    status = {
        k: v
        for k, v in state.items()
        if k not in ("accounts", "cursors", "decision", "buffer")
    }
    status.update(
        accounts=result,
        decision=bar
        if decide
        else db.execute("SELECT MAX(decision) FROM observations").fetchone()[0],
        next=bar + ex.BAR if state["decision"] == bar else bar,
        gap=gap,
        markets={
            c: [snap["books"][c][s][0][0] for s in ("bids", "asks")] for c in COINS
        },
    )
    seq = state["observations"]
    with db:
        db.execute(
            "INSERT INTO observations VALUES(?,?,?,?,?)",
            (
                seq,
                at,
                bar if decide else None,
                pack(snap),
                pack(status) if decide else None,
            ),
        )
        _record(db, seq, journal)
        _commit(db, state, status)
        # Retain every decision and execution. Ordinary depth samples roll off.
        if seq % 100 == 0:
            db.execute(
                "DELETE FROM observations WHERE at<? AND decision IS NULL AND summary IS NULL",
                (at - 7 * 86400,),
            )
            db.execute("DELETE FROM failures WHERE at<?", (at - 30 * 86400,))
    return status


def poll(db):
    state, _ = read(db)
    start = int(time.time())
    bar = start // ex.BAR * ex.BAR
    need = state["decision"] != bar and (
        not state["at"] or start - bar <= DECISION_WINDOW
    )
    snap = feed.fetch(state["cursors"], signals=need)
    return step(db, snap, now=time.time())


def serve(directory, once=False):
    stop = threading.Event()
    if not once:
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
    with ownership(directory):
        path = directory / DATABASE
        if path.is_symlink():
            raise ValueError("refusing linked paper state")
        with closing(sqlite3.connect(path, timeout=10)) as db:
            initialize(db, manifest())
            while not stop.is_set():
                started = time.monotonic()
                try:
                    status = poll(db)
                except (
                    OSError,
                    http.client.HTTPException,
                    ValueError,
                    TypeError,
                    LookupError,
                    ArithmeticError,
                ) as error:
                    status = interrupt(
                        db, int(time.time()), f"{type(error).__name__}: {error}"
                    )
                report.write(directory, status)
                if once:
                    print(report.text(status))
                    return int(bool(status.get("error")))
                stop.wait(max(10, INTERVAL - (time.monotonic() - started)))
    return 0


def verify(db):
    """Reconcile independently of the in-memory account mutation path."""
    db.execute("BEGIN")
    if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
        raise ValueError("damaged paper database")
    if db.execute("SELECT manifest FROM walk").fetchone()[0] != encode(manifest()):
        raise ValueError("protocol differs from running code")
    state, status = read(db)
    if (
        not state["at"]
        or set(state["accounts"]) != set(roster())
        or status.get("at") != state["at"]
    ):
        raise ValueError("no complete paper observation")
    k = ex.k
    fills = 0
    for name, row in state["accounts"].items():
        cash = k.START * k.SCALE
        fees = 0
        held = dict.fromkeys(COINS, 0)
        rolling = k.Volume()
        billed = {}
        prior_at = 0
        for (detail,) in db.execute(
            "SELECT detail FROM events WHERE account=? AND kind='fill' ORDER BY seq",
            (name,),
        ):
            e = json.loads(detail)
            stamp = e["at"]
            if stamp < prior_at or not 0 < e["lots"] <= e["requested"]:
                raise ValueError("fill order or quantity")
            prior_at = stamp
            if row["app"]:
                m = ex.month(stamp)
                cost, _ = k.book(e["lots"], e["price"], 0)
                fee = ex.allowance(billed.get(m, 0), cost)
                billed[m] = billed.get(m, 0) + cost
            else:
                tier = e["tier"]
                volume = rolling.prior(stamp / 3600)
                if e["volume"] != volume or tier != k.level(volume, e["assets"]):
                    raise ValueError("tier mismatch")
                bp = k.MAKER[tier - 1] if e["maker"] else k.KRAKEN[tier - 1][1]
                cost, fee = k.book(e["lots"], e["price"], bp)
                rolling.record(stamp / 3600, cost)
            sign = 1 if e["buy"] else -1
            cash -= sign * cost + fee
            fees += fee
            held[e["coin"]] += sign * e["lots"]
            fills += 1
            if (
                cash < 0
                or min(held.values()) < 0
                or (cost, fee, cash) != (e["cost"], e["fee"], e["cash"])
            ):
                raise ValueError(f"ledger mismatch in {name}")
        a = ex.wallet(row)
        rolling.prior(state["through"] / 3600)
        if (
            cash != a.cash
            or fees != a.fees
            or any(held[c] != a.holdings(i) for i, c in enumerate(COINS))
            or encode(list(rolling.fills)) != encode(list(a.volume.fills))
            or billed.get(row.get("month"), 0) != row.get("used", 0)
        ):
            raise ValueError(f"checkpoint mismatch in {name}")
    db.rollback()
    return {
        "verified_accounts": len(state["accounts"]),
        "fills": fills,
        "at": state["at"],
        "decisions": state["decisions"],
        "observations": state["observations"],
        "suspended": state["suspended"],
        "gaps": state["gaps"],
        "protocol": hashlib.sha256(encode(manifest()).encode()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "once", "status", "events", "verify"))
    parser.add_argument("--state", type=Path, default=HOME)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--account", help="filter the status or event log")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    directory = args.state.expanduser().absolute()
    if args.action in ("run", "once"):
        os.umask(0o077)
        return serve(directory, args.action == "once")
    with closing(
        sqlite3.connect(
            (directory / DATABASE).as_uri() + "?mode=ro", uri=True, timeout=10
        )
    ) as db:
        if args.action == "verify":
            print(encode(verify(db)))
            return 0
        if args.account and args.account not in roster():
            parser.error("unknown paper account")
        if args.action == "events":
            rows = db.execute(
                """SELECT account,detail FROM events
                WHERE (? IS NULL OR account=?) ORDER BY seq DESC LIMIT ?""",
                (args.account, args.account, max(1, min(args.limit, 10000))),
            )
            for name, detail in rows:
                print(encode({"account": name, **json.loads(detail)}))
            return 0
        _, status = read(db)
        if args.account and status.get("accounts"):
            status["accounts"] = {args.account: status["accounts"][args.account]}
        status["stale"] = time.time() - status.get("at", 0) > MAX_GAP
        print(encode(status) if args.json else report.text(status))
        return int(not status.get("at") or status.get("suspended") or status["stale"])


if __name__ == "__main__":
    sys.exit(main())
