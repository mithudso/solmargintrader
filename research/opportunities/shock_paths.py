"""Hourly SOL paper decisions conditional on BTC shocks. No network or order I/O."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
import pandas as pd

# Tolerate binary representation noise at the decision thresholds.
EPS = 1e-12
COST = 82 / 10_000
ARMS = (
    "round_trip",
    "round_all",
    "round_strength",
    "second",
    "second_simple",
    "trend",
    "defense",
    "stop",
    "defense_trigger",
    "defense_shock",
)


@dataclass(frozen=True)
class Event:
    bar: int
    selected: bool
    features: tuple[float, ...]


def _matches(events, prices, horizon, calipers):
    """Ex post comparison only. Pair on covariates before accessing outcomes."""
    treated = [e for e in events if e.selected]
    controls = [e for e in events if not e.selected]
    distance = np.asarray([e.features for e in controls]).reshape(-1, len(calipers))
    available = np.ones(len(controls), dtype=bool)
    deltas, pairs = [], []
    missing = 0
    for event in treated:
        gaps = np.abs(distance - event.features)
        scaled = gaps / calipers
        eligible = np.flatnonzero(available & (scaled <= 1 + EPS).all(axis=1))
        if not len(eligible):
            continue
        best = eligible[np.argmin((scaled[eligible] ** 2).sum(axis=1))]
        available[best] = False
        deltas.append(gaps[best])
        # Endpoint missingness never changes the selected neighbour.
        a, b = event.bar, controls[best].bar
        if max(a, b) + horizon >= len(prices):
            missing += 1
            continue
        opens = prices[[a, b]]
        exits = prices[[a + horizon, b + horizon]]
        if not (np.isfinite(opens).all() and np.isfinite(exits).all()):
            missing += 1
            continue
        pairs.append(exits / opens * (1 - COST) / (1 + COST) - 1)
    means = np.mean(pairs, axis=0) if pairs else None
    return {
        "selected": len(treated),
        "controls": len(controls),
        "pairs": len(pairs),
        "endpoint_missing_pairs": missing,
        "unmatched_selected": len(treated) - len(deltas),
        "missing_covariates": sum(not np.isfinite(e.features).all() for e in events),
        "calipers": calipers,
        "mean_absolute_gap": np.mean(deltas, axis=0).tolist() if deltas else None,
        "hours": horizon,
        "mean_selected_long": float(means[0]) if pairs else None,
        "mean_control_long": float(means[1]) if pairs else None,
        "mean_difference": float(means[0] - means[1]) if pairs else None,
    }


def _round_trips(btc, sol, rb, rs, vol, start, targets):
    """One shared clock for accepted, rejected and unconditional round trips."""
    events = []
    next_start = start
    audit = {
        "starts": 0,
        "expired": 0,
        "incomplete": 0,
        "interrupted": 0,
        "returned": 0,
        "missing_sol": 0,
        "truncated_holds": 0,
    }
    for i in np.flatnonzero(rb <= -0.01 + EPS):
        if i < next_start:
            continue
        audit["starts"] += 1
        for j in range(i + 1, i + 7):
            if j >= len(btc):
                audit["incomplete"] += 1
                next_start = len(btc)
                break
            if not np.isfinite(btc[j]):
                # Cannot establish the *first* recovery after a missing BTC bar.
                audit["interrupted"] += 1
                next_start = i + 7
                break
            if abs(btc[j] / btc[i - 1] - 1) > 0.0015 + EPS:
                continue
            next_start = j + 24
            audit["returned"] += 1
            audit["truncated_holds"] += int(next_start >= len(btc))
            if not np.isfinite(rs[i]) or not np.isfinite(sol[j]):
                audit["missing_sol"] += 1
                break
            gain = sol[j] / sol[i - 1] - 1
            targets["round_all"][j:next_start] = 1
            if gain >= 0.005 - EPS:
                targets["round_strength"][j:next_start] = 1
                take = bool(rs[i] > rb[i] / 2 + EPS)
                events.append(Event(int(j), take, (rb[i], gain, j - i, vol[i])))
                if take:
                    targets["round_trip"][j:next_start] = 1
            break
        else:
            audit["expired"] += 1
            next_start = i + 7
    return events, audit


def _second_shocks(rb, rs, vol, start, targets):
    """Greedily consume both shocks even if their sizes differ too much."""
    events = []
    first = None
    next_start = start
    audit = {
        "starts": 0,
        "expired": 0,
        "incomplete": 0,
        "interrupted": 0,
        "unequal": 0,
        "comparable": 0,
        "missing_sol": 0,
        "truncated_holds": 0,
    }
    for j in range(start, len(rb)):
        if j < next_start:
            continue
        if first is not None and j - first > 24:
            audit["expired"] += 1
            first = None
        if not np.isfinite(rb[j]):
            if first is not None:
                audit["interrupted"] += 1
                first = None
            continue
        if rb[j] > -0.01 + EPS:
            continue
        if first is None:
            first = j
            audit["starts"] += 1
            continue
        i, first = first, None
        if abs(rb[j] - rb[i]) > 0.0025 + EPS:
            audit["unequal"] += 1
            continue
        next_start = j + 12
        audit["comparable"] += 1
        audit["truncated_holds"] += int(next_start >= len(rb))
        if not np.isfinite(rs[i]) or not np.isfinite(rs[j]):
            audit["missing_sol"] += 1
            continue
        take = bool(rs[i] < 0 and rs[j] >= rs[i] / 2 - EPS)
        events.append(Event(j, take, (rb[j], rs[j], vol[i])))
        if take:
            targets["second"][j:next_start] = 1
        if rs[j] > rb[j] / 2 + EPS:
            targets["second_simple"][j:next_start] = 1
    if first is not None:
        audit["expired" if len(rb) - first > 24 else "incomplete"] += 1
    return events, audit


def _protection(rb, rs):
    """Use the prior 20 qualifying observations, never the current return."""
    history = deque(maxlen=20)
    weak = np.zeros(len(rb), dtype=bool)
    previous = np.full(len(rb), -1, dtype=int)
    last = -1
    for j in range(len(rb)):
        if not np.isfinite(rb[j]) or (rb[j] <= -0.005 + EPS and not np.isfinite(rs[j])):
            history.clear()
            last = -1
        elif rb[j] <= -0.005 + EPS:
            if len(history) == 20:
                weak[j] = rs[j] <= np.median(history) - 0.01 + EPS
                previous[j] = last
                last = j
            history.append(rs[j])
    return weak, previous


def _trend_exits(rb, rs, sol, start, targets):
    """One early exit per long spell. A new long spell requires a reset."""
    s = pd.Series(sol)
    trend = (s.rolling(20).mean() > s.rolling(100).mean()).to_numpy(copy=True)
    trend[:start] = False
    targets["trend"] = trend.astype(float)
    weak, previous = _protection(rb, rs)
    trigger = (previous >= 0) & weak & weak[previous]
    trigger[:start] = False
    targets["defense_trigger"] = trigger.astype(float)
    targets["defense_shock"] = (rb <= -0.005 + EPS).astype(float)
    edges = np.flatnonzero(np.diff(np.r_[False, trend, False])).reshape(-1, 2)
    first_pairs, early = [], []
    for i, end in edges:
        # An entry made after close i cannot lose protection on that same bar.
        pair = np.flatnonzero(previous[i:end] > i) + i
        if len(pair):
            # First evaluable pair per spell avoids choosing controls by future exits.
            j = pair[0]
            first_pairs.append(
                Event(int(j), bool(trigger[j]), (rb[previous[j]], rb[j]))
            )
        alarms = pair[trigger[pair]]
        if len(alarms):
            early.append((int(alarms[0]), int(end)))
        targets["defense"][i : alarms[0] if len(alarms) else end] = 1
        path = sol[i:end]
        stop = np.flatnonzero(path <= 0.95 * np.maximum.accumulate(path))
        targets["stop"][i : i + stop[0] if len(stop) else end] = 1
    return first_pairs, early


def _rebounds(early, prices):
    rebounds, declines = [], []
    for exit_bar, normal_bar in early:
        if normal_bar >= len(prices):
            continue
        a, b = prices[[exit_bar, normal_bar]]
        if np.isfinite(a) and np.isfinite(b):
            # Both arms sell once. The common proportional selling cost cancels.
            (rebounds if b > a else declines).append(b / a - 1)
    return {
        "early_exits": len(early),
        "incomplete": len(early) - len(rebounds) - len(declines),
        "rebounds_missed": len(rebounds),
        "mean_rebound": float(np.mean(rebounds)) if rebounds else None,
        "mean_nonpositive_move": float(np.mean(declines)) if declines else None,
    }


def build(hourly: pd.DataFrame, *, first=None):
    """Return close decisions, unshifted, and retrospective diagnostics only.

    Input timestamps mark bar opens. Missing observations must be represented
    explicitly. Warm-up can inform features, never an entry or a paired shock.
    """
    idx = hourly.index
    if (
        not isinstance(idx, pd.DatetimeIndex)
        or str(idx.tz) != "UTC"
        or idx.empty
        or idx.hasnans
        or idx[0] != idx[0].floor("h")
        or not idx.equals(pd.date_range(idx[0], periods=len(idx), freq="h"))
        or not hourly.columns.is_unique
        or not {"btc", "sol"} <= set(hourly)
    ):
        raise ValueError("expected continuous hourly UTC bars with btc and sol closes")
    t = idx[0] if first is None else pd.to_datetime(first, utc=True)
    if t not in idx:
        raise ValueError("first must be a bar boundary in the supplied frame")
    start = int(idx.get_loc(t))
    cols = ["btc", "sol"] + (["sol_open"] if "sol_open" in hourly else [])
    prices = hourly[cols].to_numpy(dtype=float, na_value=np.nan)
    if np.isinf(prices).any() or (prices <= 0).any():
        raise ValueError("expected positive observed prices")
    btc, sol = prices[:, 0], prices[:, 1]
    ret = pd.DataFrame(prices[:, :2]).pct_change(fill_method=None)
    rb, rs = ret.to_numpy().T
    vol = ret[1].rolling(24).std().shift().to_numpy()
    targets = {key: np.zeros(len(idx)) for key in ARMS}
    trips, round_audit = _round_trips(btc, sol, rb, rs, vol, start, targets)
    seconds, second_audit = _second_shocks(rb, rs, vol, start, targets)
    protections, early = _trend_exits(rb, rs, sol, start, targets)

    # Diagnostics cannot flow back into decisions. Do not substitute another
    # price for a missing open or a truncated holding period.
    mark = np.r_[prices[1:, 2], np.nan] if "sol_open" in hourly else sol
    diagnostics = {
        "price_proxy": "next_open" if "sol_open" in hourly else "close",
        "matched_long_cost_bps_per_side": 82,
        "round_trip": round_audit,
        "second": second_audit,
        "defense": _rebounds(early, mark),
        "round_match": _matches(trips, mark, 24, [0.0025, 0.005, 1, 0.005]),
        "second_match": _matches(seconds, mark, 12, [0.0025, 0.005, 0.005]),
        "defense_first_pair_match": _matches(protections, mark, 12, [0.0025, 0.0025]),
    }
    return pd.DataFrame(targets, index=idx), diagnostics


def calibrated_stop(hourly: pd.DataFrame, first):
    """Supplementary control added after observing the exposure mismatch.

    Freeze the stop by invested hours in 2021 Q4 only. Never optimize profit
    or refit to the later panel. Preserve the original 5% arm in build().
    """
    start = pd.to_datetime(first, utc=True)
    cutoff = pd.Timestamp("2022-01-01", tz="UTC")
    idx = hourly.index
    if (
        not isinstance(idx, pd.DatetimeIndex)
        or str(idx.tz) != "UTC"
        or idx.empty
        or not idx.equals(pd.date_range(idx[0], periods=len(idx), freq="h"))
        or start not in idx
        or start < cutoff
        or pd.Timestamp("2021-10-01", tz="UTC") not in idx
    ):
        raise ValueError("need full 2021 Q4 hourly UTC history before scoring")
    training = hourly.loc["2021-10-01":"2021-12-31"]
    arms, _ = build(training)
    observed = (
        training.sol_open.notna().to_numpy()
        if "sol_open" in training
        else np.ones(len(training), dtype=bool)
    )

    def hours(weight):
        # As in the portfolio replay, fill at the next observed open, carry
        # holdings over missing opens, and end flat at the final open.
        active = np.r_[False, weight[:-1]]
        for i in np.flatnonzero(~observed):
            active[i] = active[i - 1] if i else False
        return int(active[:-1].sum())

    def trailing(sol, trend, bp):
        # Restart the high and stop latch only on a new trend spell.
        groups = (~trend).cumsum()
        high = sol.where(trend).groupby(groups).cummax()
        breach = sol <= high * (1 - bp / 10_000)
        return trend & ~breach.groupby(groups).cummax()

    goal = hours(arms.defense.to_numpy(bool))
    if not goal:
        raise ValueError("no invested defense hours in stop calibration")
    counts = {
        bp: hours(trailing(training.sol, arms.trend.eq(1), bp).to_numpy(bool))
        for bp in range(50, 2501, 50)
    }
    stop = min(counts, key=lambda bp: (abs(counts[bp] - goal), abs(bp - 500), bp))
    sol = hourly.sol.astype(float)
    if np.isinf(sol).any() or (sol <= 0).any():
        raise ValueError("expected positive observed prices")
    trend = (sol.rolling(20).mean() > sol.rolling(100).mean()) & (idx >= start)
    target = trailing(sol, trend, stop).astype(float).rename("calibrated_stop")
    return target, {
        "training": "2021 Q4 UTC",
        "post_hoc_exposure_control": True,
        "stop_bp": stop,
        "defense_hours": goal,
        "calibrated_hours": counts[stop],
        "original_stop_hours": counts[500],
        "possible_hours": len(training) - 1,
    }
