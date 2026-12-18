"""Local execution only. No transport, authorization or external orders."""

from __future__ import annotations

import math
from collections import Counter, deque
from dataclasses import asdict
from datetime import UTC, datetime

import numpy as np

from . import kraken_passive as sim
from . import kraken_turnover as k

BAR = 4 * 3600
SLIP = 5
APP_SPREAD = 50


def wallet(row: dict) -> sim.Account:
    a = sim.Account()
    if "cash" in row:
        a.cash, a.fees = row["cash"], row["fees"]
        a.positions = {(i, s): sim.Position(**p) for i, s, p in row["positions"]}
        a.volume.fills = deque(row["volume"])
        a.volume.units = sum(cost for _, cost in a.volume.fills)
        a.counts = Counter(row["counts"])
    return a


def save(row: dict, a: sim.Account) -> None:
    if a.cash < 0 or any(p.lots <= 0 for p in a.positions.values()):
        raise ArithmeticError("invalid holdings")
    row.update(
        cash=a.cash,
        fees=a.fees,
        positions=[[i, s, asdict(p)] for (i, s), p in sorted(a.positions.items())],
        volume=list(a.volume.fills),
        counts=dict(a.counts),
    )


def midpoints(books: dict) -> np.ndarray:
    mids = []
    for coin in k.COINS:
        book = books[coin]
        for side in ("bids", "asks"):
            levels = book[side]
            if not levels or any(
                not math.isfinite(v) or v <= 0 for level in levels for v in level
            ):
                raise ValueError("invalid depth")
            prices = [p for p, _ in levels]
            if prices != sorted(set(prices), reverse=side == "bids"):
                raise ValueError("unordered depth")
        bid, ask = book["bids"][0][0], book["asks"][0][0]
        if bid >= ask:
            raise ValueError("crossed book")
        mids.append((bid + ask) / 2)
    return np.array(mids)


def sweep(levels: list, lots: int, buy: bool, slip: int) -> tuple[int, float]:
    """Consume displayed depth once per independent account. Unseen depth is unavailable."""
    remaining = lots
    total = 0.0
    for level in levels:
        if remaining == 0:
            break
        price, qty = level
        n = min(remaining, round(qty * k.LOTS))
        remaining -= n
        total += n * price
        level[1] = qty - n / k.LOTS
    done = lots - remaining
    return done, total / done * (
        1 + (1 if buy else -1) * slip / k.SCALE
    ) if done else 0.0


def allowance(prior: int, cost: int) -> int:
    """Existing subscription, UTC calendar renewal. All inputs in USD ledger units."""
    excess = max(0, cost - max(0, k.kraken_plus.CAP * k.SCALE - prior))
    if excess and cost < 200 * k.SCALE:
        return round(2 * k.SCALE * excess / cost)
    return (excess + 50) // 100


