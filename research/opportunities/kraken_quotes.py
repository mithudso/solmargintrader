"""Kraken spot touch replays using Tardis first-of-month archives.

--check verifies the saved sample offline. --fetch retrieves only its pinned
objects and checks them. --resume also requests outstanding dates and prints
an expanded report for review. No credentials or order entry.
"""

from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from . import quote_replication as quotes
from .fee_books import _touch_cases
from .venue_repricing import KRAKEN

OUTPUT = quotes.SOURCES.with_name("kraken_quotes.json")
ASSETS = ("SOL", "ZEC")
FEES = tuple(rate for _, rate in KRAKEN)
DELAYS = (0, 1, 5)


def inventory():
    for day in pd.date_range("2023-01-01", "2025-12-01", freq="MS", tz="UTC"):
        for asset in ASSETS:
            yield f"kraken/quotes/{day:%Y/%m/%d}/{asset}-USD.csv.gz", (asset, day)


def acquire(pins, *, resume=False):
    """Preserve every prior pin and leave absent dates explicit."""
    if set(pins) != dict(inventory()).keys():
        raise ValueError("changed Kraken quote inventory")
    result = dict(pins)
    for key, pin in pins.items():
        if pin is not None or resume:
            digest = quotes.acquire(key)
            if pin is not None and pin != digest:
                raise ValueError(f"changed Kraken archive {key}")
            result[key] = digest
    return result


def tape(key, pin, asset, start):
    # Tardis uses SOL-USD in the filename but SOL/USD inside Kraken CSVs.
    path = quotes.verified(quotes.CACHE / "tardis" / key, pin)
    frame = pd.read_csv(path, dtype={"exchange": "category", "symbol": "category"})
    t = frame.local_timestamp
    if (
        frame.empty
        or not frame.exchange.eq("kraken").all()
        or not frame.symbol.eq(f"{asset}/USD").all()
        or not pd.api.types.is_integer_dtype(t)
        or not pd.api.types.is_integer_dtype(frame.timestamp)
        or not t.is_monotonic_increasing
        or t.iat[0] < start
        or t.iat[-1] >= start + 86400 * quotes.SECOND
    ):
        raise ValueError(f"invalid Kraken receipt stream {key}")
    return frame


def daily(frame, day):
    at = day.value // 1000 + np.arange(5, 86400, 40) * quotes.SECOND
    return {
        delay: quotes.paths(frame, at, delay, 30, []).assign(year=day.year)
        for delay in DELAYS
    }


def cases(panels):
    for delay in DELAYS:
        panel = pd.concat(panels[delay], ignore_index=True)
        for path, rows, size, floor in _touch_cases(panel):
            if delay != 1 and path[0] != "units":
                continue
            row = quotes.summarize(rows, FEES, size, minimum=floor)
            fees = row.pop("fees_bp")
            for metric in (
                "paired_mean_bp",
                "adverse_per_slot_bp",
                "continuous_mean_bp",
                "without_two_best_bp",
            ):
                row[metric] = [fees[str(bp)].get(metric) for bp in FEES]
            yield f"delay_{delay}/{'/'.join(path)}", row


def report(pins):
    if set(pins) != dict(inventory()).keys():
        raise ValueError("changed Kraken quote inventory")
    markets = {}
    for asset in ASSETS:
        panels = {d: [] for d in DELAYS}
        dates = []
        for key, (symbol, day) in inventory():
            if symbol != asset or pins[key] is None:
                continue
            frame = tape(key, pins[key], asset, day.value // 1000)
            dates.append(str(day.date()))
            for delay, paths in daily(frame, day).items():
                panels[delay].append(paths)
        if not dates:
            raise ValueError(f"no {asset} quotes")
        markets[asset] = {"dates": dates, "cases": dict(cases(panels))}
    return {
        "base_url": quotes.BASE,
        "sha256": pins,
        "expected_days": len(pins),
        "scored_days": sum(d is not None for d in pins.values()),
        "complete": all(pins.values()),
        "scope": "Kraken USD spot, first UTC day of each month in 2023-25. Null hashes denote unobserved dates, excluded from all results. The two markets may cover different days.",
        "execution": "Last receipt by decision, entry and exit, at most two seconds old. Decision every 40 seconds starting at 00:00:05 UTC. Entry delay in seconds, hold 30 seconds. Cross displayed size at ask then bid. No extra spread, queue, depth, venue minimum or guaranteed fills.",
        "fee_bp_per_side_in_array_order": FEES,
        "basis": "Return arrays use fixed taker tiers in order. Means condition on paired slots. Adverse returns per scheduled slot lose the full outlay on an unresolved entry and earn zero on a skip.",
        "markets": markets,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    saved = json.loads(OUTPUT.read_bytes())
    pins = saved["sha256"]
    if args.fetch or args.resume:
        pins = acquire(pins, resume=args.resume)
    result = report(pins)
    payload = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
    if args.resume:
        print(payload)
    elif json.loads(payload) != saved:
        parser.error("Kraken quotes changed")
    else:
        print(f"Kraken quotes reproduced {result['scored_days']}/{len(pins)} days")


if __name__ == "__main__":
    main()
