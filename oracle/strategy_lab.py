"""Fixed experiments and chronological, prospective selection. No venue writes."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from collections import defaultdict
from datetime import UTC, datetime
from itertools import combinations

VERSION = "1.0.0"
DAY, HOUR, STEP = 86400, 3600, 600
FOLD = 14 * DAY
FACTORS = ("turn", "breakout_recovery", "btc_lead", "session", "weekday", "week", "news")
PAIRS = tuple(combinations(FACTORS, 2))
FAMILIES = FACTORS + tuple("+".join(pair) for pair in PAIRS)
BRACKETS = ((0.012, 0.024, 6 * HOUR), (0.02, 0.045, 12 * HOUR))
MODES = ("hold", "reverse_add", "double_after_loss", "half", "early_exit")


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def number(value, minimum=0):
    if type(value) not in (float, int) or not minimum <= value < math.inf:
        raise ValueError("bad_number")
    return value


def features(bars, btc, events):
    """One value per close. BTC's return ends before the signal bar opens."""
    result = {}
    for i in range(8, len(bars)):
        t, o, high, low, c = bars[i]
        window = bars[i - 8 : i]
        if window[0][0] != t - 8 * HOUR:
            continue
        previous = window[-1][-1]
        sign = (c > previous) - (c < previous)
        turn = sign if (c - o) * sign > 0 and (window[-3][-1] - previous) * sign > 0 else 0
        floor = min(b[3] for b in window)
        ceiling = max(b[2] for b in window)
        recover = (low < floor < c) - (high > ceiling > c)
        lead = 0
        if t - HOUR in btc and t - 2 * HOUR in btc:
            delta = btc[t - HOUR] / btc[t - 2 * HOUR] - 1
            lead = (delta > 0.001) - (delta < -0.001)
        stamp = datetime.fromtimestamp(t + HOUR, UTC)
        session = 12 <= stamp.hour < 20
        event = len({source for observed, source in events if t < observed <= t + HOUR}) >= 2
        result[t + HOUR] = {
            "turn": turn,
            "breakout_recovery": recover,
            "btc_lead": lead,
            "session": sign if session else 0,
            "weekday": sign if stamp.weekday() < 5 else 0,
            "week": sign if stamp.isocalendar().week % 2 else 0,
            "news": sign if event else 0,
        }
        frame = result[t + HOUR]
        for first, second in PAIRS:
            frame[first + "+" + second] = frame[first] if frame[first] == frame[second] else 0
    return result


def rules(symbol, name, stop, target, hold, mode="hold", plan=None, flat=False):
    if (
        not 0 < number(stop) < 1
        or not 0 < number(target) <= 10
        or type(hold) is not int
        or not 0 < hold <= 90 * DAY
        or mode not in MODES
        or type(flat) is not bool
    ):
        raise ValueError("invalid_rule")
    return {
        "version": VERSION,
        "symbol": symbol,
        "name": name,
        "stop": stop,
        "target": target,
        "hold": hold,
        "mode": mode,
        "plan": plan,
        "flat": flat,
    }


def entry_amount(rule, last_loss, wins=0, *, reversal=False):
    return 10 if wins >= 3 or (rule["mode"] == "double_after_loss" and last_loss and reversal) else 5


def add_signal(position, snapshot):
    sign = position["sign"]
    return (
        position["rule"]["mode"] == "reverse_add"
        and not position["adds"]
        and snapshot.get("turn") == sign
        and snapshot["bar"] > position["opened"]
        and sign * (snapshot["mark"] / position["entry"] - 1) <= -0.005
    )


def exit_reason(p, price, now, lost=False):
    move = p["sign"] * (price / p["entry"] - 1)
    rule = p["rule"]
    if move <= -rule["stop"]:
        return "stop"
    if move >= rule["target"]:
        return "target"
    if now - p["opened"] >= rule["hold"]:
        return "timeout"
    if lost and rule["flat"]:
        return "signal_lost"
    if move <= -0.005 and rule["mode"] == "early_exit":
        return "early_exit"
    return None


def cost(quote, stress):
    # No upside subsidy for funding. Include spread, observed shortfall
    # and one tick per side. Stress pays the full FOK cap on each side.
    fee = max(quote["fee"], quote["observed_fee"]) / 10000
    impact = max(quote["spread"] / 2 + quote["tick"] / quote["mark"], quote["impact"])
    return fee * (2 if stress else 1), impact + (0.005 if stress else 0)


