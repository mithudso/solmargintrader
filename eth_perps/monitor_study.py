"""Daily portfolio studies and closed-bar comparisons on additional Jupiter markets."""

import hashlib
import json
import time
from math import fsum, sqrt
from statistics import fmean

from . import bars, console, gum, market, ranking, selection, study, suite, venues

DAILY = {f"JLP:{s}" for s in market.SYMBOLS} | {f"GUM:{s}" for s in gum.SYMBOLS}
PATTERNS = {
    "trend": "5-bar mean above / below 20",
    "breakout": "Close beyond previous 20-bar range",
    "reclaim": "Close back inside previous 20-bar range",
    "momentum": "5-bar return direction",
}


def rules(spec, terms=None):
    if spec["venue"] == "1000x":
        hold = min(300, terms["max_hold_s"]) if terms else 300
        return {"stop": 0.001, "target": 0.002, "hold": hold}
    return {"stop": 0.03, "target": 0.06, "hold": 86400}


def valid_position(p):
    spec = p["spec"]
    return (
        spec["market"] == p["market"] == f"{spec['venue']}:{p['symbol']}"
        and spec["symbol"] == p["symbol"]
        and spec["venue"] in ("JLP", "GUM", "1000x")
        and spec["leverage"]
        == p["leverage"]
        == (500 if spec["venue"] == "1000x" else 10)
        and p["side"] in ("long", "short")
        and 0 < p["collateral_usd"] <= market.COLLATERAL
        and venues.valid_position(spec, p)
        # Older entries saved the five-minute rule and applied the venue
        # limit only while marking. Preserve those positions on restart.
        and p["rules"] in (rules(spec), rules(spec, spec.get("terms")))
    )


def schedule(snap):
    return selection._schedule(
        {
            k: v
            for k, v in snap.items()
            if k not in ("venue", "market", "tradable", "address")
        }
    )


def _history(net, trades, wins):
    """Rank historical after-cost wins without changing signal or approval rules."""
    score = None
    if type(wins) is not int or type(trades) is not int or not 0 <= wins <= trades:
        wins = None  # An older study may lack win counts. Never infer them from net.
    elif trades:
        # Lower endpoint of the two-sided 95% Wilson interval. A descriptive
        # score for comparing samples, not a probability for the next trade.
        z = 1.959963984540054
        margin = z * sqrt(wins * (1 - wins / trades) + z**2 / 4)
        score = round((wins + z**2 / 2 - margin) / (trades + z**2), 8)
    return {"net": net, "trades": trades, "wins": wins, "score": score}


def daily(force):
    if force:
        selection._last = None
    data = suite.history(int(time.time()))
    results = selection._studies(data)
    output = {}
    for sym, result in results.items():
        key = ("GUM:" if sym in gum.SYMBOLS else "JLP:") + sym
        details = []
        for record in result["strategies"]:
            if record["alias"] or record.get("unavailable"):
                continue
            plan = record["best"]
            if not plan:
                details.append(
                    {
                        "id": record["id"],
                        **_history(0, 0, 0),
                        "active": False,
                        "entry": "No completed trade",
                        "side": "—",
                        "exit": "—",
                    }
                )
                continue
            history = plan["history"]
            details.append(
                {
                    "id": record["id"],
                    **_history(history["net"], history["n"], history.get("wins")),
                    "active": plan["active"],
                    "entry": plan["entry"],
                    "side": plan["side"],
                    "exit": console.exit_text({"plan": plan}),
                }
            )
        output[key] = {
            "tested_at": int(time.time()),
            "details": details,
            "rows": data[sym],
            "interval": bars.DAY,
            "schedule": result["schedule"],
            "daily": result,
        }
    return output


