"""Jupiter GUM public marks, signed hourly funding and isolated paper valuation.

The model follows the Perps board's first maintenance tier and hourly funding
approximation. Market snapshots do not capture intrapoll liquidation touches.
No wallet, private endpoint, signing interface or order submission.
"""

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from http.client import HTTPException, HTTPSConnection

from . import market

SYMBOLS = ("ZEC", "HYPE", "NEAR", "JUP", "BNB")
MAX_FUNDING_AGE = 300
STRESS_BPS = 100
HOST = "api.gum.ag"
ROOT = "/app/perps/"


def _read(resource):
    """Use one bounded GET, never a redirect or an authenticated request."""
    client = HTTPSConnection(HOST, timeout=4)
    try:
        client.request("GET", ROOT + resource, headers={"Cache-Control": "no-cache"})
        with client.getresponse() as response:
            if (
                response.status != 200
                or response.headers.get_content_type() != "application/json"
            ):
                raise ValueError("GUM response unavailable")
            raw = response.read(market.MAX_BYTES + 1)
            if len(raw) > market.MAX_BYTES:
                raise ValueError("GUM response too large")
            return json.loads(raw, object_pairs_hook=market._unique)
    except (HTTPException, OSError, OverflowError, RecursionError) as exc:
        raise ValueError("GUM public read failed") from exc
    finally:
        client.close()


def _rate(value):
    if type(value) not in (int, float) or not -10000 < value < 10000:
        raise ValueError("invalid GUM funding rate")
    return value


def _symbol(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Z][A-Z0-9]{0,11}", value))


def _identity(row):
    """Legacy daily records have no venue. Only tagged catalog markets may expand."""
    symbol = row.get("symbol")
    if "venue" not in row:
        return symbol in SYMBOLS
    return (
        _symbol(symbol)
        and row["venue"] == "GUM"
        and row.get("market") == f"GUM:{symbol}"
    )


def _funding(symbol):
    if not _symbol(symbol):
        raise ValueError("invalid GUM funding symbol")
    try:
        row = _read("fundingRate/" + symbol)
        if (
            isinstance(row, dict)
            and row.get("symbol") == symbol
            and type(row.get("fundingUpdateTimestamp")) is int
        ):
            return _rate(row.get("rateBps1h")), row["fundingUpdateTimestamp"]
    except ValueError:
        pass
    return None


def _parse(symbol, catalog, funding, now, *, listed=False):
    if (
        not _symbol(symbol)
        or (not listed and symbol not in SYMBOLS)
        or not isinstance(catalog, list)
    ):
        raise ValueError("invalid GUM market")
    rows = [r for r in catalog if isinstance(r, dict) and r.get("symbol") == symbol]
    if len(rows) != 1 or (not listed and rows[0].get("status") != "active"):
        raise ValueError("missing, duplicated or inactive GUM market")
    row = rows[0]
    tiers = row.get("riskTiers")
    limits = row.get("orderLimitConfig")
    if (
        not isinstance(tiers, list)
        or not tiers
        or not isinstance(tiers[0], dict)
        or not isinstance(limits, dict)
        or not isinstance(limits.get("market"), dict)
    ):
        raise ValueError("missing GUM market limits")
    tier = tiers[0]
    limit = limits["market"]
    number = market._number
    if (
        type(row.get("timestamp")) is not int
        or not 0 <= now - row["timestamp"] <= market.MAX_AGE
    ):
        raise ValueError("stale GUM mark")
    rate = funding[0] if funding and 0 <= now - funding[1] <= MAX_FUNDING_AGE else None
    snap = {
        "symbol": symbol,
        "at": row["timestamp"],
        "price": row.get("markPrice"),
        "samples": [],
        "funding_bps": rate,
        "taker_bps": row.get("takerFeeBps"),
        "maintenance_bps": tier.get("maintenanceMarginRatioBps"),
        "liquidation_bps": row.get("liquidationFeeBps"),
        "tier_cap": tier.get("notionalCap"),
        "max_leverage": min(
            number(tier.get("maxLeverage")), number(row.get("maxLeverage"))
        ),
        "step": row.get("stepSize"),
        "min_units": limit.get("minOrderQty"),
        "min_usd": limit.get("minOrderNotional"),
        "max_units": min(
            number(limit.get("maxOpenOrderQty")), number(limit.get("maxCloseOrderQty"))
        ),
        "max_usd": min(
            number(limit.get("maxOpenOrderNotional")),
            number(limit.get("maxCloseOrderNotional")),
            number(row.get("maxAccountPositionNotional")),
        ),
        "oi_room": max(
            0,
            number(row.get("maxMarketOpenInterest"))
            - number(row.get("openInterest"), allow_zero=True),
        ),
    }
    if listed:
        # A paused market still needs an exit valuation if its mark is fresh.
        snap.update(
            venue="GUM", market=f"GUM:{symbol}", tradable=row.get("status") == "active"
        )
    check_snapshot(snap)
    return snap


