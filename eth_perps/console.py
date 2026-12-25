"""Local paper commands shared by the terminal and SolTUI's native bridge.

Only the monitor owns prices and positions. Commands contain no prices, paths,
accounts, or venue instructions. The SQLite transaction also orders Auto
changes against a pending automatic entry.
"""

import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import UUID

DB = Path.home() / ".local/share/solmargintrader/jlp-rotation/paper.db"
HEARTBEAT = 45
TTL = 30
# SolTUI loads this file directly without the package. Test parity with market.
MAX_AGE = 12
VARIANTS = (
    "original",
    "shape",
    "volatility",
    "btc",
    "consensus",
    "adaptive",
    "vol_exits",
)
FIELDS = {
    "auto": {"enabled"},
    "refresh": set(),
    "trade": {"market", "side"},
    "close": {"market", "opened"},
}


class Refusal(ValueError):
    """A local, display-safe command error."""


def connect(path, write=False):
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise Refusal("Start the local Jupiter paper monitor first.")
    mode = "rw" if write else "ro"
    db = sqlite3.connect(f"{path.absolute().as_uri()}?mode={mode}", uri=True, timeout=2)
    db.row_factory = sqlite3.Row
    return db


def setup(db, version):
    db.execute("""CREATE TABLE IF NOT EXISTS monitor (
        id INTEGER PRIMARY KEY CHECK(id=1), version TEXT, heartbeat INTEGER,
        auto INTEGER, requested INTEGER, completed INTEGER, progress TEXT, markets TEXT)""")
    # Keep historical comparisons outside the native status envelope. A
    # reader requests only the strategy in view, in the snapshot transaction.
    db.execute("""CREATE TABLE IF NOT EXISTS paper_replays (
        market TEXT PRIMARY KEY, listing TEXT NOT NULL, tested INTEGER NOT NULL,
        data TEXT NOT NULL)""")
    db.execute("DELETE FROM paper_replays")
    db.execute("""CREATE TABLE IF NOT EXISTS forward_tests (
        listing TEXT, strategy TEXT, used INTEGER NOT NULL, position TEXT,
        closed INTEGER NOT NULL, net REAL NOT NULL, PRIMARY KEY(listing,strategy))""")
    db.execute("""CREATE TABLE IF NOT EXISTS forward_exits (
        listing TEXT, strategy TEXT, signal_bar INTEGER, recorded_at INTEGER NOT NULL,
        reason TEXT NOT NULL, trade TEXT NOT NULL, PRIMARY KEY(listing,strategy,signal_bar))""")
    db.execute("""CREATE TABLE IF NOT EXISTS paper_actions (
        id TEXT PRIMARY KEY, created INTEGER, payload TEXT, result TEXT)""")
    # Retain completed actions for idempotency without scanning their history
    # each second. The pending set contains at most one paper trade or close.
    db.execute("""CREATE INDEX IF NOT EXISTS paper_pending
        ON paper_actions(created) WHERE result IS NULL""")
    db.execute("INSERT OR IGNORE INTO monitor VALUES(1,?,0,1,0,0,'','[]')", (version,))
    state = json.loads(
        db.execute("SELECT data FROM portfolio WHERE id=1").fetchone()[0]
    )
    if "forward" not in state:
        state["forward"] = {}
        for row in db.execute("SELECT data FROM events WHERE kind='exit'"):
            tally(state["forward"], json.loads(row[0]))
        db.execute(
            "UPDATE portfolio SET data=? WHERE id=1",
            (json.dumps(state, allow_nan=False),),
        )
    db.execute(
        """UPDATE monitor SET heartbeat=?,version=?,requested=requested+1,
               progress='Discovering markets',markets='[]'""",
        (int(time.time()), version),
    )


def key(p):
    if p.get("market"):
        return p["market"]
    return ("JLP:" if p["symbol"] in ("BTC", "ETH", "SOL") else "GUM:") + p["symbol"]


def exit_text(p):
    terms = p.get("rules") or p.get("plan") or {}
    stop, target = terms.get("stop", 0.03), terms.get("target", 0.253)
    hold = terms.get("hold", terms.get("days", 24) * 86400)
    hold = min(hold, p.get("max_hold_s", hold))
    if hold % 60:
        duration = f"{hold}s"
    else:
        duration = f"{hold // 86400}d" if hold % 86400 == 0 else f"{hold // 60}m"
    return f"SL {stop * 100:g}% / TP {target * 100:g}% / {duration}" + (
        " / signal" if terms.get("on_flat") else ""
    )


