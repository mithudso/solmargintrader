"""Daily parameter comparison. The full-period leader is descriptive only."""

from bisect import bisect_left
from datetime import UTC, datetime
from itertools import product
from math import fsum
from statistics import NormalDist

from . import gum, paths, ranking, signals

# Price moves, not returns on collateral. Each bracket also runs with and
# without an early exit on the first loss of signal.
BRACKETS = (
    (0.015, 0.03, 3),
    (0.02, 0.06, 6),
    (0.03, 0.09, 12),
    (0.03, 0.253, 24),
    (0.04, 0.12, 12),
    (0.05, 0.20, 24),
)
ENTRIES = (
    "New direction alone",
    "New direction with at least 3 of 4 votes",
    "First alignment with at least 3 of 4 votes",
    "First alignment with all 4 votes",
    "First 20-day breakout with at least 3 of 4 votes",
)
SIDES = {1: "long", -1: "short"}


def triggers(target, sign, votes, breaks):
    """Index the next open. len(target) is today's actionable signal."""
    out = [[] for _ in ENTRIES]
    prior = [False] * len(ENTRIES)
    for i in range(31, len(target)):
        matching = target[i] == sign
        good = matching and votes[i] >= ranking.MIN_VOTES
        flags = (
            matching,
            good and not prior[0],
            good,
            matching and votes[i] == 4,
            good and breaks[i],
        )
        for k, flag in enumerate(flags):
            if flag and not prior[k]:
                out[k].append(i + 1)
        prior = flags
    return out


def _slice(path, sign, starts, cancel, exit_rule, begin, end):
    """Start flat in every window and discard any unresolved final trade."""
    stop, target, days, on_flat = exit_rule
    index = bisect_left(starts, begin)
    results = []
    while index < len(starts):
        start = starts[index]
        if start >= end:
            break
        index += 1
        if not path.allowed(sign, start):
            continue
        result = path.trade(
            sign, start, stop, target, days, cancel[start] if on_flat else None
        )
        if result is None or result[0] >= end:
            break
        results.append(result)
        # An exit cannot use a signal for the same coin on its exit day.
        index = bisect_left(starts, result[0] + 1, lo=index)
    return results


def _metrics(trades):
    total = peak = drawdown = 0
    for _, value, _, _ in trades:
        total += value
        peak = max(total, peak)
        drawdown = max(drawdown, peak - total)
    return {
        "n": len(trades),
        "net": fsum(t[1] for t in trades),
        "stress": fsum(t[2] for t in trades),
        "drawdown": drawdown,
        "wins": sum(t[1] > 0 for t in trades),
        "liquidations": sum(t[3] == "liquidation" for t in trades),
    }


def _score(metric):
    return metric["net"], metric["stress"], -metric["drawdown"]


def _training_gate(p, snap, sign, z):
    if p["entry"] == ENTRIES[0]:
        return "Direction alone is a comparison only"
    cost = (
        snap["funding_bps"] * sign
        if snap["symbol"] in gum.SYMBOLS
        else snap[p["side"] + "_borrow_bps"]
    )
    evidence = p["evidence"]
    reason = signals._reject(
        evidence, sign, cost, 100 * p["target"], snap.get("taker_bps"), days=p["days"]
    )
    if reason:
        return reason
    if evidence["stress_mean"] <= z * evidence["stress_se"]:
        return "Stressed result too weak for the number of trials"
    return None


def _veto(plan):
    for key in ("validation", "audit"):
        metric = plan[key]
        if metric["n"] < 3:
            return f"Fewer than three exits in {key}"
        if min(metric["net"], metric["stress"]) <= 0:
            return f"Nonpositive after costs in {key}"
    return None


def _starts(path, target, features, sign, breakout):
    votes, breaks, levels = features[sign]
    starts = triggers(target, sign, votes, breaks)
    # The next opening mark must still clear the level. Today's unknown
    # opening remains provisional until the paper monitor has a fresh mark.
    variants = range(len(ENTRIES)) if breakout else (4,)
    for k in variants:
        starts[k] = [
            i
            for i in starts[k]
            if i == len(target) or sign * (path.rows[i].open - levels[i - 1]) > 0
        ]
    return starts


