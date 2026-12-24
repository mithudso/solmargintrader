"""Compare active daily paper plans at current market prices."""

import math
from statistics import fmean

from . import gum, market

SYMBOLS = market.SYMBOLS + gum.SYMBOLS
DAY = 86400
MIN_VOTES = 3
MAX_BASIS = 0.01
# Ordered like the entry sequences in study.triggers. A strategy that uses
# direction alone needs no extra votes at the mark.
ENTRY_VOTES = {
    "New direction alone": 0,
    "New direction with at least 3 of 4 votes": MIN_VOTES,
    "First alignment with at least 3 of 4 votes": MIN_VOTES,
    "First alignment with all 4 votes": 4,
    "First 20-day breakout with at least 3 of 4 votes": MIN_VOTES,
}


def within_basis(price, close):
    """Use the same inclusive price endpoints in the replay and both monitors."""
    return 0 < close < math.inf and close * (1 - MAX_BASIS) <= price <= close * (
        1 + MAX_BASIS
    )


def _ema(values, length):
    result = [values[0]]
    for value in values[1:]:
        result.append(result[-1] + (value - result[-1]) * 2 / (length + 1))
    return result


def _strength(rows, side):
    """The board's common 32-close EMA seeds, MACD and simple RSI."""
    closes = [b.close for b in rows[-32:]]
    macd = [a - b for a, b in zip(_ema(closes, 8), _ema(closes, 17), strict=True)]
    changes = [b - a for a, b in zip(closes[-15:-1], closes[-14:], strict=True)]
    movement = sum(map(abs, changes))
    rsi = 50 + 50 * sum(changes) / movement if movement else 50
    volume_ratio = rows[-1].volume / fmean(b.volume for b in rows[-21:-1])
    trend = _ema(closes, 9)[-1] - _ema(closes, 21)[-1]
    histogram = macd[-1] - _ema(macd, 6)[-1]
    sign = 1 if side == "long" else -1
    votes = {
        "ema_9_21": sign * trend > 0,
        "macd_8_17_6": sign * histogram > 0,
        "rsi_14": sign * (rsi - 50) > 0,
        "volume_above_20d": volume_ratio > 1,
    }
    prior = rows[-21:-1]
    edge = max(b.high for b in prior) if sign > 0 else min(b.low for b in prior)
    atr = fmean(
        max(b.high, a.close) - min(b.low, a.close)
        for a, b in zip(rows[-16:-2], rows[-15:-1], strict=True)
    )
    return {
        "confirmations": sum(votes.values()),
        "votes": votes,
        "rsi": rsi,
        "volume_ratio": volume_ratio,
        "breakout_level": edge,
        "breakout_atr": sign * (closes[-1] - edge) / atr if atr > 0 else 0.0,
    }


def assess(symbol, rows, signal, snap, now, excluded=()):
    """Return the full decision, including why an ineligible coin was skipped."""
    if (
        symbol not in SYMBOLS
        or len(rows) < 32
        or rows[-1].time != (now // DAY - 1) * DAY
        or signal.get("symbol") != symbol
        or signal.get("time") != rows[-1].time
        or snap.get("symbol") != symbol
        or not 0 <= now - snap["at"] <= market.MAX_AGE
        or snap["at"] < (now // DAY) * DAY
    ):
        raise ValueError("stale or mismatched comparison")
    side = signal["side"]
    on_gum = symbol in gum.SYMBOLS
    row = {
        "symbol": symbol,
        "venue": "GUM" if on_gum else "JLP",
        "history_days": len(rows),
        "bar": rows[-1].time,
        "side": side,
        "eligible": False,
        "reason": signal["reason"],
        "close": rows[-1].close,
        "mark": snap["price"],
        "support": signal["support"],
        "stress_mean": signal["stress_mean"],
        "stress_se": signal["stress_se"],
        "by_side": signal.get("by_side", {}),
        "quote_at": snap["at"],
    }
    if on_gum:
        row.update(funding_bps=snap["funding_bps"], taker_bps=snap["taker_bps"])
    else:
        row["borrow_bps"] = {s: snap[s + "_borrow_bps"] for s in ("long", "short")}
    readings = {s: _strength(rows, s) for s in ("long", "short")}
    row["long_votes"] = readings["long"]["confirmations"]
    row["short_votes"] = readings["short"]["confirmations"]
    row["rsi"] = readings["long"]["rsi"]
    row["volume_ratio"] = readings["long"]["volume_ratio"]
    if "study" in signal:
        row["study"] = signal["study"]
    plan = signal.get("plan")
    if plan:
        net = plan.get("historical_net")
        if type(net) not in (float, int) or not 0 < net < math.inf:
            raise ValueError("missing or unprofitable paper plan")
        row["plan"] = plan
    minimum = ENTRY_VOTES[plan["entry"]] if plan else MIN_VOTES
    needs_breakout = not plan or plan["breakout"]
    if side is None:
        return row
    if side not in ("long", "short"):
        raise ValueError("unknown side")
    row.update(readings[side])
    if symbol in excluded:
        row["reason"] = "already traded this signal or just exited"
    elif signal["qualified"] is not True:
        return row
    elif row["confirmations"] < minimum or (
        needs_breakout and row["breakout_atr"] <= 0
    ):
        row["reason"] = "weak confirmation"
    elif not within_basis(snap["price"], row["close"]):
        row["reason"] = "mark differs from signal by more than 1%"
    elif (
        needs_breakout
        and (snap["price"] - row["breakout_level"]) * (1 if side == "long" else -1) <= 0
    ):
        row["reason"] = "breakout reversed"
    elif on_gum and not gum.can_open(side, snap):
        row["reason"] = "outside GUM position limits"
    elif not on_gum and snap[side + "_liquidity_usd"] < market.SIZE:
        row["reason"] = "insufficient JLP liquidity"
    elif plan:
        row.update(eligible=True, reason="qualified")
    else:
        # The standalone breakout control has no study plan or net ranking.
        margin = row["stress_mean"] - 1.96 * row["stress_se"]
        if row["support"] < 20 or not math.isfinite(margin) or margin <= 0:
            row["reason"] = "insufficient stressed evidence"
            return row
        row.update(eligible=True, stress_margin=margin, reason="qualified")
    return row


def choose(candidates):
    """Compare only complete panels. Never break a tie by input order."""
    if (
        len(candidates) != len(SYMBOLS)
        or {r["symbol"] for r in candidates} != set(SYMBOLS)
        or len({r["bar"] for r in candidates}) != 1
    ):
        raise ValueError("incomplete comparison")
    qualified = [r for r in candidates if r["eligible"]]
    if not qualified:
        return None, "no qualifying signal"

    def strength(row):
        # Resolve exact paper ties by symbol so an arbitrary input order
        # cannot decide a trade. The old control keeps its tie behavior.
        return (
            row.get("plan", {}).get("historical_net", 0),
            row["confirmations"],
            row["breakout_atr"],
            row.get("stress_margin", 0),
            row["symbol"] if "plan" in row else "",
        )

    best = max(qualified, key=strength)
    if sum(strength(row) == strength(best) for row in qualified) > 1:
        return None, "tied leaders"
    return (
        best,
        "highest historical net among active paper plans"
        if "plan" in best
        else "strongest qualified signal",
    )
