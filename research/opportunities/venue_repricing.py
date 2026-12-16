"""Counterfactual spot fee swaps on the pinned Coinbase histories from PR 474.

The current public fee schedules are frozen inputs. Public historical candles
are read on demand, without account, wallet, or forward trial access.
"""

from __future__ import annotations

import argparse
import hashlib
import json

import numpy as np

from . import fee_books
from . import spot_repricing as base
from .frontier import ASSETS, intervals
from .paired_study import omit_best
from .replay import Costs, replay

OUTPUT = base.RESULTS / "venue_repricing.json"
PRIOR = base.RESULTS / "spot_repricing.json"
# Kraken Pro rolling spot USD volume thresholds and spot *taker* basis points.
# Each row is a separate fixed-tier scenario. Assets can also qualify an account.
KRAKEN = (
    (0, 80),
    (2500, 60),
    (10000, 38),
    (25000, 35),
    (50000, 30),
    (100000, 25),
    (250000, 22),
    (500000, 20),
    (1000000, 18),
    (2500000, 15),
    (5000000, 12),
    (10000000, 10),
    (50000000, 9),
    (100000000, 8),
    (250000000, 7),
    (400000000, 6),
    (500000000, 5),
)
CHARGES = {
    "coinbase": dict.fromkeys(ASSETS, base.TAKER_BP),
    "kraken_1": dict.fromkeys(ASSETS, KRAKEN[0][1]),
    "ultra": {a: 2 if a == "SOL" else 10 for a in ASSETS},
    "manual": dict.fromkeys(ASSETS, 0),
    **{
        f"kraken_{i}": dict.fromkeys(ASSETS, rate)
        for i, (_, rate) in enumerate(KRAKEN[1:], 2)
    },
}
PRIMARY = ("coinbase", "kraken_1", "ultra", "manual")
SLIPPAGE = (0, 2, 5, 10, 30)
FEE_SOURCES = {
    "https://www.kraken.com/pro/fees": "91a4aceb187eb64694d1c434596d4fffa56f080501f8addf32a00e9caab80580",
    "https://support.kraken.com/articles/cross-platform-fee-tier-changes": "bd08d00d70e55d9fa864bfccb141684a8accb3bf5b3c81fd4e1e136a1ec9e04e",
    "https://docs.jup.ag/user-docs/trade/spot/ultra-mode.md": "b16f017b4db853c611b0e787b7210bcaad596b22c5da04aef78f8432476ced53",
    "https://docs.jup.ag/user-docs/trade/spot/fees.md": "7991a3acd242c3f15aeea67e92b65893f4bbfee99d8aae29ea39a0ac9b46aa59",
}


def histories(prior):
    reference = json.loads((base.RESULTS / "frontier_reference.json").read_bytes())
    if reference["sha256"] != prior["daily_sha256"]:
        raise ValueError("changed daily history")
    frames = base._reference(reference)
    for asset in ASSETS:
        frame = frames[asset]
        yield (
            asset,
            frame.loc["2021-12-31":],
            base._daily(frame, frames["BTC"].close),
            prior["daily_2022_2025"][asset],
        )
    pending = prior["earlier_pilots"].copy()
    for asset, frame, _, digest in base._earlier():
        key = f"{asset}/{frame.index[0].isoformat()}"
        record = pending.pop(key)
        if (
            digest != record["sha256"]
            or len(frame) != record["bars"]
            or frame.index[-1].isoformat() != record["last_open"]
        ):
            raise ValueError("changed Coinbase pilot")
        yield key, frame, base._pilot(frame, asset), record["paths"]
    if pending:
        raise ValueError("missing Coinbase pilot")


