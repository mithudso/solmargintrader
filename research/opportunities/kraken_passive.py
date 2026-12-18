"""Long-only, fully funded Kraken order experiments on a four-hour decision clock.

Orders live for one decision interval. All quotes in a batch must be feasible
before any sale proceeds or acquired coins can be used. No network or live API.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from . import kraken_turnover as k

TICKS = (10, 100, 100)  # price ticks per USD, in pinned BTC, ETH, SOL order
MIN_LOTS = tuple(round(x * k.LOTS) for x in k.MINIMUM)
CAP = 750.0
PRIMARIES = ("urgent", "fade", "inventory", "momentum", "grid")
CONTROLS = {
    "urgent": ("immediate", "take_exit", "wait"),
    "fade": ("tag", "veto", "unconditional", "continuation"),
    "inventory": ("neutral", "price_skew", "cycle"),
    "momentum": ("inventory", "contrarian", "directional"),
    "grid": ("fixed_grid", "reset_grid"),
}


@dataclass(frozen=True)
class Assumptions:
    penetration: float = 5.0  # basis points beyond the rounded limit
    fraction: float = 1.0  # at most one partial fill per quote
    slip: float = 5.0  # all-in taker execution penalty per side in bp
    ioc_fraction: float = 1.0
    late: bool = False
    halt: str = "none"

    def __post_init__(self) -> None:
        if not (
            0 <= self.fraction <= 1
            and 0 < self.ioc_fraction <= 1
            and 0 <= self.slip < 10000
            and 0 <= self.penetration < 10000
        ):
            raise ValueError("invalid execution assumptions")
        if self.halt not in ("none", "events", "monthly", "unwind"):
            raise ValueError("unknown interruption model")


@dataclass(frozen=True)
class Order:
    asset: int
    slot: int
    buy: bool
    lots: int
    limit: float | None  # None is a taker instruction
    target: float = 0.0


@dataclass
class Position:
    lots: int = 0
    opened: int = -1
    entry: float = 0.0
    target: float = 0.0


def tick(price: float, asset: int, buy: bool) -> float:
    factor = TICKS[asset]
    ticks = price * factor
    # Multiplying an exact cent price by 100 can move it one ULP below an integer.
    if round(ticks) / factor == price:
        return price
    return (math.floor if buy else math.ceil)(ticks) / factor


def eligible(asset: int, lots: int, price: float) -> bool:
    return lots >= MIN_LOTS[asset] and lots * price >= 0.50 * k.LOTS


def reconcile(
    starting_lots: int,
    orders: dict[str, tuple[int, int, str]],
    executions: list[tuple[str, str, int]],
    observed_lots: int,
    *,
    online: bool,
    history_complete: bool,
) -> int | None:
    """Paper recovery fixture for one coin, with fees in USD.

    Each known order carries signed requested lots, unsigned cumulative fills
    and its final status. A bounded snapshot alone cannot assert completeness.
    Return the reconciled balance, or None when it is unsafe to simulate reuse.
    """
    if not online or not history_complete or min(starting_lots, observed_lots) < 0:
        return None
    seen: dict[str, tuple[str, int]] = {}
    totals: Counter = Counter()
    for trade, order, qty in executions:
        if order not in orders or qty <= 0 or not trade:
            return None
        if trade in seen:
            if seen[trade] != (order, qty):
                return None
            continue
        seen[trade] = order, qty
        totals[order] += qty
    expected = starting_lots
    for key, (requested, cumulative, status) in orders.items():
        if not requested or status not in ("filled", "canceled", "expired"):
            return None
        if cumulative != totals[key] or cumulative > abs(requested):
            return None
        if status == "filled" and cumulative != abs(requested):
            return None
        expected += cumulative if requested > 0 else -cumulative
    return expected if expected == observed_lots else None


def match(
    order: Order, bars: np.ndarray, assumptions: Assumptions
) -> tuple[int, int, float] | str:
    """Return hour offset, quantity and price, or a reason for no fill.

    Bars contain first trade, high, low and close. The first print is only a
    crossing proxy. No queue order, spread, or event time is inferred from it.
    """
    ref = float(bars[0, 0])
    if not math.isfinite(ref) or ref <= 0:
        return "missing"
    side = 1 if order.buy else -1
    price = order.limit
    if price is None:
        qty = order.lots if order.buy else int(order.lots * assumptions.ioc_fraction)
        return (
            (0, qty, ref * (1 + side * assumptions.slip / k.SCALE)) if qty else "queue"
        )
    if side * (price - ref) >= 0:
        return "crossed"
    threshold = price * (1 - side * assumptions.penetration / k.SCALE)
    for offset, row in enumerate(bars):
        if not np.isfinite(row).all():
            return "missing"
        extreme = row[2 if order.buy else 1]
        if side * (threshold - extreme) > 0:
            qty = int(order.lots * assumptions.fraction)
            return (offset, qty, price) if qty else "queue"
    return "expired"


@dataclass
class Account:
    cash: int = k.START * k.SCALE
    positions: dict[tuple[int, int], Position] = field(default_factory=dict)
    volume: k.Volume = field(default_factory=k.Volume)
    counts: Counter = field(default_factory=Counter)
    fees: int = 0
    repriced: int = 0
    net_sales: int = 0
    tier_counts: Counter = field(default_factory=Counter)
    peak_volume: int = 0
    first_tier_hour: dict[int, int] = field(default_factory=dict)
    attempted_bids: list[tuple[int, float, bool]] = field(default_factory=list)
    offered: float = 0.0
    matched: float = 0.0
    offered_lots: Counter = field(default_factory=Counter)
    matched_lots: Counter = field(default_factory=Counter)
    ledger: Callable[[dict], None] | None = None

    def holdings(self, asset: int) -> int:
        return sum(p.lots for (a, _), p in self.positions.items() if a == asset)

    def pool_residuals(self, marks: np.ndarray) -> None:
        """Keep non-tradable base in the balance without blocking the next signal."""
        for (asset, slot), pos in list(self.positions.items()):
            if slot < 0 or eligible(asset, pos.lots, marks[asset]):
                continue
            del self.positions[asset, slot]
            pool = self.positions.setdefault((asset, -1), Position())
            pool.entry = (pool.entry * pool.lots + pos.entry * pos.lots) / (
                pool.lots + pos.lots
            )
            pool.lots += pos.lots
            self.counts["pooled"] += 1

    def equity(self, prices: np.ndarray) -> float:
        return self.cash / k.SCALE + sum(
            pos.lots * float(prices[a]) / k.LOTS
            for (a, _), pos in self.positions.items()
        )

    def funded(
        self, orders: list[Order], opens: np.ndarray, slip: float
    ) -> list[Order]:
        """Reserve the worst maker/taker fee, with no intrabar recycling."""
        remaining = self.cash
        locked: Counter = Counter()
        accepted = []
        for order in orders:
            coin = order.asset
            price = order.limit
            if price is None:
                price = float(opens[coin]) * (
                    1 + (1 if order.buy else -1) * slip / k.SCALE
                )
            if not math.isfinite(price) or price <= 0:
                self.counts["missing"] += 1
                continue
            units = order.lots
            if order.buy:
                fee = k.KRAKEN[0][1] if order.limit is None else k.MAKER[0]
                affordable = int(
                    max(0, remaining - 2) * k.LOTS / (price * (k.SCALE + fee))
                )
                units = min(units, affordable)
            else:
                key = coin, order.slot
                free = self.positions.get(key, Position()).lots - locked[key]
                units = min(units, free)
            if not eligible(coin, units, price):
                self.counts["unfunded_or_small"] += 1
                continue
            if order.buy:
                remaining -= sum(k.book(units, price, fee))
                if remaining < 0:
                    raise ArithmeticError("over-reservation")
            else:
                locked[key] += units
            accepted.append(
                Order(coin, order.slot, order.buy, units, order.limit, order.target)
            )
        return accepted

    def trade(
        self, order: Order, hour: int, lots: int, price: float, marks: np.ndarray
    ) -> None:
        key = order.asset, order.slot
        pos = self.positions.get(key, Position())
        if not (0 < lots <= order.lots) or (not order.buy and lots > pos.lots):
            raise ArithmeticError("invalid filled quantity")
        volume = self.volume.prior(hour)
        tier = k.level(volume, self.equity(marks))
        maker = order.limit is not None
        rate = k.MAKER[tier - 1] if maker else k.KRAKEN[tier - 1][1]
        cost, fee = k.book(lots, price, rate)
        signed = -cost if order.buy else cost
        if cost <= 0 or self.cash + signed - fee < 0:
            raise ArithmeticError("invalid cash after fill")
        self.cash += signed - fee
        self.net_sales += signed
        self.fees += fee
        self.repriced += fee if maker else k.book(lots, price, k.MAKER[tier - 1])[1]
        self.volume.record(hour, cost)
        self.peak_volume = max(self.peak_volume, self.volume.units)
        self.tier_counts[tier] += 1
        self.first_tier_hour.setdefault(tier, hour)
        self.counts["maker" if maker else "taker"] += 1
        if lots < order.lots:
            self.counts["partial"] += 1
        if order.buy:
            if not pos.lots:
                pos.opened, pos.target = hour, order.target
                # Merge already-owned dust at its original basis. No artificial
                # purchase, sale, fee, or additional tier credit.
                dust = self.positions.pop((order.asset, -1), None)
                if dust:
                    pos.lots, pos.entry = dust.lots, dust.entry
            pos.entry = (pos.lots * pos.entry + lots * price) / (pos.lots + lots)
            pos.lots += lots
            self.positions[key] = pos
        else:
            pos.lots -= lots
            if not pos.lots:
                del self.positions[key]
        if self.ledger:
            self.ledger(
                {
                    "hour": hour,
                    "coin": k.COINS[order.asset],
                    "slot": order.slot,
                    "buy": order.buy,
                    "maker": maker,
                    "price": price,
                    "lots": lots,
                    "requested": order.lots,
                    "tier": tier,
                    "volume": volume,
                    "cost": cost,
                    "fee": fee,
                    "cash": self.cash,
                }
            )

    def execute(
        self,
        orders: list[Order],
        hour: int,
        prints: np.ndarray,
        assumptions: Assumptions,
    ) -> list[tuple[Order, float, int]]:
        """Taker fills precede resting fills within an hour. Ties keep submission order."""
        opens = prints[:, 0, 0]
        self.attempted_bids.clear()
        fills = []
        for i, order in enumerate(self.funded(orders, opens, assumptions.slip)):
            if order.limit is not None:
                self.counts["posted_attempts"] += 1
            result = match(order, prints[order.asset], assumptions)
            if order.limit is not None:
                self.offered_lots[order.asset] += order.lots
                self.offered += order.lots * order.limit / k.LOTS
                if order.buy:
                    self.attempted_bids.append(
                        (
                            order.asset,
                            float(opens[order.asset]),
                            not isinstance(result, str),
                        )
                    )
                if not isinstance(result, str):
                    self.matched_lots[order.asset] += result[1]
                    self.matched += result[1] * order.limit / k.LOTS
            if isinstance(result, str):
                self.counts[result] += 1
                if order.buy:
                    self.counts["missed_bids"] += 1
                continue
            offset, qty, price = result
            fills.append((offset, order.limit is not None, i, order, qty, price))
        events = []
        for offset, _, _, order, qty, price in sorted(fills):
            self.trade(order, hour + offset, qty, price, opens)
            events.append((order, price, qty))
        if events:
            self.pool_residuals(opens)
        return events


@dataclass
class Policy:
    name: str
    centers: dict[int, tuple[float, float]] = field(default_factory=dict)
    resets: int = 0

    def __post_init__(self) -> None:
        if self.name not in {
            "hold",
            *PRIMARIES,
            *(c for group in CONTROLS.values() for c in group),
        }:
            raise ValueError("unknown strategy")

    def orders(self, account: Account, hour: int, signals: np.ndarray) -> list[Order]:
        """Use completed bars only. An unfilled quote expires before the next decision."""
        batch = []
        # Exactly one opportunity every 12h, whether the previous bid filled or missed.
        weakest = int(np.argmin(signals[:, 1]))
        for asset, row in enumerate(signals):
            batch.extend(self._quotes(account, hour, asset, row, weakest))
        return batch

    def _quotes(
        self, account: Account, hour: int, asset: int, row: np.ndarray, weakest: int
    ) -> list[Order]:
        batch = []
        price, momentum, sigma, mean, width, prior_z, slope = map(float, row)
        pos = account.positions.get((asset, 0), Position())
        dollars = pos.lots * price / k.LOTS
        age = hour - pos.opened
        name = self.name

        def bid(
            budget: float, limit: float | None, slot: int = 0, target: float = 0
        ) -> None:
            quote = tick(limit, asset, True) if limit is not None else None
            batch.append(
                Order(
                    asset,
                    slot,
                    True,
                    int(budget * k.LOTS / (quote or price)),
                    quote,
                    target,
                )
            )

        def ask(lots: int, limit: float | None, slot: int = 0) -> None:
            if lots:
                batch.append(
                    Order(
                        asset,
                        slot,
                        False,
                        lots,
                        tick(limit, asset, False) if limit is not None else None,
                    )
                )

        if name == "hold":
            if hour == 0:
                bid(CAP, None)
        elif name in ("urgent", "immediate", "take_exit", "wait"):
            if pos.lots:
                take = name in ("immediate", "take_exit") or (
                    name == "urgent" and (age > 4 or price <= 0.98 * pos.entry)
                )
                ask(pos.lots, None if take else price * 1.0015)
            elif (
                asset == weakest
                and hour % 12 == 0
                and not any(slot >= 0 for _, slot in account.positions)
            ):
                bid(CAP, None if name == "immediate" else price * 0.9985)
        elif name in ("fade", "tag", "veto", "unconditional", "continuation"):
            if pos.lots:
                # Reversion target is frozen at entry. A continuation control
                # instead uses a fixed holding period.
                if age > 76 or (name != "continuation" and price >= pos.target):
                    ask(pos.lots, None)
                elif name != "continuation":
                    ask(pos.lots, pos.target)
            elif width > 0:
                z = (price - mean) / width
                returned = prior_z <= -2 and -2 < z < 0
                select = {
                    "fade": returned,
                    "tag": z <= -2,
                    "veto": returned and slope >= 0,
                    "unconditional": hour % 12 == 0,
                    "continuation": z >= 2,
                }
                if select[name]:
                    bid(CAP, price * 0.9985, target=mean)
        elif name in ("grid", "fixed_grid", "reset_grid"):
            self.grid(account, asset, price, sigma, bid, ask)
        else:
            # Positive x means excess coins. Shift both prices down in
            # the price-skew arm, or tilt the sizes in the inventory arm.
            x = min(1.0, dollars / (CAP / 2) - 1)
            tilt = 0 if name in ("neutral", "price_skew", "cycle") else x
            skew = -0.003 * x if name == "price_skew" else 0
            if name == "directional":
                skew = 0.003 * np.sign(momentum)
            allowed = not (
                (name == "momentum" and momentum <= 0)
                or (name == "contrarian" and momentum >= 0)
                or (name == "cycle" and pos.lots)
            )
            if allowed and dollars < CAP:
                bid(min(CAP - dollars, 125 * (1 - tilt)), price * (0.994 + skew))
            if pos.lots:
                qty = min(pos.lots, int(125 * (1 + tilt) * k.LOTS / price))
                if pos.lots - qty < MIN_LOTS[asset]:
                    qty = pos.lots
                ask(qty, price * (1.006 + skew))
        return batch

    def grid(
        self,
        account: Account,
        asset: int,
        price: float,
        sigma: float,
        bid: Callable,
        ask: Callable,
    ) -> None:
        step = max(0.01, 1.5 * sigma)
        center, gap = self.centers.setdefault(
            asset, (price, 0.01 if self.name == "fixed_grid" else step)
        )
        if self.name != "fixed_grid" and abs(price / center - 1) >= 3 * gap:
            center, gap = self.centers[asset] = (price, step)
            self.resets += 1
        held = account.holdings(asset) * price / k.LOTS
        spacing = gap * (1 + min(held / CAP, 1)) if self.name == "grid" else gap
        room = max(0.0, CAP - held)
        for slot in range(3):
            pos = account.positions.get((asset, slot))
            if pos:
                # Only the grid center changes on reset. Each lot keeps its
                # own original sale price and currently unreserved balance.
                ask(pos.lots, max(pos.target, price * 1.0015), slot)
            elif room:
                budget = min(CAP / 3, room)
                level = tick(center / (1 + spacing) ** (slot + 1), asset, True)
                if 0 < level < price:
                    bid(budget, level, slot, level * (1 + gap))
                    room -= budget
