"""Paper BTC, ETH and SOL perpetuals on Jupiter JLP. No wallet or order interfaces.

Use Jupiter's Pyth history as a public proxy for the venue oracle, which also
uses Edge and Chainlink. Polling can miss liquidations and changes in borrow.
The hourly JLP borrow rate applies to full size. There is no separate funding.
https://docs.jup.ag/user-docs/trade/perps/technical-reference
https://docs.jup.ag/user-docs/trade/perps/fees
https://docs.jup.ag/user-docs/trade/perps/liquidation
"""

from __future__ import annotations

import json
import math
import re
import time
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPSConnection
from typing import NamedTuple
from urllib.parse import urlencode


class _Market(NamedTuple):
    mint: str
    feed: int
    usd_per_impact_bp: int


# Jupiter JLP only. The pools and Pyth feed IDs are paired deliberately:
# pool-info gives the terms for the requested mint without echoing its name.
_MARKETS = {
    "BTC": _Market("3NZ9JMVBmGAqocybic2c7LQCJScmgsAZ6vQqTDzcqmJh", 1, 1_500_000),
    "ETH": _Market("7vfCXTUXx5WJV5JADk17DUJ4ksgau7utNKj4b963voxs", 2, 750_000),
    "SOL": _Market("So11111111111111111111111111111111111111112", 6, 375_000),
}
SYMBOLS = tuple(_MARKETS)
HOST = "perps-api.jup.ag"
POOL = "/v1/pool-info?mint="
PRICES = "/v1/pyth/fixed_rate%40200ms/prices"
MAX_BYTES = 65536
MAX_AGE = 12
GAP_SECONDS = 30
COLLATERAL = 10.0
LEVERAGE = 10
SIZE = COLLATERAL * LEVERAGE
BP = 1 / 10_000
# All three JLP markets use the same 500x protocol maintenance limit.
MAINTENANCE = SIZE / 500
# Scenario assumptions. Opening and closing each use one transaction. Only
# longs convert USDC to the underlying and back at the 10 bp base fee.
# Dynamic pool weight adjustments and refundable request rent are excluded.
SLIPPAGE = 5 * BP
NETWORK_USD = 0.01
SWAP_RATE = 10 * BP


def _market(symbol: str) -> _Market:
    if not isinstance(symbol, str) or symbol not in _MARKETS:
        raise ValueError("unsupported JLP market")
    return _MARKETS[symbol]


def _unique(pairs: list) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field in Jupiter market data")
    return obj


def _read(path: str, *, yolo: bool = False) -> dict:
    """Bounded public Jupiter GET. No redirects, cookies or credentials."""
    connection = HTTPSConnection("yolo-api.jup.ag" if yolo else HOST, timeout=5)
    try:
        headers = {"Cache-Control": "no-cache"}
        if yolo:
            headers["User-Agent"] = "SolMarginTrader/1.0 (paper market monitor)"
        connection.request("GET", path, headers=headers)
        with connection.getresponse() as response:
            if (
                response.status != 200
                or response.headers.get_content_type() != "application/json"
            ):
                raise ValueError("Jupiter market data unavailable")
            raw = response.read(MAX_BYTES + 1)
            date = parsedate_to_datetime(response.getheader("Date", ""))
            if (
                date.tzinfo is None
                or not -2 <= time.time() - date.timestamp() <= MAX_AGE
            ):
                raise ValueError("stale Jupiter response")
            if len(raw) > MAX_BYTES:
                raise ValueError("Jupiter market response too large")
            return json.loads(raw, object_pairs_hook=_unique)
    except (HTTPException, OSError, OverflowError, RecursionError) as exc:
        raise ValueError("Jupiter market read failed") from exc
    finally:
        connection.close()


def _number(value: object, *, allow_zero: bool = False) -> float:
    if type(value) not in (float, int) or not (0 <= value <= 1e15):
        raise ValueError("invalid market number")
    if not allow_zero and value == 0:
        raise ValueError("expected positive market number")
    return float(value)


def _term(pool: dict, name: str) -> float:
    value = pool.get(name)
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,15}(?:\.[0-9]{1,15})?", value):
        value = float(value)
    return _number(value, allow_zero=True)


def _check_snapshot(snap: dict) -> int:
    if not isinstance(snap, dict) or type(snap.get("at")) is not int:
        raise ValueError("missing JLP market timestamp")
    _market(snap.get("symbol", "ETH"))
    _number(snap["at"])
    _number(snap.get("price"))
    if _number(snap.get("base_bps")) != 6 or _number(snap.get("impact_cap_bps")) != 94:
        raise ValueError("JLP fee schedule has changed")
    for side in ("long", "short"):
        if _number(snap.get(side + "_borrow_bps"), allow_zero=True) >= 10_000:
            raise ValueError("invalid hourly borrow rate")
        _number(snap.get(side + "_liquidity_usd"), allow_zero=True)
    return _check_samples(snap)


