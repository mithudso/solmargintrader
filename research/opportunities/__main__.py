"""Run the offline paper matrix. Prints CSV to stdout. No orders or network."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .decisions import explain
from .indicator_trial import ASSETS, _load
from .indicators import indicators
from .replay import EXITS, Costs, exit_inputs, portfolio, replay, validate
from .signals import (
    HEDGED,
    STRATEGIES,
    TIMEFRAMES,
    exposure,
    hedged_positions,
    hedged_returns,
    participation,
    regimes,
    residual_reversion,
    rotation_weights,
    signal_decay,
)
from .validation import metrics, selection

HISTORY = Path(__file__).resolve().parents[1] / "hype-suite/history"


def spot(asset, interval):
    name = f"{asset}-USD_{interval}.csv.gz"
    meta = json.loads((HISTORY / "manifest.json").read_text())["files"][name]
    raw = (HISTORY / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("spot source mismatch")
    frame = pd.read_csv(io.BytesIO(raw), compression="gzip")
    frame.index = pd.to_datetime(frame.pop("unix"), unit="s", utc=True)
    if (
        not frame.index.is_unique
        or not frame.index.is_monotonic_increasing
        or len(frame) != meta["rows"]
    ):
        raise ValueError("invalid source")
    return frame.loc[frame.volume > 0].drop(columns=["timestamp_utc"])


def histories():
    daily = {k: _load(k) for k in ASSETS}
    for asset, frame in daily.items():
        if asset != "BTC":
            frame["btc_close"] = daily["BTC"].close
        yield "perp_proxy", asset, frame
    for interval in ["1d", "1h"]:
        leader = spot("BTC", interval)
        for asset, peer in [("HYPE", "ZEC"), ("ZEC", "HYPE")]:
            data = spot(asset, interval)
            data["btc_close"] = leader.close
            data["peer_close"] = spot(peer, interval).close
            gaps = (
                data.index.to_series()
                .diff()
                .ne(pd.Timedelta(interval.replace("d", "D")))
            )
            for _, part in data.groupby(gaps.cumsum()):
                if len(part) >= 2:
                    yield "coinbase", asset, part


def scenarios():
    yield from ((name, {"policy": name}) for name in EXITS)
    for level in (0.8, 1.2):
        for policy in [
            "profit",
            "atr",
            "time",
            "partial",
            "chandelier",
            "half_life",
            "drawdown",
        ]:
            yield f"{policy}_{level}", {"policy": policy, "level": level}
    for ratio in (1.5, 2, 3, 5):
        yield f"cost_gate_{ratio}", {"min_ratio": ratio}
    for n in (2, 3):
        yield f"cost_{n}x", {"costs": Costs(25 * n, 2 * n)}
        yield f"delay_{n}", {"delay": n}


def independent_weights(streams):
    """Reallocate every 20 bars using past net P&L. Drop losing or redundant sleeves."""
    weights = pd.DataFrame(0.0, index=streams.index, columns=streams.columns)
    for i in range(120, len(streams), 20):
        recent = streams.iloc[i - 119 : i + 1]
        vol = recent.std()
        ranks = (
            (recent.mean() / vol.where(vol > 0)).dropna().sort_values(ascending=False)
        )
        corr = recent.corr()
        selected = []
        for name, score in ranks.items():
            if (
                score > 0
                and recent[name].count() == 120
                and all(abs(corr.at[name, k]) < 0.7 for k in selected)
            ):
                selected.append(name)
        if selected:
            scale = 1 / vol[selected]
            weights.loc[weights.index[i : i + 20], selected] = (
                scale / scale.sum()
            ).to_numpy()
    return weights


def compare(frame, venue, asset):
    validate(frame)
    step = frame.index[1] - frame.index[0]
    common = {
        "source": venue,
        "asset": asset,
        "first": frame.index[0],
        "last": frame.index[-1],
        "bars": len(frame),
        "minutes": step.total_seconds() / 60,
    }
    feats = indicators(frame)
    states = regimes(frame)
    terms = exit_inputs(frame, feats, states)
    targets = exposure(frame)
    if "btc_close" in frame:
        targets["BTC residual OU"] = residual_reversion(frame)
    annual = pd.Timedelta("365D") / step
    vol = frame.close.pct_change().rolling(30).std() * np.sqrt(annual)
    controls = {
        "Cash": pd.Series(0.0, frame.index),
        "Buy and hold": pd.Series(1.0, frame.index),
        "SMA50": frame.close.gt(frame.close.rolling(50).mean()).astype(float),
        "Vol target 30%": (0.30 / vol.where(vol > 0)).clip(upper=1),
    }
    for label, target in controls.items():
        yield {
            **common,
            "strategy": label,
            "case": "benchmark",
            **metrics(replay(frame, target), states),
        }
    paired = hedged_returns(frame)
    selected = hedged_positions(frame)
    paths = {}
    sleeves = {}
    for label, target in targets.items():
        row = {**common, "strategy": label, "observations": int(target.notna().sum())}
        if not target.notna().any():
            lo, hi = TIMEFRAMES.get(label, ("0s", "30D"))
            yield {
                **row,
                "case": "missing_inputs_or_warmup"
                if pd.Timedelta(lo) <= step <= pd.Timedelta(hi)
                else "wrong_cadence",
            }
            continue
        if label in HEDGED:
            active = selected[label].eq(1)
            series = paired[label]
            if not active.any() or series[active].isna().any() or series.le(-1).any():
                yield {**row, "case": "no_package_or_missing_execution"}
            else:
                path = pd.DataFrame(
                    {
                        "equity": (1 + series.fillna(0)).cumprod(),
                        "weight": active.astype(float),
                    }
                )
                yield {**row, "case": "paired", **metrics(path)}
            continue
        if not target.iloc[:-1].gt(0).any():
            yield {**row, "case": "no_entry"}
            continue
        path = replay(frame, target)
        # Prior 60 marked bars only. Avoid the artificial terminal sale.
        marked = replay(frame, target, settle=False)
        stream = marked.equity.pct_change()
        sleeves[label] = stream
        match = stream.rolling(60).std() / frame.close.pct_change().rolling(
            60
        ).std().replace(0, np.nan)
        matched = replay(frame, match.clip(0, 1))
        entries = target.gt(0) & ~target.shift().gt(0)
        timing = signal_decay(frame.assign(roundtrip_cost=0.0054), entries)
        yield {
            **row,
            "case": "opposite",
            "trailing_vol_benchmark_pct": 100 * (matched.equity.iloc[-1] - 1),
            **metrics(path, states),
            **{f"move_{k}_pct": v.mean() * 100 for k, v in timing.items()},
        }
        for case, kw in scenarios():
            if case == "opposite":
                result = path
            else:
                result = replay(frame, target, inputs=terms, **kw)
                yield {**row, "case": case, **metrics(result)}
            if step == pd.Timedelta("1D") and case in EXITS:
                paths[label, case] = result
    if sleeves:
        mixture = independent_weights(pd.DataFrame(sleeves))
        blended = (mixture * targets[list(sleeves)].fillna(0.0)).sum(axis=1)
        yield {
            **common,
            "strategy": "Diversified sleeves",
            "case": "allocation",
            **metrics(replay(frame, blended)),
        }
    if paths:
        summary = selection({str(k): v for k, v in paths.items()}, purge=20)
        if summary:
            yield {
                **common,
                "case": "selection",
                "strategy": "Directional exit family",
                **summary,
            }


def rotations():
    daily = {k: _load(k) for k in ASSETS}
    ix = daily["HYPE"].index
    panel = {
        k: d.loc[ix].assign(btc_close=daily["BTC"].close, eligible=1)
        for k, d in daily.items()
    }
    for top, iv in [(1, False), (3, False), (3, True), (4, False)]:
        weights = rotation_weights(panel, top=top, inverse_vol=iv)
        for guarded in [False, True]:
            path = portfolio(panel, weights, guarded=guarded)
            yield {
                "source": "perp_proxy",
                "asset": "BTC ETH SOL HYPE",
                "first": ix[0],
                "last": ix[-1],
                "minutes": 1440,
                "bars": len(ix),
                "strategy": STRATEGIES[4],
                "case": f"top_{top}_inverse_{iv}_guarded_{guarded}",
                **metrics(path),
            }
    for asset, frame in panel.items():
        target = exposure(frame.assign(breadth=participation(panel)))[STRATEGIES[15]]
        yield {
            "asset": asset,
            "source": "perp_proxy",
            "strategy": STRATEGIES[15],
            "first": ix[0],
            "last": ix[-1],
            "bars": len(ix),
            "minutes": 1440,
            "case": "fixed_panel",
            **metrics(replay(frame, target)),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        type=Path,
        help="User-supplied closed UTC bars, timestamp in Unix seconds",
    )
    parser.add_argument(
        "--explain",
        type=int,
        choices=range(1, len(STRATEGIES) + 1),
        help="Print a one-bar paper decision history by strategy number, default daily SOL",
    )
    args = parser.parse_args()
    if args.csv:
        frame = pd.read_csv(args.csv)
        frame.index = pd.to_datetime(frame.pop("timestamp"), unit="s", utc=True)
    if args.explain:
        if not args.csv:
            frame = _load("SOL").assign(btc_close=_load("BTC").close)
        strategy = STRATEGIES[args.explain - 1]
        if strategy in HEDGED:
            parser.error("paired packages require their own leg accounting")
        explain(frame, strategy).to_csv(
            sys.stdout, index_label="bar_open_utc", float_format="%.8f"
        )
        return
    if args.csv:
        rows = list(compare(frame, "custom", args.csv.stem))
    else:
        rows = [
            row
            for venue, asset, frame in histories()
            for row in compare(frame, venue, asset)
        ]
        rows.extend(rotations())
    pd.DataFrame(rows).to_csv(sys.stdout, index=False, float_format="%.8f")


if __name__ == "__main__":
    main()