def month(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m")


def book_fill(a, row, order, at, qty, price, marks, events, source):
    """Use fractional hours for the trailing 720-hour window and position ages."""
    log = []
    assets = a.equity(marks)
    a.ledger = log.append
    a.trade(order, at / 3600, qty, price, marks)
    a.ledger = None
    fill = log[0]
    if row.get("app"):
        if order.limit is not None:
            raise ValueError("app path requires instant execution")
        period = month(at)
        used = row.get("used", 0) if period == row.get("month") else 0
        fee = allowance(used, fill["cost"])
        a.cash += fill["fee"] - fee
        a.fees += fee - fill["fee"]
        if a.cash < 0:
            raise ArithmeticError("unfunded app trade")
        a.volume = k.Volume()
        row.update(month=period, used=used + fill["cost"])
        fill.update(
            tier=None, volume=None, fee=fee, cash=a.cash, app_prior=used / k.SCALE
        )
    events.append(dict(kind="fill", at=at, assets=assets, **fill, **source))


def cancel(row, at, events, reason):
    for ticket in row.get("open", []):
        if ticket["left"]:
            events.append(
                {"kind": reason, "at": at, "id": ticket["id"], "left": ticket["left"]}
            )
    row["open"] = []


def match(a, row, trades, marks, events, strict):
    """Price/time priority within the virtual account. Each print has one quantity budget."""
    pending = row.get("open", [])
    if not pending:
        return
    for at, i, price, volume, side, trade_id in trades:
        buy = side == "s"
        budget = round(volume * k.LOTS)
        for ticket in pending:
            if not budget:
                break
            o = ticket["order"]
            if (
                not ticket["left"]
                or o["asset"] != i
                or o["buy"] != buy
                or not ticket["after"] < at < ticket["end"]
            ):
                continue
            limit = o["limit"]
            distance = limit - price if buy else price - limit
            factor = sim.TICKS[i]
            ticks = round(limit * factor)
            if distance < 0 or (
                strict and abs(ticks - round(price * factor)) * 10000 <= ticks * 20
            ):
                continue
            # Same-price trades first deplete the observed queue. A trade
            # through the limit implies better prices have cleared. Beyond
            # the snapshot we require a strict trade-through even in base.
            if distance > 0:
                ticket["ahead"] = 0
            if ticket["ahead"] is None:
                continue
            used = min(ticket["ahead"], budget)
            ticket["ahead"] -= used
            budget -= used
            qty = min(ticket["left"], budget)
            if strict:
                qty = min(qty, ticket["left"] - (o["lots"] + 1) // 2)
            if qty <= 0 or qty * limit * k.SCALE < k.LOTS:
                continue
            book_fill(
                a,
                row,
                sim.Order(**o),
                at,
                qty,
                limit,
                marks,
                events,
                {
                    "id": ticket["id"],
                    "trade_id": trade_id,
                    "trade_price": price,
                    "trade_lots": round(volume * k.LOTS),
                },
            )
            budget -= qty
            ticket["left"] -= qty
    row["open"] = [t for t in pending if t["left"]]


def _market(a, row, o, levels, marks, events, key, at, slip):
    app = row.get("app", False)
    target = o.lots
    if not o.buy:
        target = min(target, a.positions.get((o.asset, o.slot), sim.Position()).lots)
    # Walk only the necessary levels with a fee and slippage reserve.
    if o.buy:
        cash = a.cash - (2 * k.SCALE if app else 0) - 2
        rate = 100 if app else k.KRAKEN[0][1]
        budget = max(0, cash) * k.LOTS / ((1 + slip / k.SCALE) * (k.SCALE + rate))
        affordable = 0
        for price, quantity in levels:
            available = min(target - affordable, round(quantity * k.LOTS))
            take = min(available, int(max(0, budget) / price))
            affordable += take
            budget -= take * price
            if take < available or affordable == target:
                break
        target = affordable
    if not sim.eligible(o.asset, target, levels[0][0]):
        return 0
    qty, price = sweep(levels, target, o.buy, slip)
    if qty and qty * price * k.SCALE >= k.LOTS:
        book_fill(a, row, o, at, qty, price, marks, events, {"id": key})
        return qty
    return 0


def submit(a, row, batch, books, marks, at, boundary, events, slip=SLIP):
    """Market sales settle before turnover reallocation. Passive batches reserve upfront."""
    if row.get("open"):
        raise ArithmeticError("overlapping batches")
    if row.get("app"):
        slip = APP_SPREAD
    remaining = {}
    quotes = []
    for n, o in enumerate(batch):
        key = f"{boundary}-{n}"
        book = books[k.COINS[o.asset]]
        events.append(dict(kind="intent", id=key, at=at, **asdict(o)))
        if o.limit is None:
            side = "asks" if o.buy else "bids"
            if (o.asset, side) not in remaining:
                remaining[o.asset, side] = [list(level) for level in book[side]]
            qty = _market(
                a, row, o, remaining[o.asset, side], marks, events, key, at, slip
            )
            if qty < o.lots:
                events.append(
                    {"kind": "unfilled", "id": key, "at": at, "left": o.lots - qty}
                )
                row["policy"].pop("weights", None)
            continue
        if (o.buy and o.limit >= book["asks"][0][0]) or (
            not o.buy and o.limit <= book["bids"][0][0]
        ):
            a.counts["crossed"] += 1
            events.append({"kind": "post_rejected", "id": key, "at": at})
            continue
        quotes.append((key, o))
    accepted = a.funded([o for _, o in quotes], marks, slip)
    lookup = {(o.asset, o.slot, o.buy): o for o in accepted}
    if len({(o.asset, o.slot, o.buy) for _, o in quotes}) != len(quotes):
        raise ValueError("duplicate slot order")
    pending = []
    for key, intent in quotes:
        o = lookup.get((intent.asset, intent.slot, intent.buy))
        if o is None:
            events.append({"kind": "unfunded_or_small", "id": key, "at": at})
            continue
        levels = books[k.COINS[o.asset]]["bids" if o.buy else "asks"]
        known = o.limit >= levels[-1][0] if o.buy else o.limit <= levels[-1][0]
        ahead = (
            sum(round(q * k.LOTS) for p, q in levels if p == o.limit) if known else None
        )
        ticket = {
            "id": key,
            "order": asdict(o),
            "ahead": ahead,
            "left": o.lots,
            "after": at,
            "end": boundary + BAR,
        }
        events.append(dict(kind="posted", at=at, **ticket))
        a.counts["posted"] += 1
        pending.append(ticket)
    # Same-price tickets already share a print budget. Charge queue ahead once.
    seen = set()
    pending.sort(key=lambda t: (-1 if t["order"]["buy"] else 1) * t["order"]["limit"])
    for ticket in pending:
        o = ticket["order"]
        key = (o["asset"], o["buy"], o["limit"])
        if key in seen and ticket["ahead"] is not None:
            ticket["ahead"] = 0
        seen.add(key)
    row["open"] = pending


def value(a, row, books, marks, at, slip=SLIP):
    """Report proceeds after immediate sale costs without changing the account."""
    app = row.get("app", False)
    # Mark the current volume without evicting fills needed to price a
    # buffered trade whose timestamp precedes this quote.
    cutoff = at / 3600 - 720
    rolling = (
        a.volume.units - sum(cost for t, cost in a.volume.fills if t <= cutoff)
    ) / k.SCALE
    assets = a.equity(marks)
    tier = k.level(rolling, assets)
    rate = k.KRAKEN[tier - 1][1]
    used = row.get("used", 0) if row.get("month") == month(at) else 0
    proceeds = a.cash
    unpriced = []
    held = {}
    for i, coin in enumerate(k.COINS):
        lots = a.holdings(i)
        if not lots:
            continue
        held[coin] = lots
        bids = books[coin]["bids"]
        if not sim.eligible(i, lots, bids[0][0]):
            unpriced.append(coin)
            continue
        qty, price = sweep(
            [list(x) for x in bids], lots, False, APP_SPREAD if app else slip
        )
        cost, fee = k.book(qty, price, rate)
        if app:
            fee = allowance(used, cost)
            used += cost
        proceeds += cost - fee
        if qty < lots:
            unpriced.append(coin)
    nav = proceeds / k.SCALE
    peak = max(row.get("peak", k.START), nav)
    row.update(peak=peak, drawdown=max(row.get("drawdown", 0), 100 * (1 - nav / peak)))
    return {
        "nav": nav,
        "net": round(nav - k.START, 4),
        "mid": round(assets, 4),
        "cash": a.cash / k.SCALE,
        "fees": a.fees / k.SCALE,
        "volume": None if app else rolling,
        "tier": None if app else tier,
        "maker_bp": None if app else k.MAKER[tier - 1],
        "taker_bp": None if app else rate,
        "held": held,
        "unpriced": unpriced,
        "drawdown": round(row["drawdown"], 4),
        "maker": a.counts["maker"],
        "taker": a.counts["taker"],
        "posted": a.counts["posted"],
        "crossed": a.counts["crossed"],
        "resting": len(row.get("open", [])),
    }
