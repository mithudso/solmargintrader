"""Daily paper breakout signals, reconstructed from completed Kraken candles.

Each market has a single non-overlapping control ledger. Rejected candidates
still train it. Returns are dollars per $100 initial notional at assumed costs,
independent of paper portfolio allocation or actual fills.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from math import fsum, isfinite, sqrt

from . import gum
from .bars import DAY, start_for

# Kraken USD price ticks per dollar. GUM execution uses separate venue sizes.
_TICKS = {
    "BTC": 10,
    "ETH": 100,
    "SOL": 100,
    "ZEC": 100,
    "HYPE": 100,
    "NEAR": 10000,
    "JUP": 100000,
    "BNB": 100,
}
_TRAIN = int(datetime(2022, 4, 29, tzinfo=UTC).timestamp())
_EVALUATE = int(datetime(2025, 4, 29, tzinfo=UTC).timestamp())
_NAMES = {1: "long", -1: "short", 0: None}
_HOLD = 24
_NETWORK = 0.02  # two legs


def _short_allowed(prefix, smooth, close):
    """Compare the seven-close SMA with the filtered twice-smoothed price.

    Prefix sums give exact integer comparisons, including the 1% deadband.
    The last 51 rolling 50-close sums have denominator 2,550.
    """
    basis = smooth[-1] - smooth[-52]
    last = close * 2550
    reference = basis if abs(last - basis) * 100 > basis else last
    return (prefix[-1] - prefix[-8]) * 2550 < 7 * reference


def _fee(side, stressed, taker_bps=None):
    # GUM has no JLP long collateral swap or linear price impact charge.
    if taker_bps is not None:
        return (gum.STRESS_BPS if stressed else taker_bps) + 5
    return (100 if stressed else 7) + 5 + (10 if side == 1 else 0)


def _net(side, entry, exit_price, hours, rate, stressed, taker_bps=None):
    ratio = exit_price / entry
    friction = _fee(side, stressed, taker_bps) * (1 + ratio) / 100
    # Use a fixed notional cost scenario. Stress gives no funding credits.
    carry = (2 * max(rate, 0) if stressed else rate) * hours / 100
    return 100 * side * (ratio - 1) - friction - carry - _NETWORK


def _summary(results):
    n = len(results)
    net = fsum(x for x, _ in results) / n if n else None
    stress = [x for _, x in results]
    avg = fsum(stress) / n if n else None
    split = n // 2
    se = None
    if n > 1:
        se = sqrt(fsum((x - avg) ** 2 for x in stress) / (n * (n - 1)))
    return {
        "support": n,
        "net_mean": net,
        "stress_mean": avg,
        "stress_se": se,
        "stress_ex_two": fsum(sorted(stress)[:-2]) / (n - 2) if n > 2 else None,
        "stress_first": fsum(stress[:split]) / split if split else None,
        "stress_last": fsum(stress[split:]) / (n - split) if split else None,
    }


def _reject(stats, side, rate, target_pct, taker_bps=None, *, days=_HOLD):
    if stats["support"] < 20:
        return "Fewer than 20 prior same-side closes"
    if stats["net_mean"] <= 0:
        return "Nonpositive net mean"
    cost = _fee(side, True, taker_bps) / 100
    carry = max(rate, 0) * days * 24 * 2 / 100
    floor = (2 * cost + carry + _NETWORK) / (1 - side * cost / 100)
    if target_pct <= floor:
        return "Target below stressed costs"
    if stats["stress_ex_two"] <= 0:
        return "Nonpositive without the two strongest outcomes"
    if min(stats["stress_first"], stats["stress_last"]) <= 0:
        return "Nonpositive chronological half"
    if stats["stress_mean"] <= 1.96 * stats["stress_se"]:
        return "Stressed mean below required margin"
    return None


@dataclass
class _Control:
    side: int
    first: int  # first bar after the signal
    risk: int
    reward: int
    price: int = 0
    closing: bool = False

    def step(self, i, opening, high, low, stall, rate, taker_bps=None):
        """Return settled base and stressed outcomes, or None while open."""
        if i == self.first:
            self.price = opening
        hours = 24 * (i - self.first)
        if self.closing:
            fill = opening
        else:
            # A gap fills at the open. Otherwise the stop wins a dual touch.
            hours += 24  # charge through a bracket's entire exit day
            gap = self.side * (opening - self.price)
            adverse, favorable = (low, high) if self.side == 1 else (high, low)
            if gap <= -self.risk or gap >= self.reward:
                fill = opening
            elif self.side * (adverse - self.price) <= -self.risk:
                fill = self.price - self.side * self.risk
            elif self.side * (favorable - self.price) >= self.reward:
                fill = self.price + self.side * self.reward
            else:
                self.closing = stall == self.side or i - self.first + 1 >= _HOLD
                return None
        return tuple(
            _net(self.side, self.price, fill, hours, rate, stress, taker_bps)
            for stress in (False, True)
        )


def evaluate(
    symbol,
    rows,
    *,
    long_bps=None,
    short_bps=None,
    funding_bps=None,
    taker_bps=None,
    timeline=None,
    directions=None,
):
    """Evaluate one market with scenario carry rates in basis points per hour.

    Pass contiguous closed daily bars from the pinned market start. The optional
    list receives each candidate or stall once, timestamped by candle open.
    Decisions are available one day later, at that candle's close. The first
    evaluation date discards unfinished training trades but keeps settled ones.
    """
    if symbol not in _TICKS or not rows:
        raise ValueError("Unknown market or missing history")
    if symbol in gum.SYMBOLS:
        if (
            long_bps is not None
            or short_bps is not None
            or type(funding_bps) not in (float, int)
            or not -10000 < funding_bps < 10000
            or type(taker_bps) not in (float, int)
            or not 0 < taker_bps <= gum.STRESS_BPS
        ):
            raise ValueError("Invalid GUM fee or hourly funding")
        rates = {1: funding_bps, -1: -funding_bps}
    else:
        rates = {1: long_bps, -1: short_bps}
        if (
            funding_bps is not None
            or taker_bps is not None
            or any(
                type(x) not in (float, int) or not 0 <= x < 10000
                for x in rates.values()
            )
        ):
            raise ValueError("Invalid JLP hourly borrow rate")
    start = start_for(symbol)
    train = max(_TRAIN, start + 100 * DAY)
    scale = _TICKS[symbol]
    books = {1: [], -1: []}
    empty = _summary([])
    stats = {1: empty, -1: empty}
    prefix, smooth, highs, lows = [0], [0], [], []
    active = None
    phase = onset = anchor = best = 0
    for i, bar in enumerate(rows):
        if bar.time != start + i * DAY:
            raise ValueError("Expected contiguous UTC days from the market start")
        prices = (bar.open, bar.high, bar.low, bar.close)
        if not all(isfinite(x) and x > 0 for x in prices):
            raise ValueError("Invalid candle price")
        opening, high, low, close = (round(p * scale) for p in prices)
        if not 0 < low <= min(opening, close) <= max(opening, close) <= high:
            raise ValueError("Invalid candle range")
        prefix.append(prefix[-1] + close)
        smooth.append(smooth[-1] + (prefix[-1] - prefix[-51] if i >= 49 else 0))
        highs.append(high)
        lows.append(low)
        signal = stall = 0
        raw = 0
        if bar.time >= train:
            if close > max(highs[-21:-1]):
                raw = 1
            elif close < min(lows[-21:-1]):
                raw = -1
            if directions is not None:
                # Evaluate alternative exits independently of the legacy
                # control's holding period and its later study start.
                directions.append(
                    raw if raw != -1 or _short_allowed(prefix, smooth, close) else 0
                )
            # Raw episodes span trades and ignore the oscillator. The 5%
            # reversal ends an episode before testing for a day-two stall.
            if not phase and raw:
                phase, onset, anchor, best = raw, i, close, close
            if phase:
                if phase * (close - best) > 0:
                    best = close
                if 100 * phase * (best - close) >= 5 * best:
                    phase = 0
                elif i == onset + 2 and phase * (close - anchor) <= 0:
                    stall = phase
            if bar.time == _EVALUATE:
                active = None
            if active:
                side = active.side
                result = active.step(
                    i, opening, high, low, stall, rates[side], taker_bps
                )
                if result is not None:
                    books[side].append(result)
                    stats[side] = _summary(books[side])
                    active = None
                # An exit consumes this day even if another breakout occurs.
            elif raw == 1 or (raw == -1 and _short_allowed(prefix, smooth, close)):
                risk = max(1, (close * 3 + 50) // 100)
                reward = max(1, (close * 253 + 500) // 1000)
                active = _Control(raw, i + 1, risk, reward)
                if bar.time >= _EVALUATE:
                    signal = raw

        elif directions is not None:
            directions.append(0)
        event = bar.time >= _EVALUATE and (signal or stall)
        if i == len(rows) - 1 or (timeline is not None and event):
            evidence = stats.get(signal, empty)
            reason = "No fresh breakout"
            if signal:
                reason = _reject(
                    evidence, signal, rates[signal], 100 * reward / close, taker_bps
                )
            elif bar.time < max(train, _EVALUATE):
                reason = "Training history"
            decision = {
                "symbol": symbol,
                "time": bar.time,
                "side": _NAMES[signal],
                "stall_side": _NAMES[stall],
                "qualified": reason is None,
                "reason": reason or "Qualified",
                **evidence,
                "by_side": {_NAMES[s]: stats[s].copy() for s in books},
            }
            if timeline is not None and event:
                timeline.append(decision)
    return decision
