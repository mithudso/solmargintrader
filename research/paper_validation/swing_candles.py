"""Offline Coinbase ZEC/USD replay of the Oracle's confirmed close swings.

Coverage is an ex-post property of a research sample. A trader cannot predict
which days will have perfect data. Results describe the included days only.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from backtester.core.scorecard import zigzag_state
from research.zec_tui_metrics import SWING_BP

START = date(2025, 11, 7)
SPLIT = START + timedelta(days=292)
END = START + timedelta(days=365)
EPOCH = date(1970, 1, 1)
DAY = 1440
CUTOFF = 23 * 60
CAPITAL = 2500.0
STEPS = {"1m": 1, "5m": 5, "10m": 10, "1h": 60}
THRESHOLDS = (SWING_BP, 5, 10, 20)
COSTS = (0, 10, 15, 25, 40, 60, 85)
ENTRIES = {"low": 1, "high": -1, "higher_low": 1, "lower_high": -1}
EXITS = ("opposite", "three_bars")
FIELDS = ["timestamp", "open", "high", "low", "close", "volume"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def read_minutes(path):
    """Bind exactly the local bytes parsed, reject duplicate or malformed periods."""
    raw = path.read_bytes()
    frame = pd.read_csv(io.BytesIO(raw))
    if (
        not isinstance(frame.index, pd.RangeIndex)
        or list(frame) != FIELDS
        or any(dtype.kind not in "iuf" for dtype in frame.dtypes)
    ):
        raise ValueError("Expected a numeric minute OHLCV file")
    ts = frame.timestamp.to_numpy()
    if (
        not ts.size
        or ts.dtype.kind != "i"
        or (ts % 60).any()
        or (np.diff(ts) <= 0).any()
        or not np.isfinite(frame.to_numpy()).all()
        or (frame.low <= 0).any()
        or (frame.volume < 0).any()
        or (frame.low > np.minimum(frame.open, frame.close)).any()
        or (frame.high < np.maximum(frame.open, frame.close)).any()
    ):
        raise ValueError("Invalid minute clock or OHLCV values")
    manifest = {
        "market": "Coinbase ZEC-USD spot, cached 1m OHLCV",
        "file": str(path.resolve()),
        "sha256": digest(raw),
        "rows": len(frame),
        "first_open_utc_s": int(ts[0]),
        "last_open_utc_s": int(ts[-1]),
    }
    return frame, manifest


def sessions(frame, start, end):
    """Use a common, complete UTC-day mask across all clocks and policies."""
    day = frame.timestamp.to_numpy() // 86400
    first = (start - EPOCH).days
    count = (end - start).days
    selected = (day >= first) & (day < first + count)
    minutes = np.bincount(day[selected] - first, minlength=count)
    eligible = minutes == DAY
    if not eligible.any():
        raise ValueError("No complete UTC days in partition")
    rows = frame.loc[selected].loc[eligible[day[selected] - first]]
    coverage = {
        "start_utc": start.isoformat(),
        "end_exclusive_utc": end.isoformat(),
        "calendar_days": count,
        "missing_minutes": int(DAY * count - minutes.sum()),
        "complete_days": int(eligible.sum()),
        "included_utc": [
            (start + timedelta(days=int(i))).isoformat()
            for i in np.flatnonzero(eligible)
        ],
    }
    return (
        rows.open.to_numpy().reshape(-1, DAY),
        rows.close.to_numpy().reshape(-1, DAY),
        coverage,
    )


def turns(close, bp):
    """Emit only confirmation-bar events. Higher/lower compares like pivots."""
    leg, pivot = zigzag_state(close, bp / 10_000)
    previous = {}
    for i in np.flatnonzero(np.diff(leg, prepend=0)):
        side = int(leg[i])
        improved = side in previous and side * (pivot[i] - previous[side]) > 0
        previous[side] = pivot[i]
        yield int(i), side, bool(improved)


def orders(events, entry, exit_rule, last):
    """One position at a time. 'last' is a preassigned liquidation open index."""
    if exit_rule not in EXITS:
        raise ValueError("Unknown exit")
    target = ENTRIES[entry]
    available = 0
    bought = None
    for confirmed, side, improved in events:
        at = confirmed + 1
        if at >= last:
            break
        if bought is not None:
            if side != target:
                yield bought, at
                bought = None
            continue
        if (
            at < available
            or side != target
            or (entry in {"higher_low", "lower_high"} and not improved)
        ):
            continue
        if exit_rule == "three_bars":
            if at + 3 <= last:
                yield at, at + 3
                available = at + 4  # No exit and re-entry at the same open.
        else:
            bought = at
    if bought is not None:
        yield bought, last


def schedule(close, step, bp):
    """Bars are aligned to midnight. Only each completed bucket's last close enters."""
    clocks = [list(turns(day[step - 1 : CUTOFF : step], bp)) for day in close]
    for entry in ENTRIES:
        for exit_rule in EXITS:
            change = np.zeros((len(close), CUTOFF + 1), dtype=np.int8)
            for day, events in enumerate(clocks):
                for buy, sell in orders(events, entry, exit_rule, CUTOFF // step):
                    change[day, buy * step] = 1
                    change[day, sell * step] = -1
            yield entry, exit_rule, change


def score(prices, change):
    """Fractional unlevered exposure with every marked minute open and both costs."""
    positions = np.cumsum(change, axis=1)
    if positions[:, -1].any() or not np.isin(positions, (0, 1)).all():
        raise ValueError("Invalid or unclosed position")
    gross = np.zeros(prices.shape)
    gross[:, 1:] = positions[:, :-1] * np.log(prices[:, 1:] / prices[:, :-1])
    buys, sells = change == 1, change == -1
    trades = np.log(prices[sells] / prices[buys])
    path = np.cumsum(gross)
    bought, sold = np.cumsum(buys), np.cumsum(sells)
    for bp in COSTS:
        cost = bp / 10_000
        # Spend all cash including entry cost. Exit on gross sale value less exit cost.
        buy_cost, sell_cost = np.log1p(cost), -np.log1p(-cost)
        net = path - bought * buy_cost - sold * sell_cost
        daily = np.diff(net.reshape(prices.shape)[:, -1], prepend=0.0)
        drawdown = net - np.maximum(np.maximum.accumulate(net), 0)
        yield {
            "cost_bp_per_side": bp,
            "trades": len(trades),
            "wins": int((trades > buy_cost + sell_cost).sum()),
            "exposure_pct": float(100 * positions[:, :-1].mean()),
            "ending_usd": float(CAPITAL * np.exp(net[-1])),
            "return_pct": float(100 * np.expm1(net[-1])),
            "max_drawdown_pct": float(-100 * np.expm1(drawdown.min())),
            "days_positive": int((daily > 0).sum()),
            "median_day_bp": float(10_000 * np.median(np.expm1(daily))),
            "without_best_day_pct": float(100 * np.expm1(net[-1] - daily.max())),
        }


def evaluate(frame, start, end):
    opens, closes, coverage = sessions(frame, start, end)
    prices = opens[:, : CUTOFF + 1]
    hold = np.zeros(prices.shape, dtype=np.int8)
    hold[:, 0], hold[:, -1] = 1, -1
    controls = list(score(prices, hold))
    results = []
    for interval, step in STEPS.items():
        for bp in THRESHOLDS:
            for entry, exit_rule, change in schedule(closes, step, bp):
                for row, control in zip(score(prices, change), controls, strict=True):
                    results.append(
                        {
                            "interval": interval,
                            "threshold_bp": bp,
                            "entry": entry,
                            "exit": exit_rule,
                            "excess_hold_usd": row["ending_usd"]
                            - control["ending_usd"],
                            "excess_cash_usd": row["ending_usd"] - CAPITAL,
                            **row,
                        }
                    )
    return {
        "coverage": coverage,
        "cash_usd": CAPITAL,
        "session_hold": controls,
        "rules": results,
    }


def replay(source):
    frame, manifest = read_minutes(source)
    protocol = {
        "version": 1,
        "entry_rules": list(ENTRIES),
        "exit_rules": EXITS,
        "interval_minutes": STEPS,
        "calendar_boundaries_utc": [d.isoformat() for d in (START, SPLIT, END)],
        "clock": "UTC 00:00 to 23:00 open. Fresh swing state, flat at each boundary.",
        "split": "Frozen 292/73 calendar days, independently capitalized. No tuning.",
        "sample": "Only complete UTC days. Retrospective selection, unavailable in advance.",
        "signal": "Production zigzag_state on completed closes. Compare last like pivots strictly.",
        "entry": "Long on next open after confirmation. High is also long, no shorting.",
        "exit": "Next open after opposite confirmation or 3 bars. Flat by 23:00. No overlaps or same-open flips.",
        "cost": "All-in per-side scenarios. Entry divides by (1+c), sale multiplies by (1-c). No account tier.",
        "cost_bp_per_side": COSTS,
        "scenarios": "15/25 bp echo zec_expanded, 10/25/60 echo zec_granular. All values here are total costs, not a replay of their fill models.",
        "capital_usd": CAPITAL,
        "thresholds_bp": THRESHOLDS,
        "controls": "Cash or long each identical session, reinvest all proceeds within each split.",
        "limitations": "Historical spot open proxies, no fill guarantee, latency, leverage or live orders. Descriptive grid, no significance claim.",
        "drawdown": "Minute opens with paid costs. Intraminute moves unobserved.",
    }
    return {
        "protocol": protocol,
        "manifest": manifest,
        "runner_sha256": digest(Path(__file__).read_bytes()),
        "manifest_sha256": digest(canonical(manifest)),
        "protocol_sha256": digest(canonical(protocol)),
        "early": evaluate(frame, START, SPLIT),
        "late": evaluate(frame, SPLIT, END),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = replay(args.source)
    with args.output.open("xb") as file:
        file.write(canonical(result) + b"\n")


if __name__ == "__main__":
    main()
