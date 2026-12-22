"""One Jupiter paper position across JLP, GUM and 1000x, then a fresh comparison."""

import argparse
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from . import bars, gum, ledger, market, ranking, selection, signals, suite

VERSION = suite.VERSION
DB = Path.home() / ".local/share/solmargintrader/jlp-rotation/paper.db"
RESCAN = 1200
RETRY = 60
DAY = bars.DAY


def _json(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def initialize(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.parent.stat().st_mode & 0o077:
        raise ValueError("private directory required")
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    state = {
        "version": VERSION,
        "checked": None,
        "position": None,
        "last_exit": None,
        "scan": None,
        "next_scan": 0,
        "next_stall": 0,
        "error": None,
        "trades": 0,
        "net_usd": 0.0,
        "stress_net_usd": 0.0,
        "used": {},
        "equity_peak": 0.0,
        "drawdown_usd": 0.0,
    }
    with closing(ledger._connect(path)) as db, db:
        db.execute(
            "CREATE TABLE portfolio (id INTEGER PRIMARY KEY CHECK(id=1),data TEXT NOT NULL)"
        )
        db.execute("INSERT INTO portfolio VALUES(1,?)", (_json(state),))
        db.execute(
            "CREATE TABLE events (id INTEGER PRIMARY KEY,at INTEGER NOT NULL,kind TEXT NOT NULL,data TEXT NOT NULL)"
        )


def _valid_position(p):
    if "rules" in p:
        from .monitor_study import valid_position

        return valid_position(p)
    if "plan" in p and not selection.valid_plan(p["plan"], p["side"]):
        return False
    if p["symbol"] in gum.SYMBOLS:
        return gum.valid_position(p)
    return (
        p["symbol"] in market.SYMBOLS
        and p["size_usd"] == market.SIZE
        and p["leverage"] == market.LEVERAGE
        and p["collateral_usd"] == market.COLLATERAL
    )


def _load(db):
    row = db.execute("SELECT data FROM portfolio WHERE id=1").fetchone()
    if not row:
        raise ValueError("missing portfolio")
    state = json.loads(row[0], object_pairs_hook=ledger._unique)
    p = state["position"]
    if state["version"] in ("2.1.0", "2.2.0"):
        state["version"] = VERSION
    # Upgrade in the same transaction as the next poll. Never reset a
    # position, signal reservation, closed result or prior review event.
    if state["version"] in ("1.9.0", "2.0.0") or (
        state["version"] == "1.8.0" and (p is None or p["symbol"] in market.SYMBOLS)
    ):
        # The previous approval policy's review remains in the events table.
        # Refresh when flat. Preserve a zero only for an already pending rescan
        # so an old last exit won't exclude its market on a later trading day.
        state.update(
            version=VERSION,
            scan=None,
            next_scan=min(state["next_scan"], state["checked"] or 0),
        )
    if state["version"] != VERSION or (
        p is not None
        and (
            not _valid_position(p)
            or state["used"][p.get("market", p["symbol"])] != p["signal_bar"]
        )
    ):
        raise ValueError("invalid rotation state")
    return state


def _report(state):
    return dict(
        state,
        monitored=state.get("markets", list(ranking.SYMBOLS)),
        mode="paper",
        live_enabled=False,
        research_passed=False,
        simulation_passed=False,
        collateral_usd=market.COLLATERAL,
        leverage=(state["position"] or {}).get("leverage", market.LEVERAGE),
        size_usd=(state["position"] or {}).get("size_usd", market.SIZE),
        phase="open" if state["position"] else "waiting",
    )


def status(path):
    with closing(ledger._connect(path, "ro")) as db:
        return _report(_load(db))


def _event(db, now, kind, data):
    db.execute(
        "INSERT INTO events(at,kind,data) VALUES(?,?,?)", (now, kind, _json(data))
    )


def _evaluate(symbol, history, snap):
    if symbol in gum.SYMBOLS:
        return signals.evaluate(
            symbol,
            history,
            funding_bps=snap["funding_bps"],
            taker_bps=snap["taker_bps"],
        )
    return signals.evaluate(
        symbol,
        history,
        long_bps=snap["long_borrow_bps"],
        short_bps=snap["short_borrow_bps"],
    )


def _panel():
    return selection.panel()


def compare(state, panel, now):
    histories, quotes, readings = panel
    today = now - now % DAY
    excluded = {symbol for symbol, bar in state["used"].items() if bar >= today - DAY}
    if state["last_exit"] and (
        state["last_exit"]["recorded_at"] >= today or state["next_scan"] == 0
    ):
        excluded.add(state["last_exit"]["symbol"])
        if any(
            (gum.check_snapshot(q) if s in gum.SYMBOLS else market._check_snapshot(q))
            < state["last_exit"]["observed_us"]
            for s, q in quotes.items()
        ):
            raise ValueError("comparison predates last exit")
    candidates = []
    missing = []
    for s in ranking.SYMBOLS:
        if s not in histories:
            why = "daily history unavailable"
        elif s not in quotes:
            why = "venue quote unavailable"
        elif s not in readings:
            why = "signal unavailable"
        else:
            try:
                candidates.append(
                    ranking.assess(
                        s, histories[s], readings[s], quotes[s], now, excluded
                    )
                )
                continue
            except ValueError:
                why = "stale or invalid data"
        missing.append(s)
        candidates.append(
            {
                "symbol": s,
                "venue": "GUM" if s in gum.SYMBOLS else "JLP",
                "eligible": False,
                "reason": why,
                "unavailable": True,
            }
        )
    if missing:
        best, reason = None, "incomplete comparison · " + ", ".join(missing)
    else:
        best, reason = ranking.choose(candidates)
    return {
        "at": now,
        "missing": missing,
        "candidates": candidates,
        "reason": reason,
        "selected": best["symbol"] if best else None,
    }


def _scan(db, state):
    panel = _panel()
    now = int(time.time())
    review = compare(state, panel, now)
    winner = review["selected"]
    position = None
    if winner:
        venue = gum if winner in gum.SYMBOLS else market
        position = venue.open_position(panel[2][winner]["side"], panel[1][winner])
        position["signal_bar"] = panel[0][winner][-1].time
        if "plan" in panel[2][winner]:
            position["plan"] = panel[2][winner]["plan"]
        state["used"][winner] = position["signal_bar"]
    state.update(
        checked=now,
        scan=review,
        next_scan=min(
            now + (RETRY if review["missing"] else RESCAN), (now // DAY + 1) * DAY
        ),
        position=position,
        error=review["reason"] if review["missing"] else None,
        next_stall=(now // DAY + 1) * DAY,
    )
    _event(db, now, "review", review)
    if position:
        _event(db, now, "entry", position)


def _equity(state, position):
    equity = state["net_usd"] + (position["net_usd"] if position else 0)
    state["equity_peak"] = max(equity, state["equity_peak"])
    state["drawdown_usd"] = max(state["drawdown_usd"], state["equity_peak"] - equity)


def _update_held(state):
    p = state["position"]
    sym = p["symbol"]
    venue = gum if sym in gum.SYMBOLS else market
    plan = p.get("plan")
    clock = int(time.time())
    check_plan = plan and clock >= state["next_stall"]
    lost = False
    if check_plan:
        try:
            lost = selection.lost_signal(p, clock)
        except (ValueError, OSError):
            lost = None
    # Use the first fresh mark after the completed signal, never a mark
    # sampled before the historical data and decision became available.
    if "spec" in p:
        from . import venues

        snap = venues.quote(p["spec"])
    else:
        snap = venue.snapshot(sym)
    now = int(time.time())
    if snap["symbol"] != sym or not 0 <= now - snap["at"] <= market.MAX_AGE:
        raise ValueError("invalid held market")
    limits = {}
    if plan:
        limits = {
            "stop": plan["stop"],
            "target": plan["target"],
            "hold": plan["days"] * DAY,
        }
    p, reason = ledger._advance(p, snap, None, mark=venue.mark, **limits)
    p["price"] = snap["price"]
    gap = venue is gum and snap["funding_bps"] is None
    warning = "Funding unavailable. Using prior rate without credits." if gap else None
    state.update(position=p, error=warning, checked=now)
    if not reason and check_plan and snap["at"] >= clock - clock % DAY:
        if lost is None:
            state.update(
                error="strategy exit signal unavailable", next_stall=now + RETRY
            )
        elif lost:
            reason = "signal"
        else:
            state["next_stall"] = (clock // DAY + 1) * DAY
    if (
        not plan
        and not reason
        and now >= state["next_stall"]
        and snap["at"] >= now - now % DAY
    ):
        try:
            # The stall signal depends on price alone. This fallback is
            # local to exit evaluation, never the candidate comparison.
            terms = dict(snap, funding_bps=p["funding_bps"]) if gap else snap
            reading = _evaluate(sym, bars.history(sym, now), terms)
        except (OSError, ValueError):
            state.update(error="daily exit signal unavailable", next_stall=now + RETRY)
        else:
            if reading["stall_side"] == p["side"]:
                reason = "stall"
            state["next_stall"] = (now // DAY + 1) * DAY
    return reason


def _mark(db, state):
    reason = _update_held(state)
    if reason:
        _finish(db, state, reason, int(time.time()))


def _finish(db, state, reason, now):
    p = state["position"]
    result = dict(p, reason=reason, recorded_at=now)
    _event(db, now, "exit", result)
    if "forward" in state:
        from .console import tally

        tally(state["forward"], result)
    state.update(
        position=None,
        next_scan=0,
        last_exit=result,
        trades=state["trades"] + 1,
        net_usd=state["net_usd"] + p["net_usd"],
        stress_net_usd=state["stress_net_usd"] + p["stress_net_usd"],
    )


def _step(path):
    # Serialize even duplicate monitors. The exit commits before reading any
    # other market so a failed comparison cannot undo a completed close.
    with closing(ledger._connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='monitor'").fetchone():
            raise ValueError("portfolio owned by the paper monitor")
        state = _load(db)
        now = int(time.time())
        if now < (state["checked"] or 0):
            raise ValueError("clock moved backwards")
        held = state["position"] is not None
        state["checked"] = now
        if held or now >= state["next_scan"]:
            try:
                if held:
                    _mark(db, state)
                else:
                    _scan(db, state)
            except (OSError, ValueError):
                state["error"] = (
                    "held quote unavailable" if held else "incomplete market comparison"
                )
                if not held:
                    state.update(next_scan=now + RETRY, scan=None)
        _equity(state, state["position"])
        db.execute("UPDATE portfolio SET data=? WHERE id=1", (_json(state),))
        return _report(state), held and state["position"] is None


def poll(path):
    state, exited = _step(path)
    if exited:
        state, _ = _step(path)
    return state


def monitor(path):
    from .monitor import serve

    serve(path)


def report(state):
    def timestamp(at):
        return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%d %H:%M UTC")

    print("Jupiter paper · Perps 10× · 1000x 500× · up to $10 collateral")
    print(
        f"Closed {state['trades']}   Net ${state['net_usd']:+.2f}   Stressed ${state['stress_net_usd']:+.2f}   Drawdown ${state['drawdown_usd']:.2f}"
    )
    if state["error"]:
        print("Data warning ·", state["error"])
    if state["checked"]:
        print("Last check", timestamp(state["checked"]))
    if state["last_exit"]:
        last = state["last_exit"]
        print(
            f"Last exit {last['symbol']} {last['side']} · {last['reason']} · ${last['net_usd']:+.2f} · {timestamp(last['at'])}"
        )
    if state["position"]:
        p = state["position"]
        print(
            f"Holding {p['symbol']} {p['side']} · entry ${p['entry']:,.5f} · exposure ${p['size_usd']:.2f} · net if closed ${p['net_usd']:+.2f}"
        )
        if "plan" in p:
            plan = p["plan"]
            print(
                f"{plan['id']} · {plan['entry']} · stop {plan['stop']:.1%} · target {plan['target']:.1%} · {plan['days']} days · exit on lost signal {plan['on_flat']}"
            )
    elif state["next_scan"] > (state["checked"] or 0):
        print("Flat · next review", timestamp(state["next_scan"]))
    else:
        print("Flat · awaiting a fresh review")
    review = state["scan"]
    if review:
        print("Last review", timestamp(review["at"]), "·", review["reason"])
        if "markets" in review:
            for m in review["markets"]:
                print(
                    f"{m['market']:<15} {m['approved']:>3}/{m['tests']:<3} profitable · {m['status']} · {m['strategy'] or m['leader'] or '—'}"
                )
            return
        print("Approved · profitable strategies out of all distinct strategies")
        print(
            "Profit uses the full history after modeled costs. Entry requires a current signal and a tradable quote."
        )
        print("Coin  Venue   Long  Short    RSI   Vol/avg  Approved  Signal   Decision")
        for row in review["candidates"]:
            label = f"{row['symbol']:<5} {row.get('venue', 'JLP'):<5}"
            if row.get("unavailable"):
                print(
                    f"{label}    -      -       -        -         -    -        {row['reason']}"
                )
                continue
            why = "selected" if review["selected"] == row["symbol"] else row["reason"]
            note = row.get("study")
            approved = f"{note['approved']}/{note['unique']}" if note else "-"
            print(
                f"{label}    {row['long_votes']}/4    {row['short_votes']}/4   {row['rsi']:5.1f}    {row['volume_ratio']:5.2f}  {approved:>8}   {row['side'] or '-':<7}  {why}"
            )
            if plan := row.get("plan"):
                print(
                    f"      {plan['id']} · {plan['entry']} · historical net ${plan['historical_net']:+.2f}"
                )
        print("Highest historical net per coin · simulated USD")
        for row in review["candidates"]:
            note = row.get("study")
            if note and note["historical"]:
                print(
                    f"{row['symbol']:<5} ${note['historical_net']:+8.2f}   {note['historical']} · {'triggered' if note['historical_active'] else 'waiting'} · {note['verdict']}"
                )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=(
            "init",
            "monitor",
            "status",
            "check",
            "history",
            "report",
            "tui",
            "desk",
        ),
    )
    action = parser.parse_args().action
    if action == "tui":
        from .tui import run

        run()
        return
    if action == "desk":
        from .console import request

        print(_json(request({"action": "status"})))
        return
    if action == "monitor":
        monitor(DB)
        return
    if action == "init":
        initialize(DB)
    if action == "history":
        with closing(ledger._connect(DB, "ro")) as db:
            for at, kind, data in db.execute(
                "SELECT at,kind,data FROM events ORDER BY id"
            ):
                print(_json({"at": at, "kind": kind, "data": json.loads(data)}))
        return
    state = status(DB)
    if action == "report":
        report(state)
        return
    if action == "check":
        panel = _panel()
        review = compare(state, panel, int(time.time()))
        state = {
            "mode": "paper",
            "held": state["position"] is not None,
            "preview": review,
        }
    print(json.dumps(state, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, LookupError, TypeError) as exc:
        sys.exit(
            f"Paper rotation unavailable ({type(exc).__name__}). Check data and ledger."
        )
