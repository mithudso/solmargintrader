"""Check whether intraday BTC variance changes the daily forecast ranking."""

import argparse
import json

import numpy as np
import pandas as pd

from .frontier import candles, forecasts, intervals
from .market_archive import MANIFEST, acquire, read

SOURCE = MANIFEST.with_name("frontier_intraday_sources.json")


def inventory():
    return [
        f"spot/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-{m}.zip"
        for m in pd.period_range("2022-01", "2025-12", freq="M")
    ]


def realized(frame):
    t = frame.pop("ts")
    frame.index = pd.to_datetime(t.where(t < 10**14, t // 1000), unit="ms", utc=True)
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("invalid intraday timestamps")
    grid = pd.date_range("2022", "2026", freq="5min", inclusive="left", tz="UTC")
    if not frame.index.isin(grid).all():
        raise ValueError("off-grid prices")
    f = frame.reindex(grid)
    price = f.close.where(f.volume.gt(0) & f.close.gt(0))
    squared = np.log(price).diff().pow(2)
    # Use the first open for each day's first five-minute return.
    first = f.index == f.index.normalize()
    squared.loc[first] = (
        np.log(price[first] / f.open[first].where(f.open[first] > 0)) ** 2
    )
    return squared.resample("D").sum(min_count=288)


def run():
    index = json.loads(SOURCE.read_text())
    if list(index) != inventory():
        raise ValueError("intraday manifest mismatch")
    observed = realized(pd.concat([read(k, v) for k, v in index.items()]))
    btc = candles(json.loads(MANIFEST.read_text()), "BTC")
    p = forecasts(btc.close).shift(1).loc[observed.index]
    score = np.log(p) + p.rdiv(observed, axis=0)
    diff = (score.ewma - score.month).dropna()
    if len(diff) < 0.95 * len(observed):
        raise ValueError("sparse intraday data")
    return {
        "days": len(diff),
        "missing": [str(d.date()) for d in observed.index[observed.isna()]],
        "mean_by_year": diff.groupby(diff.index.year).mean().to_dict(),
        "paired": {
            str(b): intervals({"BTC": diff.to_numpy()}, b)["BTC"] for b in (7, 30, 90)
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        data = {k: acquire(k) for k in inventory()}
        if SOURCE.exists() and json.loads(SOURCE.read_text()) != data:
            raise ValueError("changed intraday data")
        print(json.dumps(data, indent=2))
    else:
        print(json.dumps(run(), indent=2, allow_nan=False))
