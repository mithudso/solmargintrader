"""Daily BTC crossover and leadership tests. Each target is known after close."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .btc_rules import _daily, _latched

PEERS = ("ETH", "SOL", "ZEC", "ADA", "BCH", "DOT", "LINK", "LTC", "XRP")


def _stress_gap(btc, mean):
    """Smallest relative price gap over seven hypothetical flat closes."""
    projected = mean
    gaps = []
    for offset in range(7):
        projected = projected + (btc - btc.shift(199 - offset)) / 200
        gaps.append((btc - projected) / btc)
    return pd.concat(gaps, axis=1).min(axis=1, skipna=False)


def _buffer(gaps, accepted):
    """Match the count of accepted upcrosses, never their subsequent returns."""
    if gaps.empty:
        return None
    # Strict comparison. Tied observations must receive the same decision.
    return min(
        [0.0, *gaps.unique().tolist()],
        key=lambda x: (abs(int(gaps.gt(x).sum()) - accepted), x),
    )


def _gap_overlap(gaps, durable):
    """Post hoc overlap only. No trade or performance is based on this ranking."""
    # Resolve cutoff ties chronologically to keep the two sets the same size.
    k = int(durable.sum())
    top = gaps.nlargest(k, keep="first").index
    overlap = int(durable.loc[top].sum())
    return {
        "accepted": k,
        "also_in_largest_gaps": overlap,
        "only_in_durable": k - overlap,
        "share": overlap / k if k else None,
    }


def _crossovers(btc, peers, active):
    mean = btc.rolling(200).mean()
    above = btc.gt(mean)
    cross = above & btc.le(mean).shift(fill_value=False)
    gap = (btc - mean) / mean
    stress = _stress_gap(btc, mean)
    # A numerical tie can arise from successively dropping seven prices.
    durable = stress.gt(1e-12)
    training = cross & (btc.index.year == 2021)
    accepted = int(durable[training].sum())
    cutoff = _buffer(gap[training], accepted)
    clear = gap.gt(cutoff) if cutoff is not None else pd.Series(False, index=gap.index)
    live = above & active & peers.notna().all(axis=1)
    entries = cross & live
    # Reject the full spell on a veto, even if the gap improves tomorrow.
    weights = {
        "btc": _latched(live, entries),
        "durable": _latched(live, entries & durable),
        "buffer": _latched(live, entries & clear),
    }
    diagnostics = {
        "calibration_2021_crossings": int(training.sum()),
        "calibration_durable": accepted,
        "calibration_buffer": int(clear[training].sum()),
        "buffer_cutoff": cutoff,
        "crossings": int(entries.sum()),
        "durable_entries": int((entries & durable).sum()),
        "buffer_entries": int((entries & clear).sum()),
        "post_hoc_gap_overlap": _gap_overlap(gap[entries], durable[entries]),
        "rejected_spells": [],
    }
    # Outcome diagnostics only. Never feed a future close into a target.
    for i in np.flatnonzero(entries & ~durable):
        exits = np.flatnonzero(~weights["btc"].iloc[i:])
        j = int(i) + int(exits[0]) if len(exits) else None
        complete = j is not None and btc.iloc[j] <= mean.iloc[j]
        row = {
            "date": str(btc.index[i].date()),
            "min_gap": float(stress.iloc[i]),
            "days_to_exit": j - int(i) if complete else None,
            "basket_close_gross": None,
        }
        if complete and peers.iloc[j].notna().all():
            row["basket_close_gross"] = float(
                (peers.iloc[j] / peers.iloc[i]).mean() - 1
            )
        diagnostics["rejected_spells"].append(row)
    return weights, diagnostics


def _match(btc, peers, events, leaders):
    """Descriptive nearest matches, no replacement. Never determines orders."""
    mean = btc.rolling(200).mean()
    trend = btc.gt(mean)
    vol = np.log(btc).diff().rolling(20).std()
    eligible = events & mean.notna() & vol.notna()
    controls = list(np.flatnonzero(eligible & ~leaders))
    # Close-to-close equal initial weights. Costs/fills belong to the replay.
    gross = (peers.shift(-7) / peers - 1).mean(axis=1, skipna=False)
    pairs = []
    for i in np.flatnonzero(eligible & leaders):
        candidates = [
            j
            for j in controls
            if trend.iloc[i] == trend.iloc[j]
            and abs(vol.iloc[i] - vol.iloc[j]) <= 0.005
        ]
        if not candidates:
            continue
        j = min(candidates, key=lambda k: (abs(vol.iloc[i] - vol.iloc[k]), k))
        controls.remove(j)
        gap = gross.iloc[i] - gross.iloc[j]
        pairs.append(
            {
                "persist": str(btc.index[i].date()),
                "rotate": str(btc.index[j].date()),
                "btc_above_mean": bool(trend.iloc[i]),
                "vol_difference": float(vol.iloc[i] - vol.iloc[j]),
                "basket_close_gross_difference": float(gap) if pd.notna(gap) else None,
            }
        )
    return pairs


def _breadth(btc, peers, active):
    mean = peers.rolling(20).mean()
    high = peers.gt(mean)
    six = high.sum(axis=1).eq(6) & mean.notna().all(axis=1)
    candidate = six & six.shift(3, fill_value=False) & active & btc.notna()
    retained = (high & high.shift(3, fill_value=False)).sum(axis=1)
    leaders = candidate & retained.ge(5)
    # Throttle the whole opportunity set, before splitting by retention.
    events = pd.Series(False, index=btc.index)
    next_free = 0
    for i in np.flatnonzero(candidate):
        if i >= next_free:
            events.iloc[i] = True
            next_free = i + 7
    valid = peers.notna().all(axis=1) & btc.notna()

    def held(entry):
        # If data vanish, stop the signal. Do not revive it mid-window.
        within_week = entry.rolling(7, min_periods=1).max().eq(1)
        return _latched(within_week & valid, entry)

    weights = {
        "six": held(events),
        "persist": held(events & leaders),
        "rotate": held(events & ~leaders),
        "leaders": leaders,
    }
    pairs = _match(btc, peers, events, leaders)
    differences = [
        p["basket_close_gross_difference"]
        for p in pairs
        if p["basket_close_gross_difference"] is not None
    ]
    return weights, {
        "before_cooldown": int(candidate.sum()),
        "events": int(events.sum()),
        "persistence": int((events & leaders).sum()),
        "rotation": int((events & ~leaders).sum()),
        "pairs": pairs,
        "complete_pairs": len(differences),
        "mean_gross_difference": float(np.mean(differences)) if differences else None,
    }


def build(closes: pd.DataFrame, *, first="2022-01-01"):
    """Return unshifted 0/1 targets and descriptive diagnostics for one sample.

    Rows are consecutive UTC dates, labelled by bar open. Use only completed
    closes at the decision. Slice the input at the sample end before calling.
    The first year (2021) calibrates the entry buffer, without using returns.
    """
    _daily(closes.index)
    start = pd.to_datetime(first, utc=True)
    if pd.isna(start) or start.year < 2022 or start != start.normalize():
        raise ValueError("start must be a UTC day after the 2021 calibration")
    if not closes.columns.is_unique or set(closes) != {"BTC", *PEERS}:
        raise ValueError("expected BTC and the nine fixed peers")
    data = closes.astype(float)
    if ((data.le(0) | ~np.isfinite(data)) & data.notna()).any().any():
        raise ValueError("closes must be positive and finite when present")
    peers = data.loc[:, list(PEERS)]
    active = closes.index >= start
    gates, stats = _crossovers(data.BTC, peers, active)
    breadth, matched = _breadth(data.BTC, peers, active)
    targets = pd.DataFrame({**gates, **breadth}, index=closes.index, dtype=float)
    return targets, {"crossover": stats, "breadth": matched}
