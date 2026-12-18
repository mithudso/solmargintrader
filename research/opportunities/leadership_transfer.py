"""Exploratory support checks for leadership and combined paper signals."""

from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd

from . import btc_filter, daily_signals, kraken_data, shock_paths, signal_suite
from .signal_portfolio import combine


def _features(closes, first):
    """Fixed cohort and horizon. Retain date labels even on ineligible days."""
    peers = closes.loc[:, list(daily_signals.PEERS)]
    means = peers.rolling(20).mean()
    high = peers.gt(means)
    prior = high.shift(3, fill_value=False)
    complete = means.notna().all(axis=1)
    btc = closes.BTC
    reference = btc.rolling(200).mean()
    stats = pd.DataFrame(
        {
            "before": prior.sum(axis=1),
            "now": high.sum(axis=1),
            "retained": (prior & high).sum(axis=1),
            "above": btc.gt(reference),
            "sd": np.log(btc).diff().rolling(20).std(),
        }
    )
    # If only b of nine identities are drawn uniformly, a prior leaders
    # overlap by ab/9 in expectation. Shared windows invalidate an iid test.
    stats["excess"] = stats.retained - stats.before * stats.now / 9
    stats["eligible"] = (
        complete
        & complete.shift(3, fill_value=False)
        & reference.notna()
        & stats.sd.notna()
        & stats.before.between(1, 8)
        & stats.now.between(1, 8)
    )
    return stats.loc[first:]


def _pairs(features):
    """Match on covariates alone. The earlier date may be in either group."""
    pool = defaultdict(list)
    busy = np.zeros(len(features), dtype=bool)
    pairs = []
    for i, row in enumerate(features.itertuples()):
        if not row.eligible or busy[i]:
            continue
        higher = row.excess > 0
        key = row.before, row.now, row.above
        distances = [
            (abs(row.sd - sd), j)
            for j, sd in pool[key, not higher]
            if not busy[j] and i - j >= 7 and abs(row.sd - sd) <= 0.005
        ]
        if not distances:
            pool[key, higher].append((i, row.sd))
            continue
        _, j = min(distances)
        # Seven-day returns may share an endpoint but no return interval.
        for k in (i, j):
            busy[max(0, k - 6) : k + 7] = True
        pairs.append((i, j) if higher else (j, i))
    return pairs


def _basket(opens, i):
    """Seven days from next open, equal initial weights and no rebalancing."""
    if i + 8 >= len(opens):
        return None
    quotes = opens.iloc[[i + 1, i + 8]].to_numpy(dtype=float)
    if not np.isfinite(quotes).all() or (quotes <= 0).any():
        return None
    cost = shock_paths.COST
    return float((quotes[1] / quotes[0]).mean() * (1 - cost) / (1 + cost) - 1)


def _comparison(features, opens):
    if not features.index.equals(opens.index) or list(opens) != list(
        daily_signals.PEERS
    ):
        raise ValueError("align the nine peer opens before matching")
    eligible = features[features.eligible]
    strata = eligible.groupby(["before", "now"])["excess"]
    pairs = []
    diffs = []
    for i, j in _pairs(features):
        high, low = features.iloc[i], features.iloc[j]
        a, b = _basket(opens, i), _basket(opens, j)
        if a is not None and b is not None:
            diffs.append(a - b)
        pairs.append(
            {
                "higher_date": str(high.name.date()),
                "control_date": str(low.name.date()),
                "counts": [int(high.before), int(high.now)],
                "retained": [int(high.retained), int(low.retained)],
                "btc_above": bool(high.above),
                "sd_gap": float(abs(high.sd - low.sd)),
                "net_higher": a,
                "net_control": b,
            }
        )
    six = eligible.loc[eligible.before.eq(6) & eligible.now.eq(6)]
    return {
        "nondegenerate_dates": len(eligible),
        "positive_excess": int(eligible.excess.gt(0).sum()),
        "raw_six_retained": {
            str(k): int(n) for k, n in six.retained.value_counts().sort_index().items()
        },
        "observed_strata": strata.ngroups,
        "varying_strata": int(strata.nunique().gt(1).sum()),
        "both_sides_strata": int((strata.max().gt(0) & strata.min().le(0)).sum()),
        "pairs": pairs,
        "complete_pairs": len(diffs),
        "positive_differences": sum(d > 0 for d in diffs),
        "mean_difference": float(np.mean(diffs)) if diffs else None,
        "median_difference": float(np.median(diffs)) if diffs else None,
        "mean_without_best": float((sum(diffs) - max(diffs)) / (len(diffs) - 1))
        if len(diffs) > 1
        else None,
    }


