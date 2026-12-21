"""Next-open daily paper paths under one frozen Jupiter fee scenario.

The venue model supplies lot sizing, slippage, fees and liquidation. Charge
adverse hourly carry on initial notional, without favorable funding credits.
An intraday fill incurs a full day's carry because OHLC lacks touch times.
"""

from math import isfinite

from . import gum, market
from .bars import DAY
from .ranking import MAX_BASIS


class Replay:
    """Share entry and bracket outcomes within one market and history only."""

    def __init__(self, rows, snap):
        self.rows = tuple(rows)
        self.venue = gum if snap["symbol"] in gum.SYMBOLS else market
        if self.venue is gum:
            gum.check_snapshot(snap)
        else:
            market._check_snapshot(snap)
        # Never carry live price samples into an unrelated historical day.
        self.terms = dict(snap, samples=[])
        self._entries = {}
        self._paths = {}

    def allowed(self, sign, start):
        """Require the previous signal close and a tradable next open."""
        if (
            type(sign) is not int
            or sign not in (-1, 1)
            or type(start) is not int
            or not 1 <= start < len(self.rows)
        ):
            return False
        key = sign, start
        if key not in self._entries:
            previous, bar = self.rows[start - 1], self.rows[start]
            p = None
            if (
                bar.time - previous.time == DAY
                and 0 < previous.close
                and abs(bar.open - previous.close) <= MAX_BASIS * previous.close
            ):
                try:
                    p = self.venue.open_position(
                        "long" if sign == 1 else "short",
                        dict(self.terms, at=bar.time, price=bar.open),
                    )
                except (ValueError, ArithmeticError):
                    pass  # Insufficient liquidity, margin or permitted lot size.
            self._entries[key] = p
        return self._entries[key] is not None

    def trade(self, sign, start, stop, target, days, cancel=None):
        """Return exit index, base dollars, stress dollars and exit reason.

        A pending position at the end of the tape returns None. A caller
        must first skip rejected entries via allowed(). Cancel is the first
        opening after the underlying signal no longer supports this side.
        """
        if not self.allowed(sign, start):
            raise ValueError("paper entry unavailable")
        if (
            type(days) is not int
            or days < 1
            or any(
                type(x) not in (int, float) or not isfinite(x) or x <= 0
                for x in (stop, target)
            )
            or (cancel is not None and (type(cancel) is not int or cancel <= start))
        ):
            raise ValueError("invalid paper exit terms")
        expiry = start + days
        end = min(expiry, cancel) if cancel is not None else expiry
        key = sign, start, stop, target, min(end, len(self.rows))
        if key not in self._paths:
            self._paths[key] = self._run(sign, start, stop, target, end)
        result = self._paths[key]
        if result and result[3] == "time" and end < expiry:
            return (*result[:3], "signal")
        return result

    def _run(self, sign, start, stop, target, end):
        p = self._entries[sign, start]
        loss = p["entry"] * (1 - sign * stop)
        gain = p["entry"] * (1 + sign * target)
        bps = max(0, sign * p["funding_bps"]) if self.venue is gum else p["borrow_bps"]
        hourly = p["size_usd"] * market.BP * bps
        stress = None
        snap = self.terms.copy()

        def mark(price, age, reason):
            # The stress overlay may have liquidated on a previous day.
            # Once lost, that collateral cannot recover on a later base exit.
            nonlocal stress
            snap["price"] = price
            elapsed = age * DAY
            snap["at"] = p["opened"] + elapsed
            if self.venue is gum:
                carry = 24 * age * hourly
                base = gum._value(p, snap, False, carry)
                if stress is None or not stress["stress_liquidated"]:
                    stress = gum._value(p, snap, True, 2 * carry)
            else:
                points = [(elapsed, price)]
                base = market._value(p, snap, False, points, hourly / 3600)
                if stress is None or not stress["stress_liquidated"]:
                    stress = market._value(p, snap, True, points, hourly / 3600)
            if base["liquidated"]:
                reason = "liquidation"
            if reason:
                return i, base["net_usd"], stress["stress_net_usd"], reason
            return None

        for i in range(start, min(end + 1, len(self.rows))):
            bar = self.rows[i]
            age = i - start
            if bar.time != p["opened"] + age * DAY or not 0 < bar.open <= 1e15:
                raise ValueError("invalid daily opening or timestamp")
            # A gap through a level fills at the opening price. Scheduled
            # open exits cannot see the high or low of the incoming candle.
            reason = None
            if sign * (bar.open - loss) <= 0:
                reason = "stop"
            elif sign * (bar.open - gain) >= 0:
                reason = "target"
            elif i == end:
                reason = "time"
            if age or reason:
                result = mark(bar.open, age, reason)
                if result is not None:
                    return result
            if not 0 < bar.low <= bar.open <= bar.high <= 1e15:
                raise ValueError("invalid daily range")
            adverse, favorable = (
                (bar.low, bar.high) if sign == 1 else (bar.high, bar.low)
            )
            if sign * (adverse - loss) <= 0:
                return mark(loss, age + 1, "stop")
            result = mark(adverse, age + 1, None)
            if result is not None:
                return result
            if sign * (favorable - gain) >= 0:
                return mark(gain, age + 1, "target")
        return None
