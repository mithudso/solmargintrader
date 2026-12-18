"""Additional independent calendar replays for the SOL spot takeover test."""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from . import market_archive, market_signals, signal_portfolio, signal_suite

YEARS = (2023, 2025)
MANIFEST = signal_suite.OUTPUT.with_name("signal_transfer_sources.json")
BAR = pd.Timedelta(minutes=5)


def sources(year):
    for month in pd.period_range(f"{year}-01", f"{year}-12", freq="M"):
        for venue in ("spot", "futures/um"):
            yield f"{venue}/monthly/klines/SOLUSDT/5m/SOLUSDT-5m-{month}.zip"
    for day in pd.date_range(f"{year}-01-01", f"{year}-12-31"):
        yield f"futures/um/daily/metrics/SOLUSDT/SOLUSDT-metrics-{day.date()}.zip"


def fetch():
    keys = [k for y in YEARS for k in sources(y)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        hashes = dict(zip(keys, pool.map(market_archive.verified, keys), strict=True))
    if MANIFEST.exists() and hashes != json.loads(MANIFEST.read_bytes()):
        raise ValueError("changed source inventory")
    return hashes


def _check_clock(index, period):
    if (
        not index.is_unique
        or not len(index)
        or not (index.floor(BAR) == index).all()
        or not (
            index.strftime("%Y-%m-%d" if len(period) == 10 else "%Y-%m") == period
        ).all()
    ):
        raise ValueError(f"invalid source timestamps for {period}")


def _bars(frame, period):
    unit = "us" if frame.ts.iloc[0] >= 10**15 else "ms"
    result = frame.set_index(pd.to_datetime(frame.ts, utc=True, unit=unit))
    _check_clock(result.index, period)
    return result[["open", "close"]]


def panel(year, inventory):
    spot, perp, interest = [], [], []
    for key in sources(year):
        if "/metrics/" in key:
            raw = (market_archive.CACHE / key).read_bytes()
            if hashlib.sha256(raw).hexdigest() != inventory[key]:
                raise ValueError(f"changed source {key}")
            series = signal_suite.metrics(raw)
            _check_clock(series.index, key[-14:-4])
            interest.append(series)
        else:
            frame = _bars(market_archive.read(key, inventory[key]), key[-11:-4])
            (spot if key.startswith("spot/") else perp).append(frame)
    grid = pd.date_range(
        f"{year}-01-01", f"{year + 1}-01-01", freq=BAR, tz="UTC", inclusive="left"
    )
    cash = pd.concat(spot).reindex(grid)
    data = pd.DataFrame(
        {"spot": cash.close, "perp": pd.concat(perp).close, "oi": pd.concat(interest)},
        index=grid,
    )
    # The open-interest timestamp precedes the closing decision by five minutes.
    data.index = grid + BAR
    return data, cash[["open"]]


def scenario(data, opens, *, extra_lag=0, require_rising_oi=True):
    if not (opens.index + BAR).equals(data.index) or extra_lag < 0:
        raise ValueError("expected bar opens before decision cuts")
    shifted = data.assign(oi=data.oi.shift(extra_lag))
    flags = market_signals.premium_signals(shifted, require_rising_oi=require_rising_oi)
    targets = flags.drop(columns="jump").rolling(48, min_periods=1).max()
    targets.index = opens.index
    portfolio = signal_portfolio.score(
        opens, targets, {"takeover": ["momentum", "retreat", "compression"]}, delay=2
    )
    for arm, target in targets.items():
        low_cost = signal_portfolio.path(opens, target, 10, 2)[0]
        portfolio["arms"][arm]["ten_bp"] = low_cost["net"]
        portfolio["arms"][arm]["ten_bp_without_best"] = low_cost["without_best"]
    return {
        "events": flags.sum().to_dict(),
        "different_from_momentum": int(flags.takeover.ne(flags.momentum).sum()),
        "takeover_decisions": [t.isoformat() for t in flags.index[flags.takeover]],
        "unusable": (~np.isfinite(shifted) | shifted.le(0)).sum().to_dict(),
        "portfolio": portfolio,
    }


def run():
    inventory = json.loads(MANIFEST.read_bytes())
    if set(inventory) != {k for y in YEARS for k in sources(y)}:
        raise ValueError("unexpected archived inputs")
    result = {}
    for year in YEARS:
        data, opens = panel(year, inventory)
        result[str(year)] = {
            "bars": len(data),
            "missing": data.isna().sum().to_dict(),
            "base": scenario(data, opens),
            "older_oi": scenario(data, opens, extra_lag=1),
            "no_direction_test": scenario(data, opens, require_rising_oi=False),
        }
    return result
