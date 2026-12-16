"""Measure displayed taker costs on the pinned Coinbase ZEC-USD receipt tape.

One hypothetical long every 40 seconds. Buy on the first quote
at or after decision + delay. Sell on the first quote at or after decision +
30 seconds + delay, never bridging a gap. The two-second tolerance is the
archive sampling constraint. Neither order latency nor fills were observed.
"""

from __future__ import annotations

import argparse
import io
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

import numpy as np

from .microstructure_study import ARCHIVE, MANIFEST, NS, QUANTITY, _score, _verified

FEES_BP = (0, 10, 25, 40, 60, 90, 120)
SIZES = (0.01, QUANTITY, 1.0)
DELAYS = (0, 1, 5)
BP = 10_000
REPORT = Path(__file__).resolve().parents[1] / "results/cost_validation.json"


def _vwap(levels: np.ndarray, amount: float) -> float | None:
    # A 0.1 order must clear exactly 0.01 + 0.09 displayed, without
    # silently tolerating a real shortfall at the last recorded level.
    left, cost = Decimal(str(amount)), 0.0
    for price, size in levels:
        available = Decimal(str(size))
        if available >= left:
            return float((cost + price * float(left)) / amount)
        cost += price * size
        left -= available
    return None


def _leg(book: np.ndarray, buy: bool, amount: float, reference: float) -> dict | None:
    """Use one denominator so movement + spread + book walk = shortfall."""
    side = book[int(buy)]
    vwap = _vwap(side, amount)
    if vwap is None:
        return None
    sign = 1 if buy else -1
    mid = float(book[:, 0, 0].mean())
    touch, depth = side[0]
    scale = sign * BP / reference
    return {
        "vwap": vwap,
        "touch_zec": float(depth),
        "move_bp": scale * (mid - reference),
        "half_spread_bp": scale * (touch - mid),
        "walk_bp": scale * (vwap - touch),
        "cross_bp": scale * (vwap - mid),
        "shortfall_bp": scale * (vwap - reference),
    }


def _events(times, books, info, amount, delay):
    """Yield the entry condition and either a rejection reason or a paired mark."""
    segment = np.r_[0, np.cumsum(np.diff(times) > 2 * NS)]

    def observed(deadline, start=None):
        i = int(np.searchsorted(times, deadline))
        if i == len(times) or times[i] > deadline + 2 * NS:
            return None
        first = i if start is None else start
        if segment[first] != segment[i] or any(
            a <= times[i] and b >= times[first] for a, b, _ in info["gaps"]
        ):
            return None
        return i

    for clock in range(info["start_ns"], info["end_ns"] - 40 * NS + 1, 40 * NS):
        i = observed(clock)
        if i is None:
            yield None, "no_decision_quote"
            continue
        bid, ask = books[i, :, 0, 1]
        imbalance = (bid - ask) / (bid + ask)
        group = (
            "bid_heavy"
            if imbalance >= 0.5
            else "ask_heavy"
            if imbalance <= -0.5
            else "other"
        )
        j = observed(times[i] + delay * NS, i)
        if j is None:
            yield group, "entry_gap"
            continue
        initial = float(books[i, :, 0, 0].mean())
        buy = _leg(books[j], True, amount, initial)
        if buy is None:
            yield group, "insufficient_ask"
            continue
        deadline = times[i] + 30 * NS
        ref, k = observed(deadline, i), observed(deadline + delay * NS, i)
        if ref is None or k is None:
            yield group, "unresolved_exit_gap"
            continue
        final = float(books[ref, :, 0, 0].mean())
        sell = _leg(books[k], False, amount, final)
        if sell is None:
            yield group, "unresolved_exit_depth"
            continue
        yield (
            group,
            {
                "buy": buy,
                "sell": sell,
                "entry_elapsed_s": (times[j] - times[i]) / NS,
                "exit_elapsed_s": (times[k] - deadline) / NS,
                "exit_reference_wait_s": (times[ref] - deadline) / NS,
                "mid_ratio": final / initial,
                "book_ratio": sell["vwap"] / buy["vwap"],
            },
        )


def _distribution(values) -> dict:
    a = np.asarray(values, dtype=float)
    return {
        "mean": float(a.mean()),
        "p50": float(np.median(a)),
        "p90": float(np.quantile(a, 0.90)),
        "p99": float(np.quantile(a, 0.99)),
    }


def _fee_row(gross_ratio, mid_ratio, fee_bp, completed, unresolved, decisions) -> dict:
    """Separate a mid-price approximation from book replay and extra stress."""
    f, s = fee_bp / BP, 2 / BP
    fee_factor = (1 - f) / (1 + f)
    net = BP * (gross_ratio * fee_factor - 1)
    stress = fee_factor * (1 - s) / (1 + s)
    additive = (1 - f - s) / (1 + f + s)
    return {
        "book_net_bp": net,
        "book_net_adverse_bp_per_slot": (net * completed - BP * unresolved) / decisions,
        "book_extra_2bp_stress_net_bp": BP * (gross_ratio * stress - 1),
        "mid_additive_2bp_net_bp": BP * (mid_ratio * additive - 1),
        "mid_sequential_2bp_net_bp": BP * (mid_ratio * stress - 1),
    }


