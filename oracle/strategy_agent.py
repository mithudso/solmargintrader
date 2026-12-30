"""Every ten minutes, review all strategies. Use a separate fast exit job."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from contextlib import closing, contextmanager
from datetime import UTC, datetime

from .gum_orders import GumError, gum_account_owner
from .perps_api import BOOK, HOME, policy_at
from .strategy_execution import (
    DIRECTORY,
    MANDATE,
    MICRO,
    AgentOrders,
    enabled,
    get,
    history,
    ledger,
    pending,
    protect,
    put,
    require,
    spent,
    submit,
)
from .strategy_lab import (
    DAY,
    FOLD,
    STEP,
    VERSION,
    add_signal,
    digest,
    encode,
    forward,
    qualify,
)
from .strategy_sources import Reads, account, discover, journal, packed, unpack


def public_error(exc):
    if isinstance(exc, GumError) and re.fullmatch("[a-z_]{2,70}", str(exc)):
        return str(exc)
    return type(exc).__name__


def activities(policy):
    """Read only the safe labels from already open activity pages. Never navigate."""
    origin = policy["origin"] + "src/perps/activity.html"
    script = """
if application "Google Chrome Beta" is not running then return ""
tell application "Google Chrome Beta"
set labels to ""
repeat with w in windows
repeat with t in tabs of w
if URL of t starts with ORIGIN_URL then
set labels to labels & (execute t javascript JS_READ) & linefeed
end if
end repeat
end repeat
return labels
end tell
"""
    js = """JSON.stringify({sessions:Array.from(document.querySelectorAll('#sessions button'),b=>b.innerText),
        strategy:document.getElementById('strategy').innerText,phase:document.getElementById('phase').innerText,
        values:Object.fromEntries(Array.from(document.querySelectorAll('#checks div'),
            d=>[d.querySelector('dt').innerText,d.querySelector('dd').innerText]))})"""
    script = script.replace("ORIGIN_URL", json.dumps(origin)).replace("JS_READ", json.dumps(js))
    output = subprocess.run(
        ["/usr/bin/osascript", "-"], input=script, text=True, capture_output=True, timeout=4, check=True
    ).stdout.strip()
    monitors = {}
    for line in output.splitlines():
        row = json.loads(line)
        for label in row["sessions"]:
            name, _, phase = label.partition(" · ")
            if re.fullmatch(r"(GUM|JLP):[A-Z0-9]+", name):
                monitors.setdefault(name, {"phase": phase})
        name = row["strategy"].partition(" · ")[0]
        if name in monitors:
            values = row["values"]
            monitors[name].update(
                {
                    k: values[k]
                    for k in (
                        "Last mark",
                        "Mark time",
                        "Last account read",
                        "Last confirmed position",
                        "Stop loss",
                        "Take profit",
                    )
                    if k in values
                }
            )
    return monitors or None


def visible_positions(monitors):
    """Read displayed Jupiter rows only. No navigation, clicks, balances or wallet identity."""
    watching = {
        name[4:]: view
        for name, view in (monitors or {}).items()
        if name.startswith("JLP:") and view.get("phase") == "Holding"
    }
    if not watching:
        return None
    js = r"""(()=>{
        if(!MARKETS.some(s=>location.pathname.endsWith('-'+s))) return '';
        const shown = el => el.checkVisibility() && el.getAttribute('aria-busy') !== 'true';
        const selected = [...document.querySelectorAll('[role=tab][aria-selected=true]')]
            .filter(el => shown(el) && /^Positions\b/.test(el.innerText.trim()));
        if(selected.length !== 1) return '';
        const caption = selected[0].innerText.trim();
        if(/^Positions$/.test(caption) && /No (open )?positions/i.test(document.body.innerText)) return '[]';
        const match = /^Positions\s*\((\d+)\)$/.exec(caption);
        const rows = [...document.querySelectorAll('.perps-position-table-row')].filter(shown);
        if(!match || Number(match[1]) !== rows.length) return '';
        return JSON.stringify(rows.map(row=>row.children.length === 8 ?
            [row.children[0].innerText.slice(0,60), row.children[2].innerText.slice(0,80)] : null));
    })()"""
    script = """