def score(frame, target, asset, expected):
    """Rebalance at the next open and sell residual inventory at the last close."""
    fees = {name: rates[asset] for name, rates in CHARGES.items()}
    # In the original additive model, identical combined charges share a path.
    rates = (
        {fee + 2 for fee in fees.values()}
        | {fees[n] + s for n in PRIMARY for s in SLIPPAGE}
        | {27}
    )
    net = {}
    details = {}
    logs = {}
    for rate in sorted(rates):
        path = replay(frame, target, costs=Costs(rate, 0))
        equity = path.equity.to_numpy()
        if not np.isfinite(equity).all() or equity.min() <= 0:
            raise ValueError("unusable equity")
        net[rate] = float((equity[-1] - 1) * 100)
        if rate in (27, 92) and not np.isclose(
            net[rate], expected["net_pct"][str(rate)], rtol=0, atol=1e-7
        ):
            raise ValueError(f"changed {rate} bp baseline")
        for name in PRIMARY:
            if rate == fees[name] + 2:
                logs[name] = np.diff(np.log(equity)) * 10000
                details[name] = {
                    "drawdown_pct": round(
                        float((1 - equity / np.maximum.accumulate(equity)).max() * 100),
                        6,
                    ),
                    "omit_two_pct": round(omit_best(path), 6),
                    "round_trips": int(path.giveback.notna().sum()),
                }
    row = {
        "net_pct": {n: round(net[f + 2], 6) for n, f in fees.items()},
        "execution_sensitivity_pct": {
            n: [round(net[fees[n] + s], 6) for s in SLIPPAGE] for n in PRIMARY
        },
        "diagnostics": details,
    }
    return row, logs


def compare(cases):
    paths = {}
    differences = {name: {} for name in PRIMARY}
    for key, frame, positions, baseline in cases:
        if key in paths or set(positions) != set(baseline):
            raise ValueError("changed candidate census")
        daily = key in ASSETS
        asset = key.split("/")[0]
        rows = {}
        logs = {}
        for name, target in positions.items():
            rows[name], logs[name] = score(frame, target, asset, baseline[name])
        paths[key] = rows
        if daily:
            for schedule, group in differences.items():
                gate = logs["btc"][schedule]
                for ref in ("original", "btc_control", "passive"):
                    group[f"{asset}/btc_minus_{ref}"] = gate - logs[ref][schedule]
                group[f"{asset}/btc_minus_cash"] = gate
    if (
        len(paths) != 8
        or sum(map(len, paths.values())) != 89
        or any(len(g) != 16 for g in differences.values())
    ):
        raise ValueError("incomplete comparison")
    return {
        "paths": paths,
        "positive_paths": {
            s: sum(r["net_pct"][s] > 0 for p in paths.values() for r in p.values())
            for s in CHARGES
        },
        "positive_by_execution_bp": {
            s: [
                sum(
                    r["execution_sensitivity_pct"][s][i] > 0
                    for p in paths.values()
                    for r in p.values()
                )
                for i in range(len(SLIPPAGE))
            ]
            for s in PRIMARY
        },
        "paired_gate_log_bp_day_60d_simultaneous": {
            n: {
                k: [round(float(x), 8) for x in band]
                for k, band in intervals(group, 60).items()
            }
            for n, group in differences.items()
        },
    }


def run():
    original = PRIOR.read_bytes()
    prior = json.loads(original)
    result = compare(histories(prior))
    if (
        result["positive_paths"]["coinbase"] != 47
        or result["positive_paths"]["kraken_6"] != 73
    ):
        raise ValueError("historical counts changed")
    return {
        "fee_sources_sha256_2026_12_16": FEE_SOURCES,
        "prior_report_sha256": hashlib.sha256(original).hexdigest(),
        "scope": "Coinbase USD prices and eligibility held fixed. Static fee schedules per side, unchanged next-open decisions and terminal sale. No historical tiers, cross-venue liquidity, token equivalence or fills inferred.",
        "kraken_spot_usd_volume_floor_and_taker_bp": KRAKEN,
        "fee_bp_per_side": CHARGES,
        "execution_bp_per_side": 2,
        "execution_sensitivity_bp_per_side": SLIPPAGE,
        "jupiter": "Web Ultra SOL/stable or established non-LST token/stable proxy. Manual has zero platform commission. Network, tips, rent, pool fees, gas recovery and route-specific impact are unobserved.",
        "intervals": "Separate simultaneous 95% bands for each 16-comparison family on 2022–25 daily data. Each family uses the same 1999 synchronized 60-day block draws. No correction across fee schedules.",
        "coinbase_books": fee_books.run(CHARGES),
        **result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = json.dumps(run(), allow_nan=False, indent=2, sort_keys=True)
    if args.check:
        if json.loads(payload) != json.loads(OUTPUT.read_bytes()):
            parser.error("venue comparison changed")
        print("Coinbase venue fee comparisons reproduced")
    else:
        print(payload)