def _summarize(events) -> dict:
    rejected = Counter(row for row in events if isinstance(row, str))
    rows = [row for row in events if isinstance(row, dict)]
    summary = {"slots": len(events), "completed": len(rows), "excluded": dict(rejected)}
    unresolved = rejected["unresolved_exit_depth"] + rejected["unresolved_exit_gap"]
    if not rows:
        summary["adverse_bp_per_slot"] = (
            -BP * unresolved / len(events) if events else None
        )
        return summary
    gross, mid = (
        float(np.mean([r[key] for r in rows])) for key in ("book_ratio", "mid_ratio")
    )
    summary.update(
        gross_bp=BP * (gross - 1),
        # Solve mean gross * (1-f)/(1+f) = 1. A negative value needs a rebate.
        break_even_fee_per_side_bp=BP * (gross - 1) / (gross + 1),
        net_by_fee_per_side_bp={
            str(fee): _fee_row(gross, mid, fee, len(rows), unresolved, len(events))
            for fee in FEES_BP
        },
        timing={
            key: _distribution([r[key] for r in rows])
            for key in ("entry_elapsed_s", "exit_elapsed_s", "exit_reference_wait_s")
        },
    )
    for side in ("buy", "sell"):
        stats = {}
        for key in (
            "touch_zec",
            "move_bp",
            "half_spread_bp",
            "walk_bp",
            "cross_bp",
            "shortfall_bp",
        ):
            values = np.array([r[side][key] for r in rows])
            stats[key] = _distribution(values)
            if key in ("shortfall_bp", "cross_bp"):
                stats[key]["fraction_over_2bp"] = float(np.mean(values > 2))
        summary[side] = stats
    return summary


def score(times, books, info) -> dict:
    # Use the original validation and independently reconcile its baseline
    # counts and P&L before accepting the new decomposition.
    old = _score(times, books, info)
    scenarios = {}
    for amount in SIZES:
        for delay in DELAYS:
            pairs = list(_events(times, books, info, amount, delay))
            cases = {"all": _summarize([r for _, r in pairs])}
            if amount == QUANTITY and delay == 1:
                for group, prior in old["long_markouts"].items():
                    row = _summarize([r for g, r in pairs if g == group])
                    if (
                        row["completed"] != prior["completed"]
                        or row["excluded"] != prior["excluded"]
                    ):
                        raise ValueError("baseline coverage differs")
                    if row["completed"]:
                        for key, net in prior["net_bp_by_fee_per_side"].items():
                            measured = row["net_by_fee_per_side_bp"][key][
                                "book_extra_2bp_stress_net_bp"
                            ]
                            if abs(measured - net) > 1e-8:
                                raise ValueError("baseline P&L differs")
                    cases[group] = row
            scenarios[f"{amount}zec_{delay}s"] = cases
    return scenarios


def run(directory: Path = ARCHIVE) -> dict:
    manifest = json.loads(MANIFEST.read_bytes())
    info = json.loads(_verified(directory, "capture.json", manifest))
    if (
        info["tape_sha256"] != manifest["artifacts"]["tape.npz"]
        or info["wal_sha256"] != manifest["capture_sha256"]
    ):
        raise ValueError("inconsistent depth provenance")
    with np.load(
        io.BytesIO(_verified(directory, "tape.npz", manifest)), allow_pickle=False
    ) as tape:
        results = score(tape["quote_ns"], tape["books"], info)
    return {
        "venue": "Coinbase ZEC-USD",
        "scope": "Historical displayed quote replay only. No observed fills, order delays, account tier or market response.",
        "tape_sha256": info["tape_sha256"],
        "capture_metadata_sha256": manifest["artifacts"]["capture.json"],
        "wal_sha256": manifest["capture_sha256"],
        "start_ns": info["start_ns"],
        "end_ns": info["end_ns"],
        "quotes": info["quote_samples"],
        "taker_fee_scenarios_bp_per_side": list(FEES_BP),
        "accounting": "Fees apply on both notionals. Book net includes crossing but no extra slippage. Stress adds two basis points per side. Adverse means use zero for rejected entries and total loss for unresolved exits.",
        "reference": "Entry decision midpoint and first midpoint received at or after 30 s. Signed midpoint drift, half spread and VWAP walk sum to shortfall in each reference's basis points.",
        "stride_s": 40,
        "horizon_s": 30,
        "max_wait_s": 2,
        "scenarios": results,
    }


def _rounded(report):
    if isinstance(report, dict):
        return {name: _rounded(value) for name, value in report.items()}
    return (
        round(float(report), 8) if isinstance(report, (float, np.floating)) else report
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depth", type=Path, default=ARCHIVE)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        payload = json.dumps(
            _rounded(run(args.depth)), sort_keys=True, indent=2, allow_nan=False
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.check:
        if json.loads(payload) != json.loads(REPORT.read_bytes()):
            parser.error("cost report changed")
        print("Coinbase displayed cost scenarios reproduced")
    else:
        print(payload)


if __name__ == "__main__":
    main()
