"""Offline Kraken spot replay of binary daily close signals.

Each simulation starts flat. An unchanged signal retries missed or partial
executions. A filled allocation stays put until the next signal change.
No leverage, synthetic exit, trading permissions or network access.
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import UTC, datetime
from functools import lru_cache

import numpy as np

from . import kraken_turnover as k
from .kraken_grid_plan import MODELS, TERMS
from .kraken_walk_execution import APP_SPREAD, SLIP, allowance

DAY = 86400
USD = k.SCALE
LOTS = k.LOTS
_VOLUMES = tuple(floor for floor, _ in k.KRAKEN)
# Tier 2 has no assets route. The first nonzero threshold awards tier 3.
_ASSETS = tuple(a for a in k.ASSETS if a)


def _tier(volume: float, assets: float) -> int:
    held = bisect_right(_ASSETS, assets)
    return max(bisect_right(_VOLUMES, volume), held + 2 if held else 1)


@lru_cache(maxsize=16)
def _months(start: int, n: int) -> tuple[int, ...]:
    return tuple(datetime.fromtimestamp(start + DAY * i, UTC).month for i in range(n))


def _app_budget(cash: int, used: int) -> int:
    """Fund the purchase including fees on any uncovered portion."""
    remaining = max(0, k.kraken_plus.CAP * USD - used)
    if cash <= remaining:
        return cash
    budget = (100 * cash + remaining) // 101
    if budget >= 200 * USD:
        return budget
    # The small-order charge depends on what fraction of the order is covered.
    lo, hi = remaining, cash + 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if mid + allowance(used, mid) > cash:
            hi = mid
        else:
            lo = mid
    return lo


def _book(num: int, den: int, rate: int, ratio: int) -> tuple[int, int]:
    """Round cost independently. Round fees at pair precision, then USD."""
    cost = (num * USD + den // 2) // den
    precise = (num * rate * ratio + den // 2) // den
    return cost, (precise + ratio // 2) // ratio


def simulate(
    coin: str,
    bars: np.ndarray,
    target: np.ndarray,
    start: int,
    model: str,
    *,
    waive_explicit_fees: bool = False,
    charge_taker_on_limits: bool = False,
) -> dict:
    """Replay one market, using daily OHLCV in dollars and base units.

    Row 0 starts at Unix second start (midnight UTC). Target i first affects
    day i+1. Limits expire daily. Range and volume qualify resting executions
    only. Today's close cannot change its orders, price, size, fee or tier.
    The paired diagnostic can waive commissions but retains spread, price
    impact, rejections and sizing. A second sensitivity keeps the maker fill
    rules but prices each fill at its Pro taker tier. Neither is the net account.
    """
    bars = np.asarray(bars, dtype=float)
    target = np.asarray(target)
    if (
        coin not in TERMS
        or model not in ("maker", "stress", "taker", "app")
        or not isinstance(start, (int, np.integer))
        or isinstance(start, bool)
        or start % DAY
        or bars.ndim != 2
        or not len(bars)
        or bars.shape[1] != 5
        or target.shape != (len(bars),)
        or not ((target == 0) | (target == 1)).all()
        or not np.isfinite(bars).all()
        or (bars <= 0).any()
        or (bars[:, 1] < np.maximum(bars[:, 0], bars[:, 3])).any()
        or (bars[:, 2] > np.minimum(bars[:, 0], bars[:, 3])).any()
    ):
        raise ValueError("invalid Kraken daily replay")
    terms = TERMS[coin]
    scale = round(1 / float(terms.tick_usd))
    minimum = round(float(terms.min_base) * LOTS)
    ratio = 10 ** (terms.cost_decimals - 4)
    prices = bars[:, :4] * scale
    rounded = np.rint(prices)
    if np.max(np.abs(prices - rounded)) > 1e-6 or rounded.min() < 1:
        raise ValueError("price outside Kraken tick grid")

    app = model == "app"
    passive = model in ("maker", "stress")
    if charge_taker_on_limits and (not passive or waive_explicit_fees):
        raise ValueError("invalid limit fee diagnostic")
    policy = MODELS["stress" if model == "stress" else "base"]
    through = policy.strict_through_bp
    months = _months(int(start), len(bars)) if app else ()
    volume = k.Volume()
    cash = k.START * USD
    held = used = fees = turnover = 0
    peak_tier = 1
    buys = sells = rejects = misses = partials = 0
    original = 0
    full = False
    # Preserve every day's mark even when there are no orders or fills.
    changes = np.zeros((len(bars), 2))
    changes[0, 0] = cash
    rows = rounded.astype(np.int64).tolist()
    signals = target.astype(bool).tolist()
    for i, buy in enumerate(signals[:-1], 1):
        if app and months[i] != months[i - 1]:
            used = 0
        if i == 1 or buy != signals[i - 2]:
            original = 0
            full = False
        if full or (buy and cash < USD // 2) or (not buy and held < minimum):
            continue

        previous = rows[i - 1][3]
        opening, high, low, _ = rows[i]
        rate = 0
        tier = 1
        if not app:
            marked = (cash * (LOTS // USD) * scale + held * previous) / (LOTS * scale)
            tier = _tier(volume.prior(i * 24), marked)
            if not waive_explicit_fees:
                rate = (
                    k.MAKER[tier - 1]
                    if passive and not charge_taker_on_limits
                    else k.KRAKEN[tier - 1][1]
                )

        # Price is an exact rational in dollars. Only the limit quote must
        # be on a tick. The modeled taker execution can average many prints.
        if passive:
            price = (
                previous * 9985 // USD if buy else (previous * 10015 + USD - 1) // USD
            )
            denominator = scale * LOTS
            if not price:
                misses += 1
                continue
        else:
            slip = APP_SPREAD if app else SLIP
            price = opening * (USD + (slip if buy else -slip))
            denominator = scale * LOTS * USD
        order = held
        if buy:
            # Allow for independent cost and fee rounding.
            budget = (
                _app_budget(cash - 2, used)
                if app and not waive_explicit_fees
                else cash - 2
            )
            order = budget * denominator // (price * (USD + rate))
        if order < minimum or 2 * price * order < denominator:
            continue
        quantity = order
        if passive:
            # Cap against the first order in this signal leg. Repeatedly
            # halving the outstanding balance would manufacture residual dust.
            original = original or order
            if (buy and price >= opening) or (not buy and price <= opening):
                rejects += 1
                continue
            if (buy and low * USD >= price * (USD - through)) or (
                not buy and high * USD <= price * (USD + through)
            ):
                misses += 1
                continue
            # Minimums apply to the submitted order, even if only part fills.
            cap = round(float(bars[i, 4]) * LOTS) * policy.pair_volume_cap_bp // USD
            quantity = min(order, cap)
            if model == "stress":
                quantity = min(
                    quantity, (original * policy.max_original_leg_pct + 99) // 100
                )
        cost, fee = _book(price * quantity, denominator, rate, ratio)
        if not cost:
            misses += 1
            continue
        if app:
            fee = 0 if waive_explicit_fees else allowance(used, cost)
            if not buy and fee >= cost:
                misses += 1
                continue
            used += cost
        else:
            volume.record(i * 24, cost)
            peak_tier = max(peak_tier, tier)
        full = quantity == order
        partials += int(not full)
        delta = (-cost if buy else cost) - fee
        lots = quantity if buy else -quantity
        changes[i] = (delta, lots)
        cash += delta
        held += lots
        if cash < 0 or held < 0:
            raise ArithmeticError("unfunded daily spot fill")
        fees += fee
        turnover += cost
        buys += int(buy)
        sells += int(not buy)

    curve = (
        np.cumsum(changes[:, 0]) / USD + np.cumsum(changes[:, 1]) * bars[:, 3] / LOTS
    )
    inventory = held * float(bars[-1, 3]) / LOTS
    equity = cash / USD + inventory
    if abs(curve[-1] - equity) > 1e-6:
        raise ArithmeticError("daily equity mismatch")
    trailing = volume.prior(len(bars) * 24)
    return {
        "equity": equity,
        "ret_pct": 100 * (equity / k.START - 1),
        # Same fills, no reinvestment or recomputation of tiers.
        "gross_pct": 100 * ((equity + fees / USD) / k.START - 1),
        "max_dd_pct": float(100 * np.max(1 - curve / np.maximum.accumulate(curve))),
        "fees": fees / USD,
        "fills": buys + sells,
        "buys": buys,
        "sells": sells,
        "turnover": turnover / USD,
        "peak_tier": None if app else peak_tier,
        "end_tier": None if app else _tier(trailing, equity),
        "end_volume": None if app else trailing,
        "inventory": inventory,
        "cash": cash / USD,
        "rejects": rejects,
        "misses": misses,
        "partials": partials,
    }
