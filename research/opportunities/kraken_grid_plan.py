"""Enumerate the offline Kraken maker grid study. No replay, orders or account access."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from collections.abc import Iterator
from itertools import product
from pathlib import Path
from typing import NamedTuple
from zipfile import ZipFile

import pandas as pd

from . import kraken_data
from . import kraken_turnover as fees

VERSION = "1.0.0"
ARCHIVE_SHA = "a90618256bfde69b59fb4bb57eab4ac640afc39a04554bf084f2e89524bd739c"
INITIAL_USD = 2500
RESERVE_USD = 250
SLOTS = 3
SPACING_BP = (25, 50, 75, 100, 150, 200, 300, 500)
TARGET_BP = (25, 50, 60, 75, 80, 81, 100, 125, 150, 200, 300, 500)
PRIMARY = ("BTC", "ETH", "SOL", "ADA", "BCH", "DOT", "LINK", "LTC", "XRP")
MARKETS = {coin: (coin,) for coin in (*PRIMARY, "ZEC")}
MARKETS.update(majors=PRIMARY[:3], broad=PRIMARY)
WINDOWS = {
    "development": ("2022-01-01", "2025-01-01"),
    "evaluation": ("2025-01-01", "2026-10-01"),
}


class Terms(NamedTuple):
    tick_usd: str
    min_base: str
    cost_decimals: int


# Public Kraken CLI 0.6.0 pairs snapshot, 2026-12-19. Decimal strings preserve ticks.
TERMS = {
    "ADA": Terms("0.000001", "20", 6),
    "BCH": Terms("0.01", "0.018", 6),
    "BTC": Terms("0.1", "0.00006", 5),
    "DOT": Terms("0.0001", "3.9", 5),
    "ETH": Terms("0.01", "0.002", 5),
    "LINK": Terms("0.00001", "0.35", 6),
    "LTC": Terms("0.01", "0.08", 5),
    "SOL": Terms("0.01", "0.05", 5),
    "XRP": Terms("0.00001", "4", 8),
    "ZEC": Terms("0.01", "0.004", 5),
}


class Execution(NamedTuple):
    strict_through_bp: int
    max_original_leg_pct: int
    pair_volume_cap_bp: int


MODELS = {
    "optimistic": Execution(0, 100, 100),
    "base": Execution(5, 100, 100),
    "stress": Execution(20, 50, 10),
}


def cases() -> Iterator[dict]:
    """A row represents a fresh account. Cash has no market or fill assumptions."""
    for window, (start, end) in WINDOWS.items():
        common = {
            "version": VERSION,
            "window": window,
            "start_utc": start,
            "end_exclusive_utc": end,
            "initial_usd": INITIAL_USD,
            "reserve_usd": RESERVE_USD,
            "forced_exit": False,
        }
        yield dict(
            **common,
            case_id=f"{window}-cash",
            strategy="cash",
            universe="cash",
            assets="",
            model="none",
            scope="control",
            order_type="none",
            post_only=False,
            slots_per_pair=0,
            spacing_bp=None,
            target_bp=None,
            **dict.fromkeys(Execution._fields),
        )
        for (name, assets), (model, execution) in product(
            MARKETS.items(), MODELS.items()
        ):
            key = f"{window}-{name}-{model}"
            account = dict(
                **common,
                universe=name,
                assets="+".join(assets),
                model=model,
                order_type="limit",
                post_only=True,
                **execution._asdict(),
            )
            yield dict(
                **account,
                case_id=f"{key}-hold",
                strategy="hold",
                scope="control",
                slots_per_pair=1,
                spacing_bp=None,
                target_bp=None,
            )
            for spacing, target in product(SPACING_BP, TARGET_BP):
                yield dict(
                    **account,
                    case_id=f"{key}-g{spacing}-s{target}",
                    strategy="grid",
                    scope="sensitivity" if name == "ZEC" else "primary",
                    slots_per_pair=SLOTS,
                    spacing_bp=spacing,
                    target_bp=target,
                )


def coverage(archive: Path) -> dict:
    """Count observed hours, never impute. The archive stays outside the repository."""
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA:
            raise ValueError("unexpected Kraken hourly archive")
    source = kraken_data.SOURCES
    pins = {
        **json.loads(source.read_bytes()),
        **json.loads(source.with_name("btc_filter_sources.json").read_bytes()),
    }
    hours = {}
    with ZipFile(archive) as z:
        for coin in TERMS:
            member = ("XBT" if coin == "BTC" else coin) + "USD_60.csv"
            raw = kraken_data.checked(z.read("kraken-2026q3/" + member), pins[member])
            times = pd.read_csv(io.BytesIO(raw), header=None, usecols=[0])[0]
            if (
                not times.is_monotonic_increasing
                or not times.is_unique
                or (times % 3600 != 0).any()
            ):
                raise ValueError(f"invalid hourly clock for {coin}")
            hours[coin] = pd.to_datetime(times, unit="s", utc=True)
    report = {}
    for window, (start, end) in WINDOWS.items():
        clock = pd.date_range(start, end, freq="h", inclusive="left", tz="UTC")
        common = clock
        for coin in PRIMARY:
            common = common.intersection(hours[coin])
        report[window] = {
            "expected": len(clock),
            "all_nine": len(common),
            "missing": {c: len(clock.difference(h)) for c, h in hours.items()},
        }
    return report


def manifest() -> dict:
    counts = Counter(row["strategy"] for row in cases())
    return {
        "version": VERSION,
        "status": "design_only",
        "archive_sha256": ARCHIVE_SHA,
        "counts": dict(counts),
        "total_accounts": counts.total(),
        "spacing_bp": SPACING_BP,
        "target_bp": TARGET_BP,
        "windows_utc_end_exclusive": WINDOWS,
        "markets": MARKETS,
        "sensitivity_only": ["ZEC"],
        "execution": {key: value._asdict() for key, value in MODELS.items()},
        "account": {
            "initial_usd": INITIAL_USD,
            "reserve_usd": RESERVE_USD,
            "grid_slots_per_pair": SLOTS,
            "leverage": 1,
            "interval_hours": 1,
            "post_only": True,
            "forced_exit": False,
        },
        "rules": {
            "anchor_reset_steps_when_flat": 3,
            "ask_buffer_bp": 15,
            "hold_bid_offset_bp": 15,
            "max_order_hours": 1,
            "earliest_child_delay_hours": 1,
            "terminal_inventory": "mark_only",
            "tier_update": "prior_completed_hours",
        },
        "pairs": {coin: terms._asdict() for coin, terms in TERMS.items()},
        "minimum_usd": "0.50",
        "quantity_decimals": 8,
        "fees_as_of": "2026-12-18",
        "rolling_hours": 720,
        "kraken_plus_waiver": False,
        "tiers": [
            {
                "prior_volume_usd": volume,
                "eligible_assets_usd": assets,
                "maker_bp": maker,
            }
            for (volume, _), assets, maker in zip(
                fees.KRAKEN, fees.ASSETS, fees.MAKER, strict=True
            )
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--csv", action="store_true", help="print one row per planned account"
    )
    group.add_argument(
        "--history", type=Path, help="include verified hourly archive coverage"
    )
    args = parser.parse_args()
    if args.csv:
        rows = cases()
        first = next(rows)
        writer = csv.DictWriter(sys.stdout, fieldnames=list(first), lineterminator="\n")
        writer.writeheader()
        writer.writerow(first)
        writer.writerows(rows)
        return
    plan = manifest()
    if args.history:
        plan["coverage"] = coverage(args.history)
    print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    main()