def check_snapshot(snap):
    """Verify the data shape and return the mark timestamp in microseconds."""
    if (
        not isinstance(snap, dict)
        or not _identity(snap)
        or type(snap.get("at")) is not int
    ):
        raise ValueError("invalid GUM snapshot")
    for key in (
        "at",
        "price",
        "taker_bps",
        "maintenance_bps",
        "liquidation_bps",
        "tier_cap",
        "max_leverage",
        "step",
        "min_units",
        "min_usd",
        "max_units",
        "max_usd",
    ):
        market._number(snap.get(key))
    market._number(snap.get("oi_room"), allow_zero=True)
    if "funding_bps" not in snap:
        raise ValueError("missing GUM funding field")
    if snap["funding_bps"] is not None:
        _rate(snap["funding_bps"])
    stamp = snap["at"] * 1_000_000
    if (
        snap["taker_bps"] > STRESS_BPS
        or snap["maintenance_bps"] + snap["liquidation_bps"] + STRESS_BPS >= 10000
        or snap.get("samples", []) not in ([], [[stamp, snap["price"]]])
    ):
        raise ValueError("unsupported GUM fee or mark data")
    return stamp


def snapshots():
    """Fetch the catalog once. A failed funding read cannot affect another coin."""
    with ThreadPoolExecutor(max_workers=len(SYMBOLS) + 1) as pool:
        catalog = pool.submit(_read, "markets")
        rates = dict(zip(SYMBOLS, pool.map(_funding, SYMBOLS), strict=True))
    data = catalog.result()
    now = int(time.time())
    result = {}
    for symbol in SYMBOLS:
        try:
            snap = _parse(symbol, data, rates[symbol], now)
        except ValueError:
            continue
        if snap["funding_bps"] is not None:
            result[symbol] = snap
    return result


def snapshot(symbol):
    """A held position still needs a price during a funding outage."""
    if symbol not in SYMBOLS:
        raise ValueError("unsupported GUM symbol")
    with ThreadPoolExecutor(max_workers=2) as pool:
        catalog = pool.submit(_read, "markets")
        funding = _funding(symbol)
    return _parse(symbol, catalog.result(), funding, int(time.time()))


def valid_position(p):
    if (
        not isinstance(p, dict)
        or not _identity(p)
        or p.get("side") not in ("long", "short")
        or p.get("leverage") != market.LEVERAGE
        or any(
            type(p.get(k)) is not int or p[k] < 0
            for k in (
                "opened",
                "at",
                "observed_us",
                "gap_s",
                "worst_gap_s",
                "funding_gap_s",
            )
        )
        or not 0 < p["opened"] <= p["at"]
        or p["observed_us"] != p["at"] * 1_000_000
        or any(type(p.get(k)) is not bool for k in ("liquidated", "stress_liquidated"))
    ):
        return False
    try:
        for key in ("size_usd", "collateral_usd", "entry", "units", "entry_fee_bps"):
            market._number(p.get(key))
        _rate(p.get("funding_bps"))
        if (
            type(p.get("carry_usd")) not in (int, float)
            or not -1e15 < p["carry_usd"] < 1e15
        ):
            return False
        market._number(p.get("stress_carry_usd"), allow_zero=True)
        for prefix in ("", "stress_"):
            if p[prefix + "liquidated"]:
                market._number(p.get(prefix + "liquidation"), allow_zero=True)
                loss = p.get(prefix + "net_usd")
                if (
                    type(loss) not in (int, float)
                    or not -p["collateral_usd"] <= loss <= 0
                ):
                    return False
    except ValueError:
        return False
    return (
        p["size_usd"] <= market.SIZE
        and p["collateral_usd"] <= market.COLLATERAL
        and p["entry_fee_bps"] <= STRESS_BPS
        and math.isclose(p["size_usd"], p["entry"] * p["units"], rel_tol=1e-12)
        and p["collateral_usd"] == p["size_usd"] / market.LEVERAGE
    )


