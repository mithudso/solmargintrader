"""One durable entry reservation, one exact holding, and no automatic retries."""

import json
import os
import re
import secrets
import sqlite3
import stat
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal, DecimalException

from .venue import CAP, Venue, require

STRATEGY = "ethusd-spot-once-v1.6.1"
SYMBOL = "KRAKEN:ETHUSD"
MAX_AGE = 120
# The CLI adapter wraps transport errors in RuntimeError. Its typed receipt
# checks can also reject missing fields, malformed numbers and bad containers.
BOUNDARY_ERRORS = (
    RuntimeError,
    ValueError,
    TypeError,
    LookupError,
    AttributeError,
    DecimalException,
    OverflowError,
    OSError,
    sqlite3.Error,
)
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
    "close_long": ("long", "flat", "sell"),
}


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate key")
    return result


def parse(raw, *, strategy=STRATEGY):
    require(isinstance(raw, str) and len(raw) <= 1024, "bad alert")
    msg = json.loads(raw, object_pairs_hook=_unique)
    require(
        isinstance(msg, dict)
        and msg.keys() == FIELDS
        and all(isinstance(v, str) for v in msg.values()),
        "bad fields",
    )
    require(
        msg["strategy"] == strategy
        and msg["symbol"] == SYMBOL
        and msg["interval"] in ("1D", "D")
        and TRANSITIONS.get(msg["event"]) == (msg["from"], msg["to"], msg["side"]),
        "unexpected transition",
    )
    # TradingView generates the id for strategy.close_all. Direction and
    # ownership, never that generated label, authorize a close.
    if msg["side"] == "buy":
        require(msg["id"] == "Long", "wrong entry")
    else:
        require(
            msg["id"] == "Long bracket"
            or (
                re.fullmatch(r"[ -~]{1,96}", msg["id"])
                and msg["id"].startswith("Close ")
                and "short" not in msg["id"].lower()
            ),
            "wrong exit",
        )
    stamp = datetime.strptime(msg["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=UTC
    )
    require(
        stamp.isoformat().replace("+00:00", "Z") == msg["timestamp"], "bad timestamp"
    )
    require(
        re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,8})?", msg["price"])
        and Decimal(msg["price"]) > 0,
        "bad price",
    )
    return int(stamp.timestamp()), msg["side"], Decimal(msg["price"])


def private(path):
    info = path.lstat()
    require(
        info.st_uid == os.getuid()
        and not info.st_mode & 0o077
        and stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1,
        "invalid local state",
    )


@contextmanager
def database(path):
    private(path)
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1)
    ) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        yield db


def arm(path, layout, venue):
    """Explicit first-time setup only. A consumed or broken file never resets itself."""
    require(re.fullmatch("[a-zA-Z0-9]{8,32}", layout), "bad layout")
    require(not os.path.lexists(path.parent / "KILL"), "stopped")
    account = venue.identity(entry=True)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    with database(path) as db, db:
        db.execute("""CREATE TABLE grant_once (
            id INTEGER PRIMARY KEY CHECK(id=1), strategy TEXT, layout TEXT,
            account TEXT, armed INTEGER, state TEXT, owned TEXT, baseline TEXT
        )""")
        db.execute(
            "INSERT INTO grant_once VALUES(1,?,?,?,?,'ready','0',NULL)",
            (STRATEGY, layout, account, int(time.time())),
        )
        db.execute("""CREATE TABLE orders (
            side TEXT PRIMARY KEY, sent INTEGER, client TEXT UNIQUE,
            price TEXT, units TEXT, txid TEXT, filled TEXT
        )""")


def status(path):
    if not path.exists():
        return {"state": "disarmed"}
    with database(path) as db:
        row = dict(
            db.execute(
                "SELECT layout, state, owned, armed FROM grant_once WHERE id=1"
            ).fetchone()
        )
        row["entry_used"] = bool(
            db.execute("SELECT 1 FROM orders WHERE side='buy'").fetchone()
        )
        row["stopped"] = os.path.lexists(path.parent / "KILL")
        return row


def process(path, layout, raw, *, factory=Venue):
    """Process a fresh account alert. Never use a chart quantity or sell an unrelated balance."""
    try:
        sent, side, signal = parse(raw)
    except (ValueError, OverflowError, OSError, RecursionError):
        return "ignored"

    def allowed():
        return (
            0 <= time.time() - sent <= MAX_AGE
            and not os.path.lexists(path.parent / "KILL")
            and path.is_file()
            and not path.is_symlink()
        )

    if not allowed():
        return "disarmed"
    buy = side == "buy"
    with database(path) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM grant_once WHERE id=1").fetchone()
            if (
                row["layout"] != layout
                or row["strategy"] != STRATEGY
                or sent <= row["armed"]
                or row["state"] != ("ready" if buy else "holding")
                or db.execute(
                    "SELECT 1 FROM orders WHERE sent>=? OR side=?", (sent, side)
                ).fetchone()
            ):
                return "ignored"
            client = "tv" + secrets.token_hex(8)
            db.execute(
                "INSERT INTO orders(side,sent,client) VALUES(?,?,?)",
                (side, sent, client),
            )
            db.execute("UPDATE grant_once SET state='checking'")
        # The reservation is durable before account checks, including across
        # concurrent watchers. Any uncertainty blocks further submissions.
        phase = "blocked"
        try:
            venue = factory(allowed=allowed)
            owned = Decimal(row["owned"])
            baseline = None if buy else Decimal(row["baseline"])
            require(venue.identity() == row["account"], "login changed")
            plan = venue.plan(side, signal, owned, baseline=baseline)
            require(
                plan.identity == row["account"]
                and plan.side == side
                and plan.units > 0
                and plan.price > 0
                and (
                    plan.units * plan.price < CAP and owned == 0
                    if buy
                    else plan.units == owned and plan.baseline == baseline
                ),
                "bad plan",
            )
            venue.validate(plan, client)
            require(allowed(), "expired or stopped")
            with db:
                db.execute(
                    "UPDATE orders SET price=?,units=? WHERE side=?",
                    (str(plan.price), str(plan.units), side),
                )
                db.execute(
                    "UPDATE grant_once SET state='reconcile',baseline=?",
                    (str(plan.baseline),),
                )
            phase = "reconcile"
            txid = venue.submit(plan, client)
            with db:
                db.execute("UPDATE orders SET txid=? WHERE side=?", (txid, side))
            quantity = venue.filled(txid, plan, client)
            require(Decimal(0) <= quantity <= plan.units, "unknown quantity")
            remaining = quantity if buy else owned - quantity
            state = (
                ("holding" if remaining else "unfilled")
                if buy
                else ("residual" if remaining else "closed")
            )
            with db:
                db.execute(
                    "UPDATE orders SET filled=? WHERE side=?", (str(quantity), side)
                )
                db.execute(
                    "UPDATE grant_once SET state=?,owned=?", (state, str(remaining))
                )
            return state
        except BOUNDARY_ERRORS:
            # Never include CLI output or a private account response in logs.
            with db:
                db.execute("UPDATE grant_once SET state=?", (phase,))
            return phase
