"""Costed, offline opportunity pilots on uninterrupted histories.

The portfolio primaries compare (a) compression at breakout onset and
(b) a trailing exposure multiplier with the corresponding unmodified rule.
All deterministic policies decide at closes and execute at the next open.
Random timing controls condition on realized monthly budgets and cannot trade.
"""

from __future__ import annotations

from collections.abc import Iterator

import numpy as np
import pandas as pd

from .__main__ import histories
from .breakout_study import timing
from .paired_study import SEED, omit_best
from .replay import Costs, replay, validate
from .signals import STRATEGIES, exposure, regimes
from .validation import metrics

RANDOM_DRAWS = 199


def _compression(signal: pd.Series, states: pd.Series) -> pd.Series:
    """A rejected spell cannot enter halfway through when the label changes."""
    on = signal.gt(0)
    onset = on & ~on.shift(fill_value=False)
    take = (
        states.eq("Compression")
        .fillna(False)
        .groupby(onset.cumsum())
        .transform("first")
    )
    return (take & on).astype(float)


def _sol_controls(signal: pd.Series) -> dict[str, pd.Series]:
    on = signal.gt(0)
    age = on.groupby((~on).cumsum()).cumsum()
    cap = signal.where(age <= 12, 0.0)
    # Use completed decisions only. A zero denominator carries no evidence
    # for reducing the next position, so preserve its ordinary weight.
    history = signal.fillna(0.0).shift().rolling(60).sum()
    kept = cap.fillna(0.0).shift().rolling(60).sum()
    scale = (kept / history.where(history.gt(0))).fillna(1.0)
    return {"cap12": cap, "trailing60": signal * scale, "fixed74": signal * 0.74}


def _age_attribution(path: pd.DataFrame) -> dict:
    """Assign each net increment to its holding day, including the exit gap.

    A normal sale at the next open belongs to the final day held. A sale at
    the terminal close is already in that day's equity. Log bp sum exactly.
    """
    held = path.decision.shift(fill_value=0).gt(0)
    age = held.groupby((~held).cumsum()).cumsum()
    age = age.where(held, age.shift(fill_value=0))
    net = np.diff(np.log(path.equity), prepend=0) * 10000
    return {
        str(i): {
            "invested_days": int((held & age.eq(i)).sum()),
            "sales": int((path.giveback.notna() & age.eq(i)).sum()),
            "net_log_bp": float(net[age.eq(i)].sum()),
        }
        for i in sorted(age.unique())
        if i
    }


def _by_entry_state(path: pd.DataFrame, states: pd.Series) -> dict:
    on = path.decision.gt(0)
    entries = states[on & ~on.shift(fill_value=False)].fillna("Unavailable")
    # An order at the last close has no fill.
    entries = entries[entries.index < path.index[-1]]
    gains = np.diff(np.log(path.equity[path.giveback.notna()]), prepend=0) * 10000
    result = {}
    for state, gain in zip(entries, gains, strict=True):
        row = result.setdefault(state, {"round_trips": 0, "net_log_bp": 0.0})
        row["round_trips"] += 1
        row["net_log_bp"] += float(gain)
    return result


def _random_extensions(
    signal: pd.Series, third: pd.Series, draws: int
) -> Iterator[pd.Series]:
    """Permute additional hours within each execution month, retaining entries.

    Give each exit up to four contiguous flat hours. Uniformly sample slots
    without replacement, then pack them against the corresponding exit.
    Hold cross-month runs fixed, so no split can create a new entry.
    """
    rng = np.random.default_rng(SEED)
    flat = signal.eq(0).to_numpy()[:-1]
    active = signal.gt(0).to_numpy()[:-1]
    months = signal.index[1:].strftime("%Y-%m")
    slots: dict[str, list[int]] = {}
    for start in np.flatnonzero(flat & np.r_[False, active[:-1]]):
        length = int(np.cumprod(flat[start : start + 4]).sum())
        if months[start] == months[start + length - 1]:
            slots.setdefault(months[start], []).extend([int(start)] * length)

    template = third.to_numpy(copy=True)
    budgets = []
    for pool in slots.values():
        count = 0
        starts, limits = np.unique(pool, return_counts=True)
        for i, length in zip(starts, limits, strict=True):
            count += int(template[i : i + length].sum())
            template[i : i + length] = 0.0
        budgets.append((pool, count))
    for _ in range(draws):
        target = template.copy()
        for pool, count in budgets:
            chosen = rng.choice(pool, size=count, replace=False)
            starts, lengths = np.unique(chosen, return_counts=True)
            for i, length in zip(starts, lengths, strict=True):
                target[i : i + length] = 1.0
        yield pd.Series(target, index=signal.index)


def _extension_test(
    frame: pd.DataFrame, signal: pd.Series, third: pd.Series, candidate: pd.DataFrame
) -> dict:
    extra = third.gt(0) & signal.eq(0)
    invested = extra.shift(fill_value=False)
    hours = frame.index[invested].strftime("%Y-%m")
    end = frame.open.shift(-1, fill_value=frame.close.iloc[-1])
    annual = 365 * 24 * 10000 / len(frame)
    draws = []
    for target in _random_extensions(signal, third, RANDOM_DRAWS):
        path = replay(frame, target)
        draws.append(
            float(np.log(candidate.equity.iloc[-1] / path.equity.iloc[-1]) * annual)
        )
    return {
        "extra_hours_by_month": {
            k: int(n) for k, n in hours.value_counts().sort_index().items()
        },
        "gross_extra_log_bp": float(
            10000 * np.log(end[invested] / frame.open[invested]).sum()
        ),
        "recoveries_before_exit": int((invested & signal.gt(0)).iloc[:-1].sum()),
        "seed": SEED,
        "draws": RANDOM_DRAWS,
        "third_minus_random_annual_log_bp_p05_p50_p95": np.quantile(
            draws, [0.05, 0.5, 0.95]
        ).tolist(),
        "fraction_within_200_annual_log_bp": float(np.mean(np.abs(draws) <= 200)),
    }


