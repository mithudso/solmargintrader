"""Frozen maker-grid selection and paired evaluation intervals, using account marks only."""

from __future__ import annotations

import math
from datetime import date
from itertools import product

import numpy as np

from . import kraken_grid_plan as plan

MODELS = ("base", "stress")
GATES = ("fresh", "gain", "hold", "drawdown", "cycles", "years", "neighbors")
UNIVERSES = tuple(name for name in plan.MARKETS if name != "ZEC")
START = plan.INITIAL_USD


def _index(rows: list[dict]) -> tuple[str, dict[str, dict]]:
    """Refuse mixed windows, incomplete control sets and accidentally duplicated runs."""
    if len({row["window"] for row in rows}) != 1:
        raise ValueError("expected a single complete window")
    window = rows[0]["window"]
    by_id = {row["case_id"]: row for row in rows}
    expected = {p["case_id"] for p in plan.cases() if p["window"] == window}
    if len(by_id) != len(rows) or by_id.keys() != expected:
        raise ValueError("incomplete or duplicate grid cases")
    for key, row in by_id.items():
        metrics = (
            row["equity_usd"],
            row["haircut_usd"],
            row["max_drawdown_pct"],
            row["cycles"],
            row["positive_years"],
            row["fills_per_day"],
        )
        if not all(math.isfinite(x) and x >= 0 for x in metrics):
            raise ValueError(f"invalid account metrics for {key}")
    cash = by_id[f"{window}-cash"]
    if cash["equity_usd"] != START or cash["haircut_usd"] != START:
        raise ValueError("cash control drift")
    return window, by_id


def _neighbors(g: int, s: int) -> list[str]:
    """Adjacency is by index on the irregular axes. Corners have two neighbors."""
    i, j = plan.SPACING_BP.index(g), plan.TARGET_BP.index(s)
    return [
        f"g{plan.SPACING_BP[x]}-s{plan.TARGET_BP[y]}"
        for x, y in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1))
        if 0 <= x < len(plan.SPACING_BP) and 0 <= y < len(plan.TARGET_BP)
    ]


def _candidate(by_id: dict, window: str, name: str, g: int, s: int) -> dict:
    adjacent = _neighbors(g, s)
    result = {
        "id": f"{name}-g{g}-s{s}",
        "universe": name,
        "spacing_bp": g,
        "target_bp": s,
        "neighbor_count": len(adjacent),
    }
    reasons = []
    excesses = []
    for model in MODELS:
        prefix = f"{window}-{name}-{model}-"
        cell, hold = by_id[f"{prefix}g{g}-s{s}"], by_id[prefix + "hold"]
        neighbors = [by_id[prefix + suffix] for suffix in adjacent]
        positive = sum(
            r["equity_usd"] > START and not r["stale_end"] for r in neighbors
        )
        fresh = not (cell["stale_end"] or hold["stale_end"])
        end, benchmark = cell["haircut_usd"], hold["haircut_usd"]
        if fresh:
            excesses.append((end - max(benchmark, START)) * 100 / START)
        gates = {
            "fresh": fresh,
            "gain": end > START,
            "hold": end > benchmark,
            "drawdown": cell["max_drawdown_pct"] <= 25,
            "cycles": cell["cycles"] >= 30,
            "years": cell["positive_years"] >= 2,
            "neighbors": positive * 2 > len(adjacent),
        }
        for gate, passed in gates.items():
            if not passed:
                reasons.append(f"{model}_{gate}")
            result[gate] = result.get(gate, True) and bool(passed)
        result[f"{model}_positive_neighbors"] = int(positive)
        result[f"{model}_excess_pct"] = excesses[-1] if fresh else None
        result[f"{model}_dd_pct"] = cell["max_drawdown_pct"]
        result[f"{model}_fills_per_day"] = cell["fills_per_day"]
    result.update(
        worst_excess_pct=min(excesses) if result["fresh"] else None,
        worst_dd_pct=max(result[f"{m}_dd_pct"] for m in MODELS),
        frequent=all(result[f"{m}_fills_per_day"] >= 2 for m in MODELS),
        reasons=",".join(reasons),
        passes=not reasons,
    )
    return result


def screen(rows: list[dict]) -> dict:
    """Return both-model diagnostics for one window. Only development can select."""
    window, by_id = _index(rows)
    candidates = [
        _candidate(by_id, window, universe, g, s)
        for universe, g, s in product(UNIVERSES, plan.SPACING_BP, plan.TARGET_BP)
    ]
    counts = {
        gate: sum(c[gate] for c in candidates)
        for gate in (*GATES, "frequent", "passes")
    }
    counts["candidates"] = len(candidates)
    shortlist = []
    if window == "development":
        survivors = sorted(
            (c for c in candidates if c["passes"]),
            key=lambda c: (-c["worst_excess_pct"], c["worst_dd_pct"], c["id"]),
        )
        selected = set()
        for c in survivors:
            if c["universe"] not in selected:
                selected.add(c["universe"])
                shortlist.append(c["id"])
                if len(shortlist) == 3:
                    break
    return {
        "window": window,
        "shortlist": shortlist,
        "candidates": candidates,
        "counts": counts,
    }


def intervals(daily: dict[str, list[float]], ids: list[str]) -> list[dict]:
    """Percentile intervals for cumulative return spreads in percentage points.

    Sample overlapping, non-wrapping 14-day blocks of paired daily returns.
    The same block starts apply to all accounts. Truncate only the final block.
    """
    if not ids:
        return []
    valid = {
        f"{name}-g{g}-s{s}"
        for name, g, s in product(UNIVERSES, plan.SPACING_BP, plan.TARGET_BP)
    }
    if (
        len(ids) > 3
        or not valid.issuperset(ids)
        or len({key.split("-")[0] for key in ids}) != len(ids)
    ):
        raise ValueError("invalid frozen grid shortlist")
    start, end = map(date.fromisoformat, plan.WINDOWS["evaluation"])
    n = (end - start).days
    block = 14
    starts = np.random.default_rng(20261219).integers(
        0, n - block + 1, size=(10000, math.ceil(n / block))
    )
    stops = starts + block
    stops[:, -1] -= starts.shape[1] * block - n

    def samples(key: str) -> tuple[float, np.ndarray]:
        values = np.asarray(daily[key], dtype=float)
        if values.shape != (n,) or not np.all(np.isfinite(values) & (values > 0)):
            raise ValueError(f"incomplete daily equity for {key}")
        # Endpoint ratios compound within blocks while preserving all intervening days.
        logs = np.log(np.r_[START, values])
        changes = (logs[stops] - logs[starts]).sum(axis=1)
        return float(values[-1] / START - 1), np.expm1(changes)

    if "evaluation-cash" in daily and list(daily["evaluation-cash"]) != [START] * n:
        raise ValueError("cash control drift")
    output = []
    for identifier, model in product(ids, MODELS):
        name, setting = identifier.split("-", 1)
        prefix = f"evaluation-{name}-{model}-"
        observed, draws = samples(prefix + setting)
        for control in ("cash", "hold"):
            benchmark, paired = (
                samples(prefix + "hold") if control == "hold" else (0, 0)
            )
            lo, hi = np.percentile((draws - paired) * 100, [2.5, 97.5])
            output.append(
                {
                    "id": identifier,
                    "model": model,
                    "control": control,
                    "excess_pct": (observed - benchmark) * 100,
                    "lower_pct": float(lo),
                    "upper_pct": float(hi),
                    "crosses_zero": bool(lo <= 0 <= hi),
                }
            )
    return output
