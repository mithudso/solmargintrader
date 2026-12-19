"""Descriptive, matched-cell statistics for the six Kraken maker grid follow-ups."""

from __future__ import annotations

from itertools import product
from math import isclose, isfinite
from statistics import median

from . import kraken_grid_plan as plan
from .kraken_grid_screen import MODELS, UNIVERSES

TREATMENTS = (
    "reference",
    "inventory",
    "trend",
    "volatility",
    "pool",
    "cash20",
    "cash40",
    "cash60",
    "cash80",
    "specialist",
)
# Selected from history before these follow-ups. Keep all five, even on failure.
ORIGINS = (
    ("BCH", 25, 500),
    ("BCH", 150, 500),
    ("BCH", 200, 125),
    ("BCH", 200, 150),
    ("LINK", 200, 300),
)
SCENARIOS = tuple(product(plan.WINDOWS, MODELS))
DELTAS = {
    "return_pp": "return_pct",
    "drawdown_pp": "max_drawdown_pct",
    "fees_usd": "fees_usd",
    "turnover_usd": "turnover_usd",
    "fills_per_day": "fills_per_day",
    "cycles": "cycles",
    "full_hours": "full_hours",
    "trapped_usd": "trapped_usd",
}


def _index(grids: list[dict]) -> dict:
    index = {}
    for r in grids:
        key = (
            r["treatment"],
            r["window"],
            r["model"],
            r["universe"],
            r["spacing_bp"],
            r["target_bp"],
        )
        if key in index:
            raise ValueError(f"duplicate grid {key}")
        if not all(isfinite(r[k]) for k in (*DELTAS.values(), "hold_pct", "delta_pp")):
            raise ValueError(f"nonfinite grid metric {key}")
        index[key] = r
    return index


def _compare(
    index: dict, treatment: str, scenario: tuple, cell: tuple
) -> tuple[dict, dict]:
    market, spacing, target = cell
    key = (treatment, *scenario, *cell)
    markets = ("BCH", "LINK") if market == "duo" else (market,)
    row = index[key]
    refs = [index["reference", *scenario, name, spacing, target] for name in markets]
    changes = {
        metric: row[field] - sum(r[field] for r in refs) / len(refs)
        for metric, field in DELTAS.items()
    }
    # Changing the cash reserve also changes the hold account's exposure.
    hold_change = row["hold_pct"] - sum(r["hold_pct"] for r in refs) / len(refs)
    changes["hold_adjusted_pp"] = changes["return_pp"] - hold_change
    if not isclose(row["delta_pp"], changes["return_pp"], rel_tol=0, abs_tol=1e-9):
        raise ValueError(f"incorrect reference comparison {key}")
    up = changes["return_pp"] > 0
    dd = changes["drawdown_pp"]
    flags = {
        "higher_return": up,
        "lower_drawdown": dd < 0,
        "higher_return_lower_drawdown": up and dd < 0,
        "higher_return_no_extra_drawdown": up and dd <= 0,
        "beats_cash_and_hold": row["return_pct"] > max(0, row["hold_pct"]),
        "two_fills_per_day": row["fills_per_day"] >= 2,
    }
    return changes, flags


def _counts(flags: list[dict]) -> dict:
    counts = {name: sum(int(row[name]) for row in flags) for name in flags[0]}
    return {
        "n": len(flags),
        **counts,
        "higher_return_lower_drawdown_pct": round(
            100 * counts["higher_return_lower_drawdown"] / len(flags), 6
        ),
    }


def _transfers(index: dict) -> list[dict]:
    """Show the entire cross-transfer matrix in scenario order without reselection."""
    records = []
    for origin, spacing, target in ORIGINS:
        markets = {}
        for market in (*plan.PRIMARY, "duo"):
            treatment = "specialist" if market == "duo" else "reference"
            rows = [
                index[treatment, *scenario, market, spacing, target]
                for scenario in SCENARIOS
            ]
            markets[market] = {
                field: [round(r[field], 6) for r in rows]
                for field in ("return_pct", "hold_pct", "max_drawdown_pct")
            }
            markets[market]["beats_cash_and_hold_all"] = all(
                r["return_pct"] > max(0, r["hold_pct"]) for r in rows
            )
        records.append(
            {
                "origin": origin,
                "spacing_bp": spacing,
                "target_bp": target,
                "markets": markets,
            }
        )
    return records


def summarize(grids: list[dict]) -> dict:
    """Pair by exact market and grid, then intersect flags across all four scenarios.

    The units are complete grid settings. Overlapping markets and related settings
    give correlated observations. No inferential sample size follows from the counts.
    """
    index = _index(grids)
    report = {}
    consistency = {}
    expected = 0
    for treatment in TREATMENTS:
        markets = ("duo",) if treatment == "specialist" else UNIVERSES
        cells = list(product(markets, plan.SPACING_BP, plan.TARGET_BP))
        expected += len(cells) * len(SCENARIOS)
        report[treatment] = {window: {} for window in plan.WINDOWS}
        across = {}
        for window, model in SCENARIOS:
            changes = []
            flags = []
            for cell in cells:
                try:
                    delta, result = _compare(index, treatment, (window, model), cell)
                except KeyError as exc:
                    raise ValueError(f"missing grid {exc}") from exc
                changes.append(delta)
                flags.append(result)
                if cell in across:
                    for key, passed in result.items():
                        across[cell][key] &= passed
                else:
                    across[cell] = result.copy()
            report[treatment][window][model] = {
                **_counts(flags),
                "median_delta": {
                    name: round(median(d[name] for d in changes), 6)
                    for name in changes[0]
                },
            }
        consistency[treatment] = _counts(list(across.values()))
    if len(index) != expected:
        raise ValueError("unexpected grids outside the registered comparisons")
    return {
        "basis": (
            "Each change subtracts the original 10% reserve grid at identical settings. "
            "The duo subtracts the mean of separate BCH and LINK account metrics. "
            "Their mean individual drawdown cannot establish a portfolio drawdown. "
            "Returns include fees and open inventory at the final mark. Each hold uses the same reserve. "
            "The hold-adjusted change subtracts the change in hold return from the change in grid return. "
            "Consistency counts require the same setting to meet the reported condition in all four scenarios."
        ),
        "by_treatment": report,
        "consistency": consistency,
        "transfer_order": [f"{window}/{model}" for window, model in SCENARIOS],
        "transfers": _transfers(index),
    }
