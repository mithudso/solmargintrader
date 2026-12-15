"""Paired historical replay. Run from the checkout with python -m research.scripts.cash_comparison."""

import sys
from dataclasses import replace
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from backtester.core.data import frame_to_arrays, validate_bars
from backtester.core.engine import EngineConfig, run_backtest
from backtester.core.strategies import REGISTRY
from backtester.core.types import CostConfig, Mode
from research.scripts import target_1pct_day as study


def record(asset, name, window, case, times, equity, liquidations, gaps):
    values = np.r_[1.0, equity]
    if not np.isfinite(values).all():
        raise ValueError("nonfinite account")

    def date(t):
        return datetime.fromtimestamp(int(t), UTC).isoformat()

    return {
        "asset": asset,
        "strategy": name,
        "window": window,
        "case": case,
        "first": date(times[0]),
        "last": date(times[-1]),
        "bars": len(times),
        "source_missing_5m": gaps,
        "net_pct": 100 * (values[-1] - 1),
        "drawdown_pct": 100 * (1 - values / np.maximum.accumulate(values)).max(),
        "liquidations": liquidations,
    }


def intraday():
    spot = study.VENUES["spot"]
    for asset, venue, step, leverage in [
        ("ZEC", "gum", 300, 25),
        ("HYPE", "hyperliquid", 3600, 2),
    ]:
        raw, gaps = study.load(asset)
        f = study.resample(raw, step)
        perp = study.VENUES[venue]
        specs = {"hold": {"targets": np.ones(len(f))}}
        if asset == "ZEC":
            stops = study.volty_levels(f)
            specs.update(
                volty={"stops": stops}, volty_sl={"stops": stops, "stop_loss": 0.008}
            )
        else:
            specs["rsi"] = {"targets": study.rsi_targets(f)}
        for window, (a, b) in study.windows(f.index.to_numpy(), {}).items():
            for name, signals in specs.items():
                for case, lev, costs in [
                    ("spot", 1, spot),
                    ("matched", 1, replace(spot, fee_bps=perp.fee_bps)),
                    ("perp1", 1, perp),
                    (f"perp{leverage}", leverage, perp),
                ]:
                    cash = case in ("spot", "matched")
                    result = study.simulate(
                        f,
                        step,
                        lev,
                        costs,
                        start=a,
                        end=b,
                        cash_only=cash,
                        settle=True,
                        **signals,
                    )
                    if cash and (result["funding"] or result["liquidations"]):
                        raise AssertionError("spot financing")
                    yield record(
                        asset,
                        name,
                        window,
                        case,
                        result["timestamps"],
                        result["equity"],
                        result["liquidations"],
                        gaps,
                    )


def daily():
    path = study.ROOT / "research/json/hype-structure-20261127/SOL_1d.csv"
    frame = validate_bars(pd.read_csv(path), "1d")
    for window, (a, b) in study.windows(frame.timestamp.to_numpy(), {}).items():
        arrays = frame_to_arrays(frame.iloc[a:b])
        for name, factory in REGISTRY.items():
            leverage = getattr(factory(), "engine_leverage", 2)
            for case, mode, lev, fee in [
                ("spot", Mode.SPOT, 1, 25),
                ("matched", Mode.SPOT, 1, 6),
                (f"perp{leverage:g}", Mode.PERP, leverage, 6),
            ]:
                config = EngineConfig(
                    mode=mode, leverage=lev, costs=CostConfig(fee_bps=fee)
                )
                run = run_backtest(factory(), arrays, config)
                yield record(
                    "SOL",
                    name,
                    window,
                    case,
                    run.timestamps,
                    run.equity / config.initial_capital,
                    run.liquidation_count,
                    None,
                )


if __name__ == "__main__":
    pd.DataFrame([*intraday(), *daily()]).to_csv(
        sys.stdout, index=False, float_format="%.8f"
    )
