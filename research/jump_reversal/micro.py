"""Coinbase microstructure proxies available three seconds after jump receipt.

Both scores are fractions between zero and one. Missing coverage produces NaN.
Only locally received records strictly before the decision are observable.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Iterator
from math import fsum, isfinite, nan
from pathlib import Path
from statistics import median

import numpy as np
import pandas as pd

from .archive import records


def _windows(
    rows: Iterable[dict], events: pd.DataFrame, before_ms: int
) -> Iterator[tuple[int, int, int, dict | None, list[dict]]]:
    """Use one streaming pass. Retain one prior witness for trade-ID continuity."""
    data = iter(rows)
    row = next(data, None)
    history = deque()
    witness = None
    last = None
    received = events["received"].to_numpy()
    decision = events["decision"].to_numpy()
    direction = events["sign"].to_numpy()
    for i in np.argsort(received, kind="stable"):
        start = received[i] - before_ms
        while history and history[0]["r"] < start:
            witness = history.popleft()
        while row is not None and row["r"] < decision[i]:
            if last is not None and row["r"] < last:
                raise ValueError("Coinbase receipts out of order")
            last = row["r"]
            if last < start:
                witness = row
            else:
                history.append(row)
            row = next(data, None)
        yield i, int(received[i]), int(direction[i]), witness, list(history)


def _refill(received: int, sign: int, rows: list[dict]) -> float:
    """Fraction of baseline jump-facing depth that disappeared and then returned.

    A moving band can also change with repricing or cancellations. The recorder
    has one-second snapshots, so neither order identity nor intrasecond
    depletion and refill can be inferred.
    """
    side = "ask5" if sign > 0 else "bid5"
    baseline = []
    trough = []
    previous = None
    for row in rows:
        t = row["r"] - received
        if previous is None:
            if t > -3500:
                return nan
        elif not 0 < t - previous <= 1500:
            return nan
        previous = t
        bid, ask, depth = row.get("bid"), row.get("ask"), row.get(side)
        if any(x is None or not isfinite(x) or x <= 0 for x in (bid, ask, depth)):
            return nan
        # Require both inside quotes to lie in the measured band.
        if bid >= ask or (ask - bid) * 10000 > (bid + ask) * 5:
            return nan
        if t < -1000:
            baseline.append(depth)
        elif t < 1500:
            trough.append(depth)
    if len(baseline) < 3 or not trough or previous < 1500:
        return nan
    normal = median(baseline)
    return max(0.0, min(normal, rows[-1][side]) - min(trough)) / normal


def _exhaustion(
    received: int, sign: int, witness: dict | None, rows: list[dict]
) -> float:
    """Loss of aligned aggressive notional across adjacent two-second windows.

    Require an earlier trade and a print in the final second. Treat quiet
    endings as unavailable because a later message cannot confirm continuity
    at decision time. This limits the test to active trading windows.
    """
    if not rows or rows[-1]["r"] < received + 2000:
        return nan
    if witness is None or witness["r"] < received - 31000:
        return nan
    previous_id = None
    early, late = [], []
    for row in (witness, *rows):
        stamp = row.get("t")
        trade_id = row.get("tradeId")
        if not stamp or not 0 <= row["r"] - stamp <= 1000:
            return nan
        if not isinstance(trade_id, int) or trade_id <= 0:
            return nan
        if previous_id is not None and trade_id != previous_id + 1:
            return nan
        previous_id = trade_id
        side = row.get("side")
        if side not in ("buy", "sell"):
            return nan
        price, size = row.get("price"), row.get("size")
        if (
            not price
            or not size
            or price <= 0
            or size <= 0
            or not isfinite(price * size)
        ):
            return nan
        if row is witness:
            continue
        # Coinbase Exchange match.side identifies the maker. A resting sell
        # was lifted by an aggressive buyer.
        aligned = sign if side == "sell" else -sign
        bucket = early if row["r"] < received + 1000 else late
        bucket.append(aligned * price * size)
    initial = fsum(early)
    gross = fsum(map(abs, early)) + fsum(map(abs, late))
    if gross <= 0:
        return nan
    return max(0.0, min(initial, initial - fsum(late))) / gross


def features(
    root: Path, symbol: str, events: pd.DataFrame, end_hour: str
) -> pd.DataFrame:
    """Return receipt-time refill and exhaustion scores in input event order."""
    scores = pd.DataFrame(
        index=events.index, columns=["refill", "exhaustion"], dtype=float
    )
    if events.empty:
        return scores
    if not events["sign"].isin([-1, 1]).all():
        raise ValueError("Expected a jump direction of +1 or -1")
    if not (events["decision"] - events["received"]).eq(3000).all():
        raise ValueError("Coinbase scores require a three-second observation period")

    depth = records(root, symbol, "coinbase-depth", end_hour)
    for i, received, sign, _, rows in _windows(depth, events, 5000):
        scores.iat[i, 0] = _refill(received, sign, rows)
    trades = records(root, symbol, "coinbase-trades", end_hour)
    for i, received, sign, witness, rows in _windows(trades, events, 1000):
        scores.iat[i, 1] = _exhaustion(received, sign, witness, rows)
    return scores