def strategy(p):
    return p.get("plan", {}).get("id") or p.get("strategy", "Breakout")


def tally(forward, trade):
    item = forward.setdefault(key(trade), {}).setdefault(
        strategy(trade), {"paper_trades": 0, "paper_net": 0.0}
    )
    item["paper_trades"] += 1
    item["paper_net"] += trade["net_usd"]


def outcomes(markets, state):
    p = state["position"]
    for row in markets:
        results = state.get("forward", {}).get(row["market"], {})
        for detail in row["details"]:
            # Parallel results are already attached to the published observation.
            # Keep single-account history separate, including pre-upgrade trades.
            portfolio = dict(results.get(detail["id"], {}))
            if p and key(p) == row["market"] and strategy(p) == detail["id"]:
                portfolio["open_net"] = p["net_usd"]
            if row.get("parallel"):
                if portfolio:
                    detail["portfolio"] = portfolio
            else:
                detail.update(portfolio)
    return markets


def position(p):
    if not p:
        return None
    return dict(
        market=key(p),
        strategy=strategy(p),
        price=p.get("price", p.get("exit", p["entry"])),
        exit=exit_text(p),
        **{
            k: p[k]
            for k in (
                "side",
                "entry",
                "size_usd",
                "collateral_usd",
                "leverage",
                "net_usd",
                "opened",
            )
        },
    )


def message(kind, data):
    if kind in ("entry", "exit"):
        title = f"{key(data)} {data['side']}"
        if kind == "entry":
            return f"{title} at ${data['entry']:.8g} · {position(data)['strategy']}"
        return f"{title} · {data['reason']} · ${data['net_usd']:+.2f}"
    if kind == "review":
        return f"{data.get('selected') or 'Flat'} · {data['reason']}"
    return str(data.get("message", kind))[:240]


def validate(params):
    if not isinstance(params, dict):
        raise Refusal("Invalid paper request.")
    action = params.get("action")
    if action == "status" and len(params) == 1:
        return action
    if action in ("signal", "variants"):
        if (
            set(params) != {"action", "market", "strategy"}
            or not isinstance(params["market"], str)
            or not re.fullmatch(
                r"(JLP|GUM|1000x):[A-Z][A-Z0-9]{0,11}", params["market"]
            )
            or not isinstance(params["strategy"], str)
            or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}", params["strategy"])
        ):
            raise Refusal("Choose one monitor market and strategy.")
        return action
    if not isinstance(action, str) or action not in FIELDS:
        raise Refusal("Unknown paper action.")
    if (
        set(params) != FIELDS[action] | {"confirm", "request_id", "action"}
        or params["confirm"] is not True
    ):
        raise Refusal("Confirm the paper action and its exact settings.")
    try:
        token = UUID(params["request_id"])
        if str(token) != params["request_id"] or token.version != 4:
            raise ValueError
    except (ValueError, AttributeError, TypeError):
        raise Refusal("Invalid paper request ID.") from None
    if action == "auto" and type(params["enabled"]) is not bool:
        raise Refusal("Choose Auto on or off.")
    if action == "trade" and params["side"] not in ("long", "short"):
        raise Refusal("Choose a paper direction.")
    if action == "close" and type(params["opened"]) is not int:
        raise Refusal("The paper position has changed.")
    return action


def event(db, now, kind, text):
    db.execute(
        "INSERT INTO events(at,kind,data) VALUES(?,?,?)",
        (now, kind, json.dumps({"message": text})),
    )