def _check_samples(snap: dict) -> int:
    """Return the precise oracle timestamp, or the bar time for replays."""
    samples = snap.get("samples", [])
    if not isinstance(samples, list) or len(samples) > 150:
        raise ValueError("invalid oracle sample history")
    previous = 0
    for sample in samples:
        if (
            not isinstance(sample, list)
            or len(sample) != 2
            or type(sample[0]) is not int
            or not previous < sample[0]
        ):
            raise ValueError("invalid oracle sample")
        previous = sample[0]
        _number(sample[1])
    if samples and (
        previous // 1_000_000 != snap["at"] or samples[-1][1] != snap["price"]
    ):
        raise ValueError("mismatched oracle quote")
    return previous or snap["at"] * 1_000_000


def _parse_samples(prices: dict, now: int, symbol: str, feed: int) -> dict:
    """Both Jupiter Pyth endpoints return prices on the same microsecond clock."""
    if not isinstance(prices, dict) or type(now) is not int:
        raise ValueError(f"invalid {symbol} oracle data")
    rows = prices.get("data")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 150:
        raise ValueError(f"missing {symbol} oracle samples")
    seen = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or type(row.get("price_feed_id")) is not int
            or row["price_feed_id"] != feed
        ):
            raise ValueError(f"incorrect {symbol} oracle feed")
        stamp, raw, exponent = (
            row.get("feed_update_timestamp"),
            row.get("price"),
            row.get("exponent"),
        )
        if (
            type(stamp) is not int
            or not 0 < stamp <= (now + 1) * 1_000_000 - 1
            or type(raw) is not int
            or type(exponent) is not int
            or not -18 <= exponent <= 18
        ):
            raise ValueError(f"invalid {symbol} oracle sample")
        price = _number(_number(raw) * 10.0**exponent)
        if stamp in seen and price != seen[stamp]:
            raise ValueError("conflicting oracle samples")
        seen[stamp] = price
    last = max(seen)
    if now - last // 1_000_000 > MAX_AGE:
        raise ValueError(f"stale {symbol} price")
    return {
        "symbol": symbol,
        "at": last // 1_000_000,
        "price": seen[last],
        "samples": [[t, seen[t]] for t in sorted(seen)],
    }


def parse_snapshot(pool: dict, prices: dict, now: int, symbol: str = "ETH") -> dict:
    """Parse a 10-second window. Preserve sub-second quotes for barrier checks."""
    spec = _market(symbol)
    if not isinstance(pool, dict) or pool.get("mint", spec.mint) != spec.mint:
        raise ValueError(f"invalid {symbol} market data")
    snap = {
        **_parse_samples(prices, now, symbol, spec.feed),
        "base_bps": _term(pool, "openFeePercent") * 100,
        "impact_cap_bps": _term(pool, "maxPriceImpactFeePercent") * 100,
    }
    for side in ("long", "short"):
        snap[side + "_borrow_bps"] = _term(pool, side + "BorrowRatePercent") * 100
        snap[side + "_liquidity_usd"] = _term(pool, side + "AvailableLiquidity")
    _check_snapshot(snap)
    return snap


def snapshot(symbol: str = "ETH") -> dict:
    spec = _market(symbol)
    pool = _read(POOL + spec.mint)
    end = int(time.time()) - 1
    query = urlencode(
        {"feedId": spec.feed, "fromMs": (end - 10) * 1000, "toMs": end * 1000}
    )
    return parse_snapshot(pool, _read(PRICES + "?" + query), int(time.time()), symbol)


def _direction(side: str) -> int:
    if side not in ("long", "short"):
        raise ValueError("expected long or short")
    return 1 if side == "long" else -1


def open_position(side: str, snap: dict) -> dict:
    """Open a single hypothetical position. Actual execution cannot use this model."""
    observed_us = _check_snapshot(snap)
    direction = _direction(side)
    if snap[side + "_liquidity_usd"] < SIZE:
        raise ValueError("insufficient JLP liquidity")
    position = {
        "symbol": snap.get("symbol", "ETH"),
        "side": side,
        "collateral_usd": COLLATERAL,
        "size_usd": SIZE,
        "leverage": LEVERAGE,
        "opened": snap["at"],
        "at": snap["at"],
        "observed_us": observed_us,
        "entry": snap["price"] * (1 + direction * SLIPPAGE),
        "borrow_bps": snap[side + "_borrow_bps"],
        "carry_usd": 0.0,
        "gap_s": 0,
        "worst_gap_s": 0,
        "liquidated": False,
        "stress_liquidated": False,
    }
    return mark(position, snap)


