"""Historical replication of the daily EWMA variance comparison.

Use monthly Binance spot bars from the first full year with at least 90
days of daily initialization through 2025. Exclude the entire UTC day when
any 5-minute bar is absent or has zero volume. The earlier period and the
2022-25 replay share no evaluation dates. Neither is an untouched holdout.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from backtester.core.resample import circular_block_indices

from .frontier import forecasts
from .market_archive import ASSETS, MANIFEST, acquire, read
from .paired_study import DRAWS, SEED
from .replay import validate

SOURCE = MANIFEST.with_name("risk_replication_sources.json")
START = {"BTC": 2018, "ETH": 2018, "SOL": 2021, "ZEC": 2020}
STOP = 2026


def inventory() -> list[str]:
    return [
        f"spot/monthly/klines/{asset}USDT/5m/{asset}USDT-5m-{m}.zip"
        for asset in ASSETS
        for m in pd.period_range(f"{START[asset]}-01", "2025-12", freq="M")
    ]


def fetch() -> dict:
    paths = inventory()
    with ThreadPoolExecutor(max_workers=4) as pool:
        data = dict(zip(paths, pool.map(acquire, paths), strict=True))
    if SOURCE.exists() and json.loads(SOURCE.read_bytes()) != data:
        raise ValueError("changed replication sources")
    return data


def _bars(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize milliseconds and post-2024 microseconds without rounding."""
    ts = frame.pop("ts")
    if ts.dtype.kind not in "iu" or (ts <= 0).any():
        raise ValueError("invalid archive timestamp")
    frame.index = pd.to_datetime(ts.where(ts >= 10**14, ts * 1000), unit="us", utc=True)
    if not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("repeated or unordered timestamps")
    return frame


