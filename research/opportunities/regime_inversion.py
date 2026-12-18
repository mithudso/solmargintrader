"""Daily, causal paper signals and fixed-unit replay for the inversion study."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from backtester.core import indicators
from backtester.core.strategies.advanced import HurstRegimeSwitch
from backtester.core.strategies.trigger import TriggerTrade
from backtester.core.trigger_conditions import compute_conditions
from backtester.core.types import BarWindow

from .btc_rules import _daily
from .replay import validate

POLICIES = (
    "cash",
    "follow",
    "invert",
    "regime",
    "bull_only",
    "bear_only",
    "gap",
    "opposite",
    "sideways_long",
)


def regimes(btc):
    """Classify at the close. Unknown history is distinct from a neutral reading."""
    _daily(btc.index)
    if not (np.isfinite(btc) & btc.gt(0)).all():
        raise ValueError("invalid BTC history")
    average = btc.rolling(200).mean()
    slope = average.diff(20)
    gap = np.sign(btc - average)
    sustained = gap.rolling(7).sum()
    side = pd.Series(0.0, index=btc.index)
    side[(sustained == 7) & (slope > 0)] = 1
    side[(sustained == -7) & (slope < 0)] = -1
    return pd.DataFrame({"regime": side.where(slope.notna()), "gap": gap})


def _windows(frame, warmup):
    arrays = [frame.index.as_unit("s").asi8]
    arrays.extend(
        frame[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume")
    )
    for i in range(warmup, len(frame)):
        yield BarWindow(*arrays, i)


def target(frame, strategy):
    """Run a fresh registry rule, using its native warmup and exit state."""
    active = np.zeros(len(frame), dtype=bool)
    for bar in _windows(frame, strategy.warmup_bars()):
        active[bar.i] = strategy.on_bar(bar) > 0
    return pd.Series(active, index=frame.index)


def _trigger(fires, rule):
    # Match TriggerTrade's three invested days and mandatory flat decision.
    active = np.zeros(len(fires), dtype=bool)
    ready = rule.warmup_bars()
    for i in np.flatnonzero(fires):
        if i >= ready:
            active[i : i + rule.horizon] = True
            ready = i + rule.horizon + 1
    return active


def signals(frame, *, check=False):
    """Single-condition controls use the same holding and re-entry rules."""
    validate(frame)
    _daily(frame.index)
    rule = TriggerTrade()
    conditions = compute_conditions(
        *(frame[k] for k in ("open", "high", "low", "close", "volume")),
        names=set(rule.names),
    )
    rsi, band = (conditions[key] for key in rule.names)
    rolling = frame.close.rolling(20)
    # A flat tape can produce a nominal RSI of zero and a zero-width band.
    # Reject the input instead of counting those as extreme moves.
    if rolling.max().eq(rolling.min()).iloc[rule.warmup_bars() :].any():
        raise ValueError("flat 20-day price window")
    outside = frame.close < rolling.mean() - 2 * rolling.std(ddof=0)
    result = pd.DataFrame(
        {
            "joint": _trigger(rsi & band, rule),
            "rsi": _trigger(rsi, rule),
            "band": _trigger(band, rule),
            "close_below": _trigger(rsi & outside.to_numpy(), rule),
            "hurst": target(frame, HurstRegimeSwitch()),
        },
        index=frame.index,
    )
    if check:
        # The faster whole-history RSI and the engine's 600-bar calculation
        # must actually select identical trades on each archived input.
        for key, conditions in (
            ("joint", rule.names),
            ("rsi", rule.names[:1]),
            ("band", rule.names[1:]),
        ):
            native = target(frame, TriggerTrade(conditions="&".join(conditions)))
            if not result[key].equals(native):
                raise ValueError(f"{key} differs from registry on this history")
    return result


def hurst_branch(closes):
    """Label a Hurst entry using the same estimator and cutoffs as the registry."""
    rule = HurstRegimeSwitch()
    ratio = indicators.variance_ratio(closes, rule.window, rule.lag)
    h = indicators.hurst_from_variance_ratio(ratio, rule.lag)
    if h < rule.revert_threshold:
        return "oversold"
    if h > rule.trend_threshold:
        return "trend"
    raise ValueError("unexpected Hurst entry")


@dataclass(frozen=True)
class Event:
    decision: int
    exit_decision: int
    regime: int
    gap: int

    def side(self, policy):
        return {
            "cash": 0,
            "follow": 1,
            "invert": -1,
            "regime": self.regime,
            "bull_only": max(0, self.regime),
            "bear_only": min(0, self.regime),
            "gap": self.gap,
            "opposite": -self.regime,
            "sideways_long": int(self.regime == 0),
        }[policy]


def events(active, states):
    """Start flat and act on the first active close supplied by the caller.

    Exit information is used only for closing. A terminal open forces a sale
    or cover. The regime is latched even if BTC subsequently changes sides.
    """
    _daily(active.index)
    if not active.index.equals(states.index) or not active.isin([0, 1]).all():
        raise ValueError("invalid or misaligned signals")
    if not states[["regime", "gap"]].isin([-1, 0, 1]).all().all():
        raise ValueError("missing or invalid regime")
    edges = np.flatnonzero(np.diff(np.r_[False, active.to_numpy(bool), False]))
    return [
        Event(int(i), int(j), int(states.regime.iloc[i]), int(states.gap.iloc[i]))
        for i, j in edges.reshape(-1, 2)
    ]


@dataclass(frozen=True)
class Costs:
    fee_bp: float = 82
    roll_bp: float = 2
    delay: int = 1

    def __post_init__(self):
        if not (0 <= self.fee_bp < 10000 and 0 <= self.roll_bp < 10000):
            raise ValueError("invalid fee or financing")
        if type(self.delay) is not int or self.delay < 1:
            raise ValueError("invalid delay")


DEFAULT_COSTS = Costs()


def _marks(opens, highs, entry, exit_, side, costs):
    """Value at daily opens including entry and exit costs. No daily resizing."""
    fee, roll = costs.fee_bp / 10000, costs.roll_bp / 10000
    price = opens[entry]
    ratio = opens[entry : exit_ + 1] / price
    if side == 1:
        marks = ratio / (1 + fee)
        marks[-1] *= 1 - fee
    else:
        charges = roll * (1 + 6 * np.arange(len(ratio)))
        marks = 2 - ratio - fee - charges
        marks[-1] -= ratio[-1] * fee
        # An opening-only check can miss ruin and then book a recovery. Use
        # the full day's financing at its high as a conservative stress bound.
        stressed = 2 - highs[entry:exit_] / price - fee - charges[1:]
        breached = np.flatnonzero(stressed <= 0)
        if len(breached):
            marks[breached[0] :] = 0
        marks[marks <= 0] = 0
    return marks


def replay(frame, spells, policy, costs=DEFAULT_COSTS):
    """Return a wealth series plus the executed trade ledger. An exhausted sleeve stays at zero."""
    validate(frame)
    _daily(frame.index)
    if policy not in POLICIES:
        raise ValueError("unknown policy")
    opens, highs = frame.open.to_numpy(float), frame.high.to_numpy(float)
    wealth = np.ones(len(frame))
    ledger = []
    balance = 1.0
    cursor = 0
    for event in spells:
        if not 0 <= event.decision < event.exit_decision <= len(frame):
            raise ValueError("invalid event interval")
        side = event.side(policy)
        entry = event.decision + costs.delay
        exit_ = min(event.exit_decision + costs.delay, len(frame) - 1)
        if not side or entry >= exit_:
            continue
        if entry < cursor or side not in (-1, 1):
            raise ValueError("overlap or invalid direction")
        wealth[cursor:entry] = balance
        marks = _marks(opens, highs, entry, exit_, side, costs)
        failed = np.flatnonzero(marks <= 0)
        if len(failed):
            exit_ = entry + int(failed[0])
            marks = marks[: int(failed[0]) + 1]
        wealth[entry : exit_ + 1] = balance * marks
        balance = wealth[exit_]
        cursor = exit_ + 1
        ledger.append(
            {
                "decision": str(frame.index[event.decision].date()),
                "entry": str(frame.index[entry].date()),
                "end": str(frame.index[exit_].date()),
                "regime": event.regime,
                "side": side,
                "days": exit_ - entry,
                "net": marks[-1] - 1,
                "exhausted": bool(len(failed)),
                "forced_end": bool(
                    not len(failed)
                    and event.exit_decision + costs.delay > len(frame) - 1
                ),
            }
        )
        if not balance:
            break
    wealth[cursor:] = balance
    return wealth, ledger


def summary(wealth, ledger):
    peak = np.maximum.accumulate(np.r_[1.0, wealth])[1:]
    best = max((row["net"] for row in ledger), default=0.0)
    return {
        "net": wealth[-1] - 1,
        "drawdown": (1 - wealth / peak).max(),
        "trades": len(ledger),
        "shorts": sum(row["side"] == -1 for row in ledger),
        "wins": sum(int(row["net"] > 0) for row in ledger),
        "days": sum(row["days"] for row in ledger),
        "exhausted": bool(wealth[-1] == 0),
        "without_best": wealth[-1] / (1 + best) - 1 if ledger and wealth[-1] else None,
    }
