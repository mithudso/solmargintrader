"""Checksum-verified public market inputs for the opportunity frontier."""

import hashlib
import io
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

ROOT = "https://data.binance.vision/data/"
CACHE = Path.home() / ".cache/solmargintrader/opportunity-frontier"
MANIFEST = Path(__file__).resolve().parents[1] / "results/frontier_sources.json"
ASSETS = ("BTC", "ETH", "SOL", "ZEC")
BOOKS = ("SOL", "ZEC")


def keys():
    for asset in ASSETS:
        for month in pd.period_range("2021-01", "2025-12", freq="M"):
            yield f"spot/monthly/klines/{asset}USDT/1d/{asset}USDT-1d-{month}.zip"
    for asset in BOOKS:
        for month in pd.period_range("2024-01", "2024-12", freq="M"):
            yield f"futures/um/monthly/klines/{asset}USDT/5m/{asset}USDT-5m-{month}.zip"
        for day in pd.date_range("2024-01-01", "2024-12-31"):
            yield f"futures/um/daily/bookDepth/{asset}USDT/{asset}USDT-bookDepth-{day.date()}.zip"


def download(path):
    for attempt in range(4):
        try:
            with urlopen(
                Request(
                    ROOT + path, headers={"User-Agent": "solmargintrader-research/1.0"}
                ),
                timeout=30,
            ) as response:
                return response.read()
        except OSError as error:
            if attempt == 3 or getattr(error, "code", None) in (403, 404, 418, 429):
                raise
            time.sleep(2**attempt)


def acquire(key):
    try:
        return verified(key)
    except OSError as error:
        if "bookDepth" in key and getattr(error, "code", None) == 404:
            return None
        raise


def verified(key):
    dest = CACHE / key
    check = dest.with_suffix(".zip.CHECKSUM")
    digest = (
        (check.read_bytes() if check.exists() else download(key + ".CHECKSUM"))
        .decode()
        .split()[0]
    )
    raw = dest.read_bytes() if dest.exists() else download(key)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"checksum mismatch {key}")
    dest.parent.mkdir(exist_ok=True, parents=True)
    if not dest.exists():
        dest.write_bytes(raw)
    if not check.exists():
        check.write_text(digest)
    return digest


def read(key, digest):
    raw = (CACHE / key).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"revised input {key}")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        (name,) = z.namelist()
        data = z.read(name)
    if "bookDepth" in key:
        return pd.read_csv(io.BytesIO(data))
    return pd.read_csv(
        io.BytesIO(data),
        header=None,
        skiprows=int(not data[:1].isdigit()),
        usecols=range(6),
        names=["ts", "open", "high", "low", "close", "volume"],
    )


if __name__ == "__main__":
    paths = list(keys())
    with ThreadPoolExecutor(max_workers=4) as pool:
        index = dict(zip(paths, pool.map(acquire, paths), strict=True))
    if MANIFEST.exists() and json.loads(MANIFEST.read_text()) != index:
        raise ValueError("source inventory changed")
    print(json.dumps(index, indent=2))
