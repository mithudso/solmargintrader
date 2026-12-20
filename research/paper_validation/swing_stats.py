"""Summarize one frozen swing replay. Each return is percent of one stake.

Paired diagnostics use the common complete opportunities, including overlap.
Independent books reject signals through the close receipt. A missing path
reserves the full observation window and contributes no fabricated return.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections.abc import Iterable
from pathlib import Path

import numpy as np

HOUR = 3_600_000
RESERVE = 75_000
SEED = 20261220
DRAWS = 10_000
SYMBOLS = ("BTC", "ETH", "SOL", "ZEC")
STEPS = (3, 5, 10, 20)
EXPLORATORY = ("close5", "close10", "halfLeverage")
BOOKS = (
    "follow",
    "fade",
    "opposite",
    "fadeOpposite",
    "slip",
    "fast",
    "slow",
    *EXPLORATORY,
)
POLICIES = (*BOOKS, "perfect")
PAIRS = (
    ("follow", "fade"),
    ("opposite", "follow"),
    ("fadeOpposite", "fade"),
    *((name, "follow") for name in EXPLORATORY),
)
LABELS = (None, "Higher", "Lower", "Equal")


def validate(row: dict) -> None:
    """Refuse partial policy joins and impossible entries before comparison."""
    at, confirmed, received = row["at"], row["confirmedAt"], row["receivedAt"]
    if not (
        row["symbol"] in SYMBOLS
        and row["bp"] in STEPS
        and row["kind"] in ("high", "low")
        and row["comparison"] in LABELS
        and row["priorComparison"] in LABELS
        and all(type(x) is int for x in (at, confirmed, received))
        and 0 <= at < confirmed <= received
    ):
        raise ValueError("Invalid swing key, label or clock")
    for name in POLICIES:
        trade = row[name]
        if (trade is None) != (row["follow"] is None):
            raise ValueError("Partial match")
        if trade is None:
            continue
        decision = at if name == "perfect" else received
        delay = 1000 if name == "fast" else 5000 if name == "slow" else 2000
        net = trade["net"]
        if not (
            type(net) in (float, int)
            and math.isfinite(net)
            and net >= -100
            and trade["bust"] in (0, 1)
            and (net == -100) == bool(trade["bust"])
            and type(trade["entryMs"]) is int
            and type(trade["endMs"]) is int
            and decision + delay
            <= trade["entryMs"]
            <= trade["endMs"]
            <= received + RESERVE
        ):
            raise ValueError(f"Invalid {name} clock or payoff")


def labels(row: dict) -> dict:
    """Only the last two confirmed comparisons contribute to direction."""
    kind, current, prior = row["kind"], row["comparison"], row["priorComparison"]
    lag = row["receivedAt"] - row["at"]
    if current is None or prior is None:
        structure = alignment = "unknown"
    elif current == prior and current != "Equal":
        rising = current == "Higher"
        structure = "HH_HL" if rising else "LH_LL"
        alignment = "trend" if rising == (kind == "low") else "countertrend"
    else:
        structure = alignment = "mixed"
    return {
        "side": kind,
        "lag": "le3" if lag <= 3000 else "3to6" if lag <= 6000 else "gt6",
        "comparison": current or "unknown",
        "structure": structure,
        "alignment": alignment,
    }


def observations(rows: Iterable[dict]) -> dict:
    """Keep independent chronological state even for interleaved markets."""
    previous, blocked, groups = {}, {}, {bp: [] for bp in STEPS}
    for row in rows:
        validate(row)
        market = row["symbol"], row["bp"]
        received = row["receivedAt"]
        last, receipt = previous.get(market, (-1, -1))
        if row["confirmedAt"] <= last or received < receipt:
            raise ValueError("Duplicate or unordered swing")
        previous[market] = row["confirmedAt"], received
        free = set()
        for name in BOOKS:
            key = market, name
            if received <= blocked.get(key, -1):
                continue
            free.add(name)
            trade = row[name]
            blocked[key] = received + RESERVE if trade is None else trade["endMs"]
        groups[row["bp"]].append(
            {
                **labels(row),
                "symbol": market[0],
                "hour": received // HOUR,
                "lag_ms": received - row["at"],
                "duration_ms": row["durationMs"],
                "leg_bp": None if row["legBp"] is None else abs(row["legBp"]),
                "free": free,
                "net": None
                if row["follow"] is None
                else {k: row[k]["net"] for k in POLICIES},
            }
        )
    return groups


def average(values: np.ndarray) -> float | None:
    return float(values.mean()) if values.size else None


def describe(values: list[float]) -> dict:
    x = np.asarray(values, dtype=float)
    return {
        "n": len(x),
        "mean": average(x),
        "median": float(np.median(x)) if len(x) else None,
        "max": float(x.max()) if len(x) else None,
    }


def summary(net: np.ndarray) -> dict:
    return {
        "n": len(net),
        "mean": average(net),
        "median": float(np.median(net)) if len(net) else None,
        "win_share": average(net > 0),
        "bust_share": average(net == -100),
        "without_two": average(np.sort(net)[:-2]),
    }


def bounds(nets: dict[str, np.ndarray]) -> dict:
    """Hindsight ceilings require a trade on every matched event, even a loss."""
    follow = nets["follow"]
    gain = average(np.maximum(follow, 0))
    loss = average(np.maximum(-follow, 0))
    return {
        "best_follow_exit": average(np.maximum(follow, nets["opposite"])),
        "best_direction": average(np.maximum(follow, nets["fade"])),
        "best_both": average(np.maximum.reduce([nets[key] for key in BOOKS[:4]])),
        "gain_points": gain,
        "loss_points": loss,
        "loss_reduction": max(0.0, 1 - gain / loss)
        if loss and gain is not None
        else None,
    }


def paired(hours: np.ndarray, delta: np.ndarray) -> dict:
    """Jointly draw entire UTC hours across assets. Weight by pair count."""
    unique, index, count = np.unique(hours, return_inverse=True, return_counts=True)
    interval = None
    if len(unique) >= 2:
        total = np.bincount(index, weights=delta)
        rng = np.random.default_rng(SEED)
        select = rng.integers(len(unique), size=(DRAWS, len(unique)))
        means = total[select].sum(axis=1) / count[select].sum(axis=1)
        interval = np.percentile(means, [2.5, 97.5]).tolist()
    return {
        "n": len(delta),
        "mean": average(delta),
        "blocks": len(unique),
        "interval": interval,
    }


def cohort(rows: list[dict], *, detail: bool = True) -> dict:
    matched = [r for r in rows if r["net"] is not None]
    policies = POLICIES if detail else BOOKS[:4]
    nets = {k: np.array([r["net"][k] for r in matched], dtype=float) for k in policies}
    result = {
        "signals": len(rows),
        "matched": len(matched),
        "incomplete": len(rows) - len(matched),
        "events": {k: summary(net) for k, net in nets.items()},
        "measurements": {
            k: describe([r[k] for r in rows if r[k] is not None])
            for k in ("lag_ms", "leg_bp", "duration_ms")
        },
    }
    if not detail:
        return result
    result["bounds"] = bounds(nets)
    result["books"] = {}
    for key in BOOKS:
        available = sum(key in r["free"] for r in rows)
        net = nets[key][np.array([key in r["free"] for r in matched], dtype=bool)]
        missing = available - len(net)
        result["books"][key] = {
            **summary(net),
            "skipped_busy": len(rows) - available,
            "missing": missing,
            # Only known pass decisions can contribute cash returns.
            "per_signal": float(net.sum() / len(rows))
            if rows and not missing
            else None,
            "per_matched": float(net.sum() / len(matched)) if matched else None,
        }
    hours = np.array([r["hour"] for r in matched])
    result["pairs"] = {
        f"{a}_minus_{b}": paired(hours, nets[a] - nets[b]) for a, b in PAIRS
    }
    for field in ("side", "lag", "comparison", "structure", "alignment"):
        result[field] = {
            label: cohort([r for r in rows if r[field] == label], detail=False)
            for label in sorted({r[field] for r in rows})
        }
    return result


def report(rows: Iterable[dict]) -> dict:
    groups = observations(rows)
    return {
        "schema": 1,
        "unit": "percent of independent stake",
        "cash": 0,
        "exploratory": list(EXPLORATORY),
        "bootstrap": {
            "draws": DRAWS,
            "seed": SEED,
            "block": "UTC receipt hour",
            "percentiles": [2.5, 97.5],
        },
        "notes": [
            "Events and pairs include overlap and are diagnostic. Perfect uses hindsight.",
            "Bounds use hindsight over the stated menus with mandatory entries. They are never executable.",
            "Loss_reduction is the fraction of follow losses to remove for break-even if every gain stays.",
            "Books are independent per policy, asset and threshold, pooled by entry count.",
            "An unresolved idle entry reserves 75 seconds and makes per_signal unknown.",
            "Per_matched includes cash on busy signals among matched opportunities only.",
            "Lag is pivot publication through confirmation receipt. Leg magnitude is absolute.",
        ],
        "thresholds": {
            str(bp): {
                "ALL": cohort(group),
                **{
                    symbol: cohort([r for r in group if r["symbol"] == symbol])
                    for symbol in SYMBOLS
                },
            }
            for bp, group in groups.items()
        },
    }


def run(source: Path, output: Path) -> None:
    digest = hashlib.sha256()

    def events() -> Iterable[dict]:
        with gzip.open(source, "rb") as stream:
            for line in stream:
                digest.update(line)
                yield json.loads(line)

    data = report(events())
    data["rowsSha256"] = digest.hexdigest()
    payload = json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":"))
    with output.open("x", encoding="utf-8") as stream:
        stream.write(payload + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.input, args.output)
