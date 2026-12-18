"""Offline extensions to eight signal experiments and the short-veto study."""

from __future__ import annotations

import argparse
import hashlib
import json
from itertools import combinations
from math import prod

import numpy as np
import pandas as pd

from . import (
    daily_signals,
    kraken_data,
    leadership_transfer,
    premium_transfer,
    rejected_shorts,
    shock_transfer,
    signal_portfolio,
    signal_suite,
)
from .btc_rules import _daily
from .kraken_replay import rounded

OUTPUT = signal_suite.OUTPUT.with_name("signal_transfer.json")


def decisions(btc, first, last):
    """Compare seven flat future closes with a gap cutoff fitted before each signal."""
    _daily(btc.index)
    if not (np.isfinite(btc) & btc.gt(0)).all():
        raise ValueError("incomplete BTC history")
    mean = btc.rolling(200).mean()
    up = btc.gt(mean) & btc.le(mean).shift(fill_value=False)
    gaps = ((btc - mean) / mean)[up]
    stress = daily_signals._stress_gap(btc, mean)[up]
    accepted = stress.gt(1e-12)
    rows = []
    for t, gap in gaps.loc[first:last].items():
        prior = gaps.index < t
        cutoff = daily_signals._buffer(gaps[prior], int(accepted[prior].sum()))
        if cutoff is None:
            raise ValueError("need earlier crossings to calibrate the control")
        rows.append(
            {
                "date": str(t.date()),
                "past_crossings": int(prior.sum()),
                "gap": gap,
                "minimum_projected_gap": stress[t],
                "cutoff": cutoff,
                "veto": bool(not accepted[t]),
                "buffer_veto": bool(gap <= cutoff),
            }
        )
    return rows


def returns(rows, excluded):
    """Compound nonoverlapping completed spells. Never recapitalize a failed short."""
    long = prod(1 + r["long"] for i, r in enumerate(rows) if i not in excluded)
    shorts = [r["short"] for i, r in enumerate(rows) if i in excluded]
    short = None if None in shorts else prod(1 + v for v in shorts)
    return {
        "long": long - 1,
        "short": None if short is None else short - 1,
        "switch": None if short is None else long * short - 1,
    }


def census(rows):
    """Exact historical ordering at the observed veto count, no exchangeability claim."""
    selected = {i for i, r in enumerate(rows) if r["veto"]}
    count = len(selected)
    buffer = {i for i, r in enumerate(rows) if r["buffer_veto"]}
    smallest = set(sorted(range(len(rows)), key=lambda i: rows[i]["gap"])[:count])
    observed = returns(rows, selected)
    out = {
        "durability": observed,
        "expanding_gap": returns(rows, buffer),
        "gap_disagreements": len(selected ^ buffer),
        "expanding_vetoes": len(buffer),
        "hindsight_smallest": returns(rows, smallest),
        "hindsight_veto_overlap": len(selected & smallest),
        "vetoes": count,
        "crossings": len(rows),
        "ordering": None,
    }
    if count == 0 or count == len(rows):
        return out
    # Duration is known only at exit. Use this second ordering to diagnose
    # exposure differences after the fact, never to make a decision.
    days = sum(rows[i]["days"] for i in selected)
    alternatives, matched = [], []
    common = selected.copy()
    for subset in combinations(range(len(rows)), count):
        values = returns(rows, set(subset))
        alternatives.append(values)
        if sum(rows[i]["days"] for i in subset) == days:
            matched.append(values)
            common.intersection_update(subset)
    out["veto_days"] = days
    out["shared_spell_indices"] = sorted(common)
    out["ordering"] = _ordering(alternatives, observed)
    out["same_days_ordering"] = _ordering(matched, observed)
    return out


def _ordering(alternatives, observed):
    stats = {}
    for arm, value in observed.items():
        finite = [a[arm] for a in alternatives if a[arm] is not None]
        stats[arm] = {
            "sets": len(alternatives),
            "equity_exhausted": len(alternatives) - len(finite),
            "finite_median": float(np.median(finite)) if finite else None,
            "positive": sum(bool(v > 0) for v in finite),
            "tied": None if value is None else sum(bool(v == value) for v in finite),
            "at_least_observed": None
            if value is None
            else sum(bool(v >= value) for v in finite),
        }
    return stats


