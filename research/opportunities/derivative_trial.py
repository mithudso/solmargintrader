"""Offline SOLUSDT event trials from 2024 static public ZIP archives.

Run with --fetch to cache historical archives and their published checksums.
Without --fetch the simulation reads the local cache and verifies it against
the committed digest inventory. No live or authenticated operations.

Hourly and five-minute timestamps denote interval starts. The decision is made
at the interval end. The funding series records SETTLED rates, not forecasts.
Trials 6 and 18 explicitly substitute the last observed settlement for an
unknown future rate. For 18 use offset eight-hour bars [01,09), [09,17),
[17,01) UTC. One settlement per bar is valued using the opening hourly mark
price as an approximation. The order is based on the prior bar. Do not infer
funded execution quality, collateral adequacy or liquidation safety.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd

from .replay import Costs, replay
from .signals import HEDGED, STRATEGIES, hedged_returns, signals

SOURCE_LOG = (
    Path(__file__).resolve().parents[1] / "results/opportunity_derivative_sources.csv"
)
GLOBAL = "https://data.binance.vision/data/"
US = "https://data.binance.us/public_data/"
TICKER = "SOLUSDT"
START = pd.Timestamp("2024-01-01", tz="UTC")
END = pd.Timestamp("2025-01-01", tz="UTC")
Q1_END = pd.Timestamp("2024-04-01", tz="UTC")


def sources() -> list[tuple[str, str, str]]:
    """Month archives plus open interest, only available daily."""
    items = []
    for time in pd.date_range(START, END, freq="MS", inclusive="left"):
        stamp = time.strftime("%Y-%m")
        for kind, host, group, series, freq in (
            ("spot", GLOBAL, "spot", "klines", "1h"),
            ("perp", GLOBAL, "futures/um", "klines", "1h"),
            ("mark", GLOBAL, "futures/um", "markPriceKlines", "1h"),
            ("fast", GLOBAL, "spot", "klines", "5m"),
            ("us", US, "spot", "klines", "5m"),
        ):
            path = (
                f"{group}/monthly/{series}/{TICKER}/{freq}/{TICKER}-{freq}-{stamp}.zip"
            )
            items.append((kind, stamp, host + path))
        items.append(
            (
                "funding",
                stamp,
                f"{GLOBAL}futures/um/monthly/fundingRate/{TICKER}/{TICKER}-fundingRate-{stamp}.zip",
            )
        )
    for day in pd.date_range(START, END, freq="1D", inclusive="left"):
        stamp = day.strftime("%Y-%m-%d")
        items.append(
            (
                "metrics",
                stamp,
                f"{GLOBAL}futures/um/daily/metrics/{TICKER}/{TICKER}-metrics-{stamp}.zip",
            )
        )
    return items


def _archive(cache: Path, kind: str, stamp: str) -> Path:
    return cache / f"{kind}-{stamp}.zip"


def fetch(cache: Path, items: list[tuple[str, str, str]] | None = None) -> pd.DataFrame:
    """Separate explicit acquisition step, verify before accepting each file."""
    cache.mkdir(parents=True, exist_ok=True)

    def get(item: tuple[str, str, str]) -> dict:
        kind, stamp, url = item
        path = _archive(cache, kind, stamp)
        with urlopen(url + ".CHECKSUM", timeout=25) as resp:
            digest = resp.read(512).decode("ascii").split()[0].lower()
        if path.exists():
            raw = path.read_bytes()
        else:
            with urlopen(url, timeout=45) as resp:
                raw = resp.read(5_000_000)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"archive checksum mismatch: {url}")
        if not path.exists():
            path.write_bytes(raw)
        return {
            "kind": kind,
            "period": stamp,
            "url": url,
            "sha256": digest,
            "bytes": len(raw),
        }

    with ThreadPoolExecutor(max_workers=4) as workers:
        return pd.DataFrame(workers.map(get, sources() if items is None else items))


def _decode(raw: bytes, kind: str, *, flow: bool = False) -> pd.DataFrame:
    with ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist()) != 1 or z.infolist()[0].file_size > 10_000_000:
            raise ValueError("unexpected archive layout")
        payload = z.read(z.infolist()[0])
    if kind == "metrics":
        data = pd.read_csv(io.BytesIO(payload))
        if not data.symbol.eq(TICKER).all():
            raise ValueError("unexpected open interest market")
        data.index = pd.to_datetime(data.create_time, utc=True)
        return data[["sum_open_interest_value"]].rename(
            columns={"sum_open_interest_value": "open_interest"}
        )
    if kind == "funding":
        data = pd.read_csv(io.BytesIO(payload))
        if not data.funding_interval_hours.eq(8).all():
            raise ValueError("unexpected funding period")
        data.index = pd.to_datetime(data.calc_time, unit="ms", utc=True)
        return data[["last_funding_rate"]]
    candles = pd.read_csv(
        io.BytesIO(payload), header=None if kind in {"spot", "fast"} else "infer"
    )
    step = 300_000 if kind in {"fast", "us"} else 3_600_000
    if not (candles.iloc[:, 6] - candles.iloc[:, 0] == step - 1).all():
        raise ValueError("unexpected candle duration")
    out = candles.iloc[:, 1:6].copy()
    out.columns = ["open", "high", "low", "close", "volume"]
    out.index = pd.to_datetime(candles.iloc[:, 0], utc=True, unit="ms")
    o, h, lo, c, v = out.to_numpy().T
    if ((lo <= 0) | (lo > np.minimum(o, c)) | (h < np.maximum(o, c)) | (v < 0)).any():
        raise ValueError("invalid OHLCV bounds")
    if flow and kind in {"spot", "perp"}:
        if candles.shape[1] != 12:
            raise ValueError("missing trade flow fields")
        quote, count, buy, buy_quote = candles.iloc[:, 7:11].to_numpy(dtype=float).T
        if (
            (quote < lo * v)
            | (quote > h * v)
            | (buy < 0)
            | (buy > v)
            | (buy_quote < lo * buy)
            | (buy_quote > h * buy)
            | (quote - buy_quote < lo * (v - buy))
            | (quote - buy_quote > h * (v - buy))
            | (count < 0)
            | (count % 1 != 0)
            | ((count > 0) != (v > 0))
        ).any():
            raise ValueError("invalid trade flow bounds")
        out["quote_volume_usd"] = quote
        out["trade_count"] = count
        out["buy_volume"] = buy
        out["buy_quote"] = buy_quote
    return out


def load(cache: Path, *, flow: bool = False) -> dict[str, pd.DataFrame]:
    log = pd.read_csv(SOURCE_LOG)
    if (
        list(log[["kind", "period", "url"]].itertuples(index=False, name=None))
        != sources()
    ):
        raise ValueError("archive inventory changed")
    series = {}
    for kind, rows in log.groupby("kind"):
        frames = []
        for row in rows.itertuples():
            raw = _archive(cache, kind, row.period).read_bytes()
            if len(raw) != row.bytes or hashlib.sha256(raw).hexdigest() != row.sha256:
                raise ValueError(f"modified or incomplete archive: {row.url}")
            frames.append(_decode(raw, kind, flow=flow))
        df = pd.concat(frames).sort_index()
        if not df.index.is_unique or not np.isfinite(df).all().all():
            raise ValueError(f"invalid {kind} series")
        if kind == "funding":
            expected = pd.date_range(START, END, freq="8h", inclusive="left")
            if not df.index.floor("h").equals(expected):
                raise ValueError("funding schedule contains gaps")
        else:
            step = "5min" if kind in {"metrics", "us", "fast"} else "1h"
            times = pd.date_range(
                START,
                END,
                freq=step,
                inclusive="left",
            )
            if not df.index.isin(times).all():
                raise ValueError(f"off-clock {kind} series")
            df = df.reindex(times)
            if kind not in {"metrics", "mark"}:
                df = df.where(df.volume > 0)
            if kind in {"fast", "spot", "mark"} and df.isna().any().any():
                raise ValueError("incomplete execution clock or mark history")
        series[kind] = df
    return series


def _frames(inputs: dict[str, pd.DataFrame]) -> dict[int, pd.DataFrame]:
    spot, perp, fast = inputs["spot"], inputs["perp"], inputs["fast"]
    rates = inputs["funding"].last_funding_rate
    venue = fast.assign(venue_close=inputs["us"].close)
    basis = spot.assign(spot_close=spot.close, perp_close=perp.close)
    # Use a :45 snapshot and require that exact observation. Never fill missing OI.
    positioning = spot.copy()
    snapshot = positioning.index + pd.Timedelta("45min")
    positioning["open_interest"] = (
        inputs["metrics"].open_interest.reindex(snapshot).to_numpy()
    )
    positioning["funding_rate"] = rates.reindex(
        snapshot, method="ffill", tolerance=pd.Timedelta("8h")
    ).to_numpy()
    # Each full 8h bar is offset to separate entry from the funding boundary.
    # The same settlement is a *realized* cashflow on this bar and a lagged
    # signal for the next bar, never a prediction of its own amount.
    periods = spot.index[1::8]
    periods = periods[periods + pd.Timedelta("7h") <= spot.index[-1]]
    last = periods + pd.Timedelta("7h")
    group = spot.resample("8h", origin=spot.index[0], offset="1h")
    packages = group.agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).loc[periods]
    packages["spot_open"] = packages.open
    packages["spot_close"] = packages.close
    packages["perp_open"] = perp.open.loc[periods]
    packages["perp_close"] = perp.close.loc[last].to_numpy()
    # Include only payments already settled before each 8h bar closes.
    paid = rates.groupby(rates.index.floor("h")).sum().reindex(last)
    packages["funding_rate"] = paid.to_numpy()
    packages["realized_funding"] = (
        paid * inputs["mark"].open.loc[last]
    ).to_numpy() / packages.perp_open
    packages["borrow_cost"] = 0.0  # Fully cash collateralized, no financed purchase.
    return {6: positioning, 11: basis, 12: venue, 18: packages}


def _result(rank: int, data: pd.DataFrame, costs: Costs) -> list[dict]:
    metadata = {
        "rank": rank,
        "strategy": STRATEGIES[rank - 1],
        "first_open": data.index[0].isoformat(),
        "last_open": data.index[-1].isoformat(),
        "bar_count": len(data),
        "unavailable_input_bars": int(data.isna().any(axis=1).sum()),
        "fee_bp": costs.fee,
        "slippage_bp": costs.slippage,
    }
    if rank != 18:
        target = signals(data)[STRATEGIES[rank - 1]]
        rows = []
        for delay in (1, 2):
            result = replay(data, target, delay=delay, costs=costs)
            held = result.weight > 0
            rows.append(
                {
                    **metadata,
                    "variant": {
                        6: "last-settled funding",
                        11: "global spot vs linear perp",
                        12: "US leads global spot",
                    }[rank],
                    "delay_bars": delay,
                    "ready": int(target.notna().sum()),
                    "signals": int(target.eq(1).sum()),
                    "entries": int((held & ~held.shift(fill_value=False)).sum()),
                    "net_pct": 100 * (result.equity.iloc[-1] - 1),
                    "drawdown_pct": _drawdown(result.equity),
                }
            )
        return rows
    # Equal unit spot + opposite linear perpetual. Each complete package incurs
    # costs on entry and exit by gross traded value across both legs.
    rate = (costs.fee + costs.slippage) / 10000
    packages = data.assign(roundtrip_cost=2 * rate)
    target = signals(packages)[HEDGED[0]]
    pnl = hedged_returns(packages)[HEDGED[0]]
    exit_ratio = (data.spot_close + data.perp_close) / (data.spot_open + data.perp_open)
    # Correct the estimated round trip for actual exit notionals.
    pnl = pnl - (exit_ratio - 1) * rate * target.shift()
    active = target.shift().eq(1)
    if pnl[active].isna().any():
        raise ValueError("missing paired execution legs")
    equity = (1 + pnl.fillna(0.0)).cumprod()
    return [
        {
            **metadata,
            "variant": "last-settled funding + opening mark proxy",
            "delay_bars": 1,
            "ready": int(target.notna().sum()),
            "signals": int(target.eq(1).sum()),
            "entries": int(active.sum()),
            "net_pct": 100 * (equity.iloc[-1] - 1),
            "drawdown_pct": _drawdown(equity),
        }
    ]


def _drawdown(equity: pd.Series) -> float:
    wealth = np.r_[1.0, equity]
    return 100 * (1 - wealth / np.maximum.accumulate(wealth)).max()


def evaluate(inputs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    frames = _frames(inputs)
    # Preserve the first-quarter read before extending the same fixed rule to
    # the year. These two windows overlap and cannot count as independent.
    runs = [(6, frames[6].loc[frames[6].index < Q1_END]), *frames.items()]
    return pd.DataFrame(
        [
            row
            for rank, data in runs
            for fee in (25, 6)
            for row in _result(rank, data, Costs(fee=fee, slippage=2))
        ]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        got = fetch(args.cache)
        if not got.equals(pd.read_csv(SOURCE_LOG)):
            raise ValueError("provider archive revisions differ from the pinned study")
    evaluate(load(args.cache)).to_csv(sys.stdout, index=False, float_format="%.8f")
