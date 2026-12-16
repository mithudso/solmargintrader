"""First-of-month quote replays. Fetch is explicit, separate from evaluation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import numpy as np
import pandas as pd

from .market_archive import CACHE, MANIFEST

SOURCES = MANIFEST.with_name("quote_replication_sources.json")
BASE = "https://datasets.tardis.dev/v1/"
MARKETS = (
    "coinbase/ZEC-USD",
    "coinbase/SOL-USD",
    "binance-futures/ZECUSDT",
    "binance-futures/SOLUSDT",
)


def inventory():
    for month in pd.period_range("2023-01", "2025-12", freq="M"):
        for market in MARKETS:
            exchange, symbol = market.split("/")
            for channel in (
                ("quotes", "trades") if market == "coinbase/ZEC-USD" else ("quotes",)
            ):
                yield f"{exchange}/{channel}/{month.year}/{month.month:02d}/01/{symbol}.csv.gz"


def acquire(key: str) -> str | None:
    path = CACHE / "tardis" / key
    if not path.exists():
        for attempt in range(4):
            try:
                with urlopen(BASE + key, timeout=180) as r:
                    data = r.read()
                break
            except OSError as exc:
                if isinstance(exc, HTTPError) and exc.code == 404:
                    return None
                if attempt == 3 or getattr(exc, "code", None) in (401, 403, 429):
                    raise
                time.sleep(2**attempt)
        if data[:2] != b"\x1f\x8b":
            raise ValueError("not gzip")
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(data)
        try:
            os.link(tmp.name, path)
        finally:
            Path(tmp.name).unlink()
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch():
    keys = list(inventory())
    with ThreadPoolExecutor(4) as pool:
        data = dict(zip(keys, pool.map(acquire, keys), strict=True))
    if SOURCES.exists() and json.loads(SOURCES.read_bytes()) != data:
        raise ValueError("quote inventory changed")
    return data


FUNDING = SOURCES.with_name("funding_sources.json")
SECOND = 1_000_000


def funding_keys():
    for asset in ("SOL", "ZEC"):
        for month in pd.period_range("2023-01", "2025-12", freq="M"):
            yield f"futures/um/monthly/fundingRate/{asset}USDT/{asset}USDT-fundingRate-{month}.zip"


def fetch_rates():
    from .market_archive import acquire as verified_binance

    keys = list(funding_keys())
    with ThreadPoolExecutor(4) as pool:
        data = dict(zip(keys, pool.map(verified_binance, keys), strict=True))
    if FUNDING.exists() and json.loads(FUNDING.read_bytes()) != data:
        raise ValueError("funding inventory changed")
    return data


def verified(path, expected):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"revised archive {path.name}")
    return path


def tape(key, digest, start):
    exchange, _channel, *_, name = key.split("/")
    path = verified(CACHE / "tardis" / key, digest)
    frame = pd.read_csv(path, dtype={"exchange": "category", "symbol": "category"})
    t = frame.local_timestamp
    if (
        frame.empty
        or not frame.exchange.eq(exchange).all()
        or not frame.symbol.eq(name.removesuffix(".csv.gz")).all()
        or not pd.api.types.is_integer_dtype(t)
        or not pd.api.types.is_integer_dtype(frame.timestamp)
        or not t.is_monotonic_increasing
        or t.iat[0] < start
        or t.iat[-1] >= start + 86400 * SECOND
    ):
        raise ValueError(f"invalid receipt stream {key}")
    return frame


def touch(q, when):
    """Most recent receipt at or before the scheduled time. No backfill."""
    pos = np.searchsorted(q.local_timestamp.to_numpy(), when, side="right") - 1
    rows = q.iloc[pos.clip(min=0)]
    levels = rows[["bid_price", "bid_amount", "ask_price", "ask_amount"]].to_numpy(
        dtype=float
    )
    ts = rows.timestamp.to_numpy()
    valid = (
        (pos >= 0)
        & (ts <= rows.local_timestamp.to_numpy())
        & (when - ts <= 2 * SECOND)
        & np.isfinite(levels).all(axis=1)
        & (levels > 0).all(axis=1)
        & (levels[:, 0] < levels[:, 2])
    )
    return np.where(valid[:, None], levels, np.nan)


def signed_volume(trades, at):
    """Signed fraction of observed taker volume in (decision - 5s, decision]."""
    size = trades.amount.to_numpy(float)
    sign = trades.side.map({"buy": 1, "sell": -1}).to_numpy(float)
    if not (np.isfinite(size).all() and (size > 0).all()):
        raise ValueError("invalid volume")
    ok = np.isfinite(sign) & (
        trades.timestamp.to_numpy() <= trades.local_timestamp.to_numpy()
    )
    left = np.searchsorted(trades.local_timestamp, at - 5 * SECOND, side="right")
    right = np.searchsorted(trades.local_timestamp, at, side="right")

    def total(x):
        cum = np.r_[0, np.cumsum(x)]
        return cum[right] - cum[left]

    vol = total(size)
    frac = np.divide(
        total(np.where(ok, sign, 0) * size), vol, out=np.zeros_like(vol), where=vol > 0
    )
    frac[total(~ok) > 0] = np.nan
    return frac


def paths(q, at, delay, hold, funding):
    """Long round trips. Exclude trades that could touch a funding event."""
    enter = at + delay * SECOND
    leave = enter + hold * SECOND
    decision = touch(q, at)
    buy = touch(q, enter)
    sell = touch(q, leave)
    mid = (decision[:, 0] + decision[:, 2]) / 2
    # A quiet book may be unchanged. Count how many paired outcomes survive
    # treating every inter-receipt silence over two seconds as an outage.
    receipts = q.local_timestamp.to_numpy()
    gaps = receipts[1:][np.diff(receipts) > 2 * SECOND]
    silent = np.searchsorted(gaps, leave, side="right") != np.searchsorted(
        gaps, at, side="right"
    )
    crossed = np.searchsorted(funding, leave, side="right") != np.searchsorted(
        funding, enter, side="left"
    )
    return pd.DataFrame(
        {
            "mid": mid,
            "pressure": (decision[:, 1] - decision[:, 3])
            / (decision[:, 1] + decision[:, 3]),
            "half_spread_bp": (decision[:, 2] - decision[:, 0]) * 5000 / mid,
            "ask": buy[:, 2],
            "available_buy": buy[:, 3],
            "bid": sell[:, 0],
            "available_sell": sell[:, 1],
            "funding": crossed,
            "silent": silent,
            "buy_shortfall_bp": (buy[:, 2] / mid - 1) * 10000,
            "sell_shortfall_bp": (1 - sell[:, 0] / (sell[:, 0] + sell[:, 2]) * 2)
            * 10000,
            "future_mid_bp": ((sell[:, 0] + sell[:, 2]) / (buy[:, 0] + buy[:, 2]) - 1)
            * 10000,
        }
    )


def summarize(frame, fees, size=0.1, *, futures=False, minimum=0):
    offered = frame.mid.notna()
    bought = offered & frame.available_buy.ge(size) & frame.ask.ge(minimum / size)
    paired = (
        bought
        & frame.available_sell.ge(size)
        & ~frame.funding
        & frame.bid.ge(minimum / size)
    )
    unresolved = int((bought & ~paired).sum())
    result = {
        "slots": len(frame),
        "decisions": int(offered.sum()),
        "entries": int(bought.sum()),
        "funding_overlaps": int((bought & frame.funding).sum()),
        "unresolved": unresolved,
        "paired": int(paired.sum()),
    }
    if offered.any():
        half = frame.half_spread_bp[offered]
        result.update(
            mean_half_spread_bp=round(float(half.mean()), 6),
            half_over_2_pct=round(float((half > 2).mean() * 100), 6),
        )
    if not paired.any():
        result["fees_bp"] = {
            str(bp): {
                "paired_mean_bp": None,
                "adverse_per_slot_bp": round(-10000 * unresolved / len(frame), 6)
                if len(frame)
                else None,
            }
            for bp in fees
        }
        return result
    p = frame[paired]
    gross = p.bid / p.ask
    mean = gross.mean()
    # A common fee on both legs has zero expected arithmetic return at this rate.
    result.update(
        continuous_pairs=int((~p.silent).sum()),
        gross_bp=round(float((mean - 1) * 10000), 6),
        break_even_fee_bp=round(float((mean - 1) / (mean + 1) * 10000), 6),
        mid_bp=round(float(p.future_mid_bp.mean()), 6),
        buy_shortfall_p90_bp=round(float(p.buy_shortfall_bp.quantile(0.9)), 6),
        sell_cross_p90_bp=round(float(p.sell_shortfall_bp.quantile(0.9)), 6),
        fees_bp={},
    )
    for bp in fees:
        f = bp / 10000
        # Linear perps use entry notional. Spot uses the full cash outlay.
        net = (gross - 1 - f * (gross + 1)) * 10000
        if not futures:
            net /= 1 + f
        result["fees_bp"][str(bp)] = {
            "paired_mean_bp": round(float(net.mean()), 6),
            "continuous_mean_bp": round(float(net[~p.silent].mean()), 6)
            if (~p.silent).any()
            else None,
            "without_two_best_bp": round(float(net.sort_values().iloc[:-2].mean()), 6)
            if len(net) > 2
            else None,
            "adverse_per_slot_bp": round(
                float((net.sum() - unresolved * 10000) / len(frame)), 6
            ),
        }
    return result


def movements(q, trades, at):
    from .flow_check import flow

    now = touch(q, at)
    then = touch(q, at - 5 * SECOND)
    mid = now[:, 0] + now[:, 2]
    ahead = touch(q, at + 30 * SECOND)
    pair = np.stack([then, now], axis=1).reshape(-1, 2, 2)
    return pd.DataFrame(
        {
            "imbalance": (now[:, 1] - now[:, 3]) / (now[:, 1] + now[:, 3]),
            "change": flow(pair)[::2],
            "trades": signed_volume(trades, at),
            "move": ((ahead[:, 0] + ahead[:, 2]) / mid - 1) * 10000,
        }
    ).dropna()


def forecasts(data):
    train = data[data.year == 2023]
    if train.empty:
        raise ValueError("no training observations")
    out = {"train": len(train), "years": {}}
    for year in (2024, 2025):
        test = data[data.year == year]
        if test.empty:
            raise ValueError("no evaluation observations")
        stats = {
            "n": len(test),
            "trade_imbalance_nonzero": int(test.trades.ne(0).sum()),
        }
        base = test.move.abs()
        stats["unchanged_mae_bp"] = round(float(base.mean()), 6)
        for cols in (
            ["imbalance"],
            ["change"],
            ["imbalance", "change"],
            ["imbalance", "change", "trades"],
        ):
            beta, _, rank, _ = np.linalg.lstsq(
                train[cols].to_numpy(), train.move.to_numpy(), rcond=None
            )
            if rank != len(cols):
                raise ValueError("unidentified coefficient")
            error = (test.move - test[cols].to_numpy() @ beta).abs()
            daily = (error - base).groupby(test.date).mean()
            stats["+".join(cols)] = {
                "mae_bp": round(float(error.mean()), 6),
                "better_dates": int((daily < 0).sum()),
                "dates": len(daily),
                "beta": beta.round(8).tolist(),
            }
        out["years"][str(year)] = stats
    return out


def rates(day, asset, mapping):
    key = f"futures/um/monthly/fundingRate/{asset}USDT/{asset}USDT-fundingRate-{day:%Y-%m}.zip"
    d = pd.read_csv(verified(CACHE / key, mapping[key]))
    t = d.calc_time.to_numpy()
    gaps = np.diff(t)
    if (
        not np.issubdtype(t.dtype, np.integer)
        or not np.isfinite(d.last_funding_rate).all()
        or len(t) < 2
        or not np.all(gaps > 0)
        or not np.allclose(
            gaps, d.funding_interval_hours.to_numpy()[1:] * 3_600_000, rtol=0, atol=1000
        )
        or abs(t[0] - day.value // 1000000) > 1000
        or t[-1] < (day.value // 1000000) + 86400000
    ):
        raise ValueError(f"incomplete funding series {key}")
    return t * 1000


def depth_comparison(day, asset, q, mapping, times):
    from .frontier import snapshot
    from .market_archive import read

    key = (
        f"futures/um/daily/bookDepth/{asset}USDT/{asset}USDT-bookDepth-{day.date()}.zip"
    )
    hours = pd.date_range(day, periods=24, freq="h")[1:]
    at = np.array([h.value // 1000 for h in hours])
    out = paths(q, at, 301, 300, times)
    if mapping[key] is None:
        out["depth"] = np.nan
    else:
        book = snapshot(read(key, mapping[key])).reindex(hours)
        out["depth"] = ((book[-1] - book[1]) / (book[-1] + book[1])).to_numpy()
    return out


def report():
    manifest = json.loads(SOURCES.read_bytes())
    funding = json.loads(FUNDING.read_bytes())
    archive = json.loads(MANIFEST.read_bytes()) | json.loads(
        MANIFEST.with_name("frontier_extra_sources.json").read_bytes()
    )
    if (
        set(manifest) != set(inventory())
        or not all(manifest.values())
        or set(funding) != set(funding_keys())
        or not all(funding.values())
    ):
        raise ValueError("incomplete first-of-month inventory")
    features = []
    result = {"days_per_market": 36, "receipt_cutoff_seconds": 2, "markets": {}}
    for market in MARKETS:
        exchange, symbol = market.split("/")
        futures = exchange == "binance-futures"
        fees = (2, 5, 10) if futures else (25, 90)
        observations, depth = [], []
        for day in pd.date_range("2023-01-01", "2025-12-01", freq="MS", tz="UTC"):
            start = day.value // 1000
            at = start + np.arange(5, 86400, 40) * SECOND
            key = f"{exchange}/quotes/{day:%Y/%m/%d}/{symbol}.csv.gz"
            q = tape(key, manifest[key], start)
            times = (
                rates(day, symbol[:3], funding)
                if futures
                else np.array([], dtype="int64")
            )
            slots = paths(q, at, 1, 30, times)
            observations.append(slots.assign(year=day.year))
            if futures:
                panel = depth_comparison(day, symbol[:3], q, archive, times)
                depth.append(panel.assign(year=day.year))
            elif symbol == "ZEC-USD":
                key = key.replace("/quotes/", "/trades/")
                trades = tape(key, manifest[key], start)
                features.append(
                    movements(q, trades, at).assign(date=day, year=day.year)
                )
            del q
        panel = pd.concat(observations, ignore_index=True)
        market_stats = {
            "return_basis": "linear_entry_notional" if futures else "cash_paid",
            "units": {
                str(size): summarize(panel, fees, size, futures=futures)
                for size in (0.01, 0.1, 1)
            },
            "notional_sensitivity": {
                str(floor): {
                    str(size): summarize(
                        panel, fees, size, futures=futures, minimum=floor
                    )
                    for size in (0.01, 0.1, 1)
                }
                for floor in (1, 5)
            },
            "touch_0.1": {
                "bid_heavy": summarize(
                    panel[panel.pressure >= 0.5], fees, futures=futures
                ),
                "ask_heavy": summarize(
                    panel[panel.pressure <= -0.5], fees, futures=futures
                ),
                "other": summarize(
                    panel[panel.pressure.abs() < 0.5], fees, futures=futures
                ),
            },
            "years_0.1": {
                str(year): summarize(group, fees, futures=futures)
                for year, group in panel.groupby("year")
            },
        }
        if futures:
            joint = pd.concat(depth, ignore_index=True)
            market_stats["depth_0.1"] = {}
            for year, group in [("all", joint), *joint.groupby("year")]:
                market_stats["depth_0.1"][str(year)] = {
                    "hours": len(group),
                    "observed_depth": int(group.depth.notna().sum()),
                    "bid_heavy": summarize(
                        group[group.depth >= 0.2], fees, futures=True
                    ),
                    "ask_heavy": summarize(
                        group[group.depth <= -0.2], fees, futures=True
                    ),
                }
        result["markets"][market] = market_stats
    result["coinbase_zec_30s"] = forecasts(pd.concat(features, ignore_index=True))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--fetch-funding", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            fetch()
            if args.fetch
            else fetch_rates()
            if args.fetch_funding
            else report(),
            indent=2,
            allow_nan=False,
        )
    )
