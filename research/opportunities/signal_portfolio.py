"""Fixed paper portfolio arithmetic for the eight-signal comparison."""

from __future__ import annotations

import numpy as np
import pandas as pd


def combine(hourly, daily, liquid):
    """Bar-open labels. A daily close is first known at the 23:00 hourly close.

    liquid is indexed by actual receipt time. A late receipt cannot authorize an
    earlier decision. Never carry a previous hour's quote to a new decision.
    """
    clock = hourly.index + pd.Timedelta(hours=1)
    gate = daily[["durable", "leaders"]].copy()
    gate["leaders"] = gate.leaders.rolling(7, min_periods=1).max().eq(1)
    gate.index += pd.Timedelta(days=1)
    gate = gate.reindex(clock, method="ffill", tolerance=pd.Timedelta(hours=23)).eq(1)
    start = hourly.round_trip.eq(1) & ~hourly.round_trip.astype(bool).shift(
        fill_value=False
    )
    ready = (
        liquid.reindex(clock) if liquid is not None else pd.Series(pd.NA, index=clock)
    )
    if not all(isinstance(x, (bool, np.bool_)) for x in ready.dropna()):
        raise ValueError("liquidity decisions must be boolean")
    allowed = ready.astype("boolean").to_numpy(dtype=bool, na_value=False)
    durable = gate.durable.to_numpy()
    candidates = start.to_numpy() & durable & gate.leaders.to_numpy()
    shocks = hourly.defense_shock.eq(1).to_numpy()
    alarm = hourly.defense_trigger.eq(1).to_numpy()
    out = {}
    for name, entry in (
        ("combined", candidates & allowed),
        ("without_book", candidates),
    ):
        # Both qualifying shocks must occur during this trade.
        held = False
        observed = 0
        weight = np.zeros(len(entry), dtype=bool)
        for i in range(len(entry)):
            if held:
                observed += int(shocks[i])
                if not durable[i] or (observed >= 2 and alarm[i]):
                    held = False
            elif entry[i]:
                held = True
                observed = 0
            weight[i] = held
        out[name] = weight
    return pd.DataFrame(out, index=hourly.index), {
        "fresh_round_trip": int(start.sum()),
        "during_durable": int((start.to_numpy() & durable).sum()),
        "candidates": int(candidates.sum()),
        "missing_gate": int((candidates & ready.isna().to_numpy()).sum()),
        "book_observations": int(ready.notna().sum()),
    }