if application "Google Chrome Beta" is not running then return ""
tell application "Google Chrome Beta"
set tables to ""
repeat with w in windows
repeat with t in tabs of w
if URL of t starts with "https://jup.ag/perps/" then
set viewRows to execute t javascript JS_READ
if viewRows is not "" then set tables to tables & viewRows & linefeed
end if
end repeat
end repeat
return tables
end tell
"""
    result = subprocess.run(
        ["/usr/bin/osascript", "-"],
        input=script.replace("JS_READ", json.dumps(js.replace("MARKETS", json.dumps(list(watching))))),
        text=True,
        capture_output=True,
        timeout=4,
        check=True,
    )
    return matching_table(
        watching,
        [displayed_moves(json.loads(line)) for line in result.stdout.strip().splitlines() if line.strip()],
    )


def matching_table(watching, tables):
    """Background tabs can show older holdings. Require a fresh matching monitor."""
    matches = []
    for table in tables:
        if table is None or not watching.keys() <= table.keys():
            continue
        delta = 0
        for symbol, view in watching.items():
            row = table[symbol]
            side, entry = view["Last confirmed position"].split(" from ")
            basis = float(entry.replace(",", "").removeprefix("$"))
            stamp = datetime.strptime(view["Mark time"], "%Y-%m-%d %H:%M:%S UTC")
            account_at = datetime.strptime(view["Last account read"], "%Y-%m-%d %H:%M:%S UTC")
            if (
                row["side"].lower() != side
                or row["basis"] != basis
                or not -5 <= time.time() - account_at.replace(tzinfo=UTC).timestamp() <= 75
                or not -5 <= time.time() - stamp.replace(tzinfo=UTC).timestamp() <= 20
            ):
                break
            check = float(view["Last mark"].replace(",", "").removeprefix("$"))
            if not 0 < check < float("inf"):
                break
            delta += abs(row["mark"] - check)
        else:
            identity = sorted((s, r["basis"], r["side"]) for s, r in table.items())
            matches.append((delta, identity, table))
    if not matches or any(x[1] != matches[0][1] for x in matches):
        return None
    return min(matches, key=lambda x: x[0])[2]


def displayed_moves(rows):
    """Unverified UI observations can only exclude a market from new entries."""
    if not isinstance(rows, list):
        return None
    positions = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 2:
            return None
        label = re.fullmatch(r"([A-Z][A-Z0-9]{0,11})\s+[\d.]+x\s+(Long|Short)", row[0].strip())
        prices = re.fullmatch(r"\$([\d,.]+)\s*/\s*\$([\d,.]+)", row[1].strip())
        if not label or not prices or label[1] in positions:
            return None
        basis, mark = (float(p.replace(",", "")) for p in prices.groups())
        if not 0 < basis < float("inf") or not 0 < mark < float("inf"):
            return None
        direction = 1 if label[2] == "Long" else -1
        positions[label[1]] = {
            "side": label[2],
            "basis": basis,
            "mark": mark,
            "price_move": direction * (mark / basis - 1),
            "action": "observe only",
            "source": "displayed wallet, unverified",
        }
    return positions


@contextmanager
def exclusive(directory=DIRECTORY):
    fd = os.open(directory / "review.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def study(db, records, info, now):
    """Retain exact parameter identities and only use subsequent observations."""
    states = {key: unpack(blob) for key, blob in db.execute("SELECT key,state FROM paper")}
    selected = get(db, "selected")
    incumbent = states.get(selected)
    previous = get(db, "previous")
    active = get(db, "active")
    perf = get(db, "performance", {})
    changed, ranked, keys = [], [], set()
    trials = max(len(records), len(states), get(db, "trials", 0))
    elapsed = max(1, (now - get(db, "started", now)) // DAY + 1)
    for r in records:
        r.update(at=now, outcome="block")
        if "rule" not in r:
            continue
        rule = r["rule"]
        q = info["quotes"].get(rule["symbol"])
        key = digest(rule)
        require(key not in keys, "duplicate_rule")
        keys.add(key)
        if not q or q["delay"] > 15 or not -5 <= now - q["stamp"] <= 90:
            r["reason"] = "missing_or_stale_quote"
            continue
        s = states.get(
            key, {"since": now, "normal": {}, "stress": {}, "outcomes": {"normal": [], "stress": []}}
        )
        # Freeze the first passing screen before collecting either forward fold.
        # A later favorable rerun cannot retrospectively enroll earlier trades.
        enrolled = "frozen" in s
        if (
            not enrolled
            and type(r["training_net"]) in (int, float)
            and 0 < r["training_net"] < float("inf")
            and type(r["training_n"]) is int
            and r["training_n"] >= 10
        ):
            s = {
                "since": now,
                "normal": {},
                "stress": {},
                "outcomes": {"normal": [], "stress": []},
                "frozen": [r["training_net"], r["training_n"]],
            }
        if "frozen" in s:
            r["latest_screen"] = [r["training_net"], r["training_n"]]
            r["training_net"], r["training_n"] = s["frozen"]
        r.update(key=key, since=s["since"], outcome="simulate")
        before = s["normal"].get("position") or {}
        adds_before = before.get("adds", 0)
        for lane in ("normal", "stress"):
            trade = forward(s[lane], r, q, now, lane == "stress")
            if trade:
                s["outcomes"][lane].append(trade)
            s["outcomes"][lane] = [t for t in s["outcomes"][lane] if t[1] >= now - 2 * FOLD - 2 * DAY]
        normal = s["normal"].get("position") or {}
        r["entry_now"] = normal.get("opened") == now
        r["add_now"] = normal.get("adds", 0) > adds_before
        if normal:
            r["paper_position"] = {k: normal[k] for k in ("units", "paid", "entry", "fees", "carry")}
        if key not in states or (not enrolled and "frozen" in s) or s["normal"] or s["stress"]:
            changed.append((key, packed(s)))
        r["paper"] = {
            lane: [len(trades), round(sum(t[2] for t in trades), 6)] for lane, trades in s["outcomes"].items()
        }
        baseline = states.get(digest(dict(rule, mode="hold"))) if rule["mode"] != "hold" else None
        r["reason"], r["score"] = qualify(
            r,
            s["outcomes"],
            now,
            trials * elapsed,
            incumbent["outcomes"] if incumbent and key != selected else None,
            baseline["outcomes"] if baseline else None,
        )
        results = perf.get(key, [])
        recent = s["outcomes"]["stress"][-3:]
        if (
            ("latest_screen" in r and (r["latest_screen"][0] is None or r["latest_screen"][0] <= 0))
            or (results and (sum(results[-2:]) <= -2 * MICRO or len(results) >= 2 and max(results[-2:]) < 0))
            or (len(recent) == 3 and sum(t[2] for t in recent) <= -2)
        ):
            r.update(outcome="pause", reason="recent_losses", score=0)
        if r["reason"] == "eligible":
            ranked.append(r)
    if selected and not any(r["key"] == selected for r in ranked):
        for r in records:
            if r.get("key") == selected:
                r["outcome"] = "pause"
    ranked.sort(key=lambda r: (-r["score"], r["key"]))
    inventory = info.get("inventory") or {}
    reserved = (
        set(inventory.get("positions", {}))
        | set(inventory.get("reserved", []))
        | set(info.get("wallet_view") or {})
    )
    available = [
        r
        for r in ranked
        if r["rule"]["symbol"] not in reserved and r["market"] not in (info.get("monitors") or {})
    ]
    winner = (
        next((r for r in ranked if r["key"] == active["key"]), None)
        if active
        else next((r for r in available if r["entry_now"]), next(iter(available), None))
    )
    choice = winner["key"] if winner else None
    if winner:
        winner["outcome"] = "hold" if selected == choice else "roll_back" if choice == previous else "promote"
        winner["quote"] = info["quotes"][winner["rule"]["symbol"]]
    novel = [r for r in records if "historical_usdc" in r]
    info["positive_standard"] = sum((r["historical_usdc"][0] or 0) > 0 for r in novel)
    info["top_screen"] = [
        {
            "market": r["market"],
            "name": r["name"],
            "mode": r["rule"]["mode"],
            "trades": r["training_n"],
            "net_usdc": r["historical_usdc"],
            "reason": r["reason"],
        }
        for r in sorted(
            (r for r in novel if r["training_n"] >= 10 and r["training_net"] is not None),
            key=lambda r: -r["training_net"],
        )[:3]
    ]
    with db:
        db.executemany("INSERT OR REPLACE INTO paper VALUES(?,?)", changed)
        put(db, "started", get(db, "started", now))
        put(db, "trials", trials)
        if selected and choice != selected:
            put(db, "previous", selected)
        put(db, "selected", choice)
        put(db, "intent", digest(winner) if winner else None)
    info.update(
        evaluated=len(records),
        eligible=len(ranked),
        selected=choice,
        selected_name=winner and winner["name"],
        reasons=dict(Counter(r["reason"] for r in records)),
        simulations=sum("key" in r for r in records),
        novel=len(novel),
        positive_novel=sum("historical_usdc" in r and (r["training_net"] or 0) > 0 for r in records),
        signals=sum(1 for r in records if r.get("signal")),
        scored_at=now,
        version=VERSION,
    )
    return winner


def positions(info, records, active):
    # Browser values never supply order prices or proof of ownership.
    for symbol, row in (info.get("wallet_view") or {}).items():
        direction = 1 if row["side"] == "Long" else -1
        turn = info.get("btc_turn") if symbol == "BTC" else info["quotes"].get(symbol, {}).get("turn")
        row["confirmed_turn"] = turn == direction if turn is not None else None
        row["adjustment"] = "outside agent ownership"
    for name, view in (info.get("monitors") or {}).items():
        if view.get("phase") != "Holding":
            continue
        view["action"] = "preserve monitor"
        view["adjustment"] = "no verified incremental net benefit"
        try:
            checked = datetime.strptime(view["Last account read"], "%Y-%m-%d %H:%M:%S UTC")
            at = info.get("monitor_observed", time.time())
            mark_time = datetime.strptime(view["Mark time"], "%Y-%m-%d %H:%M:%S UTC")
            if (
                not -5 <= at - checked.replace(tzinfo=UTC).timestamp() <= 75
                or not -5 <= at - mark_time.replace(tzinfo=UTC).timestamp() <= 20
            ):
                raise ValueError
            side, entry = view["Last confirmed position"].split(" from ")
            direction = {"long": 1, "short": -1}[side]
            mark = float(view["Last mark"].replace(",", "").removeprefix("$"))
            basis = float(entry.replace(",", "").removeprefix("$"))
            if not 0 < mark < float("inf") or not 0 < basis < float("inf"):
                raise ValueError
            view["price_move"] = direction * (mark / basis - 1)
            turn = info.get("btc_turn") if name == "JLP:BTC" else None
            if name.startswith("GUM:"):
                turn = info["quotes"].get(name[4:], {}).get("turn")
            view["confirmed_turn"] = turn == direction if turn is not None else None
        except (KeyError, TypeError, ValueError):
            view["adjustment"] = "monitor data unavailable or stale"
            info["gaps"].append("monitor_stale:" + name)
    inventory = info.get("inventory")
    if not inventory:
        return
    for sym, pos in inventory["positions"].items():
        own = active and active["rule"]["symbol"] == sym
        pos["owner"] = "agent subject to fill verification" if own else "external"
        pos["action"] = "check exits" if own else "preserve monitor"
        pos["confirmed_turn"] = info["quotes"].get(sym, {}).get("turn") == (1 if pos["side"] == "Bid" else -1)
        pos["comparisons"] = {
            mode: max(
                (
                    r["historical_usdc"][0]
                    for r in records
                    if r.get("rule", {}).get("symbol") == sym
                    and r["rule"]["mode"] == mode
                    and r.get("historical_usdc")
                    and r["historical_usdc"][0] is not None
                ),
                default=None,
            )
            for mode in ("hold", "half", "early_exit", "reverse_add", "double_after_loss")
        }
        pos["collateral_only"] = "unchanged entry, no additional transfer"
        pos["comparisons_unit"] = "historical screen net USDC, not current position PnL"


def act(db, policy, reads, info, winner, records):
    active = get(db, "active")
    if pending(db):
        return "reconciliation_required"
    if active:
        lost = any(r.get("key") == active["key"] and r.get("lost") for r in records)
        if lost and active["rule"]["flat"]:
            return protect(db, policy, reads, lost=True)
    if not winner:
        return "no_qualifying_strategy"
    if not info.get("inventory") or info.get("monitored") is None or info.get("blocked"):
        return "incomplete_inventory"
    sym = winner["rule"]["symbol"]
    inventory = info["inventory"]
    if (
        sym in inventory["reserved"]
        or ("GUM:" + sym) in (info.get("monitors") or {})
        or (not active and sym in inventory["positions"])
    ):
        return "reserved_by_monitor"
    if active:
        pos = dict(active, entry=float(active["position"]["entry"]))
        if not winner["add_now"] or not add_signal(pos, winner["quote"]):
            return "hold"
    elif not winner["signal"] or not winner["entry_now"]:
        return "waiting_for_signal"
    if not enabled(db, policy):
        return "simulation_only"
    v = AgentOrders(policy, sym, 5, reads)
    with gum_account_owner(v, "perps-api", HOME / BOOK):
        require(active == get(db, "active"), "ownership_changed")
        action = "resize" if active else "enter"
        submit(db, policy, reads, action, "confirmed_reversal" if active else "validated_edge", winner)
    return action


def save(db, slot, info, records=None):
    with db:
        db.execute(
            "UPDATE cycles SET summary=?,decisions=coalesce(?,decisions) WHERE slot=?",
            (encode(info), packed(records) if records is not None else None, slot),
        )


def cycle(db, policy):
    now = int(time.time())
    slot = now // STEP
    with db:
        if not db.execute(
            "INSERT OR IGNORE INTO cycles VALUES(?,?,?,NULL)", (slot, now, encode({"action": "incomplete"}))
        ).rowcount:
            return "already_reviewed"
    info = {"slot": slot, "started": now, "action": "review", "inventory": None}
    reads = Reads()
    samples = []
    try:
        try:
            if pending(db) or get(db, "active"):
                info["protection"] = protect(db, policy, reads)
            samples = journal() + history(db)
            info["inventory"] = account(policy, reads)
        except (ValueError, OSError, KeyError, TypeError, GumError, sqlite3.Error) as exc:
            info["blocked"] = public_error(exc)
        try:
            info["monitors"] = activities(policy)
            info["monitor_observed"] = int(time.time())
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            info["monitors"] = None
        try:
            info["wallet_view"] = visible_positions(info["monitors"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
            info["wallet_view"] = None
        records, data = discover(db, policy, reads, samples, now)
        info.update(data)
        if info["monitors"] is None:
            info["gaps"].append("browser_visibility")
        if info["wallet_view"] is None:
            info["gaps"].append("wallet_positions_unverified")
        if info.get("blocked"):
            info["gaps"].append("account:" + info["blocked"])
        when = int(time.time())
        winner = study(db, records, info, when)
        positions(info, records, get(db, "active"))
        save(db, slot, info, records)
        require(int(time.time()) // STEP == slot, "cycle_expired")
        info["action"] = act(db, policy, reads, info, winner, records)
    except Exception as exc:
        info.update(action="blocked", error=public_error(exc))
        raise
    finally:
        info.update(completed=int(time.time()), requests=192 - reads.remaining)
        save(db, slot, info)
        with db:
            # Retain daily full snapshots plus the last two days. Order evidence,
            # selection summaries, reservations and receipts never expire.
            db.execute(
                "UPDATE cycles SET decisions=NULL WHERE slot<? AND slot%144<>0 AND decisions IS NOT NULL",
                (slot - 288,),
            )
    return info["action"]


def status(db):
    row = db.execute("SELECT at,summary FROM cycles ORDER BY slot DESC LIMIT 1").fetchone()
    last = json.loads(row[1]) if row else {}
    last.pop("quotes", None)
    result = {
        "version": VERSION,
        "mandate": MANDATE,
        "armed": enabled(db, policy_at(HOME)),
        "authorization": bool(get(db, "authorization")),
        "reserved_usdc": spent(db) / MICRO,
        "net_usdc": get(db, "realized_micro", 0) / MICRO,
        "halt": get(db, "halt"),
        "pending": bool(pending(db)),
        "owned": (get(db, "active") or {}).get("rule"),
        "guard": get(db, "guard"),
        "cycles": db.execute("SELECT count(*) FROM cycles").fetchone()[0],
        "latest": last,
        "age_s": int(time.time()) - row[0] if row else None,
    }
    return result


class Expired(BaseException):
    pass


def expire(*_):
    raise Expired()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for name in ("review", "guard", "status", "receipts", "pause", "resume"):
        group.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    signal.signal(signal.SIGALRM, expire)
    signal.alarm(40 if args.guard else 540)
    try:
        with closing(ledger()) as db:
            if args.status:
                print(json.dumps(status(db), indent=2, allow_nan=False))
            elif args.receipts:
                for p, receipt in history(db):
                    print(
                        encode(
                            {
                                "symbol": p["symbol"],
                                "side": p["side"],
                                "status": receipt["status"],
                                "fees": receipt["actual_fee_usdc"],
                                "transactions": receipt["transactions"],
                            }
                        )
                    )
            elif args.pause:
                (DIRECTORY / "PAUSE").touch(mode=0o600)
            elif args.resume:
                (DIRECTORY / "PAUSE").unlink(missing_ok=True)
            elif args.guard:
                if get(db, "active") or pending(db):
                    try:
                        protect(db, policy_at(HOME))
                    except (GumError, ValueError, OSError, sqlite3.Error) as exc:
                        with db:
                            put(db, "guard", {"at": int(time.time()), "error": public_error(exc)})
                        raise
            else:
                with exclusive():
                    print(cycle(db, policy_at(HOME)))
    except (Exception, Expired) as exc:  # noqa: BLE001 - never leak transport or account details
        signal.alarm(0)
        print(encode({"at": int(time.time()), "error": public_error(exc)}), file=sys.stderr)
        # The independent guard also reconciles after a process kill.
        if isinstance(exc, Expired):
            signal.alarm(35)
            with closing(ledger()) as db:
                if pending(db):
                    protect(db, policy_at(HOME))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
