"""Forward decisions for the two Kraken spot studies, with no I/O or fills.

A four-hour UTC boundary is the opening instant of the new interval. Passive
orders use the immediately preceding close. Turnover signals have one more
bar of lag. Warm-up prices only seed indicators. Positions, trading clocks and
monthly entry budgets start with the first observed forward decision.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from . import kraken_allowance as allowance
from . import kraken_maker_study as study
from . import kraken_passive as sim
from . import kraken_turnover as k

BAR = 4 * 3600
ALLOWANCE = tuple("turnover:" + name for name in allowance.RULES)
VOLATILE = ("fade", "grid")
RULES = (
    *("passive:" + name for name in (*study.RULES, "hold")),
    *("turnover:" + name for name in k.CANDIDATES + k.CONTROLS),
    *ALLOWANCE,
    *("volatile:" + name for name in VOLATILE),
    *(f"calendar:{day:02d}" for day in range(1, 29)),
    *("unwind:" + name for name in sim.PRIMARIES),
    *("unwind:volatile_" + name for name in VOLATILE),
)


@dataclass(frozen=True)
class Inputs:
    boundary: int
    signals: np.ndarray
    paused: np.ndarray
    prices: np.ndarray
    targets: dict[str, np.ndarray]


def prepare(closes: dict[str, list[list]], boundary: int) -> Inputs:
    """Validate synchronized, completed candles and compute shared features."""
    if boundary % BAR or set(closes) != set(k.COINS):
        raise ValueError("expected a four-hour UTC boundary and all Kraken coins")
    length = len(closes[k.COINS[0]])
    if length < 361:
        raise ValueError("need 360 closes plus the turnover lag")
    times = range(boundary - length * BAR, boundary, BAR)
    values = {}
    for coin in k.COINS:
        rows = closes[coin]
        if len(rows) != length or any(
            row[0] != stamp for row, stamp in zip(rows, times, strict=True)
        ):
            raise ValueError("misaligned, incomplete or stale Kraken candles")
        values[coin] = [float(row[1]) for row in rows]
    index = pd.to_datetime(list(times), unit="s", utc=True)
    frame = pd.DataFrame(values, index=index)
    if not np.isfinite(frame.values).all() or (frame.values <= 0).any():
        raise ValueError("invalid Kraken close")

    # At the decision row we have no new price. targets() also needs an
    # exclusive end index. Neither placeholder can supply a signal price.
    stamp = pd.Timestamp(boundary, unit="s", tz="UTC")
    end = stamp + pd.Timedelta(hours=4)
    frame.loc[stamp] = np.nan
    paused = frame.copy()
    paused.loc[(paused.index.day == 15) & (paused.index.hour < 8)] = np.nan
    static = {
        name: k.plan(frame, name)[-1]
        for name in ("btc", "basket", "trend", "chase", "fade", "breadth", "band")
    }
    for name in ("chase", "fade"):
        static["small_" + name] = static[name] * 0.2
    manual = allowance.targets(
        frame.reindex(frame.index.append(pd.DatetimeIndex([end]))),
        stamp.strftime("%Y-%m-%d %H:%M"),
        end.strftime("%Y-%m-%d %H:%M"),
    )
    static.update({name: weights[-2] for name, weights in manual.items()})
    return Inputs(
        boundary,
        study.features(frame)[-1],
        study.features(paused)[-1],
        frame.iloc[:-2].to_numpy(),
        static,
    )


def _campaign(name: str, state: dict, inputs: Inputs, month: int) -> np.ndarray:
    """Persist finite holds on UTC time, including staircase purchases and sales."""
    duration = {
        "recoil": 2,
        "shelter": 18,
        "flush": 18,
        "staircase": 22,
        "repair": 30,
        "catch_up": 60,
    }[name]
    now = inputs.boundary
    p = inputs.prices
    target = np.zeros(3)
    if not state.get("campaign"):
        if name in ("recoil", "shelter"):
            day = p[-1] / p[-7] - 1
            if name == "recoil":
                move = p[-1] / p[-2] - 1
                if not (move.min() <= -0.02 and p[-1, 0] > p[-121, 0]):
                    return target
                coin = int(move.argmin())
            else:
                if not (day[0] <= -0.03 and day.max() > 0):
                    return target
                coin = int(day.argmax())
        else:
            trigger = inputs.targets[name]
            if month == state.get("entry_month") or not trigger.any():
                return target
            state["entry_month"] = month
            coin = int(trigger.argmax())
        state["campaign"] = [now, coin]
    start, coin = state["campaign"]
    age = (now - start) // BAR
    if age >= duration:
        # Even after an offline interval, observe the flat decision before
        # considering another entry. Missed sales cannot be backdated.
        del state["campaign"]
    elif name == "staircase":
        target[coin] = sum(
            0.5 / 3 for offset in (0, 2, 4) if offset <= age < offset + 18
        )
    else:
        target[coin] = 0.6 if name == "shelter" else 0.5
    return target


def _rotation(name: str, state: dict, p: np.ndarray, stamp: datetime) -> np.ndarray:
    """Track the actual choice across moving windows and restarts."""
    held = state.get("asset")
    last = p[-1]
    if name == "relay":
        if stamp.weekday() == 0 and stamp.hour == 0:
            eligible = last > p[-360:].mean(axis=0)
            score = np.where(eligible, last / p[-181] - 1, -np.inf)
            best = int(score.argmax())
            if not eligible[0]:
                held = None
            elif held is None or score[best] > score[held] + 0.08:
                held = best
    elif held is not None:
        if last[held] < p[-61:-1, held].min():
            held = None
    elif (last > p[-180:].mean(axis=0)).sum() >= 2:
        high = p[-121:-1].max(axis=0)
        previous = p[-181:-1] / p[-182:-2] - 1
        contraction = previous[-42:].std(axis=0, ddof=1) < previous.std(axis=0, ddof=1)
        score = np.where(contraction & (last > high), last / high, 0)
        if score.max() > 0:
            held = int(score.argmax())
    state["asset"] = held
    target = np.zeros(3)
    if held is not None:
        target[held] = 0.95
    return target


def _pool(account: sim.Account, asset: int) -> int:
    """Consolidate a sale without changing lot count, turnover or cash.

    If the sale is incomplete, keep the average basis, oldest entry time
    and most conservative original exit target.
    """
    entries = [key for key in account.positions if key[0] == asset]
    lots = account.holdings(asset)
    if lots and entries != [(asset, 0)]:
        positions = [account.positions.pop(key) for key in entries]
        account.positions[asset, 0] = sim.Position(
            lots=lots,
            opened=min((p.opened for p in positions if p.opened >= 0), default=-1),
            entry=sum(p.entry * p.lots for p in positions) / lots,
            target=max(p.target for p in positions),
        )
    return lots


def _allocation(
    name: str,
    state: dict,
    account: sim.Account,
    stamp: datetime,
    inputs: Inputs,
    marks: np.ndarray,
) -> list[sim.Order]:
    if name in ("release", "relay"):
        weights = _rotation(name, state, inputs.prices, stamp)
    elif name in ("recoil", "shelter", "flush", "staircase", "repair", "catch_up"):
        weights = _campaign(name, state, inputs, stamp.year * 100 + stamp.month)
    else:
        weights = inputs.targets[name]
    if name not in ("breadth", "band") and state.get("weights") == weights.tolist():
        return []
    state["weights"] = weights.tolist()
    nav = account.equity(marks)
    held = np.array([account.holdings(a) for a in range(3)])
    delta = weights * nav - held * marks / k.LOTS
    band = 10 if name == "breadth" else (0.06 * nav if name == "band" else 0)
    batch = []
    for a in np.argsort(delta, kind="stable").tolist():
        close = weights[a] == 0 and held[a] > 0
        if not close and abs(delta[a]) < max(band, 0.0001):
            continue
        buy = bool(delta[a] > 0)
        qty = int(abs(delta[a]) * k.LOTS / marks[a])
        if not buy:
            lots = _pool(account, a)
            if close or lots - qty < sim.MIN_LOTS[a]:
                qty = lots
        if qty:
            batch.append(sim.Order(a, 0, buy, qty, None))
    return batch


def _passive(
    family: str,
    name: str,
    state: dict,
    account: sim.Account,
    stamp: datetime,
    inputs: Inputs,
    marks: np.ndarray,
) -> list[sim.Order]:
    unwind = family == "unwind"
    scheduled = family == "calendar"
    volatile = scheduled or family == "volatile" or name.startswith("volatile_")
    if (scheduled and stamp.day == int(name)) or (unwind and stamp.day == 15):
        if unwind and stamp.hour < 8:
            return []
        if stamp.hour == 8:
            batch = []
            for a in range(3):
                lots = _pool(account, a)
                if sim.eligible(a, lots, marks[a]):
                    batch.append(sim.Order(a, 0, False, lots, None))
            account.pool_residuals(marks)
            return batch

    policy = sim.Policy("grid" if scheduled else name.removeprefix("volatile_"))
    policy.centers = {
        int(a): tuple(pair) for a, pair in state.get("centers", {}).items()
    }
    policy.resets = state.get("resets", 0)
    hour = inputs.boundary // 3600
    if name == "hold" and not state.get("started"):
        hour = 0
        state["started"] = True
    signals = inputs.paused if unwind else inputs.signals
    batch = policy.orders(account, hour, signals)
    if policy.centers:
        state["centers"] = {str(a): list(pair) for a, pair in policy.centers.items()}
        state["resets"] = policy.resets
    if volatile and np.median(signals[:, 2]) < 0.02:
        return [order for order in batch if not order.buy]
    return batch


def orders(
    rule: str,
    state: dict,
    account: sim.Account,
    boundary: int,
    inputs: Inputs,
    marks: np.ndarray,
) -> list[sim.Order]:
    """Propose one batch per boundary. Persist state atomically with the account.

    Clear state["weights"] after an incomplete turnover allocation to retry the
    next target, preserving its holding schedule. All orders remain subject to
    the caller's independent funding, minimum, availability and fill checks.
    """
    if rule not in RULES or boundary != inputs.boundary:
        raise ValueError("unknown rule or mismatched decision time")
    if marks.shape != (3,) or not np.isfinite(marks).all() or (marks <= 0).any():
        raise ValueError("invalid Kraken marks")
    if state.get("last_boundary") == boundary:
        return []
    if state.get("last_boundary", -1) > boundary:
        raise ValueError("out-of-order decision")
    stamp = datetime.fromtimestamp(boundary, tz=UTC)
    family, name = rule.split(":")
    decision = (
        _allocation(name, state, account, stamp, inputs, marks)
        if family == "turnover"
        else _passive(family, name, state, account, stamp, inputs, marks)
    )
    state["last_boundary"] = boundary
    return decision