def open_position(side, snap):
    observed = check_snapshot(snap)
    direction = market._direction(side)
    if snap.get("tradable", True) is not True:
        raise ValueError("GUM market closed for entries")
    if snap["funding_bps"] is None or snap["max_leverage"] < market.LEVERAGE:
        raise ValueError("missing GUM funding or unsupported leverage")
    entry = snap["price"] * (1 + direction * market.SLIPPAGE)
    step = Decimal(str(snap["step"]))
    lot = step * Decimal(str(entry))
    # Floor whole lots before converting to floats. Never round up the stake.
    lots = Decimal(str(market.SIZE)) // lot
    units = float(lots * step)
    size = float(lots * lot)
    if (
        not snap["min_units"] <= units <= snap["max_units"]
        or not snap["min_usd"]
        <= size
        <= min(snap["max_usd"], snap["oi_room"], market.SIZE)
        or market.SIZE >= snap["tier_cap"]
    ):
        raise ValueError("GUM size outside order or margin limits")
    p = {
        "symbol": snap["symbol"],
        "side": side,
        "units": units,
        "entry": entry,
        "size_usd": size,
        "collateral_usd": size / market.LEVERAGE,
        "leverage": market.LEVERAGE,
        "opened": snap["at"],
        "at": snap["at"],
        "observed_us": observed,
        "entry_fee_bps": snap["taker_bps"],
        "funding_bps": snap["funding_bps"],
        "carry_usd": 0.0,
        "stress_carry_usd": 0.0,
        "funding_gap_s": 0,
        "gap_s": 0,
        "worst_gap_s": 0,
        "liquidated": False,
        "stress_liquidated": False,
    }
    if "venue" in snap:
        p.update(venue="GUM", market=snap["market"])
    result = mark(p, snap)
    if (
        result["liquidated"]
        or result["stress_liquidated"]
        or units * result["liquidation"] >= snap["tier_cap"]
    ):
        raise ValueError("GUM liquidation buffer or maintenance tier exceeded")
    return result


def can_open(side, snap):
    try:
        open_position(side, snap)
    except (ValueError, ArithmeticError):
        return False
    return True


def _value(p, snap, stress, carry):
    prefix = "stress_" if stress else ""
    direction = market._direction(p["side"])
    opened = STRESS_BPS if stress else p["entry_fee_bps"]
    closing = STRESS_BPS if stress else snap["taker_bps"]
    equity = (
        p["collateral_usd"]
        - p["size_usd"] * opened * market.BP
        - market.NETWORK_USD
        - carry
    )
    reserve = (snap["maintenance_bps"] + closing + snap["liquidation_bps"]) * market.BP
    threshold = max(
        0.0, (direction * p["entry"] - equity / p["units"]) / (direction - reserve)
    )
    price = snap["price"] * (1 - direction * market.SLIPPAGE)
    if p[prefix + "liquidated"]:
        # An earlier stress liquidation remains final even if the quote recovers.
        return {
            prefix + k: p[prefix + k] for k in ("liquidation", "liquidated", "net_usd")
        }
    busted = direction * (snap["price"] - threshold) <= 0
    if busted:
        closing += snap["liquidation_bps"]
    balance = (
        equity
        + direction * p["units"] * (price - p["entry"])
        - price * p["units"] * closing * market.BP
        - market.NETWORK_USD
    )
    return {
        prefix + "liquidation": threshold,
        prefix + "liquidated": busted,
        prefix + "net_usd": max(0, balance) - p["collateral_usd"],
    }


def mark(position, snap):
    observed = check_snapshot(snap)
    if (
        not valid_position(position)
        or position["symbol"] != snap["symbol"]
        or position["observed_us"] > observed
    ):
        raise ValueError("invalid GUM holding or reversed quote clock")
    direction = market._direction(position["side"])
    elapsed = snap["at"] - position["at"]
    hours = snap["at"] // 3600 - position["at"] // 3600
    missing = snap["funding_bps"] is None
    current = position["funding_bps"] if missing else snap["funding_bps"]
    rate = direction * position["funding_bps"]
    gap = elapsed if elapsed > market.GAP_SECONDS else 0
    # Funding settles on UTC hour boundaries. During an outage retain the
    # worse known endpoint and suppress credits for unobserved settlements.
    if gap or missing or position.get("funding_missing"):
        rate = max(0, rate, direction * current)
    delta = hours * position["units"] * snap["price"] * market.BP * rate
    carry = position["carry_usd"] + delta
    stressed = position["stress_carry_usd"] + 2 * max(0, delta)
    return {
        **position,
        **_value(position, snap, False, carry),
        **_value(position, snap, True, stressed),
        "at": snap["at"],
        "observed_us": observed,
        "exit": snap["price"] * (1 - direction * market.SLIPPAGE),
        "funding_bps": current,
        "funding_missing": missing,
        "carry_usd": carry,
        "stress_carry_usd": stressed,
        "gap_s": position["gap_s"] + gap,
        "funding_gap_s": position["funding_gap_s"] + (elapsed if missing else 0),
        "worst_gap_s": max(position["worst_gap_s"], elapsed),
    }
