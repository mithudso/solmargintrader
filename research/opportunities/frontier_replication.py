"""Disjoint archive checks for the BTC variance and depth findings."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .frontier import forecasts, intervals, order_books
from .market_archive import MANIFEST, acquire, keys, read
from .replay import validate

EXTRA = MANIFEST.with_name("frontier_extra_sources.json")


def inventory():
    for month in pd.period_range("2018-01", "2020-12", freq="M"):
        yield f"spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-{month}.zip"
    for year in (2023, 2025):
        for k in keys():
            if k.startswith("futures/") and "2024-02-29" not in k:
                yield k.replace("2024-", f"{year}-")


def prior_variance(index):
    btc = pd.concat([read(k, v) for k, v in index.items() if k.startswith("spot/")])
    btc.index = pd.to_datetime(btc.pop("ts"), unit="ms", utc=True)
    if not btc.index.equals(pd.date_range("2018", "2021", inclusive="left", tz="UTC")):
        raise ValueError("BTC dates")
    validate(btc)
    pred = forecasts(btc.close)
    y = np.log(btc.close).diff().pow(2).shift(-1)
    score = np.log(pred) + pred.rdiv(y, axis=0)
    diff = (score.ewma - score.month).loc["2018-12-31":].iloc[:-1]
    return {str(n): intervals({"BTC": diff.to_numpy()}, n)["BTC"] for n in (7, 30, 90)}


def run():
    index = json.loads(EXTRA.read_text())
    if list(index) != list(inventory()):
        raise ValueError("incomplete replication inventory")
    return {
        "BTC": prior_variance(index),
        "books": {
            str(y): order_books({k: v for k, v in index.items() if f"-{y}-" in k}, y)
            for y in (2023, 2025)
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        paths = list(inventory())
        with ThreadPoolExecutor(max_workers=4) as pool:
            data = dict(zip(paths, pool.map(acquire, paths), strict=True))
        if EXTRA.exists() and json.loads(EXTRA.read_text()) != data:
            raise ValueError("replication inputs changed")
        print(json.dumps(data, indent=2))
    else:
        print(json.dumps(run(), indent=2, allow_nan=False))
