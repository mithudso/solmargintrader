"""Select the most profitable paper plan with a current entry signal."""

import math
import subprocess
import time

from . import bars, market, ranking, study, suite

_last = None


def summary(result):
    rows = result["strategies"]
    leader = max(
        (r for r in rows if r["best"]),
        key=lambda r: study._score(r["best"]["history"]),
        default=None,
    )
    return {
        "tested": sum("unavailable" not in r for r in rows),
        "unique": result["unique"],
        "trials": result["trials"],
        "approved": len(result["approved"]),
        "historical": leader and leader["id"],
        "historical_net": leader and leader["best"]["history"]["net"],
        "historical_active": bool(leader and leader["best"]["active"]),
        "verdict": leader and leader["reason"],
    }


def signal(result, snap, history=None):
    """Use the same full-history winner for paper approval and entry."""
    rows = {r["id"]: r for r in result["strategies"]}
    review = summary(result)
    signal = {
        "study": review,
        "side": None,
        "qualified": False,
        "stress_mean": None,
        "stress_se": None,
        "support": 0,
        "reason": "Waiting for entry"
        if result["approved"]
        else "No profitable strategy",
    }
    active = (
        rows[name]
        for name in result["approved"]
        if rows[name]["approved"]
        and not rows[name].get("alias")
        and rows[name]["best"]
        and rows[name]["best"]["active"]
        and study.profitable(rows[name]["best"])
    )
    for record in sorted(
        active, key=lambda r: study._score(r["best"]["history"]), reverse=True
    ):
        name, choice = record["id"], record["best"]
        plan = {
            "id": name,
            "entry": choice["entry"],
            "side": choice["side"],
            "historical_net": choice["history"]["net"],
            "breakout": choice["entry"] == study.ENTRIES[4]
            or name == "rotation.breakout",
            "stop": choice["stop"],
            "target": choice["target"],
            "days": choice["days"],
            "on_flat": choice["on_flat"],
        }
        if not valid_plan(plan, choice["side"]):
            raise ValueError("invalid study selection")
        candidate = dict(signal)
        candidate.update(
            **choice["evidence"],
            plan=plan,
            side=choice["side"],
            qualified=True,
            reason="Qualified",
        )
        if history is not None:
            sym = snap["symbol"]
            candidate.update(symbol=sym, time=history[-1].time)
            assessment = ranking.assess(sym, history, candidate, snap, int(time.time()))
            if not assessment["eligible"]:
                signal["reason"] = assessment["reason"]
                continue
        return candidate
    return signal


def valid_plan(plan, side):
    """Accept 2.0 training metadata only for restoring a previously held plan."""
    if not isinstance(plan, dict):
        return False
    legacy = "historical_net" not in plan
    net = plan.get("training_net" if legacy else "historical_net")
    return (
        plan.get("side") == side
        and side in ("long", "short")
        and isinstance(plan.get("id"), str)
        and bool(plan["id"])
        and type(plan.get("on_flat")) is bool
        and type(plan.get("breakout")) is bool
        and plan.get("entry") in (study.ENTRIES[1:] if legacy else study.ENTRIES)
        and type(plan.get("days")) is int
        and (plan.get("stop"), plan.get("target"), plan.get("days")) in study.BRACKETS
        and (legacy or "training_net" not in plan)
        and type(net) in (float, int)
        and 0 < net < math.inf
    )


def _schedule(snap):
    # Latest marks are for the prospective entry. Prices do not figure in
    # the historical fee scenario. Cap available room at the fixed stake.
    room = {"oi_room", "long_liquidity_usd", "short_liquidity_usd"}
    return {
        k: min(market.SIZE, v) if k in room else v
        for k, v in snap.items()
        if k not in ("at", "price", "samples")
    }


def _studies(data, terms=None, *, contexts=False):
    """Reuse only unchanged candle, peer and venue terms for each market."""
    global _last
    symbols = ranking.SYMBOLS + bars.PEERS
    if not all(s in data for s in symbols):
        return {}
    if terms is None:
        terms = suite.quotes()
    now = int(time.time())
    results = {}
    cached = _last[1] if _last and data == _last[0] and contexts == _last[2] else {}
    for sym in ranking.SYMBOLS:
        if sym in terms and 0 <= now - terms[sym]["at"] <= market.MAX_AGE:
            schedule = _schedule(terms[sym])
            if sym in cached and cached[sym]["schedule"] == schedule:
                results[sym] = cached[sym]
            else:
                results[sym] = (
                    suite.measure(sym, data, terms[sym], contexts=True)
                    if contexts
                    else suite.measure(sym, data, terms[sym])
                )
                results[sym]["schedule"] = schedule
    if len(results) == len(ranking.SYMBOLS):
        _last = (data, results, contexts)
    return results


def panel():
    data = suite.history(int(time.time()))
    try:
        results = _studies(data)
        # Some funding schedules refresh faster than a cold full replay.
        # Reprice only changed markets. The very last mark must still be
        # fresh and match that scenario or this comparison stays incomplete.
        quotes = suite.quotes()
        if len(results) == len(ranking.SYMBOLS) and any(
            results[s]["schedule"] != _schedule(quotes[s])
            for s in results
            if s in quotes
        ):
            results = _studies(data, quotes)
            quotes = suite.quotes()
    except (
        ImportError,
        subprocess.SubprocessError,
        ArithmeticError,
        RuntimeError,
    ) as exc:
        raise ValueError("daily strategy evaluation unavailable") from exc
    readings = {}
    for s in ranking.SYMBOLS:
        if s in data and s in quotes and s in results:
            if results[s]["schedule"] != _schedule(quotes[s]):
                continue
            try:
                readings[s] = dict(
                    signal(results[s], quotes[s], data[s]),
                    symbol=s,
                    time=data[s][-1].time,
                )
            except ValueError:
                continue
    return data, quotes, readings


def lost_signal(position, now):
    """Only the original rule controls an open position, even after re-ranking."""
    plan = position["plan"]
    if not plan["on_flat"]:
        return False
    symbol = position["symbol"]
    needed = {symbol}
    if plan["id"].startswith("sniper."):
        needed.update(("BTC", "ETH", "SOL", "LTC", "LINK"))
    if plan["id"].startswith("tv."):
        from research.opportunities.kraken_tv_builtins import PEER_MARKETS

        needed.update(PEER_MARKETS)
    data = suite.history(now, sorted(needed))
    if symbol not in data:
        raise ValueError("missing daily exit inputs")
    try:
        record = suite.collect(symbol, data[symbol], data, focus=plan["id"]).get(
            plan["id"]
        )
    except (
        ImportError,
        subprocess.SubprocessError,
        ArithmeticError,
        RuntimeError,
    ) as exc:
        raise ValueError("daily strategy exit unavailable") from exc
    if not record or not record.get("target"):
        raise ValueError("missing held strategy")
    # A signal lost during downtime remains an exit even if it recovered.
    # Execute against a new mark, never backdate the close to the missed day.
    opened = position["opened"]
    direction = 1 if position["side"] == "long" else -1
    return any(
        value != direction
        for bar, value in zip(data[symbol], record["target"], strict=True)
        if bar.time + bars.DAY > opened
    )
