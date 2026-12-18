"""Offline historical tests. No downloads or interaction with funded accounts."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from contextlib import nullcontext
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import (
    btc_filter,
    daily_signals,
    derivative_trial,
    kraken_data,
    market_archive,
    market_signals,
    shock_paths,
    signal_receipts,
)
from .kraken_replay import rounded
from .signal_portfolio import combine, score

OUTPUT = btc_filter.SOURCES.with_name("signal_suite.json")
DATES = (("2022-01-01", "2025-12-31"), ("2026-01-01", "2026-09-30"))


def histories():
    daily = {}
    for asset in ("BTC", *daily_signals.PEERS):
        manifest = (
            btc_filter.SOURCES if asset in btc_filter.EXTRA else kraken_data.SOURCES
        )
        daily[asset] = kraken_data.load(asset, 1440, manifest=manifest).loc[
            "2021":"2026-09-30"
        ]
    clocks = pd.date_range("2021-10-01", "2026-09-30 23:00", freq="h", tz="UTC")
    sol = kraken_data.load("SOL", 60, manifest=btc_filter.SOURCES)
    hourly = pd.DataFrame(
        {
            "sol": sol.close,
            "sol_open": sol.open,
            "btc": kraken_data.load("BTC", 60).close,
        },
        index=clocks,
    )
    closes = pd.DataFrame({k: v.close for k, v in daily.items()})
    opens = pd.DataFrame({k: v.open for k, v in daily.items() if k != "BTC"})
    return closes, opens, hourly


def kraken(first, last, closes, opens, hourly, book=None):
    day, dd = daily_signals.build(closes.loc[:last], first=first)
    hour, hd = shock_paths.build(hourly.loc[:last], first=first)
    hour["calibrated_stop"], hd["stop_calibration"] = shock_paths.calibrated_stop(
        hourly.loc[:last], first
    )
    day, hour = day.loc[first:], hour.loc[first:]
    if book is not None and not book.currency.eq("USD").all():
        raise ValueError("combined gate requires SOL/USD on the same market")
    gate = market_signals.liquidity_gate(book) if book is not None else None
    both, coverage = combine(hour, day, gate)
    arms = hour.drop(columns=["defense_trigger", "defense_shock"]).join(both)
    pairs = {
        "round_trip": ["round_strength", "round_all"],
        "second": ["second_simple"],
        "defense": ["stop", "trend", "calibrated_stop"],
        "without_book": ["round_trip"],
    }
    if coverage["book_observations"]:
        pairs["combined"] = ["without_book", "round_trip"]
    else:
        arms = arms.drop(columns="combined")
    return {
        "last": last,
        "hourly": score(hourly.loc[first:last, ["sol_open"]], arms, pairs),
        "daily": score(
            opens.loc[first:last],
            day.drop(columns="leaders"),
            {"durable": ["buffer", "btc"], "persist": ["rotate", "six"]},
        ),
        "missing_bars": hourly.loc[first:last].isna().sum().to_dict(),
        "combination": coverage,
        "hour_events": hd,
        "day_events": dd,
    }


def metrics(raw):
    with ZipFile(io.BytesIO(raw)) as archive:
        (member,) = archive.infolist()
        if member.file_size > 10_000_000:
            raise ValueError("unexpected metrics archive")
        table = pd.read_csv(io.BytesIO(archive.read(member)))
    if not table.symbol.eq("SOLUSDT").all():
        raise ValueError("unexpected open interest market")
    table.index = pd.to_datetime(table.create_time, utc=True)
    return table.sum_open_interest


def binance_inputs(source):
    """Use only pinned source members. Accept a cache directory or its private ZIP."""
    log = pd.read_csv(derivative_trial.SOURCE_LOG)
    if (
        list(log[["kind", "period", "url"]].itertuples(index=False, name=None))
        != derivative_trial.sources()
    ):
        raise ValueError("changed source coverage")
    groups = {"metrics": [], "fast": []}
    with nullcontext(None) if source.is_dir() else ZipFile(source) as pack:
        for row in log.itertuples():
            if row.kind not in groups:
                continue
            name = f"{row.kind}-{row.period}.zip"
            raw = (
                pack.read("market-cache/" + name)
                if pack
                else (source / name).read_bytes()
            )
            if len(raw) != row.bytes or hashlib.sha256(raw).hexdigest() != row.sha256:
                raise ValueError(f"changed input {name}")
            groups[row.kind].append(
                metrics(raw)
                if row.kind == "metrics"
                else derivative_trial._decode(raw, "fast")
            )
    inventory = json.loads(market_archive.MANIFEST.read_bytes())
    parts = []
    for m in range(1, 13):
        key = f"futures/um/monthly/klines/SOLUSDT/5m/SOLUSDT-5m-2024-{m:02d}.zip"
        data = market_archive.read(key, inventory[key])
        data.index = pd.to_datetime(data.ts, unit="ms", utc=True)
        parts.append(data.close)
    time = pd.date_range(
        "2024-01-01", "2025-01-01", inclusive="left", tz="UTC", freq="5min"
    )
    spot = pd.concat(groups["fast"]).reindex(time)
    # Use the sample timestamped at bar OPEN, one full bar before decision.
    oi = pd.concat(groups["metrics"]).reindex(time)
    panel = pd.DataFrame(
        {"spot": spot.close, "perp": pd.concat(parts).reindex(time), "oi": oi}
    )
    panel.index += pd.Timedelta(minutes=5)
    return panel, spot[["open"]]


def takeover(source):
    panel, opens = binance_inputs(source)
    flags = market_signals.premium_signals(panel)
    entry = flags.drop(columns="jump")
    targets = entry.rolling(48, min_periods=1).max()
    # Convert decision-time labels back to the originating bar. delay=2 is
    # the open five minutes after the decision, never the jump price.
    targets.index = opens.index
    return {
        "events": flags.sum().to_dict(),
        "missing": panel.isna().sum().to_dict(),
        "unusable": (~np.isfinite(panel) | panel.le(0)).sum().to_dict(),
        "portfolio": score(
            opens,
            targets,
            {"takeover": ["momentum", "retreat", "compression"]},
            delay=2,
        ),
    }


def run(source, receipts=None):
    pins = (
        kraken_data.SOURCES,
        btc_filter.SOURCES,
        derivative_trial.SOURCE_LOG,
        market_archive.MANIFEST,
    )
    inputs = histories()
    data = {
        "inventories": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in pins
        },
        "kraken": {a: kraken(a, b, *inputs) for a, b in DATES},
        "unavailable": {
            "6": "no continuous fixed-size two-way quotes",
            "7": "no synchronized routes with pool identities",
            "8": "no executable quote replay",
            "combined": "missing liquidity gate",
        },
    }
    if source:
        data["binance_2024"] = takeover(source)
    if receipts:
        data["receipt_sample"] = signal_receipts.run(receipts)
    return rounded(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--derivatives", type=Path, help="2024 daily metrics and fast archives"
    )
    parser.add_argument("--receipts", type=Path, help="pinned first-day sample")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = run(args.derivatives, args.receipts)
    if args.check:
        expected = json.loads(OUTPUT.read_bytes())
        if not args.derivatives:
            expected.pop("binance_2024")
        if not args.receipts:
            expected.pop("receipt_sample")
        if expected != result:
            raise SystemExit("signal suite differs from committed results")
        print("Verified:", ", ".join(result))
    else:
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
