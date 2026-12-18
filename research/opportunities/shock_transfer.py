"""Cross-market check of the frozen hourly SOL rules. Offline paper replay only."""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from . import btc_filter, kraken_data, shock_paths, signal_portfolio
from .kraken_replay import rounded

ASSETS = ("ETH", "ZEC", "ADA", "BCH", "DOT", "LINK", "LTC", "XRP")
WINDOWS = (("2022-01-01", "2025-12-31"), ("2026-01-01", "2026-09-30"))
CONTROLS = {
    "round_trip": ("round_strength", "round_all"),
    "second": ("second_simple",),
    "defense": ("trend", "stop", "calibrated_stop"),
}
STRESS = {"gross": (0, 1), "high_cost": (110, 1), "late": (82, 2)}


def _sleeve(frame, first):
    """The original 'sol' and 'sol_open' input names now refer to one peer."""
    targets, events = shock_paths.build(frame, first=first)
    targets = targets.drop(columns=["defense_trigger", "defense_shock"])
    try:
        stop, calibration = shock_paths.calibrated_stop(frame, first)
    except ValueError as exc:
        if str(exc) != "no invested defense hours in stop calibration":
            raise
        events["stop_calibration"] = {"unavailable": str(exc)}
    else:
        targets["calibrated_stop"] = stop
        events["stop_calibration"] = calibration
    opens = frame.loc[first:, ["sol_open"]]
    arms, daily, buys = {}, {}, {}
    for name, target in targets.loc[first:].items():
        row, daily[name], spells = signal_portfolio.path(opens, target, 82, 1)
        buys[name] = set(opens.index[spells[0]])
        for label, (fee, delay) in STRESS.items():
            row[label] = signal_portfolio.path(opens, target, fee, delay)[0]["net"]
        arms[name] = row
    return {"arms": arms, "events": events}, daily, buys


def _combine(logs):
    """Combine sleeve wealth, never average log returns or rebalance winners."""
    index = next(iter(logs.values())).index
    if not all(series.index.equals(index) for series in logs.values()):
        raise ValueError("different daily calendars")
    days = pd.DataFrame(logs)
    if not np.isfinite(days.to_numpy()).all():
        raise ValueError("missing daily sleeve returns")
    wealth = np.r_[1.0, np.exp(days.cumsum()).mean(axis=1).to_numpy()]
    return np.diff(np.log(wealth)), float(
        1 - (wealth / np.maximum.accumulate(wealth)).min()
    )


def _aggregate(replays):
    # Keep all eight allocations. If a comparator lacks calibration in even one
    # sleeve, omit that pooled comparison rather than changing the asset mix.
    if set(replays) != set(ASSETS):
        raise ValueError("missing or unexpected asset")
    rows = {a: results["arms"] for a, (results, _, _) in replays.items()}
    pooled, daily = {}, {}
    for name in rows[ASSETS[0]]:
        if not all(name in r for r in rows.values()):
            continue
        daily[name], drawdown = _combine(
            {a: d[name] for a, (_, d, _) in replays.items()}
        )
        returns = {a: r[name]["net"] for a, r in rows.items()}
        best = max(returns, key=returns.get)
        filled = set().union(*(buys[name] for _, _, buys in replays.values()))
        pooled[name] = {
            key: float(np.mean([r[name][key] for r in rows.values()]))
            for key in ("net", *STRESS)
        }
        pooled[name].update(
            daily_drawdown=drawdown,
            best_market=best,
            without_best_market=float(
                np.mean([r for a, r in returns.items() if a != best])
            ),
            positive_markets=sum(bool(r > 0) for r in returns.values()),
            mean_sleeve_exposure=float(
                np.mean([r[name]["exposure"] for r in rows.values()])
            ),
            sleeve_entries=sum(r[name]["trades"] for r in rows.values()),
            distinct_entry_hours=len(filled),
        )
    # Retain the original calendar-block procedure for 18 new pooled contrasts.
    # The same BTC episode can trigger all assets. Do not stack their samples.
    contrasts = {}
    for name, controls in CONTROLS.items():
        contrasts[name] = {}
        for control in (*controls, "cash"):
            if control != "cash" and control not in daily:
                contrasts[name][control] = None
                continue
            diff = daily[name] - (0 if control == "cash" else daily[control])
            contrasts[name][control] = {
                "annual_log_bp": float(diff.mean() * 365.25 * 10000),
                "adjusted_interval": signal_portfolio.intervals(diff),
            }
    return {
        "arms": pooled,
        "contrasts": contrasts,
        "markets": {a: results for a, (results, _, _) in replays.items()},
    }


def run():
    """Use the same pinned Kraken data, warm-up and independent panel starts."""
    calendar = pd.date_range("2021-10-01", "2026-09-30 23:00", freq="h", tz="UTC")
    btc = kraken_data.load("BTC", 60).close.reindex(calendar)
    replays = {first: {} for first, _ in WINDOWS}
    for asset in ASSETS:
        manifest = kraken_data.SOURCES if asset == "ZEC" else btc_filter.SOURCES
        bars = kraken_data.load(asset, 60, manifest=manifest)
        frame = pd.DataFrame(
            {"btc": btc, "sol": bars.close, "sol_open": bars.open}, index=calendar
        )
        for first, last in WINDOWS:
            replays[first][asset] = _sleeve(frame.loc[:last], first)
    return rounded(
        {
            "manifests": {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (kraken_data.SOURCES, btc_filter.SOURCES)
            },
            "panels": {
                first: {
                    "last": last,
                    "missing_btc_bars": int(btc.loc[first:last].isna().sum()),
                    **_aggregate(replays[first]),
                }
                for first, last in WINDOWS
            },
        }
    )