def _clocks(hourly, daily):
    """Count the same decision in multiple coins only once in pooled support."""
    both, coverage = combine(hourly, daily, None)
    clock = hourly.index + pd.Timedelta(hours=1)
    # After a 23:00 UTC bar closes, that day's close is first known.
    lag = clock.normalize() - pd.Timedelta(days=1)
    durable = daily.durable.reindex(lag).eq(1).to_numpy()
    leaders = (
        daily.leaders.rolling(7, min_periods=1).max().reindex(lag).eq(1).to_numpy()
    )
    trip = hourly.round_trip.eq(1)
    new = (trip & ~trip.shift(fill_value=False)).to_numpy()
    held = both.without_book
    stages = {
        "fresh_round_trip": clock[new],
        "during_durable": clock[new & durable],
        "candidates": clock[new & durable & leaders],
        "without_book_entries": clock[held & ~held.shift(fill_value=False)],
    }
    for k in ("fresh_round_trip", "during_durable", "candidates"):
        if len(stages[k]) != coverage[k]:
            raise ValueError("combined filter counts disagree")
    return stages


def _support(clocks):
    unique = sorted(set(clocks))
    clusters = 0
    free = None
    for t in unique:
        if free is None or t >= free:
            clusters += 1
            free = t + pd.Timedelta(hours=24)
    return {
        "asset_events": len(clocks),
        "unique_times": len(unique),
        "utc_days": len({t.date() for t in unique}),
        "spaced_24h": clusters,
    }


def _transfer(history, daily, first, last):
    pooled = defaultdict(list)
    assets = {}
    for asset, bars in history.items():
        frame = bars.loc[:last]
        signals, _ = shock_paths.build(frame, first=first)
        stages = _clocks(signals.loc[first:], daily)
        for k, times in stages.items():
            pooled[k].extend(times)
        assets[asset] = {
            **{k: len(times) for k, times in stages.items()},
            "missing_asset_hours": int(frame.sol.loc[first:].isna().sum()),
        }
    return {
        "assets": assets,
        "pooled": {k: _support(v) for k, v in pooled.items()},
        "candidate_times_utc": [
            t.isoformat() for t in sorted(set(pooled["candidates"]))
        ],
        "book_observations": 0,
        "full_book_entries": None,
    }


def run():
    """Recheck both original periods with no new venue or market requests."""
    closes, opens, hourly = signal_suite.histories()
    history = {"SOL": hourly}
    for asset in daily_signals.PEERS:
        if asset == "SOL":
            continue
        manifest = kraken_data.SOURCES if asset == "ZEC" else btc_filter.SOURCES
        bars = kraken_data.load(asset, 60, manifest=manifest).reindex(hourly.index)
        history[asset] = pd.DataFrame(
            {"btc": hourly.btc, "sol": bars.close, "sol_open": bars.open}
        )
    result = {}
    for first, last in signal_suite.DATES:
        prices = closes.loc[:last]
        daily, stats = daily_signals.build(prices, first=first)
        result[first] = {
            "last": last,
            "fixed_six": stats["breadth"],
            "exploratory": _comparison(
                _features(prices, first),
                opens.loc[first:last, list(daily_signals.PEERS)],
            ),
            "combination": _transfer(history, daily.loc[first:], first, last),
        }
    return result