def _test(path, target, features, cuts, z, snap, breakout):
    # Compare fixed directions independently. Never turn a cash target into a short.
    n, a, b = cuts
    best = selected = fallback = None
    failed = "No completed trade"
    trials = 0
    for sign, name in SIDES.items():
        if sign not in target:
            continue
        cancel = [None] * (n + 1)
        for i in range(n - 1, -1, -1):
            cancel[i] = i + 1 if target[i] != sign else cancel[i + 1]
        for entry, starts in zip(
            ENTRIES, _starts(path, target, features, sign, breakout), strict=True
        ):
            for (stop, take, days), flat in product(BRACKETS, (False, True)):
                trials += 1
                if not starts:
                    continue
                rule = stop, take, days, flat
                plan = {
                    "side": name,
                    "entry": entry,
                    "stop": stop,
                    "target": take,
                    "days": days,
                    "on_flat": flat,
                    "active": starts[-1] == n,
                }
                train = _slice(path, sign, starts, cancel, rule, 0, a)
                plan["train"] = _metrics(train)
                plan["evidence"] = signals._summary([(t[1], t[2]) for t in train])
                if train:
                    reason = _training_gate(plan, snap, sign, z)
                    if reason is None:
                        if selected is None or _score(plan["train"]) > _score(
                            selected["train"]
                        ):
                            selected = plan
                    elif fallback is None or _score(plan["train"]) > _score(
                        fallback["train"]
                    ):
                        fallback, failed = plan, reason
                history = _metrics(_slice(path, sign, starts, cancel, rule, 0, n))
                plan["history"] = history
                if history["n"] and (
                    best is None or _score(history) > _score(best["history"])
                ):
                    best = plan
    # The later windows may only veto the training choice. A runner-up
    # never gets a second try after seeing validation or final results.
    chosen = selected or fallback
    for p in (best, chosen):
        if p is None or "audit" in p:
            continue
        sign = 1 if p["side"] == "long" else -1
        starts = _starts(path, target, features, sign, breakout)[
            ENTRIES.index(p["entry"])
        ]
        cancel = [None] * (n + 1)
        for i in range(n - 1, -1, -1):
            cancel[i] = i + 1 if target[i] != sign else cancel[i + 1]
        rule = p["stop"], p["target"], p["days"], p["on_flat"]
        for key, begin, end in (("validation", a, b), ("audit", b, n)):
            p[key] = _metrics(_slice(path, sign, starts, cancel, rule, begin, end))
    why = (
        _veto(selected)
        if selected
        else failed
        if fallback or not best
        else "No completed training trade"
    )
    return {
        "best": best,
        "selected": chosen,
        "approved": why is None,
        "reason": why or "Passed paper checks",
    }, trials


def evaluate(symbol, rows, snap, catalog):
    if symbol != snap["symbol"] or len(rows) < 100 or not catalog:
        raise ValueError("insufficient or mismatched study data")
    n = len(rows)
    a, b = n * 3 // 5, n * 4 // 5
    path = paths.Replay(rows, snap)
    features = {}
    for sign, side in SIDES.items():
        votes = [0] * n
        breaks = [False] * n
        levels = [None] * n
        for i in range(31, n):
            info = ranking._strength(rows[i - 31 : i + 1], side)
            votes[i] = info["confirmations"]
            breaks[i] = info["breakout_atr"] > 0
            levels[i] = info["breakout_level"]
        features[sign] = (votes, breaks, levels)
    # Count even aliases and unused sides for a conservative per-coin
    # multiple-comparison screen. This is a heuristic, not a proof of edge.
    budget = len(catalog) * len(ENTRIES) * len(BRACKETS) * 4
    z = NormalDist().inv_cdf(1 - 0.05 / budget)
    found = {}
    strategies = []
    trials = 0
    for key, spec in sorted(catalog.items()):
        row = {
            "id": key,
            "title": spec["title"],
            "rule": spec["rule"],
            "best": None,
            "selected": None,
            "approved": False,
            "alias": None,
        }
        strategies.append(row)
        if "target" not in spec:
            row.update(reason=spec["reason"], unavailable=True)
            continue
        target = tuple(spec["target"])
        if len(target) != n or any(
            type(t) is not int or t not in (-1, 0, 1) for t in target
        ):
            raise ValueError(f"invalid daily targets for {key}")
        signature = (target, key == "rotation.breakout")
        if signature not in found:
            result, count = _test(
                path, target, features, (n, a, b), z, snap, signature[1]
            )
            found[signature] = (key, result)
            trials += count
        origin, result = found[signature]
        row.update(**result, alias=origin if key != origin else None)
    approved = [r for r in strategies if r["approved"] and not r["alias"]]
    approved.sort(key=lambda r: _score(r["selected"]["train"]), reverse=True)

    def date(i):
        return datetime.fromtimestamp(rows[i].time, UTC).date().isoformat()

    return {
        "first": date(0),
        "last": date(-1),
        "bars": n,
        "trials": trials,
        "unique": len(found),
        "validation_start": date(a),
        "audit_start": date(b),
        "strategies": strategies,
        "approved": [r["id"] for r in approved],
        "budget": budget,
        "z": z,
    }