def _patterns(rows):
    def direction(x):
        return (x > 0) - (x < 0)

    for i in range(21, len(rows)):
        close = rows[i].close
        window = rows[i - 20 : i]
        closes = [b.close for b in rows[i - 19 : i + 1]]
        high = max(b.high for b in window)
        low = min(b.low for b in window)
        before = rows[i - 21 : i - 1]
        prev = rows[i - 1].close
        yield (
            i,
            {
                "trend": direction(fmean(closes[-5:]) - fmean(closes)),
                "breakout": int(close > high) - int(close < low),
                "reclaim": int(prev < min(b.low for b in before) <= close)
                - int(prev > max(b.high for b in before) >= close),
                "momentum": direction(close - closes[-6]),
            },
        )


def _replay(spec, snap, rows, interval, starts, side):
    """Enter at the next open. Count only completed non-overlapping trades."""
    limits = rules(spec, snap.get("terms"))
    sign = 1 if side == "long" else -1
    next_free = 0
    results = []
    for start in starts:
        if not 1 <= start < len(rows) or start < next_free:
            continue
        first = rows[start]
        if first.time != rows[start - 1].time + interval:
            continue  # a stale signal cannot fill after a missing opening candle
        try:
            p = venues.open_position(
                spec, side, dict(snap, at=first.time, price=first.open, samples=[])
            )
        except ValueError:
            continue  # e.g. current GUM lot limits cannot size this historical bar
        stop = p["entry"] * (1 - sign * limits["stop"])
        target = p["entry"] * (1 + sign * limits["target"])
        for j in range(start, len(rows)):
            b = rows[j]
            if b.time != first.time + (j - start) * interval:
                next_free = j
                break  # never carry a hypothetical trade across a data gap
            end = b.time + interval
            if j > start and (
                sign * (b.open - stop) <= 0 or sign * (b.open - target) >= 0
            ):
                # The open precedes both extremes, including liquidation.
                opening = venues.mark(
                    spec, p, dict(snap, at=b.time, price=b.open, samples=[])
                )
                results.append(opening["net_usd"])
                next_free = j + 1
                break
            if end - first.time > limits["hold"]:
                # A cap inside this bar has no observable exit price. Never
                # use a later close, high or low to score the missing fill.
                next_free = j + 1
                break
            adverse, favourable = (b.low, b.high) if sign == 1 else (b.high, b.low)
            worst = venues.mark(spec, p, dict(snap, at=end, price=adverse, samples=[]))
            # Unknown intrabar order: liquidation and adverse moves first.
            # A first-minute high cannot prove it occurred after the 15s hold.
            restricted = spec["venue"] == "1000x" and j == start
            if worst["liquidated"]:
                results.append(worst["net_usd"])
                next_free = j + 1
                break
            if sign * (adverse - stop) <= 0:
                price = stop
            elif sign * ((b.close if restricted else favourable) - target) >= 0:
                price = target
            elif end - first.time >= limits["hold"]:
                price = b.close
            else:
                continue
            last = venues.mark(spec, p, dict(snap, at=end, price=price, samples=[]))
            results.append(last["net_usd"])
            next_free = j + 1
            break
        else:
            break
    return fsum(results), len(results), sum(net > 0 for net in results)


def intraday(spec):
    rows, interval = venues.history(spec)
    if len(rows) < 23 or interval != (60 if spec["venue"] == "1000x" else 3600):
        raise ValueError("insufficient intraday history")
    snap = venues.quote(spec)
    if not snap["tradable"]:
        raise ValueError("market closed")
    patterns = [
        (i, v)
        for i, v in _patterns(rows)
        if rows[i].time - rows[i - 21].time == 21 * interval
    ]
    if not patterns or patterns[-1][0] != len(rows) - 1:
        raise ValueError("missing recent bars")
    details = []
    exit_text = console.exit_text({"rules": rules(spec, snap.get("terms"))})
    for name, condition in PATTERNS.items():
        for side, sign in (("long", 1), ("short", -1)):
            starts = [i + 1 for i, v in patterns if v[name] == sign]
            net, n, wins = _replay(spec, snap, rows, interval, starts, side)
            details.append(
                {
                    "id": f"{interval // 60}m.{name}.{side}",
                    "side": side,
                    **_history(net, n, wins),
                    "active": bool(starts and starts[-1] == len(rows)),
                    "entry": condition,
                    "exit": exit_text,
                }
            )
    return {
        "tested_at": int(time.time()),
        "details": details,
        "rows": rows,
        "interval": interval,
        "schedule": schedule(snap),
    }


