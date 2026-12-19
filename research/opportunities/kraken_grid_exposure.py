"""Exploratory exposure diagnostics on the completed maker grid study."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from itertools import groupby
from math import fsum
from operator import itemgetter
from pathlib import Path
from statistics import median

from .kraken_grid_followups import cases
from .kraken_grid_plan import SPACING_BP, TARGET_BP
from .kraken_grid_replay import sha

USD = 10_000
DISCOUNTS = (0, 1, 5)


def _units(value: str) -> int:
    amount = Decimal(value) * USD
    if not amount.is_finite() or amount != int(amount):
        raise ValueError("invalid cash precision")
    return int(amount)


def _exposure(pairs: list[tuple[dict, dict]]) -> dict:
    """Compare grids and their actual reserve-matched holds on equal terms."""
    wins = dict.fromkeys(DISCOUNTS, 0)
    fills = marks = robust = 0
    signed = []
    hours = []
    trapped = []
    for row, hold in pairs:
        if (
            hold["strategy"] != "hold"
            or any(
                row[k] != hold[k]
                for k in ("model", "window", "assets", "reserve_usd", "initial_usd")
            )
            or row["stale_end"] != "False"
            or hold["stale_end"] != "False"
        ):
            raise ValueError("stale or mismatched control")
        n, total = int(row["markout_count"]), int(row["fills"])
        if not 0 <= n <= total:
            raise ValueError("invalid markout count")
        if n:
            signed.append(float(row["markout_bp"]) * n)
        marks += n
        fills += total
        hours.append(int(row["underwater_hours"]))
        trapped.append(float(row["trapped_usd"]))
        passed = True
        for pct in wins:
            grid = float(row["equity_usd"]) - pct / 100 * float(row["inventory_usd"])
            kept = float(hold["equity_usd"]) - pct / 100 * float(hold["inventory_usd"])
            better = grid > max(float(row["initial_usd"]), kept)
            wins[pct] += better
            passed &= better
        robust += passed
    return {
        "grids": len(pairs),
        "fills": fills,
        "markout_count": marks,
        "markout_bp": round(fsum(signed) / marks, 6) if marks else None,
        "median_underwater_hours": median(hours),
        "median_trapped_usd": round(median(trapped), 4),
        "with_trapped_basis": sum(x > 0 for x in trapped),
        "beats_both_by_discount_pct": {str(k): v for k, v in wins.items()},
        "beats_both_at_all_discounts": robust,
    }


def _portfolio(row: dict, records: Iterable[str]) -> dict:
    """Check actual fill order and also all purchases before any same-hour sale."""
    coins = set(row["assets"].split("+"))
    cash = low = first = _units(row["initial_usd"])
    reserve = _units(row["reserve_usd"])
    buys = count = fees = buy_hours = joint_hours = peak = simultaneous = 0
    last = 0
    for hour, group in groupby(
        (line.split(maxsplit=12) for line in records), key=lambda parts: int(parts[0])
    ):
        if hour <= last:
            raise ValueError("non-increasing fill hour")
        last = hour
        entry = cash
        spent = 0
        bought = set()
        for parts in group:
            coin, side = parts[1:3]
            gross, fee = map(int, parts[6:8])
            if coin not in coins or side not in ("B", "S") or gross <= 0 or fee < 0:
                raise ValueError("invalid portfolio fill")
            fees += fee
            count += 1
            if side == "B":
                buys += 1
                bought.add(coin)
                cash -= gross + fee
                spent += gross + fee
            else:
                cash += gross - fee
            if cash < reserve:
                raise ValueError("reserve breached during fills")
            low = min(low, cash)
        first = min(first, entry - spent)
        buy_hours += bool(bought)
        if len(bought) >= 2:
            joint_hours += 1
            peak = max(peak, spent)
            simultaneous = max(simultaneous, len(bought))
    if (cash, fees, count, buys) != (
        _units(row["cash_usd"]),
        _units(row["fees_usd"]),
        int(row["fills"]),
        int(row["buys"]),
    ):
        raise ValueError("unreconciled portfolio fills")
    return {
        "buy_hours": buy_hours,
        "joint_hours": joint_hours,
        "max_coins": simultaneous,
        "peak_joint_usd": peak / USD,
        "cash_above_reserve_usd": (low - reserve) / USD,
        "buys_first_above_reserve_usd": (first - reserve) / USD,
    }


def _portfolios(study: Path, groups: dict) -> list[dict]:
    portfolios = defaultdict(dict)
    for (window, arm), rows in sorted(groups.items()):
        pending = {r["case_id"]: r for r in rows if "+" in r["assets"]}
        path = study / f"{window}-{arm}-fills.txt.gz"
        with gzip.open(path, "rt", encoding="ascii") as log:
            entries = (line.split(" ", 1) for line in log)
            for key, chunk in groupby(entries, itemgetter(0)):
                if key in pending:
                    row = pending.pop(key)
                    _record(portfolios, row, (line for _, line in chunk))
        for row in pending.values():
            _record(portfolios, row, ())
    result = []
    for (window, arm, model, market), cells in sorted(portfolios.items()):
        values = list(cells.values())
        peaks = [cells[g, s]["peak_joint_usd"] for g in SPACING_BP for s in TARGET_BP]
        result.append(
            {
                "window": window,
                "treatment": arm,
                "model": model,
                "market": market,
                "grids": len(values),
                "buy_hours": sum(x["buy_hours"] for x in values),
                "joint_hours": sum(x["joint_hours"] for x in values),
                "joint_grids": sum(x["joint_hours"] > 0 for x in values),
                "max_coins": max(x["max_coins"] for x in values),
                "min_above_reserve_usd": min(
                    x["cash_above_reserve_usd"] for x in values
                ),
                "min_buys_first_above_reserve_usd": min(
                    x["buys_first_above_reserve_usd"] for x in values
                ),
                "median_peak_joint_usd": round(median(peaks), 4),
                "max_peak_joint_usd": max(peaks),
                "peak_joint_usd": peaks,
            }
        )
    return result


def _record(portfolios: dict, row: dict, records: Iterable[str]) -> None:
    key = (row["window"], row["treatment"], row["model"], row["universe"])
    cell = int(row["spacing_bp"]), int(row["target_bp"])
    if cell in portfolios[key]:
        raise ValueError("repeated portfolio log")
    portfolios[key][cell] = _portfolio(row, records)


def analyze(study: Path) -> dict:
    accounts = study / "accounts.csv"
    digest = sha(accounts)
    if (
        json.loads((study / "summary.json").read_text())["hashes"]["accounts.csv"]
        != digest
    ):
        raise ValueError("account digest mismatch")
    expected = {r["case_id"]: r for r in cases()}
    groups = defaultdict(list)
    controls = {}
    with accounts.open(newline="") as f:
        for row in csv.DictReader(f):
            spec = expected.pop(row["case_id"], None)
            if not spec or any(
                row[k] != str(spec[k])
                for k in (
                    "strategy",
                    "treatment",
                    "window",
                    "model",
                    "assets",
                    "universe",
                    "initial_usd",
                    "reserve_usd",
                )
            ):
                raise ValueError("unregistered or duplicate observation")
            if row["strategy"] == "grid":
                groups[row["window"], row["treatment"]].append(row)
            elif row["strategy"] == "hold":
                controls[row["case_id"]] = row
    if expected:
        raise ValueError("incomplete account file")
    scenarios = []
    for (window, arm), rows in sorted(groups.items()):
        for model in ("base", "stress"):
            pairs = [
                (r, controls[r["matched_hold"]]) for r in rows if r["model"] == model
            ]
            scenarios.append(
                {"treatment": arm, "window": window, "model": model, **_exposure(pairs)}
            )
    return {
        "version": "1.0.0",
        "accounts_sha256": digest,
        "method": [
            "Exploratory diagnostics only. Repeated grid cells on common prices are dependent.",
            "Fill-weighted next-hour close versus fill price, positive for favorable moves. Excludes unavailable next closes. Before fees.",
            "Underwater hours count all hourly marks below the running peak. Trapped dollars are remaining cost basis older than 720 hours.",
            "Strict wins over cash and matched hold discount both terminal inventories equally. Actual liquidation prices are unknown.",
            "Multi-coin grids allocate fixed initial budgets to slots and share an account cash floor. Hour counts sum over accounts.",
            "Joint hours have purchases in at least two distinct coins. Peak joint spend includes all purchase fees and ignores offsetting sales. Zero denotes no joint purchases.",
            "Each peak array is ordered by spacing, then target. The buys-first check puts all purchases before sales within each hour.",
        ],
        "spacing_bp": SPACING_BP,
        "target_bp": TARGET_BP,
        "scenarios": scenarios,
        "portfolios": _portfolios(study, groups),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = analyze(args.study)
    with args.out.open("x") as f:
        json.dump(report, f, allow_nan=False, separators=(",", ":"))
        f.write("\n")
    print(
        len(report["scenarios"]),
        "scenarios",
        len(report["portfolios"]),
        "portfolio groups",
    )


if __name__ == "__main__":
    main()