def increase(p, q, amount, stress):
    fee, impact = cost(q, stress)
    price = q["mark"] * (1 + p["sign"] * impact)
    risk = q["mark"] * (1 + q["spread"] / 2 + 0.005) + q["tick"]
    unit = risk * (0.125 + fee + q["spread"] + 0.005)
    units = math.floor(amount / unit / q["step"]) * q["step"]
    if (
        units < q["min_qty"]
        or units * price < q["minimum"]
        or price <= 0
        or p["paid"] + amount > 20
        or amount > 10
    ):
        return False
    p["entry"] = (p["units"] * p["entry"] + units * price) / (units + p["units"])
    p["fees"] += units * price * fee
    p["units"] += units
    p["paid"] += amount
    return True


def paper_position(rule, sign, at):
    return {
        "rule": rule,
        "sign": sign,
        "opened": at,
        "last": at,
        "entry": 0,
        "units": 0,
        "fees": 0,
        "carry": 0,
        "paid": 0,
        "adds": 0,
        "realized": 0,
        "half": False,
    }


def mark(p, q, stress, fraction=1):
    fee, impact = cost(q, stress)
    price = q["mark"] * (1 - p["sign"] * impact)
    size = p["units"] * fraction
    return size * ((price - p["entry"]) * p["sign"] - price * fee)


def advance(p, q, at, stress, *, low=None, high=None, lost=False):
    """Adverse extreme first. No additions on a stop, stale sample or liquidation."""
    price = q["mark"]
    p["carry"] += (
        p["units"]
        * max(price, p["entry"])
        * abs(q["funding"])
        * (at - p["last"])
        / HOUR
        / 10000
        * (2 if stress else 1)
    )
    p["last"] = at
    adverse, good = (low, high) if p["sign"] == 1 else (high, low)
    adverse, good = adverse or price, good or price
    net = p["realized"] - p["fees"] - p["carry"]
    maintenance = q["maintenance"] * p["units"] * adverse
    if p["paid"] + net + mark(p, dict(q, mark=adverse), stress) <= maintenance:
        return -p["paid"], "liquidation"
    reason = exit_reason(p, adverse, at, lost)
    if reason or exit_reason(p, good, at, lost):
        if not reason:
            reason = "target"
            price = p["entry"] * (1 + p["sign"] * p["rule"]["target"])
        elif reason == "stop":
            price = adverse
        return net + mark(p, dict(q, mark=price), stress), reason
    if p["rule"]["mode"] == "half" and not p["half"] and p["sign"] * (price / p["entry"] - 1) < -0.005:
        lots = math.floor(p["units"] / q["step"] / 2)
        cut = lots * q["step"]
        if cut >= q["min_qty"] and cut * price >= q["minimum"]:
            p["realized"] += mark(p, q, stress, cut / p["units"])
            p["units"] -= cut
            p["half"] = True
    return None


def replay(rule, bars, frames, quote, stress=False):
    """Historical screen only. Entire intervening bar(s) before execution.

    Today's terms are a scenario, never asserted to be the historical terms.
    Funding and costs for deployment come from subsequent observations.
    """
    delay = 2 if stress else 1
    trades = []
    p = None
    wins = 0
    for i in range(9 + delay, len(bars)):
        t, o, high, low, close = bars[i]
        frame = frames.get(t - delay * HOUR)
        if p and t != p["last"]:
            return {"trades": 0, "net": None, "reason": "gap"}
        q = dict(quote, mark=o)
        if p is None and frame and frame[rule["name"]]:
            p = paper_position(rule, frame[rule["name"]], t)
            if not increase(
                p,
                q,
                entry_amount(
                    rule, bool(trades and trades[-1] < 0), wins, reversal=frame["turn"] == p["sign"]
                ),
                stress,
            ):
                p = None
        if not p:
            continue
        if (
            frame
            and add_signal(p, dict(q, turn=frame["turn"], bar=t - delay * HOUR))
            and not exit_reason(p, o, t)
            and increase(p, q, 10, stress)
        ):
            p["adds"] += 1
        outcome = advance(p, dict(q, mark=close), t + HOUR, stress, low=low, high=high)
        if outcome:
            trades.append(outcome[0])
            wins = wins + 1 if outcome[0] > 0 else 0
            p = None
    # Liquidate remaining test exposure at the last observable close.
    if p:
        trades.append(p["realized"] - p["fees"] - p["carry"] + mark(p, dict(q, mark=close), stress))
    return {"trades": len(trades), "net": round(sum(trades), 6)}