def attach_plans(row, spec, test, snap, now):
    """Expose each tested rule independently of paper ranking and position state.

    Pin strategy semantics and venue identity across price and bar updates.
    Never write dynamic eligibility back into the cached replay.
    """
    interval = test["interval"]
    last = test["rows"][-1]
    daily = test.get("daily")
    records = {r["id"]: r for r in daily["strategies"]} if daily else {}
    market_wait = None
    if not row["tradable"]:
        market_wait = "market"
    elif not (
        last.time + interval == now // interval * interval
        and snap["at"] >= last.time + interval
    ):
        market_wait = "bar"
    elif test["schedule"] != schedule(snap):
        market_wait = "terms"
    row["address"] = spec.get("address")
    if spec["venue"] == "1000x" and snap:
        for name in ("terms", "min_margin", "room", "feed"):
            row[name] = snap.get(name)
    row["details"] = [dict(d) for d in test["details"]]
    for d in row["details"]:
        name, side = d["id"], d["side"]
        if not d.get("entry"):
            continue
        wait = market_wait or (None if d["active"] else "signal")
        current = None
        if daily:
            record = records[name]
            plan = record["best"]
            if not plan:
                continue
            current = record.get("current")
            limits = {
                "stop": plan["stop"],
                "target": plan["target"],
                "hold": plan["days"] * bars.DAY,
                "on_flat": plan["on_flat"],
            }
            # The closed-bar flag includes the entry's direction, vote and
            # first-cross conditions. Recheck the price-dependent conditions.
            if wait is None:
                if not ranking.within_basis(snap["price"], last.close):
                    wait = "basis"
                elif plan["entry"] == study.ENTRIES[4] or name == "rotation.breakout":
                    prior = test["rows"][-21:-1]
                    beyond = (
                        snap["price"] > max(b.high for b in prior)
                        if side == "long"
                        else snap["price"] < min(b.low for b in prior)
                    )
                    if not beyond:
                        wait = "breakout"
        else:
            limits = {**rules(spec, test["schedule"].get("terms")), "on_flat": False}
        identity = [
            suite.VERSION,
            row["market"],
            row["address"],
            spec.get("feed"),
            name,
            d["entry"],
            side,
            interval,
            limits,
        ]
        plan_id = hashlib.sha256(
            json.dumps(identity, sort_keys=True, allow_nan=False).encode()
        ).hexdigest()[:32]
        d["live"] = dict(
            planId=plan_id,
            side=side,
            interval=interval,
            bar=last.time,
            current=current,
            since=records[name].get("since") if daily else None,
            eligible=wait is None,
            **limits,
        )
        # These describe this observation only, outside the approved plan ID.
        if wait:
            d["live"]["entryWait"] = wait
        if daily and d["active"]:
            d["live"].update(entryClose=last.close, maxBasis=ranking.MAX_BASIS)


def candidate(test, snap, now):
    """Return only a still actionable plan under the simulated cost schedule."""
    interval = test["interval"]
    last = test["rows"][-1]
    if (
        last.time + interval != now // interval * interval
        or snap["at"] < last.time + interval
    ):
        return None, "Updating closed bars"
    if test["schedule"] != schedule(snap):
        return None, "Updating venue terms"
    if "daily" in test:
        signal = selection.signal(test["daily"], snap, test["rows"])
        if not signal["qualified"]:
            return None, signal["reason"]
        return signal["plan"], "Daily signal"
    best = max(
        (r for r in test["details"] if r["active"] and r["net"] > 0 and r["trades"]),
        key=lambda r: (r["net"], r["id"]),
        default=None,
    )
    if not best:
        return None, "Waiting for profitable signal"
    return {
        "id": best["id"],
        "side": best["side"],
        "historical_net": best["net"],
    }, "Intraday signal"