def _blocks(asset: str, candidate: pd.DataFrame, original: pd.DataFrame) -> list[float]:
    daily = asset == "SOL"
    n = 60 if daily else 168
    origin = original.index[0] if daily else pd.Timestamp("1970-01-05", tz="UTC")
    delta = np.diff(np.log(candidate.equity / original.equity), prepend=0)
    bins = (original.index - origin) // pd.Timedelta("60D" if daily else "7D")
    groups = pd.Series(delta, index=original.index).groupby(bins)
    return (
        groups.mean()[groups.size().eq(n)] * 10000 * 365 * (1 if daily else 24)
    ).tolist()


def _summary(path: pd.DataFrame, base_drawdown: float) -> dict:
    m = metrics(path)
    return {
        "net_pct": float(m["net_pct"]),
        "max_drawdown_pct": float(m["max_drawdown_pct"]),
        "extra_drawdown_pp": float(m["max_drawdown_pct"] - base_drawdown),
        "mean_weight": float(m["mean_weight"]),
        "round_trips": int(m["episodes"]),
        "terminal_liquidation": bool(path.decision.iloc[-2] > 0),
        "omit_two_pct": omit_best(path),
    }


def study(asset: str, frame: pd.DataFrame, samples: dict | None = None) -> dict:
    """Score one uninterrupted UTC cohort. Supply synchronized BTC for ZEC."""
    validate(frame)
    step = {"ZEC": pd.Timedelta("1h"), "SOL": pd.Timedelta("1D")}
    if (
        asset not in step
        or frame.index[1] - frame.index[0] != step[asset]
        or not frame.index.equals(frame.index.floor(step[asset]))
    ):
        raise ValueError("expected hourly ZEC or daily SOL on UTC boundaries")
    zec = asset == "ZEC"
    if zec and (
        "btc_close" not in frame
        or not (np.isfinite(frame.btc_close) & frame.btc_close.gt(0)).all()
    ):
        raise ValueError("missing synchronized BTC price")
    signal = exposure(frame)[STRATEGIES[1 if zec else 14]]
    states = regimes(frame)
    primary = "compression" if zec else "trailing60"
    targets = {
        "original": signal,
        "cash": pd.Series(0.0, index=frame.index),
        "passive": pd.Series(1.0, index=frame.index),
    }
    if zec:
        # Fixed two-hour append and two extra flat closes coincide on a
        # binary signal if overlapping spells merge. Never hold over NaNs.
        fixed = signal.groupby(signal.isna().cumsum()).transform(
            lambda s: s.rolling(3, min_periods=1).max()
        )
        targets.update(
            compression=_compression(signal, states),
            third_flat=timing(frame, signal, 0, 2),
            fixed_two=fixed,
        )
    else:
        targets.update(_sol_controls(signal))
    report = {
        "asset": asset,
        "first_open": frame.index[0].isoformat(),
        "last_open": frame.index[-1].isoformat(),
        "bars": len(frame),
        "eligible_signals": int(signal.iloc[:-1].notna().sum()),
        "primary": primary,
        "costs_bp_per_side": {},
    }
    for multiple in (1, 2, 3):
        costs = Costs(25 * multiple, 2 * multiple)
        paths = {k: replay(frame, v, costs=costs) for k, v in targets.items()}
        original = paths["original"]
        base_drawdown = metrics(original)["max_drawdown_pct"]
        report["costs_bp_per_side"][str(27 * multiple)] = {
            k: _summary(v, base_drawdown) for k, v in paths.items()
        }
        if multiple == 1:
            report["original_by_entry_regime"] = _by_entry_state(original, states)
            if samples is not None:
                samples["regime" if zec else "exposure"] = _blocks(
                    asset, paths[primary], original
                )
            if zec:
                report["extension"] = _extension_test(
                    frame, signal, targets["third_flat"], paths["third_flat"]
                )
            else:
                report["holding_age"] = {
                    k: _age_attribution(paths[k])
                    for k in ("original", "cap12", "trailing60")
                }
    return report


def run(samples: dict | None = None) -> dict:
    """Return separate pilots. Use the longest segment per asset for planning."""
    result = {"ZEC": [], "SOL": []}
    longest = {"ZEC": 0, "SOL": 0}
    for venue, asset, frame in histories():
        if (venue, asset) == ("perp_proxy", "SOL") or (
            (venue, asset) == ("coinbase", "ZEC")
            and frame.index[1] - frame.index[0] == pd.Timedelta("1h")
        ):
            result[asset].append(
                study(asset, frame, samples if len(frame) > longest[asset] else None)
            )
            longest[asset] = max(longest[asset], len(frame))
    if not all(result.values()):
        raise ValueError("both histories required")
    return {
        "status": "pilot only, ZEC Coinbase spot and SOL perpetual price proxy without funding",
        **result,
    }