def forward(state, record, q, now, stress):
    """Two independent books. Observe first, fill on a later cycle, once per bar."""
    rule = record["rule"]
    delay = (2 if stress else 1) * STEP
    p = state.get("position")
    if p and not 0 < now - p["last"] <= STEP + 120:
        # Never turn missing liquidation evidence into a profitable exit.
        state.update(position=None, pending=None, lost=True, wins=0)
        return [p["opened"], now, -p["paid"], "gap", p["adds"]]
    if p:
        # A favorable excursion does not establish a fill. Charge adverse
        # intracycle touches even if price recovered before the next review.
        lows = [q["mark"]]
        highs = [q["mark"]]
        for at, low, high in q.get("minutes", ()):
            if p["last"] <= at and at + 60 <= now:
                lows.append(low)
                highs.append(high)
        outcome = advance(
            p,
            q,
            now,
            stress,
            lost=record.get("lost", False),
            low=min(lows) if p["sign"] == 1 else None,
            high=max(highs) if p["sign"] == -1 else None,
        )
        if outcome:
            net, reason = outcome
            state.update(
                position=None, pending=None, lost=net < 0, wins=state.get("wins", 0) + 1 if net > 0 else 0
            )
            return [p["opened"], now, round(net, 6), reason, p["adds"] + int(p.get("doubled", False))]
    pending = state.get("pending")
    if pending:
        if now - pending["at"] < delay - 120:
            return None
        state["pending"] = None
        if now - pending["at"] > delay + 120:
            return None
        if p:
            if add_signal(p, q) and increase(p, q, 10, stress):
                p["adds"] += 1
        elif record["signal"] == pending["sign"] and record["bar"] == pending["bar"]:
            p = paper_position(rule, pending["sign"], now)
            amount = entry_amount(
                rule, state.get("lost"), state.get("wins", 0), reversal=q.get("turn") == p["sign"]
            )
            p["doubled"] = bool(amount == 10 and state.get("lost"))
            if increase(p, q, amount, stress):
                state["position"] = p
    elif (p and add_signal(p, q)) or (not p and record["signal"] and record["bar"] > state.get("used", 0)):
        state["pending"] = {"at": now, "sign": record["signal"], "bar": record["bar"]}
        state["used"] = record["bar"]
    return None


def window(trades, start, end):
    """Aggregate by UTC day and require distinct, non-overlapping observations."""
    days = defaultdict(float)
    count = adds = 0
    last = start
    peak = net = drawdown = 0
    for opened, closed, gain, reason, added in trades:
        if closed < start or closed >= end:
            continue
        if opened < last or opened >= closed or reason in ("gap", "liquidation") or not math.isfinite(gain):
            return None
        count += 1
        adds += added
        last = closed
        days[closed // DAY] += gain
        net += gain
        peak = max(peak, net)
        drawdown = max(drawdown, peak - net)
    if count < 10 or len(days) < 8 or drawdown >= 5 or net <= 0:
        return None
    return [days[i] for i in range(start // DAY, end // DAY)], count, adds


def lower_bound(daily, trials):
    """Multiplicity-penalized score, not a calibrated probability of profit."""
    # Nonoverlapping 48h blocks, a variance floor, and a growing trial penalty.
    blocks = [a + b for a, b in zip(daily[::2], daily[1::2], strict=True)]
    penalty = math.sqrt(2 * math.log(40 * trials))
    return statistics.mean(blocks) - penalty * max(0.01, statistics.stdev(blocks)) / math.sqrt(len(blocks))


def qualify(record, outcomes, now, trials, benchmark=None, baseline=None):
    """Compare frozen variants against cash and the same-period incumbent.

    Time cuts depend only on the UTC calendar. The strict forward test follows
    validation. In-sample net never contributes to the lower bound.
    """
    finish = now // DAY * DAY
    if record["training_net"] is None or record["training_net"] <= 0 or record["training_n"] < 10:
        return "historical_screen", 0
    if record["rule"]["mode"] == "half":
        return "partial_close_simulation_only", 0
    if record["since"] > finish - 2 * FOLD:
        return "collecting_forward", 0
    needs_pair = record["rule"]["mode"] in ("reverse_add", "double_after_loss", "early_exit")
    if needs_pair and not baseline:
        return "unmatched_hold", 0
    score = math.inf
    for start in (finish - 2 * FOLD, finish - FOLD):
        for lane in ("normal", "stress"):
            result = window(outcomes[lane], start, start + FOLD)
            if not result:
                return "insufficient_or_unprofitable", 0
            daily, _, adds = result
            if record["rule"]["mode"] in ("reverse_add", "double_after_loss") and adds < 5:
                return "too_few_adjustments", 0
            score = min(score, lower_bound(daily, trials))
            for reference in (benchmark, baseline):
                if not reference:
                    continue
                other = window(reference[lane], start, start + FOLD)
                if not other:
                    return "unmatched_incumbent", 0
                score = min(score, lower_bound([x - y for x, y in zip(daily, other[0], strict=True)], trials))
    return ("eligible", score) if score > 0 else ("uncertain_edge", 0)