def _write(db, action, params, state, desk, markets, now):
    token = params["request_id"]
    old = db.execute(
        "SELECT payload,result FROM paper_actions WHERE id=?", (token,)
    ).fetchone()
    if old:
        # Compare the original command even after a listing changes or retires.
        original = json.loads(old["payload"])
        original.pop("listing", None)
        if original != params:
            raise Refusal("A request ID cannot be reused with different settings.")
        return old["result"] or "Paper request already queued."
    if not 0 <= now - desk["heartbeat"] <= HEARTBEAT:
        raise Refusal("Monitor is offline. No request queued.")
    p = state["position"]
    text = None
    if action == "auto":
        enabled = params["enabled"]
        db.execute("UPDATE monitor SET auto=?", (enabled,))
        text = (
            "Auto on · watching for entries"
            if enabled
            else "Auto off · open positions still monitored"
        )
    elif action == "refresh":
        db.execute("UPDATE monitor SET requested=requested+1")
        text = "All paper tests queued for refresh"
    else:
        if db.execute("SELECT 1 FROM paper_actions WHERE result IS NULL").fetchone():
            raise Refusal("A paper order is already pending.")
        if action == "trade":
            if p:
                raise Refusal("One paper position is already open.")
            matches = [m for m in markets if m["market"] == params["market"]]
            if len(matches) != 1 or not matches[0]["tradable"]:
                raise Refusal("Market is unavailable for paper entry.")
            # Only the monitor can supply the contract and feed being queued.
            row = matches[0]
            fields = ("market", "symbol", "venue", "address", "feed")
            params = dict(params, listing={k: row[k] for k in fields if k in row})
        elif not p or key(p) != params["market"] or params["opened"] != p["opened"]:
            raise Refusal("The paper position has changed.")
    payload = json.dumps(params, sort_keys=True)
    db.execute("INSERT INTO paper_actions VALUES(?,?,?,?)", (token, now, payload, text))
    reply = text or f"Paper {action} queued for {params['market']}"
    event(db, now, "control", reply)
    return reply


def paper_key(strategy, variant):
    # The separator is outside the grammar accepted by the live signal reader.
    # Re-start the matched control alongside the variants. Old observation
    # totals would otherwise give Original a head start in the paper ranking.
    return f"{variant}|{strategy}"


def _variants(db, desk, params, now):
    """Read only one published listing. Never return a tradeable plan."""
    market, name = params["market"], params["strategy"]
    rows = [m for m in json.loads(desk["markets"]) if m["market"] == market]
    if len(rows) != 1:
        raise Refusal("Market unavailable for comparison.")
    row = rows[0]
    details = [d for d in row["details"] if d["id"] == name]
    stored = db.execute(
        "SELECT listing,data FROM paper_replays WHERE market=? AND tested=?",
        (market, row.get("tested_at")),
    ).fetchone()
    if len(details) != 1 or not details[0].get("live") or not stored:
        raise Refusal("Waiting for paper comparison results.")
    histories = json.loads(stored["data"]).get(name, {})
    if histories.keys() != set(VARIANTS):
        raise Refusal("Waiting for all paper comparison results.")
    plan = details[0]["live"]
    online = 0 <= now - desk["heartbeat"] <= HEARTBEAT
    step = plan["interval"]
    fresh = (
        online
        and row["tradable"]
        and type(row["at"]) is int
        and 0 <= now - row["at"] < MAX_AGE
        and plan["bar"] + step == now // step * step
        and row["at"] > row["tested_at"]
    )
    variants = []
    for variant in VARIANTS:
        history = histories[variant]
        ledger = db.execute(
            "SELECT position,closed,net FROM forward_tests WHERE listing=? AND strategy=?",
            (stored["listing"], paper_key(name, variant)),
        ).fetchone()
        p = json.loads(ledger["position"]) if ledger and ledger["position"] else None
        exits = dict(
            plan,
            stop=plan["stop"] * history["scale"],
            target=plan["target"] * history["scale"],
        )
        if p:
            exits = dict(p["rules"], on_flat=p["on_flat"])
        description = exit_text({"rules": exits})
        if p and p["source"] != history["source"]:
            description += f" · held from {p['source']}"
        marked = p and online and p["at"] == row["at"] and 0 <= now - p["at"] < MAX_AGE
        variants.append(
            {
                "id": variant,
                "source": history["source"],
                "net": history["net"],
                "trades": history["trades"],
                "wins": history["wins"],
                "passes": history["passes"],
                "eligible": fresh and plan["eligible"] and history["passes"],
                "exit": description,
                "paper_trades": ledger["closed"] if ledger else 0,
                "paper_net": ledger["net"] if ledger else 0.0,
                "open_net": p["net_usd"] if marked else None,
                "selected": False,
            }
        )
    # A descriptive pick only. Never add overlapping replay and paper dollars
    # or count floating gains. Historical profit breaks realized-net ties.
    pick = max(
        (v for v in variants if v["eligible"] and v["trades"] and v["net"] > 0),
        key=lambda v: (v["paper_net"], v["net"]),
        default=None,
    )
    if pick:
        pick["selected"] = True
    return {
        "market": market,
        "strategy": name,
        "at": row["published_at"],
        "btc_missing": row.get("btc_missing", False),
        "context": row.get("context"),
        "quote_at": row["at"],
        "bar": plan["bar"],
        "online": online,
        "variants": variants,
    }


