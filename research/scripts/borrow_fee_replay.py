"""Reproduce the paired PR 433 profitability calculations on local cached candles."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from dataclasses import asdict
from functools import partial
from pathlib import Path

import pandas as pd

from backtester.core.data import CsvLoader, frame_to_arrays
from backtester.core.gridsim import GridConfig, run_grid_backtest
from backtester.core.leverage import tier_costs
from backtester.core.strategies import REGISTRY
from backtester.core.types import CostConfig
from research import leverage_tiers, ratio_rotation, strategy_compare, sweep

ROOT = Path(__file__).resolve().parents[2]
HYPE = ROOT / "research/json/hype-structure-20261127"
END_DAY = "2026-08-04"
END_TS = 1785801600
LEGACY = CostConfig(utilization=0.5, utilization_short=0.5, max_hourly_rate_bps_short=0.3)
CORRECTED = CostConfig()
SCENARIOS = {"legacy": LEGACY, "corrected": CORRECTED}


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, payload):
    path.write_text(json.dumps(strategy_compare.clean_json(payload), indent=2, allow_nan=False) + "\n")


def replay_hype(out):
    for interval in ("1d", "1h"):
        for label, costs in SCENARIOS.items():
            target = out / f"hype-{interval}-{label}"
            args = [
                sys.executable, "-B", "-m", "backtester.cli", "--asset", "HYPE", "--interval", interval,
                "--data", str(HYPE / f"HYPE_{interval}.csv"), "--mode", "perp", "--allow-short", "--split", "0.7",
                "--borrow-bps-long", str(costs.max_hourly_rate_bps_long), "--borrow-bps-short",
                str(costs.max_hourly_rate_bps_short), "--utilization", str(costs.utilization), "--utilization-short",
                str(costs.utilization_short), "--no-charts", "--out", str(target),
            ]
            for name in sorted(REGISTRY):
                args.extend(("--strategy", name))
            with (out / f"{target.name}.log").open("w") as log:
                subprocess.run(args, stdout=log, cwd=ROOT, check=True)


def replay_tiers(data, out):
    staged = out / "tier-inputs"
    staged.mkdir()
    daily = pd.read_csv(data / "SOL_1d.csv").query("timestamp <= @END_TS")
    hourly = pd.read_csv(data / "SOL_1h.csv").query("timestamp < @END_TS + 86400").tail(8823)
    if len(daily) != 1875 or len(hourly) != 8823:
        raise ValueError("the SOL cache does not cover the archived tier windows")
    daily.to_csv(staged / "SOL_1d.csv", index=False)
    hourly.to_csv(staged / "SOL_1h.csv", index=False)
    (staged / "SOL_1m_last30d.csv").write_bytes((data / "SOL_1m_last30d.csv").read_bytes())
    original_dir, original_config = leverage_tiers.data_dir, leverage_tiers.tier_config
    previous_override = sweep._DATA_DIR_OVERRIDE
    sweep._DATA_DIR_OVERRIDE = staged
    leverage_tiers.data_dir = lambda: staged
    summaries = {}
    try:
        for label, costs in SCENARIOS.items():
            leverage_tiers.tier_config = partial(original_config, costs=tier_costs(costs))
            rows, summary, layers, arrays = leverage_tiers.run(
                "SOL", "1d", leverage_tiers.resolve_tiers(None), 8, 2,
            )
            rows.to_csv(out / f"tiers-{label}-per-strategy.csv", index=False)
            summaries[label] = summary.to_dict("records")
    finally:
        leverage_tiers.data_dir, leverage_tiers.tier_config = original_dir, original_config
        sweep._DATA_DIR_OVERRIDE = previous_override
    return {"inputs": {path.name: sha(path) for path in sorted(staged.iterdir())},
            "coverage": leverage_tiers.coverage_audit(arrays, layers), "summary": summaries}


def replay_rotation(data, out):
    panel = ratio_rotation.load_panel(ratio_rotation.PRIMARY_ASSETS, data_dir=data)
    panel = ratio_rotation.slice_panel(panel, 0, int((panel.timestamps <= END_TS).sum()))
    if panel.n_bars != 1875 or int(panel.timestamps[-1]) != END_TS:
        raise ValueError("the common rotation calendar differs from the original study")
    tables = {}
    for label, costs in SCENARIOS.items():
        frame = ratio_rotation.sweep(panel, costs=costs)
        frame.to_csv(out / f"rotation-{label}.csv", index=False)
        carry = ratio_rotation.carry_table(panel, 30, 1, "momentum", 0.0, costs=costs)
        counts = frame.groupby(["book", "direction"])["oos_sharpe"].agg(
            positives=lambda sharpe: int((sharpe > 0).sum()), best="max",
        )
        groups = counts.reset_index().to_dict("records")
        tables[label] = {"carry": carry.to_dict("records"), "groups": groups}
    return tables


def replay_experiment(data, out):
    config = strategy_compare.tier_config
    results = {}
    try:
        for label, costs in SCENARIOS.items():
            strategy_compare.tier_config = partial(config, costs=tier_costs(costs))
            for tail in (True, False):
                name = f"experiment-{label}-{'tail' if tail else 'gapped'}"
                manifest = strategy_compare.run(
                    ROOT / "research/strategy_experiment", data, list(strategy_compare.DEFAULT_DATASETS),
                    out / name, names=["lev_low", "lev_medium", "lev_high"], contiguous_tail=tail,
                )
                if manifest["failed_cells"] != (0 if tail else 12):
                    raise ValueError(f"{name} produced unexpected gaps or failures")
                results[name] = {
                    "completed_cells": manifest["completed_cells"], "failed_cells": manifest["failed_cells"],
                    "datasets": [{key: value for key, value in dataset.items() if key != "path"}
                                 for dataset in manifest["datasets"]],
                }
    finally:
        strategy_compare.tier_config = config
    return results


def replay_grid(data):
    source = ROOT / "research/json/results/grid_review_20261107.json"
    review = json.loads(source.read_text())
    frame = CsvLoader(data / "SOL_1d.csv").load("SOL", None, END_DAY, "1d")
    arrays = frame_to_arrays(frame)
    if len(frame) != review["static_daily"]["bars"]:
        raise ValueError("the grid calendar differs from the original study")
    rows = []
    for block in [review["static_daily"], *review["daily_blocks"]]:
        start, end = block["bar_slice"]
        prices = {key: values[start:end] for key, values in arrays.items()}
        cfg = GridConfig(**block["config"])
        before, after = [
            run_grid_backtest(cfg, prices, initial_capital=review["initial_account_usd"], costs=costs)
            for costs in SCENARIOS.values()
        ]
        if before.metrics.to_dict() != after.metrics.to_dict() or before.carry_paid_usd or after.carry_paid_usd:
            raise ValueError("borrow changed the spot grid")
        rows.append({"bar_slice": [start, end], "archive_return": block["return_on_account"],
                     "paired_return": after.metrics.total_return, "archive_hold": block["hold_return"],
                     "paired_hold": after.baseline_metrics.total_return, "round_trips": after.round_trips,
                     "carry_usd": after.carry_paid_usd})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new local output directory")
    args = parser.parse_args()
    data = args.data_dir.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True)
    inputs = sorted({f"{asset}_1d.csv" for asset in ratio_rotation.PRIMARY_ASSETS}
                    | {"SOL_1h.csv", "SOL_1m_last30d.csv"})
    input_hashes = {name: sha(data / name) for name in inputs}
    replay_hype(out)
    result = {
        "replay_script_sha256": sha(Path(__file__)),
        "price_cache_sha256": input_hashes,
        "hype_inputs_sha256": {name: sha(HYPE / name) for name in ("HYPE_1d.csv", "HYPE_1h.csv")},
        "scenarios": {label: asdict(costs) for label, costs in SCENARIOS.items()},
        "tiers": replay_tiers(data, out),
        "rotation": replay_rotation(data, out),
        "strategy_experiment": replay_experiment(data, out),
        "grid": replay_grid(data),
    }
    if {name: sha(data / name) for name in inputs} != input_hashes:
        raise ValueError("price cache changed during the paired rerun")
    write_json(out / "summary.json", result)


if __name__ == "__main__":
    main()
