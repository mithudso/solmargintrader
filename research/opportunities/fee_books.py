"""Rerun pinned Coinbase books with alternate proportional fees per side.

Crossing and available size come from the original Coinbase observations.
No substitute venue fills or order eligibility are inferred.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import cost_validation as depth
from . import quote_replication as quotes

DEPTH_COLUMNS = (
    "book_net_bp",
    "book_net_adverse_bp_per_slot",
    "book_extra_2bp_stress_net_bp",
)
TOUCH_COLUMNS = (
    "paired_mean_bp",
    "adverse_per_slot_bp",
    "continuous_mean_bp",
    "without_two_best_bp",
)


def _rates(schedules, asset):
    if not schedules or any(asset not in row for row in schedules.values()):
        raise ValueError(f"missing {asset} fee")
    fees = [row[asset] for row in schedules.values()]
    if any(type(f) is not int or not 0 <= f < depth.BP for f in fees):
        raise ValueError(f"invalid {asset} fee")
    return sorted({90, *fees})


def _depth_case(row, fees):
    paired, slots = row["completed"], row["slots"]
    unresolved = sum(
        row["excluded"].get(k, 0)
        for k in ("unresolved_exit_depth", "unresolved_exit_gap")
    )
    # The original VWAP replay returns the unrounded mean gross. A common fee
    # multiplies every matched sell/buy ratio by the same factor.
    gross = 1 + row["gross_bp"] / depth.BP
    net = {}
    for fee in fees:
        ratio = gross * (depth.BP - fee) / (depth.BP + fee)
        mean = depth.BP * (ratio - 1)
        adverse = (paired * mean - unresolved * depth.BP) / slots
        stress = depth.BP * (ratio * (depth.BP - 2) / (depth.BP + 2) - 1)
        net[str(fee)] = [round(x, 6) for x in (mean, adverse, stress)]
    prior = row["net_by_fee_per_side_bp"]["90"]
    if net["90"] != [round(prior[c], 6) for c in DEPTH_COLUMNS]:
        raise ValueError("90 bp depth mismatch")
    return {
        "slots": slots,
        "paired": paired,
        "unresolved": unresolved,
        "gross_bp": round(row["gross_bp"], 6),
        "fees_bp": net,
    }


def _depth(fees):
    replay = depth.run()
    if depth._rounded(replay) != json.loads(depth.REPORT.read_bytes()):
        raise ValueError("Coinbase depth baseline changed")
    return {
        f"{key}/{group}": _depth_case(row, fees)
        for key, groups in replay["scenarios"].items()
        for group, row in groups.items()
    }


def _panel(asset, manifest):
    days = []
    for day in pd.date_range("2023-01-01", "2025-12-01", freq="MS", tz="UTC"):
        start = day.value // 1000
        key = f"coinbase/quotes/{day:%Y/%m/%d}/{asset}-USD.csv.gz"
        tape = quotes.tape(key, manifest[key], start)
        at = start + np.arange(5, 86400, 40) * quotes.SECOND
        slots = quotes.paths(tape, at, 1, 30, [])
        days.append(slots.assign(year=day.year))
        del tape
    return pd.concat(days, ignore_index=True)


def _touch_cases(panel):
    for size in (0.01, 0.1, 1):
        yield ("units", str(size)), panel, size, 0
        for floor in (1, 5):
            yield ("notional_sensitivity", str(floor), str(size)), panel, size, floor
    yield ("touch_0.1", "bid_heavy"), panel[panel.pressure >= 0.5], 0.1, 0
    yield ("touch_0.1", "ask_heavy"), panel[panel.pressure <= -0.5], 0.1, 0
    yield ("touch_0.1", "other"), panel[panel.pressure.abs() < 0.5], 0.1, 0
    for year, group in panel.groupby("year"):
        yield ("years_0.1", str(year)), group, 0.1, 0


def _touch(panel, fees, baseline):
    out = {}
    for path, rows, size, floor in _touch_cases(panel):
        reference = baseline
        for part in path:
            reference = reference[part]
        result = quotes.summarize(rows, sorted({25, 90, *fees}), size, minimum=floor)
        net = result.pop("fees_bp")
        if {**result, "fees_bp": {key: net[key] for key in ("25", "90")}} != reference:
            raise ValueError(f"Coinbase touch baseline changed at {path}")
        out["/".join(path)] = {
            **{
                k: result[k]
                for k in (
                    "slots",
                    "decisions",
                    "entries",
                    "paired",
                    "unresolved",
                )
            },
            "gross_bp": result.get("gross_bp"),
            "continuous_pairs": result.get("continuous_pairs", 0),
            "fees_bp": {
                str(f): [net[str(f)].get(k) for k in TOUCH_COLUMNS] for f in fees
            },
        }
    if len(out) != 15:
        raise ValueError("incomplete Coinbase quote cases")
    return out


def run(schedules: dict[str, dict[str, int]]) -> dict:
    rates = {a: _rates(schedules, a) for a in ("SOL", "ZEC")}
    manifest = json.loads(quotes.SOURCES.read_bytes())
    baseline = json.loads(
        quotes.SOURCES.with_name("quote_replication.json").read_bytes()
    )
    return {
        "fee_key": "One-way bp. Values are round-trip bp. Spread included. Only the explicit depth stress adds 2 bp per side.",
        "depth_columns": list(DEPTH_COLUMNS),
        "touch_columns": list(TOUCH_COLUMNS),
        "depth_zec": _depth(rates["ZEC"]),
        "touch": {
            asset: _touch(
                _panel(asset, manifest),
                fees,
                baseline["markets"][f"coinbase/{asset}-USD"],
            )
            for asset, fees in rates.items()
        },
    }