def path(opens, target, fee_bp, delay):
    """Allocate available cash, paying fees from capital even on rebalances.

    Entries wait for a complete open while the target is active. At gaps retain
    actual holdings and mark at the last observed price. Reject an unpriced end.
    """
    if (
        not opens.shape[1]
        or not opens.index.equals(target.index)
        or not target.isin([0, 1]).all()
        or not opens.index.is_unique
        or not opens.index.is_monotonic_increasing
        or len(target) < 2
        or not 0 <= fee_bp < 10000
        or delay < 1
    ):
        raise ValueError("invalid replay inputs")
    px = opens.to_numpy(float)
    if not np.isfinite(px[~np.isnan(px)]).all() or np.any(px <= 0):
        raise ValueError("invalid quote")
    valid = np.isfinite(px).all(axis=1)
    if not valid[-1]:
        raise ValueError("cannot liquidate at an unknown price")
    wanted = target.astype(bool).shift(delay, fill_value=False).to_numpy(copy=True)
    wanted[-1] = False
    active = wanted.copy()
    for i in np.flatnonzero(~valid):
        active[i] = active[i - 1] if i else False
    prev = np.r_[False, active[:-1]]
    buy, sell = active & ~prev, prev & ~active
    price = opens.ffill().to_numpy(float)
    prior = np.maximum.accumulate(np.where(valid, np.arange(len(active)), 0))
    last_fill = np.r_[0, prior[:-1]]
    # During a missing open, calculate cumulative movement since last actual
    # rebalance and divide by yesterday's mark on exactly those holdings.
    growth = np.ones(len(active))
    turnover = np.zeros(len(active))
    fee = fee_bp / 10000
    turnover[buy] = 1 / (1 + fee)
    turnover[sell] = 1
    pos = np.flatnonzero(prev)
    if len(pos):
        base = price[last_fill[pos]]
        values = price[pos] / base
        growth[pos] = values.sum(axis=1) / (price[pos - 1] / base).sum(axis=1)
        if px.shape[1] > 1:
            mask = active[pos] & valid[pos]
            weights = values[mask] / values[mask].sum(axis=1, keepdims=True)
            # Solve for equal post-fee weights from pre-fee weights.
            cost = np.zeros((len(weights), 1))
            for _ in range(12):
                traded = np.abs((1 - cost) / px.shape[1] - weights).sum(
                    axis=1, keepdims=True
                )
                cost = traded * fee
            if not np.allclose(
                cost,
                fee
                * np.abs((1 - cost) / px.shape[1] - weights).sum(axis=1, keepdims=True),
                atol=1e-12,
                rtol=0,
            ):
                raise ValueError("rebalance did not converge")
            turnover[pos[mask]] = traded[:, 0]
    steps = growth * (1 - fee * turnover)
    if not np.isfinite(steps).all() or np.any(steps <= 0):
        raise ValueError("invalid wealth")
    wealth = steps.cumprod()
    opens_at, exits_at = map(np.flatnonzero, (buy, sell))
    spells = wealth[exits_at] / wealth[opens_at - 1] - 1
    best = float(spells.max()) if len(spells) else 0.0
    row = {
        "net": wealth[-1] - 1,
        "drawdown": 1 - (wealth / np.maximum.accumulate(wealth)).min(),
        "exposure": active[:-1].mean(),
        "turnover": turnover.sum(),
        "missing_opens": int((~valid).sum()),
        "deferred_switches": int((active != wanted).sum()),
        "trades": len(spells),
        "best_spell": best if len(spells) else None,
        "without_best": wealth[-1] / (1 + best) - 1,
    }
    daily = pd.Series(np.log(steps), index=opens.index).resample("D").sum()
    return row, daily, (opens_at, exits_at, spells, active)


def intervals(difference):
    """Paired circular 28-day blocks, family of up to 50 prespecified contrasts."""
    x = np.asarray(difference)
    if len(x) < 56 or np.count_nonzero(x) < 2:
        return None
    rng = np.random.default_rng(287)
    blocks, tail = divmod(len(x), 28)
    starts = rng.integers(0, len(x), size=(20000, blocks + 1))
    prefix = np.r_[0.0, x, x[:27]].cumsum()
    sums = (prefix[starts[:, :blocks] + 28] - prefix[starts[:, :blocks]]).sum(axis=1)
    sums += prefix[starts[:, -1] + tail] - prefix[starts[:, -1]]
    scale = 365.25 * 10000 / len(x)
    return [v * scale for v in np.quantile(sums, [0.0005, 0.9995])]


def score(opens, targets, comparisons, *, delay=1):
    """Cumulative fractions and paired annualized differences in log bp."""
    if not targets.index.equals(opens.index):
        raise ValueError("different trading calendars")
    rows, days, spells = {}, {}, {}
    for name, weight in targets.items():
        row, days[name], spells[name] = path(opens, weight, 82, delay)
        for key, cost, lag in (
            ("gross", 0, delay),
            ("high_cost", 110, delay),
            ("late", 82, delay + 1),
        ):
            row[key] = path(opens, weight, cost, lag)[0]["net"]
        rows[name] = row
    contrasts = {}
    for name, controls in comparisons.items():
        contrasts[name] = {}
        for control in (*controls, "cash"):
            diff = days[name] - (0 if control == "cash" else days[control])
            missed = []
            if control != "cash":
                entry, exit_, returns, _ = spells[control]
                active = spells[name][-1]
                missed = [
                    r
                    for a, b, r in zip(entry, exit_, returns, strict=True)
                    if r > 0 and not active[a:b].any()
                ]
            contrasts[name][control] = {
                "annual_log_bp": diff.mean() * 365.25 * 10000,
                "adjusted_interval": intervals(diff),
                "largest_fully_missed_gain": max(missed, default=0.0),
            }
    return {"arms": rows, "contrasts": contrasts}