def measure(bars: pd.DataFrame, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Both resolutions require exactly the same 288 valid source bars."""
    expected = pd.date_range(days[0], periods=len(days) * 288, freq="5min", tz="UTC")
    if not bars.index.normalize().isin(days).all() or not bars.index.is_unique:
        raise ValueError("outside period or repeated intraday bar")
    # Two early BTC/ETH dates include a sequence offset by several minutes.
    # Quarantine both dates, even if an exact-grid bar also exists.
    off_grid = bars.index[~bars.index.isin(expected)].normalize().unique()
    if not bars.index.is_monotonic_increasing or not days.equals(expected[::288]):
        raise ValueError("invalid intraday calendar")
    if not np.isfinite(bars.to_numpy()).all() or (bars.volume < 0).any():
        raise ValueError("invalid price or volume")
    tradable = bars.volume > 0
    if (
        (bars.low[tradable] <= 0).any()
        or (bars.low > np.minimum(bars.open, bars.close)).any()
        or (bars.high < np.maximum(bars.open, bars.close)).any()
    ):
        raise ValueError("inconsistent OHLC")
    f = bars.reindex(expected)
    # For a separate thin-market diagnostic, allow only published flat
    # zero-volume bars at the last recorded close. Never create missing bars.
    # Midnight must have a traded open, consistent with the daily candle.
    stable = (
        f.volume.eq(0)
        & f.close.eq(f.close.shift())
        & f.low.eq(f.high)
        & ~f.index.isin(days)
    )
    affected = days.isin(off_grid)
    positive = f.volume.gt(0)
    complete = positive.to_numpy().reshape(-1, 288).all(axis=1) & ~affected
    relaxed = (positive | stable).to_numpy().reshape(-1, 288).all(axis=1) & ~affected
    opening = f.open.to_numpy()[::288][relaxed, None]
    closes = f.close.to_numpy().reshape(-1, 288)[relaxed]
    rv = pd.DataFrame(index=days, columns=["rv5", "rv15"], dtype=float)
    for stride, name in ((1, "rv5"), (3, "rv15")):
        path = np.column_stack([opening, closes[:, stride - 1 :: stride]])
        rv.loc[relaxed, name] = np.square(np.diff(np.log(path), axis=1)).sum(axis=1)
    rv["flat_ok"] = rv.rv5
    rv.loc[~complete, ["rv5", "rv15"]] = np.nan
    rv["off_grid"] = affected
    return rv


def contrasts(close: pd.Series, rv: pd.DataFrame) -> pd.DataFrame:
    """Positive QLIKE differences favor the alternative to daily EWMA."""
    p = forecasts(close).shift(1)
    if not rv.index.isin(p.index).all():
        raise ValueError("missing daily forecast origin")
    one = p.loc[rv.index]
    two = p.shift(1).loc[rv.index]
    # The prior week uses seven consecutive, complete days only. This control
    # can therefore cover fewer dates than the daily-close models.
    week = rv.rv5.rolling(7).mean().shift(1).clip(lower=1e-12)

    def diff(y, model, control):
        return (np.log(model) + y / model) - (np.log(control) + y / control)

    return pd.DataFrame(
        {
            "primary": diff(rv.rv5, one.ewma, one.month),
            "include_flat": diff(rv.flat_ok, one.ewma, one.month),
            "rv15": diff(rv.rv15, one.ewma, one.month),
            "extra_day_lag": diff(rv.rv5, two.ewma, two.month),
            "vs_week_realized": diff(rv.rv5, one.ewma, week),
        }
    )


def _history(asset: str, index: dict, intraday: dict) -> tuple[pd.Series, pd.DataFrame]:
    keys = sorted(k for k in index if f"/{asset}USDT/1d/" in k and index[k])
    daily = _bars(pd.concat([read(k, index[k]) for k in keys]))
    validate(daily)
    days = pd.date_range(
        str(START[asset]), str(STOP), freq="D", inclusive="left", tz="UTC"
    )
    if (
        not days.isin(daily.index).all()
        or daily.index[90] >= days[0]
        or daily.index[-1] != days[-1]
    ):
        raise ValueError(f"wrong daily period for {asset}")
    f = _bars(
        pd.concat([read(k, v) for k, v in intraday.items() if f"/{asset}USDT/" in k])
    )
    rv = measure(f, days)
    # Reconcile start and end prices between the two independently retrieved
    # resolutions. An incomplete day cannot enter either realized proxy.
    first = f.open.reindex(days)
    last = f.close.reindex(days + pd.Timedelta("23h55min")).set_axis(days)
    agree = first.eq(daily.open.loc[days]) & last.eq(daily.close.loc[days])
    if (rv.flat_ok.notna() & ~agree).any():
        raise ValueError(f"daily and intraday boundaries disagree for {asset}")
    return daily.close, rv


def bands(panel: pd.DataFrame, block: int) -> dict:
    """Synchronous calendar resampling with pairwise missing-date masks.

    Stratify at changes in eligible asset sets and the pre/post split. A
    missing day stays on the calendar, and contributes to neither numerator
    nor denominator. Use a single maximum statistic for all contrast cells.
    """
    if not panel.index.equals(
        pd.date_range(panel.index[0], periods=len(panel), tz="UTC")
    ):
        raise ValueError("expected all UTC dates")
    values = panel.to_numpy(float)
    observed = ~np.isnan(values)
    if np.isinf(values).any() or not observed.any(axis=0).all():
        raise ValueError("empty or invalid contrast")
    rng = np.random.default_rng(SEED)
    eras = np.searchsorted([2020, 2021, 2022], panel.index.year, side="right")
    sizes = np.unique(eras, return_counts=True)[1]
    counts = np.column_stack(
        [
            np.stack(
                [
                    np.bincount(circular_block_indices(n, block, rng), minlength=n)
                    for _ in range(DRAWS)
                ]
            )
            for n in sizes
        ]
    ).astype(float)
    denominators = counts @ observed.astype(float)
    if not (denominators > 0).all():
        raise ValueError("insufficient coverage for resampling")
    draws = (counts @ np.nan_to_num(values)) / denominators
    center = np.nanmean(values, axis=0)
    se = draws.std(axis=0, ddof=1)
    scale = np.divide(draws - center, se, out=np.zeros_like(draws), where=se > 0)
    radius = np.quantile(abs(scale).max(axis=1), 0.95) * se
    return {
        k: [float(round(v - r, 8)), float(round(v + r, 8))]
        for k, v, r in zip(panel, center, radius, strict=True)
    }


def run() -> dict:
    intraday = json.loads(SOURCE.read_bytes())
    if list(intraday) != inventory():
        raise ValueError("incomplete intraday inventory")
    earlier = MANIFEST.with_name("timing_replication_sources.json")
    daily = json.loads(earlier.read_bytes()) | json.loads(MANIFEST.read_bytes())
    original = json.loads(
        MANIFEST.with_name("frontier_intraday_sources.json").read_bytes()
    )
    if len(original) != 48 or not original.items() <= intraday.items():
        raise ValueError("changed original BTC sample")
    rows, series, off_grid = {}, {}, {}
    for asset in ASSETS:
        close, rv = _history(asset, daily, intraday)
        off_grid[asset] = rv.index[rv.off_grid].strftime("%Y-%m-%d").tolist()
        for period, pre in (("earlier", True), ("2022-25", False)):
            realized = rv.loc[(rv.index.year < 2022) == pre]
            # Exactly reproduce the prior study's 2021 daily initialization
            # on the later period. The earlier period starts at listing.
            losses = contrasts(close if pre else close.loc["2021":], realized)
            for name, x in losses.items():
                key = f"{asset}/{period}/{name}"
                series[key] = x
                rows[key] = {
                    "calendar_days": len(x),
                    "matched": int(x.count()),
                    "sparse_below_95pct": bool(x.count() < 0.95 * len(x)),
                    "mean": round(float(x.mean()), 8),
                    "by_year": {
                        str(year): [
                            int(v.count()),
                            round(float(v.mean()), 8) if v.count() else None,
                        ]
                        for year, v in x.groupby(x.index.year)
                    },
                    "intervals": {},
                }
    panel = pd.DataFrame(series).sort_index()
    for block in (7, 30, 90):
        for name, bounds in bands(panel, block).items():
            rows[name]["intervals"][str(block)] = bounds
    return {
        "scope": "Retrospective Binance spot USDT daily variance forecasts only. No trading returns or costs.",
        "loss": "EWMA minus comparator QLIKE. Negative favors EWMA. Primary benchmark is 30-day rolling mean squared daily log return. vs_week_realized compares EWMA to the previous seven complete days of 5-minute realized variance.",
        "uncertainty": "95% simultaneous max-standardized calendar block bands over all contrasts, separately per block length. 30 days primary. Strata 2018-19, 2020, 2021 and 2022-25. Sparse comparisons are descriptive.",
        "draws": DRAWS,
        "seed": SEED,
        "intraday_months": len(intraday),
        "off_grid_excluded_dates": off_grid,
        "contrasts": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="verify public monthly archives and print their SHA-256 digests",
    )
    print(
        json.dumps(
            fetch() if parser.parse_args().fetch else run(), indent=2, allow_nan=False
        )
    )
