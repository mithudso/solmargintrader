"""Read-only Coinbase Exchange USD spot bars for the Sniper research display."""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from http.client import HTTPException, HTTPSConnection
from sys import float_info
from time import monotonic

import pandas as pd

PANEL = ("BTC", "ETH", "SOL", "LTC", "LINK")
_STEPS = (300, 3600, 86400)
_LIMIT = 1024 * 1024
_HOUR = 3600
_PAGE = 285  # Four additional pages and 300 recent bars cover 60 days.
_MIN_BARS = 100


class CandleGap(ValueError):
    """Known, display-safe history shortage. No response text or private input."""


def _candles(symbol: str, step: int, before: int | None = None) -> list:
    """One public page. The fixed HTTPS host never follows redirects."""
    path = f"/products/{symbol}-USD/candles?granularity={step}"
    if before is not None:
        path += f"&start={before - _PAGE * step}&end={before}"
    timeout = 4 if before is not None else 8
    with closing(HTTPSConnection("api.exchange.coinbase.com", timeout=timeout)) as conn:
        conn.request(
            "GET",
            path,
            headers={"User-Agent": "Oraclebot-sniper/1", "Accept": "application/json"},
        )
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError("Coinbase request failed")
            body = response.read(_LIMIT + 1)
    if len(body) > _LIMIT:
        raise ValueError("oversized Coinbase response")
    return json.loads(body)


def _page(symbol: str, step: int, end: int, earlier: bool = False) -> dict:
    try:
        rows = _candles(symbol, step, end) if earlier else _candles(symbol, step)
    except (OSError, HTTPException, ValueError, RecursionError):
        raise ValueError(f"{symbol}-USD Coinbase data unavailable") from None
    if not isinstance(rows, list) or not 0 < len(rows) <= 400:
        raise ValueError(f"{symbol}-USD invalid candle response")
    bars = {}
    for row in rows:
        if (
            not isinstance(row, list)
            or len(row) != 6
            or type(row[0]) is not int
            or not all(
                type(v) in (int, float) and 0 <= v <= float_info.max for v in row[1:]
            )
        ):
            raise ValueError(f"{symbol}-USD invalid candle")
        stamp, low, high, opening, close, volume = row
        if (
            not 0 < stamp <= end
            or stamp % step
            or stamp in bars
            or not 0 < low <= min(opening, close) <= max(opening, close) <= high
        ):
            raise ValueError(f"{symbol}-USD invalid candle or timestamp")
        bars[stamp] = (opening, high, low, close, volume)

    return bars


def _extend_hourly(pool, asset, bars, end, deadline):
    """Keep only consecutive observed history. An older page can never replace a newer one."""
    before = max(min(bars), end - 300 * _HOUR)
    if (
        monotonic() >= deadline
        or before > end - 100 * _HOUR
        or any(t not in bars or not bars[t][-1] for t in range(before, end, _HOUR))
    ):
        return
    width = _PAGE * _HOUR
    earlier = {
        stop: pool.submit(_page, asset, _HOUR, stop, True)
        for stop in range(before, before - 4 * width, -width)
    }
    for stop, future in earlier.items():
        try:
            page = future.result(timeout=max(0, deadline - monotonic()))
        except (ValueError, TimeoutError):
            break
        if any(t in bars and bars[t] != row for t, row in page.items()):
            break
        for t in range(stop - _HOUR, stop - width - _HOUR, -_HOUR):
            if t not in page or not page[t][-1]:
                return
            bars[t] = page[t]


def _history(
    symbol: str, bars: dict, step: int, end: int, limit: int = 300
) -> pd.DataFrame:
    # The bar opening at end is still forming. Do not bridge missing trades.
    stamps = []
    for stamp in range(end - step, end - (limit + 1) * step, -step):
        if stamp not in bars or not bars[stamp][-1]:
            break
        stamps.append(stamp)
    if len(stamps) < _MIN_BARS:
        missing = end - (len(stamps) + 1) * step
        at = datetime.fromtimestamp(missing, UTC).strftime("%Y-%m-%d %H:%M UTC")
        raise CandleGap(
            f"{symbol}-USD needs {_MIN_BARS} consecutive closed {step}s bars. "
            f"Found {len(stamps)} since a missing or zero-volume bar at {at}."
        )
    stamps.reverse()
    return pd.DataFrame(
        [bars[t] for t in stamps],
        index=pd.to_datetime(stamps, unit="s", utc=True),
        columns=["open", "high", "low", "close", "volume"],
        dtype=float,
    )


def load_market(asset: str, step: int) -> dict[str, pd.DataFrame]:
    """Return closed UTC tails. Only the selected hourly series can exceed 300 bars.

    Hourly peers share the last close. Reindex peers by UTC open without filling
    prior missing observations. Five-minute and daily frames share the full index.
    """
    if type(asset) is not str or not re.fullmatch(r"[A-Z][A-Z0-9]{0,11}", asset):
        raise ValueError("invalid asset symbol")
    if type(step) is not int or step not in _STEPS:
        raise ValueError("unsupported bar interval")
    peers = PANEL if step == 86400 else ("ETH" if asset == "BTC" else "BTC",)
    symbols = (asset, *(s for s in peers if s != asset))
    end = int(time.time()) // step * step
    deadline = monotonic() + 14
    pool = ThreadPoolExecutor(max_workers=max(4, len(symbols)))
    try:
        pending = {s: pool.submit(_page, s, step, end) for s in symbols}
        try:
            bars = pending[asset].result(timeout=max(0, deadline - monotonic()))
        except TimeoutError:
            raise ValueError(f"{asset}-USD Coinbase data unavailable") from None
        if step == _HOUR:
            _extend_hourly(pool, asset, bars, end, deadline)
        market = {
            asset: _history(asset, bars, step, end, 1440 if step == _HOUR else 300)
        }
        for symbol in symbols[1:]:
            try:
                peer = pending[symbol].result(timeout=max(0, deadline - monotonic()))
                market[symbol] = _history(symbol, peer, step, end)
            except (ValueError, TimeoutError):
                continue
    finally:
        # A slow optional page must not hold the display past the refresh budget.
        pool.shutdown(wait=False, cancel_futures=True)
    if int(time.time()) // step * step != end:
        raise ValueError("bar closed during Coinbase refresh")
    if step == _HOUR:
        return market
    size = min(map(len, market.values()))
    return {s: frame.tail(size) for s, frame in market.items()}
