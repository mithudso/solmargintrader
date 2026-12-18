"""Pinned Kraken OHLCVT archive, release generated 2026-10-01.

Fetch only the requested raw DEFLATE streams in the multipart ZIP. The member
ranges come from the central directory plus each ZIP64 local header.
An archive refresh requires new receipts, never a silent substitution.
"""

import argparse
import hashlib
import io
import json
import zlib
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from .market_archive import CACHE, MANIFEST

ROOT = CACHE / "kraken-2026q3"
SOURCES = MANIFEST.with_name("kraken_sources.json")


def checked(data, record):
    if (
        len(data) != record["size"]
        or hashlib.sha256(data).hexdigest() != record["sha256"]
    ):
        raise ValueError("Kraken member changed")
    return data


def download(record):
    start = record["start"]
    length = record["length"]
    span = f"{start}-{start + length - 1}"
    request = Request(
        record["url"],
        headers={
            "Range": f"bytes={span}",
            "User-Agent": "solmargintrader-research/1.0",
        },
    )
    with urlopen(request, timeout=60) as response:
        if response.status != 206 or not response.headers.get(
            "Content-Range", ""
        ).startswith(f"bytes {span}/"):
            raise ValueError("unexpected Kraken range")
        block = response.read(length + 1)
    if (
        len(block) != length
        or hashlib.sha256(block).hexdigest() != record["compressed_sha256"]
    ):
        raise ValueError("changed Kraken archive")
    return checked(zlib.decompress(block, -15), record)


def load(asset, minutes, *, manifest=SOURCES):
    name = f"{'XBT' if asset == 'BTC' else asset}USD_{minutes}.csv"
    record = json.loads(manifest.read_bytes())[name]
    raw = checked((ROOT / name).read_bytes(), record)
    frame = pd.read_csv(io.BytesIO(raw), header=None)
    frame.columns = ["time", "open", "high", "low", "close", "volume", "trades"]
    times = frame.pop("time")
    trades = frame.pop("trades")
    if (
        times.dtype.kind not in "iu"
        or not times.is_monotonic_increasing
        or not times.is_unique
        or (times % (60 * minutes)).any()
        or trades.dtype.kind not in "iu"
        or (trades <= 0).any()
        or not np.isfinite(frame.to_numpy()).all()
    ):
        raise ValueError("invalid Kraken history")
    frame.index = pd.to_datetime(times, unit="s", utc=True)
    return frame


def fetch(manifest=SOURCES):
    """Download missing pinned members only and verify cached bytes."""
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, record in json.loads(manifest.read_bytes()).items():
        path = ROOT / name
        if not path.exists():
            data = download(record)
            with path.open("xb") as out:
                out.write(data)
        checked(path.read_bytes(), record)
        print(name, record["sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", required=True)
    parser.parse_args()
    fetch()