def _signal(desk, params, now):
    """One read-only observation. A missing or duplicate plan has no signal."""
    rows = [
        row for row in json.loads(desk["markets"]) if row["market"] == params["market"]
    ]
    if len(rows) != 1 or not 0 <= now - desk["heartbeat"] <= HEARTBEAT:
        raise Refusal("Market or monitor unavailable.")
    row = rows[0]
    details = [d for d in row["details"] if d["id"] == params["strategy"]]
    if len(details) != 1 or not details[0].get("live"):
        raise Refusal("Strategy settings unavailable.")
    plan = details[0]["live"]
    interval = plan["interval"]
    if (
        type(row["at"]) is not int
        or not 0 <= now - row["at"] < MAX_AGE
        or interval not in (60, 3600, 86400)
        or plan["bar"] + interval != now // interval * interval
        or row["at"] < plan["bar"] + interval
        or plan["side"] != details[0]["side"]
        or not re.fullmatch("[a-f0-9]{32}", plan["planId"])
    ):
        raise Refusal("Waiting for a fresh strategy observation.")
    fields = (
        "market",
        "at",
        "price",
        "tradable",
        "address",
        "terms",
        "room",
        "min_margin",
        "feed",
    )
    return {
        **{k: row[k] for k in fields if k in row},
        **plan,
        "id": params["strategy"],
        "entry": details[0]["entry"],
    }


def request(params, *, path=DB):
    """Return one consistent, bounded, paper-only snapshot."""
    action = validate(params)
    write = action not in ("status", "signal", "variants")
    try:
        with closing(connect(path, write)) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if action in ("signal", "variants"):
                desk = db.execute(
                    "SELECT heartbeat,markets FROM monitor WHERE id=1"
                ).fetchone()
                if action == "variants":
                    return _variants(db, desk, params, int(time.time()))
                return _signal(desk, params, int(time.time()))
            state = json.loads(
                db.execute("SELECT data FROM portfolio WHERE id=1").fetchone()[0]
            )
            desk = db.execute("SELECT * FROM monitor WHERE id=1").fetchone()
            markets = json.loads(desk["markets"])
            now = int(time.time())
            reply = ""
            if write:
                reply = _write(db, action, params, state, desk, markets, now)
                if action in ("auto", "refresh"):
                    desk = db.execute(
                        "SELECT version,heartbeat,auto,requested,completed,progress "
                        "FROM monitor WHERE id=1"
                    ).fetchone()
            pending = db.execute(
                "SELECT 1 FROM paper_actions WHERE result IS NULL LIMIT 1"
            ).fetchone()
            events = [
                {"at": stamp, "kind": kind, "message": message(kind, json.loads(data))}
                for stamp, kind, data in db.execute(
                    "SELECT at,kind,data FROM events ORDER BY id DESC LIMIT 80"
                )
            ]
            return {
                "mode": "paper",
                "version": desk["version"],
                "now": now,
                "updated": desk["heartbeat"],
                "auto": bool(desk["auto"]),
                "online": 0 <= now - desk["heartbeat"] <= HEARTBEAT,
                "refreshing": desk["completed"] < desk["requested"],
                "progress": desk["progress"],
                "markets": outcomes(markets, state),
                "position": position(state["position"]),
                "trades": state["trades"],
                "net_usd": state["net_usd"],
                "drawdown_usd": state["drawdown_usd"],
                "events": events,
                "message": reply,
                "pending": bool(pending),
                "error": state["error"],
            }
    except Refusal:
        raise
    except (sqlite3.Error, OSError, KeyError, TypeError, ValueError) as exc:
        raise Refusal(
            "Paper ledger unavailable. Check the local monitor service."
        ) from exc
