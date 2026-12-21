"""Closed Kraken USD daily candles for Jupiter paper signals, never execution prices.

Kraken returns up to 720 OHLC rows. Pin a local archive, require a week of
overlap with the public endpoint and drop the active UTC candle every time.
https://docs.kraken.com/exchange/guides/general/historical-data
"""

import csv
import hashlib
import json
import math
import re
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import NamedTuple

DAY = 86_400
START = 1_640_995_200  # 2022-01-01 UTC, including study warm-up
CUT = 1_790_812_800  # 2026-10-01 UTC, exclusive end of the archive
OVERLAP = 7
SINCE = CUT - OVERLAP * DAY
DECIMAL = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,18})?")
ARCHIVE = Path.home() / ".cache/solmargintrader/opportunity-frontier/kraken-2026q3"
# Breadth and comparison inputs only. The portfolio follows ranking.SYMBOLS.
PEERS = ("ADA", "BCH", "DOT", "LINK", "LTC", "XRP")
# The files have no symbol column. Bind each digest to its expected REST key.
MARKETS = {
    "BTC": (
        "XXBTZUSD",
        "XBTUSD_1440.csv",
        "27fd91e9528d421c606ff7cd37bf3b8a4eed3b39631beb09ac8aec36a9b69266",
    ),
    "ETH": (
        "XETHZUSD",
        "ETHUSD_1440.csv",
        "63f81fbd846bf54f7a55e4ac98e8da42bd419ebbf70227fbf15272add46cec63",
    ),
    "SOL": (
        "SOLUSD",
        "SOLUSD_1440.csv",
        "6f4f69714095aa26c673b2d7002ee56ef7efe76d07fc5f946d1906ce41cb825e",
    ),
    "ZEC": (
        "XZECZUSD",
        "ZECUSD_1440.csv",
        "60ee7ce00515171b9fd9c4fb15a3d56b11cd5fb0680251ce09d503b9a344709a",
    ),
    "HYPE": (
        "HYPEUSD",
        "HYPEUSD_1440.csv",
        "b3a7bbdf1bc8b72736b8c9a3bb5b5180616a650a991da268594fc2ef3dbd18c6",
    ),
    "NEAR": (
        "NEARUSD",
        "NEARUSD_1440.csv",
        "44f397bfcfc7ca8a87ed433f5be34580a3c9016cfe5bbb072732e8c05c0bc376",
    ),
    "JUP": (
        "JUPUSD",
        "JUPUSD_1440.csv",
        "0a349f388c1b33ee50c8d6adcf07cb2d587493b84c18f4c69b1c9d7b05870dfd",
    ),
    "BNB": (
        "BNBUSD",
        "BNBUSD_1440.csv",
        "40d89447a7da1c0205030c4cf818a5ce4c772070362a1a472f74baa84caa542d",
    ),
    # Additional daily receipts from the BTC filter study.
    "ADA": (
        "ADAUSD",
        "ADAUSD_1440.csv",
        "b8487515fd0a31147bf928b1eb2febb70813fe8db2f95e0fa69d14d570857590",
    ),
    "BCH": (
        "BCHUSD",
        "BCHUSD_1440.csv",
        "9feb40f5c8fd43e8d41a256d979a36f54829173123d9e039fabd62ecb309d1e0",
    ),
    "DOT": (
        "DOTUSD",
        "DOTUSD_1440.csv",
        "33cb153ba06cf70811a880780368c97a74eb44e6dd2aa9c2597c22c2016aeaa2",
    ),
    "LINK": (
        "LINKUSD",
        "LINKUSD_1440.csv",
        "eade8ae89b763e953b5a3275e82eb036d241e2501b5b1f808d85654228d01f70",
    ),
    "LTC": (
        "XLTCZUSD",
        "LTCUSD_1440.csv",
        "64f31cd10d75a048bc95666f3e5cbc5d83fba5eca7e126c235bea32cb88afcce",
    ),
    "XRP": (
        "XXRPZUSD",
        "XRPUSD_1440.csv",
        "479cd9e37cd8de2eb4a3ad3de8ed1a224c6d8139dc5ac6cea1a02f061ff48c26",
    ),
}

# First UTC bar in each later listing's pinned archive. Never backfill a
# pre-listing gap or advance the start to mask a missing day.
_LATER_STARTS = {
    "HYPE": 1_769_558_400,  # 2026-01-28
    "NEAR": 1_655_337_600,  # 2022-06-16
    "JUP": 1_706_659_200,  # 2024-01-31
    "BNB": 1_745_280_000,  # 2025-04-22
}


