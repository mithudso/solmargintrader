"""Retrospective signal variants for manual Kraken+ trading, USD only."""

from __future__ import annotations

import numpy as np
import pandas as pd

RULES = ("small_chase", "small_fade", "flush", "staircase", "repair", "catch_up")


def targets(close: pd.DataFrame, start: str, end: str) -> dict[str, np.ndarray]:
    """Flat start, including the month counter. Highs use preceding closes."""
    p = close.ffill().shift(2)
    day = p.pct_change(6, fill_method=None)
    week = p.pct_change(42, fill_method=None)
    relative = p / p.shift(1).rolling(84).max()
    breakout = p / p.shift(1).rolling(180).max()
    flush = (
        (day.BTC <= -0.04) & (day.median(axis=1) <= -0.06) & (day.min(axis=1) <= -0.08)
    )
    repair = (relative <= 0.90).all(axis=1) & (day > 0).all(axis=1)
    lag = breakout.where((breakout <= 0.9) & (day > 0), np.inf)
    catch = (breakout.BTC > 1) & (lag.min(axis=1) < np.inf)
    first = p.index.get_loc(pd.Timestamp(start, tz="UTC"))
    last = p.index.get_loc(pd.Timestamp(end, tz="UTC"))
    out = {}
    for name, trigger, rank, bars in (
        ("flush", flush, day, 18),
        ("staircase", flush, day, 18),
        ("repair", repair, week, 30),
        ("catch_up", catch, lag, 60),
    ):
        values = np.zeros(p.shape)
        occupied = first
        month = None
        for i in np.flatnonzero(trigger):
            if i < occupied or i >= last:
                continue
            stamp = p.index[i]
            if (stamp.year, stamp.month) == month:
                continue
            month = stamp.year, stamp.month
            coin = int(np.argmin(rank.iloc[i].values))
            if name == "staircase":
                for j in range(3):
                    values[i + 2 * j : i + bars + 2 * j, coin] += 0.5 / 3
                occupied = i + bars + 5
            else:
                values[i : i + bars, coin] = 0.5
                occupied = i + bars + 1
        out[name] = values
    return out