def daily(btc, opens, first, last):
    flags = rejected_shorts.crossovers(btc, first, last)
    book = opens.loc[first:last]
    if not book.index.equals(flags.index) or book.isna().any().any():
        raise ValueError("incomplete daily basket")
    rows = decisions(btc, first, last)
    _, _, (entries, exits, spells, _) = signal_portfolio.path(book, flags["all"], 82, 1)
    for row, a, b, gain in zip(rows, entries, exits, spells, strict=True):
        if (
            row["date"] != str(book.index[a - 1].date())
            or row["veto"] != flags.veto.iloc[a - 1]
        ):
            raise ValueError("crossing does not match a filled spell")
        # Run every short separately so an exhausted selection never supplies
        # cash to a later spell. The signal ends before the cover open.
        signal = pd.Series(False, index=book.index)
        signal.iloc[a - 1 : b - 1] = True
        scenario = rejected_shorts.short(book, signal)
        row.update(
            entry=str(book.index[a].date()),
            exit=str(book.index[b].date()),
            days=int(b - a),
            long=gain,
            short=scenario["net"],
            short_status=scenario["status"],
        )
    stats = census(rows)
    # Check against continuous replays before interpreting subset products.
    actual_long = signal_portfolio.path(book, flags.long, 82, 1)[0]["net"]
    actual_short = rejected_shorts.short(book, flags.veto)["net"]
    for key, actual in (("long", actual_long), ("short", actual_short)):
        replay = stats["durability"][key]
        if (actual is None) != (replay is None) or (
            actual is not None and not np.isclose(replay, actual, rtol=0, atol=1e-12)
        ):
            raise ValueError("episode product differs from full replay")
    return {"last": last, "spells": rows, **stats}


def daily_panel(btc, opens, start, end):
    result = daily(btc, opens, start, end)
    # Sensitivity to using only the original 2021-onward calibration history.
    later = decisions(btc.loc["2021":], start, end)
    skipped = set()
    for i, (row, decision) in enumerate(zip(result["spells"], later, strict=True)):
        if (row["date"], row["veto"]) != (decision["date"], decision["veto"]):
            raise ValueError("inconsistent crossover dates or durability")
        row["cutoff_from_2021"] = decision["cutoff"]
        row["buffer_veto_from_2021"] = decision["buffer_veto"]
        if decision["buffer_veto"]:
            skipped.add(i)
    result["expanding_gap_from_2021"] = {
        "vetoes": len(skipped),
        **returns(result["spells"], skipped),
    }
    return result


def run():
    # Last missing UTC day in the pinned BTC archive is 2014-12-25.
    btc = kraken_data.load("BTC", 1440).close.loc["2014-12-26":]
    _, opens, _ = signal_suite.histories()
    return rounded(
        {
            "daily": {
                start: daily_panel(btc, opens, start, end)
                for start, end in signal_suite.DATES
            },
            "hourly": shock_transfer.run(),
            "leadership": leadership_transfer.run(),
            "premium_manifest_sha256": hashlib.sha256(
                premium_transfer.MANIFEST.read_bytes()
            ).hexdigest(),
            "premium": premium_transfer.run(),
            "unavailable": {
                "6": "no continuous week of timestamped spot depth",
                "7": "no simultaneous identified route histories",
                "8": "no paired quotes with source and receipt times",
                "combined": "no historical liquidity gate",
            },
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--fetch",
        action="store_true",
        help="download and verify the pinned Binance archive only",
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="compare offline replay to the saved results",
    )
    args = parser.parse_args()
    if args.fetch:
        print(f"Verified {len(premium_transfer.fetch())} public archives")
        return
    result = run()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("transfer results differ from committed observations")
        print(
            "Verified gap, short, hourly, leadership, combination and premium results"
        )
    else:
        print(json.dumps(result, allow_nan=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