class Bar(NamedTuple):
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


def start_for(symbol: str) -> int:
    """Earliest permitted daily signal input for this market."""
    if not isinstance(symbol, str) or symbol not in MARKETS:
        raise ValueError("unknown Kraken daily market")
    return _LATER_STARTS.get(symbol, START)


def _bar(stamp, prices, volume, trades):
    if type(trades) is not int or trades <= 0:
        raise ValueError("missing Kraken trades")
    values = [*prices, volume]
    if any(not isinstance(x, str) or not DECIMAL.fullmatch(x) for x in values):
        raise ValueError("invalid Kraken decimal")
    opening, high, low, close, qty = map(float, values)
    if not (0 < low <= min(opening, close) <= max(opening, close) <= high and qty > 0):
        raise ValueError("invalid Kraken candle")
    return Bar(stamp, opening, high, low, close, qty)


def _archive(filename, digest, start):
    with (ARCHIVE / filename).open("rb") as src:
        raw = src.read(512 * 1024)
        if src.read(1) or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Kraken daily archive changed")
    bars = []
    for row in csv.reader(raw.decode("ascii").splitlines()):
        if len(row) != 7:
            raise ValueError("unexpected Kraken archive row")
        stamp = int(row[0])
        if stamp < start:
            continue
        if stamp != start + len(bars) * DAY:
            raise ValueError("discontinuous Kraken archive")
        bars.append(_bar(stamp, row[1:5], row[5], int(row[6])))
    if start + len(bars) * DAY != CUT:
        raise ValueError("incomplete Kraken archive")
    return bars


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate Kraken field")
    return obj


def _read(pair):
    connection = HTTPSConnection("api.kraken.com", timeout=8)
    try:
        connection.request(
            "GET", f"/0/public/OHLC?pair={pair}&interval=1440&since={SINCE}"
        )
        with connection.getresponse() as response:
            if (
                response.status != 200
                or response.headers.get_content_type() != "application/json"
            ):
                raise ValueError("Kraken OHLC unavailable")
            raw = response.read(256 * 1024 + 1)
            if len(raw) > 256 * 1024:
                raise ValueError("oversized Kraken response")
            return json.loads(raw, object_pairs_hook=_unique)
    finally:
        connection.close()


def _recent(payload, pair, today):
    if not isinstance(payload, dict) or payload.get("error") != []:
        raise ValueError("Kraken OHLC error")
    result = payload.get("result")
    if not isinstance(result, dict) or set(result) != {pair, "last"}:
        raise ValueError("wrong Kraken market")
    rows = result[pair]
    if (
        not isinstance(rows, list)
        or len(rows) != (today - SINCE) // DAY + 1
        or type(result["last"]) is not int
        or result["last"] != today - DAY
    ):
        raise ValueError("incomplete Kraken daily history")
    bars = []
    for i, row in enumerate(rows):
        if (
            not isinstance(row, list)
            or len(row) != 8
            or type(row[0]) is not int
            or row[0] != SINCE + i * DAY
        ):
            raise ValueError("discontinuous Kraken OHLC data")
        if row[0] < today:
            bars.append(_bar(row[0], row[1:5], row[6], row[7]))
    return bars


def history(symbol: str, now: int) -> list[Bar]:
    """Return all UTC days from the pinned start through yesterday, or fail closed."""
    start = start_for(symbol)
    if type(now) is not int:
        raise ValueError("invalid daily history request")
    today = now - now % DAY
    if today < CUT or today >= SINCE + 720 * DAY:
        raise ValueError("Kraken daily archive does not cover this window")
    pair, filename, digest = MARKETS[symbol]
    try:
        base = _archive(filename, digest, start)
        recent = _recent(_read(pair), pair, today)
    except (OSError, HTTPException, csv.Error, RecursionError) as exc:
        raise ValueError("Kraken daily history unavailable") from exc
    for old, new in zip(base[-OVERLAP:], recent[:OVERLAP], strict=True):
        # Archive and REST volumes differ slightly in decimal rounding.
        if old[:5] != new[:5] or not math.isclose(
            old.volume, new.volume, rel_tol=1e-12, abs_tol=1e-8
        ):
            raise ValueError("Kraken archive and API disagree")
    return base + recent[OVERLAP:]
