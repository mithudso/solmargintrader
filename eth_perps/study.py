"""Choose profitable paper settings using completed trades at modeled costs."""

from bisect import bisect_left
from datetime import UTC, datetime
from itertools import product
from math import fsum, isfinite

from . import bars, context, paths, ranking, signals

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
ENTRIES = tuple(ranking.ENTRY_VOTES)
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


def _slice(path, sign, starts, cancel, exit_rule, begin, end, *, scales=None):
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
        scale = scales[start] if scales is not None else 1
        result = path.trade(
            sign,
            start,
            stop * scale,
            target * scale,
            days,
            cancel[start] if on_flat else None,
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


def profitable(plan):
    """Paper approval depends only on realized net in the full replay."""
    history = plan["history"]
    net = history["net"]
    return (
        type(history["n"]) is int
        and history["n"] > 0
        and type(net) in (int, float)
        and isfinite(net)
        and net > 0
    )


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


def _test(path, target, features, cuts, breakout, frames=None):
    # Compare fixed directions independently. Never turn a cash target into a short.
    n, a, b = cuts
    best = None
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
                trades = _slice(path, sign, starts, cancel, rule, 0, n)
                if not trades:
                    continue
                history = _metrics(trades)
                if best and _score(history) <= _score(best["history"]):
                    continue
                best = {
                    "side": name,
                    "entry": entry,
                    "stop": stop,
                    "target": take,
                    "days": days,
                    "on_flat": flat,
                    "active": starts[-1] == n,
                    "history": history,
                }
                # Retain the exact entry sequence and exits that earned this
                # profit. The time slices below describe that same plan.
                winning = sign, starts, cancel, rule, trades
    if best is None:
        return {
            "best": None,
            "approved": False,
            "reason": "No completed trade",
        }, trials
    sign, starts, cancel, rule, trades = winning
    best["evidence"] = signals._summary([(t[1], t[2]) for t in trades])
    for key, begin, end in (("train", 0, a), ("validation", a, b), ("audit", b, n)):
        best[key] = _metrics(_slice(path, sign, starts, cancel, rule, begin, end))
    approved = profitable(best)
    result = {
        "best": best,
        "approved": approved,
        "reason": "Approved for paper" if approved else "No profit after modeled costs",
    }
    if frames is not None:
        # Reuse the exact winning direction, triggers, cancellation clock,
        # fees and bracket. Only the dedicated exit trial varies the bracket.
        def replay(entries, scales):
            outcomes = _slice(path, sign, entries, cancel, rule, 0, n, scales=scales)
            return (
                fsum(t[1] for t in outcomes),
                len(outcomes),
                sum(t[1] > 0 for t in outcomes),
            )

        result["variants"] = context.compare(frames, starts, best["side"], replay)
    return result, trials


def evaluate(symbol, rows, snap, catalog, *, btc_rows=None, replay_type=paths.Replay):
    if symbol != snap["symbol"] or len(rows) < 100 or not catalog:
        raise ValueError("insufficient or mismatched study data")
    n = len(rows)
    a, b = n * 3 // 5, n * 4 // 5
    path = replay_type(rows, snap)
    frames = (
        context.frames(rows, btc_rows, bars.DAY, symbol == "BTC")
        if btc_rows is not None
        else None
    )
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
    found = {}
    strategies = []
    trials = 0
    for key, spec in sorted(catalog.items()):
        row = {
            "id": key,
            "title": spec["title"],
            "rule": spec["rule"],
            "best": None,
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
                path, target, features, (n, a, b), signature[1], frames
            )
            found[signature] = (key, result)
            trials += count
        origin, result = found[signature]
        # Recover a lost direction even if the monitor missed that close
        # and the same direction has since returned.
        since = n - 1
        while since > 0 and target[since - 1] == target[-1]:
            since -= 1
        row.update(
            **result,
            alias=origin if key != origin else None,
            current=target[-1],
            since=rows[since].time,
        )
        if row["alias"]:
            row.pop("variants", None)
    approved = [r for r in strategies if r["approved"] and not r["alias"]]
    approved.sort(key=lambda r: _score(r["best"]["history"]), reverse=True)

    def date(i):
        return datetime.fromtimestamp(rows[i].time, UTC).date().isoformat()

    return {
        **({"context": frames[-1].description()} if frames else {}),
        "first": date(0),
        "last": date(-1),
        "bars": n,
        "trials": trials,
        "unique": len(found),
        "validation_start": date(a),
        "audit_start": date(b),
        "strategies": strategies,
        "approved": [r["id"] for r in approved],
    }
