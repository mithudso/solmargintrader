"""Causal signal clocks and counterfactual Classic payouts, without wallet access."""

from datetime import UTC, datetime

import numpy as np
import pandas as pd

from .archive import records

SPLIT = int(datetime(2026, 12, 18, tzinfo=UTC).timestamp() * 1000)
SUPPLEMENT = int(datetime(2026, 12, 20, 8, tzinfo=UTC).timestamp() * 1000)
FEATURES = ["bp", "sign", "local_rms", "progress", "retreat", "last_second"]
CURVE = 1983979 / 7259685000


def adjusted(bp):
    """Pre-fee profit multiple, capped. Input is favorable basis points."""
    d = np.maximum(np.asarray(bp, dtype=float) / 10000 - 0.00002, 0)
    return np.minimum(30.0, 900 * d * d / (d + CURVE))


def payoff(bp):
    """Return in percent of a fresh stake using 1000x Classic, December 2026."""
    bp = np.asarray(bp, dtype=float)
    g = adjusted(bp)
    win_fee = 0.03 * g + 0.01 * sum(np.maximum(g - k, 0) for k in (3, 5, 7))
    return np.where(bp <= -7, -100.0, np.where(bp > 0, g - win_fee, bp / 10) * 100 - 10)


def settle(bp):
    """Include all marks through close, respecting the first absorbing barrier."""
    if not len(bp) or not np.isfinite(bp).all():
        raise ValueError("Invalid path")
    bust = np.flatnonzero(bp <= -7 + 1e-9)
    cap = np.flatnonzero(adjusted(bp) >= 30)
    if len(bust) and (not len(cap) or bust[0] < cap[0]):
        return -100.0, True
    return float(payoff(bp[cap[0]] if len(cap) else bp[-1])), False


def _period(t):
    return "train" if t < SPLIT else "later" if t < SUPPLEMENT else "extra"


def _signal(e, r, p, seg, i, move):
    sign = 1 if move > 0 else -1
    decision = int(r[i]) + 3000
    j = r.searchsorted(decision) - 1
    if j < i or seg[i] != seg[j] or decision - e[j] > 1000:
        return None
    # All volatility inputs end on the update immediately before the jump.
    a = e.searchsorted(e[i - 1] - 60000, side="right") - 1
    scale = np.nan
    if a >= 0 and seg[a] == seg[i] and i - a >= 30:
        prior = (p[a + 1 : i] / p[a : i - 1] - 1) * 10000
        scale = float(np.sqrt(np.mean(prior**2)))
    k = r.searchsorted(decision - 1000) - 1
    if k < i or decision - 1000 - e[k] > 1000:
        return None
    path = sign * (p[i : j + 1] / p[i] - 1) * 10000
    return {
        "at": e[i],
        "prev_at": e[i - 1],
        "received": r[i],
        "decision": decision,
        "decision_at": e[j],
        "decision_price": p[j],
        "start": p[i - 1],
        "price": p[i],
        "sign": sign,
        "bp": abs(move),
        "local_rms": scale,
        "scaled": abs(move) / scale if scale > 0 else np.nan,
        "progress": path[-1],
        "retreat": path.max() - path[-1],
        "last_second": sign * (p[j] / p[k] - 1) * 10000,
        "period": _period(e[i]),
        "hour": e[i] // 3600000,
    }


def _outcomes(e, p, seg, i, signal):
    last = e.searchsorted(e[i] + 60000)
    if last >= len(e) or seg[i] != seg[last] or _period(e[i]) != _period(e[last]):
        return None
    result = {}
    for delay, hold, name in [(2, 15, "net"), (5, 15, "slow"), (2, 20, "longer")]:
        entry = e.searchsorted(signal["decision"] + delay * 1000)
        close = e.searchsorted(e[entry] + (hold + 2) * 1000)
        direction = -signal["sign"]
        path = direction * (p[entry : close + 1] / p[entry] - 1) * 10000
        value, bust = settle(path)
        result[name] = value
        if name == "net":
            result.update(
                entry_at=e[entry],
                close_at=e[close],
                entry=p[entry],
                exit_mark=p[close],
                mark_bp=path[-1],
                bust=int(bust),
                trend=settle(-path)[0],
                retraced=int(
                    direction * (p[close] - p[i]) >= abs(p[i] - p[i - 1]) * 0.5 - 1e-9
                ),
            )
    return result


def build_events(e, r, p):
    if (
        len(p) < 2
        or len(e) != len(p)
        or len(r) != len(p)
        or not np.isfinite(p).all()
        or (p <= 0).any()
        or (np.diff(e) <= 0).any()
        or (np.diff(r) < 0).any()
    ):
        raise ValueError("Invalid oracle series or order")
    good = (r >= e) & (r - e <= 1000)
    adjacent = good[:-1] & good[1:] & (np.diff(e) <= 1000)
    seg = np.r_[0, np.cumsum(~adjacent)]
    moves = np.r_[0.0, np.where(adjacent, (p[1:] / p[:-1] - 1) * 10000, 0)]
    until = -1
    count = 0
    events = []
    # Include exact 3 bp changes despite floating division at the boundary.
    for i in np.flatnonzero(np.abs(moves) >= 3 - 1e-9):
        if e[i] < until:
            continue
        count += 1
        # Reserve the interval even if later marks will be unavailable.
        until = e[i] + 60000
        signal = _signal(e, r, p, seg, i, moves[i])
        if signal is not None:
            values = _outcomes(e, p, seg, i, signal)
            if values is not None:
                events.append({**signal, **values})
    return pd.DataFrame(events), {
        "ticks": len(e),
        "hours": float(np.diff(e)[adjacent].sum() / 3600000),
        "first": int(e[0]),
        "last": int(e[-1]),
        "crossings": count,
        "usable": len(events),
    }


def load_events(root, symbol, end_hour):
    def quotes():
        for x in records(root, symbol, "oracle", end_hour):
            if x["a"] != symbol:
                raise ValueError("Wrong asset")
            yield x["e"], x["r"], x["p"]

    rows = np.fromiter(quotes(), dtype=[("e", "i8"), ("r", "i8"), ("p", "f8")])
    return build_events(rows["e"].copy(), rows["r"].copy(), rows["p"].copy())
