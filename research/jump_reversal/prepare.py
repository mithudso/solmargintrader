"""Extract receipt-time features without copying venue trade IDs or wallet data."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from . import micro, venues
from .replay import load_events

COINS = ("ZEC", "BTC", "SOL", "ETH")


def extract(args, *, allow_quiet=False):
    root, symbol, end_hour, out = args
    events, meta = load_events(root, symbol, end_hour)
    if events.empty:
        if allow_quiet:
            return symbol, meta
        raise ValueError(f"No eligible events for {symbol}")
    clocks = events[
        [
            "at",
            "received",
            "decision",
            "prev_at",
            "sign",
            "bp",
            "price",
            "start",
            "decision_at",
            "decision_price",
        ]
    ].copy()
    data = pd.concat(
        [
            events,
            micro.features(root, symbol, clocks, end_hour),
            venues.features(root, symbol, clocks, end_hour),
        ],
        axis=1,
    )
    data.insert(0, "symbol", symbol)
    path = out / f"{symbol}.csv.gz"
    data.to_csv(path, index=False, compression={"method": "gzip", "mtime": 0})
    meta["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    print(symbol, meta, flush=True)
    return symbol, meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--end-hour", default="20261220T09")
    parser.add_argument("--workers", type=int, choices=[1, 2, 3, 4], default=1)
    args = parser.parse_args()
    hour = datetime.strptime(args.end_hour, "%Y%m%dT%H").replace(tzinfo=UTC)
    if hour >= datetime.now(UTC).replace(minute=0, second=0, microsecond=0):
        parser.error("Select closed hours only")
    args.output.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        symbols = dict(
            pool.map(
                extract, [(args.root, c, args.end_hour, args.output) for c in COINS]
            )
        )
    (args.output / "sample.json").write_text(
        json.dumps({"end_hour": args.end_hour, "assets": symbols}, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