def _value(
    position: dict, snap: dict, stress: bool, observations: list, carry_rate: float
) -> dict:
    """Estimate a close under baseline or capped impact with doubled borrowing."""
    prefix = "stress_" if stress else ""
    direction = _direction(position["side"])
    entry = position["entry"]
    swap = SWAP_RATE if direction == 1 else 0
    # Liquidation uses base and linear fees only. The ordinary close can also
    # incur imbalance impact. Network costs use SOL outside position margin.
    spec = _market(snap.get("symbol", "ETH"))
    linear_bps = min(snap["impact_cap_bps"], math.ceil(SIZE / spec.usd_per_impact_bp))
    close_reserve = SIZE * (snap["base_bps"] + linear_bps) * BP
    fee = (
        SIZE * (snap["base_bps"] + snap["impact_cap_bps"]) * BP
        if stress
        else close_reserve
    )
    margin = COLLATERAL * (1 - swap) - fee

    def threshold(seconds: float) -> float:
        carry = (position["carry_usd"] + carry_rate * seconds) * (2 if stress else 1)
        buffer = margin - close_reserve - MAINTENANCE - carry
        return entry * (1 - direction * buffer / SIZE)

    # A temporary breach stays liquidated even after the price recovers.
    level = threshold(snap["at"] - position["at"])
    liquidated = position[prefix + "liquidated"]
    if not liquidated:
        for seconds, price in observations:
            trigger = threshold(seconds)
            if direction * (price - trigger) <= 0:
                level, liquidated = trigger, True
                break
    else:
        level = _number(position.get(prefix + "liquidation"))
    if liquidated:
        net = -COLLATERAL - NETWORK_USD
    else:
        exit_price = snap["price"] * (1 - direction * SLIPPAGE)
        gross = direction * SIZE * (exit_price - entry) / entry
        carry = (position["carry_usd"] + carry_rate * (snap["at"] - position["at"])) * (
            2 if stress else 1
        )
        returned = max(0.0, margin + gross - fee - carry)
        net = returned * (1 - swap) - COLLATERAL - 2 * NETWORK_USD
    return {
        prefix + "net_usd": net,
        prefix + "liquidation": level,
        prefix + "liquidated": liquidated,
    }


def mark(position: dict, snap: dict) -> dict:
    """Revalue a JSON-roundtrippable holding without mutating it or sending orders."""
    observed_us = _check_snapshot(snap)
    if not isinstance(position, dict):
        raise TypeError("missing paper position")
    # Pre-rotation ETH records had no symbol. Never adopt a replacement
    # market from a new quote when recovering one of those positions.
    symbol = position.get("symbol", "ETH")
    if symbol != snap.get("symbol", "ETH"):
        raise ValueError("JLP position and quote symbols differ")
    side = position.get("side")
    direction = _direction(side)
    if (
        position.get("size_usd") != SIZE
        or position.get("collateral_usd") != COLLATERAL
        or position.get("leverage") != LEVERAGE
        or type(position.get("liquidated")) is not bool
        or type(position.get("stress_liquidated")) is not bool
        or any(
            type(position.get(key)) is not int or position[key] < 0
            for key in ("opened", "at", "gap_s", "worst_gap_s")
        )
        or not 0 < position["opened"] <= position["at"] <= snap["at"]
        or type(position.get("observed_us")) is not int
        or position["observed_us"] // 1_000_000 != position["at"]
        or position["observed_us"] > observed_us
    ):
        raise ValueError("invalid JLP paper position or reversed market clock")
    _number(position.get("entry"))
    _number(position.get("carry_usd"), allow_zero=True)
    rate = _number(position.get("borrow_bps"), allow_zero=True)
    if rate >= 10_000:
        raise ValueError("invalid saved borrow rate")
    elapsed = snap["at"] - position["at"]
    current = snap[side + "_borrow_bps"]
    gap = elapsed if elapsed > GAP_SECONDS else 0
    # The rate observed at the start of each interval prevails until the next
    # poll. Across outages use the worse endpoint and flag unobserved time.
    if gap:
        rate = max(rate, current)
    carry_rate = SIZE * rate * BP / 3600
    observations = [
        (min(elapsed, (stamp - position["observed_us"]) / 1_000_000), price)
        for stamp, price in snap.get("samples", [])
        if position["observed_us"] < stamp < observed_us
    ]
    observations.append((elapsed, snap["price"]))
    base = _value(position, snap, False, observations, carry_rate)
    stress = _value(position, snap, True, observations, carry_rate)
    return {
        **position,
        **base,
        **stress,
        "symbol": symbol,
        "at": snap["at"],
        "observed_us": observed_us,
        "exit": base["liquidation"]
        if base["liquidated"]
        else snap["price"] * (1 - direction * SLIPPAGE),
        "borrow_bps": current,
        "carry_usd": position["carry_usd"] + carry_rate * elapsed,
        "gap_s": position["gap_s"] + gap,
        "worst_gap_s": max(position["worst_gap_s"], elapsed),
    }
