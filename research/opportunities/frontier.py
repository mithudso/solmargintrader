"""Exploratory four-market comparisons. No access to live or prospective data."""

import json

import numpy as np
import pandas as pd

from backtester.core.resample import circular_block_indices

from .frontier_sensitivity import allocation, stress
from .market_archive import ASSETS, BOOKS, MANIFEST, keys, read
from .paired_study import DRAWS, SEED, omit_best
from .replay import Costs, replay, validate
from .signals import STRATEGIES, exposure, regimes
from .validation import metrics


def candles(index, asset, spot=True, year=2024):
    prefix = "spot" if spot else "futures"
    frame = pd.concat(
        [
            read(k, v)
            for k, v in index.items()
            if k.startswith(prefix) and "/klines/" in k and f"/{asset}USDT/" in k
        ]
    )
    stamp = frame.pop("ts")
    frame.index = pd.to_datetime(
        stamp.where(stamp < 10**14, stamp // 1000), unit="ms", utc=True
    )
    expected = pd.date_range(
        "2021" if spot else str(year),
        "2026" if spot else str(year + 1),
        inclusive="left",
        freq="D" if spot else "5min",
        tz="UTC",
    )
    if not frame.index.equals(expected):
        raise ValueError(f"wrong dates {asset}")
    if spot:
        validate(frame)
    else:
        values = frame.to_numpy()
        if (
            not np.isfinite(values).all()
            or (frame.volume < 0).any()
            or (frame.open <= 0).any()
        ):
            raise ValueError("invalid futures prices")
        frame.loc[frame.volume == 0, "open"] = np.nan
    return frame


def forecasts(close):
    squared = np.log(close).diff() ** 2
    return pd.DataFrame(
        {
            "expanding": squared.expanding(90).mean(),
            "week": squared.rolling(7).mean(),
            "month": squared.rolling(30).mean(),
            "ewma": squared.ewm(alpha=0.06, adjust=False, min_periods=90).mean(),
            "blend": sum(squared.rolling(n).mean() for n in (1, 7, 30)) / 3,
        }
    ).clip(lower=1e-12)


def targets(frame, btc):
    c = frame.close
    trend = exposure(frame)[STRATEGIES[14]].fillna(0)
    state = regimes(frame)
    vol = np.sqrt(365 * forecasts(c).ewma)
    return {
        "original": trend,
        "passive": pd.Series(1.0, index=c.index),
        "scaled": 0.74 * trend,
        "up": trend * state.isin(["Strong uptrend", "Weak uptrend"]),
        "btc": trend * (btc > btc.rolling(200).mean()).reindex(c.index),
        "drawdown": trend * (1 - 0.5 * (c < c.rolling(90).max() * 0.8)),
        "vol_cap": np.minimum(trend, 0.20 / vol).fillna(0),
        "vol_only": (0.30 / vol).clip(upper=1).fillna(0),
    }


def intervals(series, block):
    data = pd.DataFrame(series)
    if not np.isfinite(data).all().all():
        raise ValueError("unpaired comparisons")
    # Scale each comparison by its bootstrap standard error before taking the
    # family maximum, so a noisy comparator cannot set every interval width.
    x = data.to_numpy()
    rng = np.random.default_rng(SEED)
    center = x.mean(axis=0)
    draws = np.array(
        [
            x[circular_block_indices(len(x), block, rng)].mean(axis=0)
            for _ in range(DRAWS)
        ]
    )
    se = draws.std(axis=0, ddof=1)
    standardized = np.divide(draws - center, se, out=np.zeros_like(draws), where=se > 0)
    radius = se * np.quantile(np.abs(standardized).max(axis=1), 0.95)
    return {k: [m, m - r, m + r] for k, m, r in zip(data, center, radius, strict=True)}


def daily(frames):
    results = {}
    deltas = {}
    losses = {}
    for asset, frame in frames.items():
        raw = targets(frame, frames["BTC"].close)
        # Use the last pre-period close to queue the first January open.
        test = frame.loc["2021-12-31":]
        rows = {}
        for rate in (27, 54, 81):
            paths = {}
            for name, target in raw.items():
                paths[name] = replay(
                    test, target.loc[test.index], costs=Costs(rate - 2, 2)
                )
                if name not in ("passive", "original", "scaled"):
                    # Trailing invested fraction of the original strategy retained.
                    scale = (
                        (
                            target.rolling(180).sum()
                            / raw["original"].rolling(180).sum().replace(0, np.nan)
                        )
                        .fillna(0)
                        .clip(0, 1)
                    )
                    control = (
                        raw["original"] * scale
                        if name != "vol_only"
                        else target.rolling(180).mean()
                    )
                    paths[name + "_control"] = replay(
                        test, control.loc[test.index], costs=Costs(rate - 2, 2)
                    )
            for name, path in paths.items():
                m = metrics(path)
                daily_log = np.diff(np.log(path.equity.to_numpy())) * 10000
                years = (
                    pd.Series(daily_log, index=test.index[1:])
                    .groupby(test.index[1:].year)
                    .sum()
                )
                key = f"{name}/{rate}"
                rows[key] = {
                    "net_pct": m["net_pct"],
                    "drawdown_pct": m["max_drawdown_pct"],
                    "exposure_pct": 100 * m["mean_weight"],
                    "episodes": m["episodes"],
                    "omit_two_pct": omit_best(path),
                    "year_pct": (100 * np.expm1(years / 10000)).tolist(),
                }
                if name.endswith("_control"):
                    continue
                for ref in ("cash", "original", name + "_control"):
                    if ref == name or (ref != "cash" and ref not in paths):
                        continue
                    delta = (
                        daily_log
                        if ref == "cash"
                        else daily_log
                        - np.diff(np.log(paths[ref].equity.to_numpy())) * 10000
                    )
                    deltas[f"{asset}/{key}/{ref}"] = delta
        results[asset] = rows
        pred = forecasts(frame.close)
        sq = np.log(frame.close).diff() ** 2
        for horizon in (1, 7):
            actual = sq.rolling(horizon).mean().shift(-horizon)
            selected = pred.loc["2021-12-31":].iloc[:-horizon]
            y = actual.loc[selected.index]
            score = np.log(selected) + selected.rdiv(y, axis=0)
            for name in selected:
                if name == "month":
                    continue
                losses.setdefault(horizon, {})[f"{asset}/{name}"] = (
                    score[name] - score.month
                ).to_numpy()
    return {
        "allocation": allocation(frames, forecasts, intervals),
        "sensitivity": stress(frames, intervals),
        "spot": results,
        "paired_log_bp": intervals(deltas, 60),
        "qlike_difference": {str(h): intervals(x, 30) for h, x in losses.items()},
    }


def snapshot(frame):
    """Last complete near-hour observation strictly before each UTC hour."""
    d = frame.loc[
        frame.percentage.isin([-1, 1, -5, 5]), ["timestamp", "percentage", "depth"]
    ].copy()
    d["timestamp"] = pd.to_datetime(d.timestamp, utc=True)
    d = d.pivot(index="timestamp", columns="percentage", values="depth").reindex(
        columns=[-1, 1, -5, 5]
    )
    d = d.loc[np.isfinite(d).all(axis=1) & d.gt(0).all(axis=1)]
    decision = d.index.floor("h") + pd.Timedelta(hours=1)
    ok = decision - d.index <= pd.Timedelta(seconds=60)
    d = d.loc[ok]
    d.index = decision[ok]
    return d.loc[~d.index.duplicated(keep="last")]


def markouts(depth, prices, year=2024):
    grid = pd.date_range(str(year), str(year + 1), freq="h", inclusive="left", tz="UTC")
    depth = depth.reindex(grid)
    out = {}
    for width in (1, 5):
        imbalance = (depth[-width] - depth[width]) / (depth[-width] + depth[width])
        for lag in (1, 2):
            for bars in (1, 6, 12):
                ret = (prices.shift(-lag - bars) / prices.shift(-lag) - 1).reindex(
                    grid
                ) * 10000
                usable = (
                    prices.notna()
                    .rolling(lag + bars + 1)
                    .min()
                    .shift(-lag - bars)
                    .reindex(grid)
                )
                ret = ret.where(usable.eq(1))
                pairs = pd.DataFrame({"pressure": imbalance, "bp": ret}).dropna()
                if not len(pairs):
                    raise ValueError("missing book outcomes")
                high = pairs.pressure >= 0.2
                low = pairs.pressure <= -0.2
                daily = pairs.index.floor("D")
                means = (
                    pairs.bp.where(high).groupby(daily).mean()
                    - pairs.bp.where(low).groupby(daily).mean()
                )
                month = pairs.index.month
                monthly = (
                    pairs.bp.where(high).groupby(month).mean()
                    - pairs.bp.where(low).groupby(month).mean()
                )
                out[f"{width}/{lag * 5}/{bars * 5}"] = {
                    "matched": len(pairs),
                    "pressure_return_rank_corr": pairs.pressure.rank().corr(
                        pairs.bp.rank()
                    )
                    if pairs.pressure.nunique() > 1 and pairs.bp.nunique() > 1
                    else None,
                    "high_net_bp_by_one_way_cost": {
                        str(b): float(
                            (
                                (1 + pairs.bp[high] / 10000)
                                * (1 - b / 10000)
                                / (1 + b / 10000)
                                - 1
                            ).mean()
                            * 10000
                        )
                        if high.any()
                        else None
                        for b in (2, 5, 10, 27)
                    },
                    "missing": len(grid) - len(pairs),
                    "high": int(high.sum()),
                    "low": int(low.sum()),
                    "high_mean_bp": pairs.bp[high].mean(),
                    "low_mean_bp": pairs.bp[low].mean(),
                    "high_after_cost_bp": (
                        (1 + pairs.bp[high] / 10000) * (1 - 0.0027) / (1 + 0.0027) - 1
                    ).mean()
                    * 10000,
                    "paired_days": int(means.count()),
                    "paired_day_spread_bp": means.mean(),
                    "positive_months": int((monthly > 0).sum()),
                    "months": int(monthly.count()),
                    "monthly_spreads": [
                        None if pd.isna(x) else x for x in monthly.reindex(range(1, 13))
                    ],
                }
    # Keep empty pressure groups explicitly undefined in sparse years.
    for row in out.values():
        for key, value in row.items():
            if isinstance(value, float) and not np.isfinite(value):
                row[key] = None
    return out


def order_books(index, year=2024):
    results = {}
    for asset in BOOKS:
        prices = candles(index, asset, False, year).open
        selected = {
            k: v
            for k, v in index.items()
            if "/bookDepth/" in k and f"/{asset}USDT/" in k
        }
        depth = pd.concat([snapshot(read(k, v)) for k, v in selected.items() if v])
        results[asset] = {
            "unavailable": [k for k, v in selected.items() if not v],
            "comparisons": markouts(depth, prices, year),
        }
    return results


def run():
    index = json.loads(MANIFEST.read_text())
    if list(index) != list(keys()):
        raise ValueError("incomplete source inventory")
    result = daily({a: candles(index, a) for a in ASSETS})
    result["books"] = order_books(index)
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
