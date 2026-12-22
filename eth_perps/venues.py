"""Public Jupiter catalogs, closed bars and venue-specific paper valuations.

The same ticker can identify three different contracts. Never join by ticker
alone. The 1000x chart and oracle use Jupiter's YOLO Pyth service, whose feed
coverage differs from JLP's. No authentication, wallet data or order methods.
"""

import math
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

from oracle_leverage.exit50 import HOLD_US, D, bracketed_win_fee, quote_position

from . import bars, gum, market

YOLO = "1000x"
LEVERAGE = 500
MARGIN = int(market.COLLATERAL * D)
NOTIONAL = MARGIN * LEVERAGE
PYTH = "/pyth/fixed_rate%40200ms/"
ADDRESS = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


def _integer(value, minimum=0, maximum=2**64 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("invalid Jupiter integer")
    return value


def _amount(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9]{1,20}", value):
        raise ValueError("invalid Jupiter micro-USD")
    return _integer(int(value))


def _spec(venue, symbol, status="open", **extra):
    return dict(
        venue=venue,
        symbol=symbol,
        market=f"{venue}:{symbol}",
        leverage=LEVERAGE if venue == YOLO else market.LEVERAGE,
        tradable=status == "open",
        status=status,
        **extra,
    )


def _identity(spec):
    """Only a validated symbol can become part of a URL."""
    if not isinstance(spec, dict) or not spec:
        raise ValueError("missing market")
    symbol, venue = spec.get("symbol"), spec.get("venue")
    if (
        not gum._symbol(symbol)
        or venue not in ("JLP", "GUM", YOLO)
        or spec.get("market") != f"{venue}:{symbol}"
        or spec.get("leverage") != (LEVERAGE if venue == YOLO else market.LEVERAGE)
        or type(spec.get("tradable")) is not bool
    ):
        raise ValueError("invalid Jupiter market")
    identity = {"symbol": symbol, "market": spec["market"], "venue": venue}
    if venue == "JLP":
        market._market(symbol)
    else:
        address = spec.get("address")
        if not isinstance(address, str) or not ADDRESS.fullmatch(address):
            raise ValueError("invalid Jupiter market address")
        identity["address"] = address
    if venue == YOLO:
        identity["feed"] = _integer(spec.get("feed"), 1)
    return identity


def _match(spec, data):
    if not isinstance(data, dict) or any(
        data.get(k) != v for k, v in _identity(spec).items()
    ):
        raise ValueError("Jupiter market or feed changed")
    if spec["venue"] == YOLO:
        _integer(data["feed"], 1)


def _unique_rows(rows):
    if not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError("invalid Jupiter catalog")
    candidates = [
        row for row in rows if isinstance(row, dict) and gum._symbol(row.get("symbol"))
    ]
    counts = Counter(row["symbol"] for row in candidates)
    return (row for row in candidates if counts[row["symbol"]] == 1)


def _terms(data):
    """Normalize the published marginal win-fee tiers for our fixed margin."""
    fees, tiers = data.get("fees"), data.get("winFeeTiers")
    if not isinstance(fees, dict) or not fees or not isinstance(tiers, list):
        raise ValueError("missing 1000x fee schedule")
    rate = _integer(fees.get("winFeePpm"), 0, D)
    brackets = []
    for tier in tiers:
        if not isinstance(tier, dict) or ("above" in tier) == ("aboveBps" in tier):
            raise ValueError("bad 1000x fee tier")
        lower = (
            _amount(tier["above"])
            if "above" in tier
            else MARGIN * _integer(tier["aboveBps"], 1) // 10000
        )
        if lower <= (brackets[-1][0] if brackets else 0):
            raise ValueError("unordered 1000x fee tiers")
        brackets.append([lower, rate])
        rate = _integer(tier.get("ppm"), 0, D)
    brackets.append([None, rate])
    return {
        "close_fee_ppm": _integer(fees.get("closeFeePpm"), 0, D),
        "fee_brackets": brackets,
        "buffer_bps": _integer(data.get("liquidationBufferBps"), 0, 255),
        "max_win_multiple": _integer(data.get("maxWinMultiple"), 1),
        "max_hold_s": _integer(data.get("maxHoldSecs"), 1),
    }


def _check_terms(terms):
    """Check normalized terms again when reloading a position or replay."""
    if not isinstance(terms, dict) or not terms:
        raise ValueError("missing saved 1000x terms")
    _integer(terms.get("close_fee_ppm"), 0, D)
    _integer(terms.get("buffer_bps"), 0, 255)
    _integer(terms.get("max_win_multiple"), 1)
    _integer(terms.get("max_hold_s"), 1)
    tiers = terms.get("fee_brackets")
    if not isinstance(tiers, list) or not tiers:
        raise ValueError("missing 1000x fee brackets")
    lower = 0
    for i, tier in enumerate(tiers):
        if not isinstance(tier, list) or len(tier) != 2:
            raise ValueError("invalid 1000x fee bracket")
        _integer(tier[1], 0, D)
        if i == len(tiers) - 1:
            if tier[0] is not None:
                raise ValueError("incomplete 1000x fee brackets")
        else:
            lower = _integer(tier[0], lower + 1)


def _yolo_catalog():
    data = market._read("/markets", yolo=True)
    if not isinstance(data, dict) or type(data.get("paused")) is not bool:
        raise ValueError("missing 1000x catalog")
    terms = _terms(data)
    minimum = _amount(data.get("minMargin"))
    result = {}
    now = int(time.time())
    for row in _unique_rows(data.get("markets")):
        try:
            if any(type(row.get(k)) is not bool for k in ("closed", "closeOnly")):
                continue
            closes = row.get("closesAt")
            closed = row["closed"] or (
                closes is not None and _integer(closes, 1) <= now
            )
            status = (
                "paused"
                if data["paused"]
                else "closed"
                if closed
                else "close-only"
                if row["closeOnly"]
                else "open"
            )
            limit = _amount(row.get("maxMarketOi"))
            position = _amount(row.get("maxPositionOi"))
            room = {
                side: max(
                    0, min(NOTIONAL, position, limit - _amount(row.get(side + "Oi")))
                )
                for side in ("long", "short")
            }
            spec = _spec(
                YOLO,
                row["symbol"],
                status,
                address=row.get("address"),
                feed=row.get("feedId"),
                terms=terms,
                min_margin=minimum,
                room=room,
                closes_at=closes,
            )
            _identity(spec)
        except ValueError:
            continue
        result[spec["market"]] = spec
    return result


def catalog():
    """Discover contracts independently so an outage cannot hide other venues."""
    result = {f"JLP:{s}": _spec("JLP", s) for s in market.SYMBOLS}
    with ThreadPoolExecutor(max_workers=2) as pool:
        yolo = pool.submit(_yolo_catalog)
        try:
            for row in _unique_rows(gum._read("markets")):
                status = "open" if row.get("status") == "active" else "inactive"
                spec = _spec("GUM", row["symbol"], status, address=row.get("pubkey"))
                try:
                    _identity(spec)
                except ValueError:
                    continue
                result[spec["market"]] = spec
        except ValueError:
            pass
        try:
            result.update(yolo.result())
        except ValueError:
            pass
    return result


def _ticks(feed, symbol):
    end = int(time.time()) - 1
    query = urlencode({"feedId": feed, "fromMs": (end - 10) * 1000, "toMs": end * 1000})
    prices = market._read(PYTH + "prices?" + query, yolo=True)
    return market._parse_samples(prices, int(time.time()), symbol, feed)


def _quoted(spec, value, listings):
    identity = _identity(spec)
    symbol = spec["symbol"]
    if spec["venue"] == "JLP":
        snap = value
        if snap.get("symbol") != symbol:
            raise ValueError("wrong JLP quote")
        snap = dict(snap, tradable=True)
    elif spec["venue"] == "GUM":
        snap = gum._parse(symbol, listings, value, int(time.time()), listed=True)
        if not any(
            r.get("pubkey") == spec["address"] and r.get("symbol") == symbol
            for r in listings
            if isinstance(r, dict)
        ):
            raise ValueError("GUM market address changed")
    else:
        # A delisted contract may still have a fresh price. Permit only a
        # valuation against its last known terms, never another entry.
        current = listings.get(spec["market"])
        if current is None:
            _check_terms(spec.get("terms"))
            current = dict(spec, tradable=False, room={}, min_margin=None)
        _match(spec, current)
        snap = dict(
            value,
            terms=current["terms"],
            room=current["room"],
            min_margin=current["min_margin"],
            tradable=current["tradable"],
            max_hold_s=current["terms"]["max_hold_s"],
        )
    if not 0 <= int(time.time()) - snap["at"] <= market.MAX_AGE:
        raise ValueError("stale Jupiter mark")
    return {**snap, **identity}


def quotes(catalog):
    """Fan out bounded public reads. One market list per venue per round."""
    result = {}
    listings = {}
    pending = {}
    with ThreadPoolExecutor(max_workers=12) as pool:
        for key, spec in catalog.items():
            try:
                identity = _identity(spec)
            except ValueError:
                continue
            if identity["market"] != key:
                continue
            venue, symbol = identity["venue"], identity["symbol"]
            if venue == "GUM":
                if venue not in listings:
                    listings[venue] = pool.submit(gum._read, "markets")
                pending[key] = pool.submit(gum._funding, symbol)
            elif venue == YOLO:
                if venue not in listings:
                    listings[venue] = pool.submit(_yolo_catalog)
                pending[key] = pool.submit(_ticks, spec["feed"], symbol)
            else:
                pending[key] = pool.submit(market.snapshot, symbol)
    for key, future in pending.items():
        spec = catalog[key]
        listing = listings.get(spec["venue"])
        try:
            result[key] = _quoted(
                spec, future.result(), listing.result() if listing else None
            )
        except (ValueError, ArithmeticError):
            continue
    return result


def quote(spec):
    identity = _identity(spec)
    key = identity["market"]
    snap = quotes({key: spec}).get(key)
    if snap is None:
        raise ValueError(f"{key} fresh quote unavailable")
    return snap


def _gum_rows(symbol, start, end):
    rows = gum._read(f"ohlcv/{symbol}?from={start}&to={end}&interval=1h")
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing GUM history")
    for row in rows:
        if (
            not isinstance(row, dict)
            or row.get("s") != symbol
            or row.get("i") != "1h"
            or _integer(row.get("t"), 1) % 1000
            or _integer(row.get("T"), 1) != row["t"] + 3_600_000
        ):
            raise ValueError("invalid GUM candle")
        yield row["t"] // 1000, *(row.get(c) for c in "ohlcv")


def _oracle_rows(symbol, start, end, interval, yolo):
    query = urlencode(
        {
            "symbol": symbol + "USD",
            "resolution": interval // 60,
            "from": start,
            "to": end,
        }
    )
    data = market._read(("" if yolo else "/v1") + PYTH + "history?" + query, yolo=yolo)
    if (
        not isinstance(data, dict)
        or data.get("s") != "ok"
        or not all(isinstance(data.get(k), list) for k in "tohlc")
    ):
        raise ValueError("missing Jupiter oracle history")
    # YOLO publishes only oracle prices. A zero volume cannot generate a
    # positive volume signal and must not be interpreted as exchange volume.
    if yolo and "v" not in data:
        data["v"] = [0.0] * len(data["t"])
    if not isinstance(data.get("v"), list) or len(data["v"]) != len(data["t"]):
        raise ValueError("invalid Jupiter volume data")
    return zip(*(data[k] for k in "tohlcv"), strict=True)


def history(spec):
    """Closed UTC-hour perps bars or one-minute 1000x bars. Never fill gaps."""
    _identity(spec)
    yolo = spec["venue"] == YOLO
    interval = 60 if yolo else 3600
    end = int(time.time()) // interval * interval
    start = end - (720 if yolo else 320) * interval
    if spec["venue"] == "GUM":
        rows = _gum_rows(spec["symbol"], start, end)
    else:
        rows = _oracle_rows(spec["symbol"], start, end, interval, yolo)
    result = []
    for at, o, h, l, c, v in rows:
        if (
            not start <= _integer(at, 1) <= end
            or at % interval
            or (result and result[-1].time >= at)
        ):
            raise ValueError("invalid Jupiter bar clock")
        if at == end:
            continue
        o, h, l, c = map(market._number, (o, h, l, c))
        if not l <= min(o, c) <= max(o, c) <= h:
            raise ValueError("invalid Jupiter OHLC range")
        result.append(bars.Bar(at, o, h, l, c, market._number(v, allow_zero=True)))
    if not result:
        raise ValueError("no closed bars")
    return result, interval


def valid_position(spec, p):
    """Validate restored holdings independently of the current trading session."""
    try:
        _match(spec, p)
        market._direction(p.get("side"))
        market._number(p.get("entry"))
        opened = _integer(p.get("opened"), 1)
        at = _integer(p.get("at"), opened)
        observed = _integer(p.get("observed_us"), at * D, (at + 1) * D - 1)
        for key in ("gap_s", "worst_gap_s"):
            _integer(p.get(key), 0, at - opened)
        for key in ("liquidated", "stress_liquidated"):
            if type(p.get(key)) is not bool:
                return False
        for prefix in ("", "stress_"):
            market._number(p.get(prefix + "liquidation"), allow_zero=True)
            net = p.get(prefix + "net_usd")
            if type(net) not in (int, float) or not -1e15 < net < 1e15:
                return False
            if p[prefix + "liquidated"] and net > 0:
                return False
        if spec["venue"] == "GUM":
            return gum.valid_position(p)
        if spec["venue"] == YOLO:
            if "terms" in spec:
                _check_terms(spec["terms"])
            _integer(
                p.get("opened_us"), opened * D, min(observed, (opened + 1) * D - 1)
            )
            _integer(p.get("max_hold_s"), 1)
        else:
            market._number(p.get("carry_usd"), allow_zero=True)
            if market._number(p.get("borrow_bps"), allow_zero=True) >= 10000:
                return False
        return (
            p.get("collateral_usd") == market.COLLATERAL
            and p.get("leverage") == spec["leverage"]
            and p.get("size_usd") == market.COLLATERAL * spec["leverage"]
        )
    except ValueError:
        return False


def _price(value):
    # The same 8 decimal rounding as the extension's 1000x paper engine.
    return _integer(math.floor(market._number(value) * 1e8 + 0.5), 1)


def _yolo_value(position, snap, stress):
    """Use the current catalog rather than the legacy flat settlement settings.

    quote_position supplies the integer profit adjustment, capped win, and
    adverse rounding. Today's program additionally reserves a liquidation
    buffer and quotes marginal win fees as multiples of the stake.
    """
    terms = snap["terms"]
    prefix = "stress_" if stress else ""
    if position.get(prefix + "liquidated"):
        return {
            prefix + k: position[prefix + k]
            for k in ("liquidation", "liquidated", "net_usd")
        }
    side = position["side"]
    direction = market._direction(side)
    fee = min(D, terms["close_fee_ppm"] * (2 if stress else 1))
    entry = _price(position["entry"])
    price = _price(snap["price"])
    q = quote_position(
        MARGIN,
        NOTIONAL,
        entry,
        price,
        side.upper(),
        close_fee_ppm=fee,
        max_win_multiple=terms["max_win_multiple"],
        win_fee_ppm=0,
    )
    reserve = (
        q["available_collateral"] * entry
        - NOTIONAL * entry * terms["buffer_bps"] // 10000
    )
    worst = direction * (entry - price)
    for stamp, tick in snap.get("samples", []):
        if stamp > position["observed_us"]:
            worst = max(worst, direction * (entry - _price(tick)))
    busted = worst > 0 and worst * NOTIONAL >= reserve
    win_fee = bracketed_win_fee(q["adjusted_profit"], terms["fee_brackets"])
    payout = 0 if busted else q["payout"] - win_fee
    return {
        prefix + "liquidation": (entry - direction * max(0, reserve) / NOTIONAL) / 1e8,
        prefix + "liquidated": busted,
        prefix + "net_usd": (payout - MARGIN) / D,
    }


def _yolo_mark(p, snap):
    _check_terms(snap.get("terms"))
    observed = market._check_samples(snap)
    if observed < p["observed_us"]:
        raise ValueError("reversed 1000x quote clock")
    elapsed = snap["at"] - p["at"]
    base = _yolo_value(p, snap, False)
    return {
        **p,
        **base,
        **_yolo_value(p, snap, True),
        "observed_us": observed,
        "at": snap["at"],
        "price": snap["price"],
        "exit": base["liquidation"] if base["liquidated"] else snap["price"],
        "gap_s": p["gap_s"] + (elapsed if elapsed > market.GAP_SECONDS else 0),
        "worst_gap_s": max(elapsed, p["worst_gap_s"]),
        "max_hold_s": snap["terms"]["max_hold_s"],
        "can_close": base["liquidated"] or observed - p["opened_us"] >= HOLD_US,
    }


def open_position(spec, side, snap):
    """Model a fill at a validated quote or replay candle. Never place an order."""
    _match(spec, snap)
    market._direction(side)
    if not spec["tradable"] or snap.get("tradable") is not True:
        raise ValueError("market unavailable for entries")
    identity = _identity(spec)
    if spec["venue"] != YOLO:
        model = gum if spec["venue"] == "GUM" else market
        return {**model.open_position(side, snap), **identity, "price": snap["price"]}
    if (
        not isinstance(snap.get("room"), dict)
        or _integer(snap.get("min_margin"), 1) > MARGIN
        or _integer(snap["room"].get(side)) < NOTIONAL
    ):
        raise ValueError("1000x margin or open interest limit")
    at = _integer(snap.get("at"), 1)
    observed = market._check_samples(snap)
    p = dict(
        **identity,
        side=side,
        entry=snap["price"],
        opened=at,
        at=at,
        collateral_usd=market.COLLATERAL,
        size_usd=NOTIONAL / D,
        leverage=LEVERAGE,
        observed_us=observed,
        opened_us=observed,
        gap_s=0,
        worst_gap_s=0,
    )
    result = _yolo_mark(p, snap)
    if result["net_usd"] <= -market.COLLATERAL or result["liquidation"] == p["entry"]:
        raise ValueError("1000x insufficient liquidation buffer")
    return result


def mark(spec, p, snap):
    """Mark even a paused listing. A liquidation touch survives quote recovery."""
    _match(spec, snap)
    if not valid_position(spec, p):
        raise ValueError("invalid saved Jupiter holding")
    if spec["venue"] == YOLO:
        _integer(snap.get("at"), 1)
        return _yolo_mark(p, snap)
    model = gum if spec["venue"] == "GUM" else market
    return {**model.mark(p, snap), "price": snap["price"]}
