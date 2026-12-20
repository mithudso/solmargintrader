"""Offline venue dislocations, labeled forced orders and an OI control.

All timestamps are epoch milliseconds except the recorder's venueTime (seconds).
A zero denotes observed conditions with no matching signal. A missing stream or
unobserved window yields NaN. Nothing here queries or submits to an exchange.
"""

from collections.abc import Iterable
from math import isfinite, nan
from numbers import Integral
from pathlib import Path

import numpy as np
import pandas as pd

from .archive import records

WINDOW = 5000


def _pairs(rows, starts, ends, max_age, max_gap):
    """Capture both as-of observations in one streaming pass per feed.

    A record cannot affect an earlier endpoint even if its venue time is old.
    Two fresh endpoints separated by a recorder outage also fail closed.
    """
    stream = iter(rows)
    current = next(stream, None)
    last = None
    segment = 0
    points = {}
    for stamp in sorted(set(starts) | set(ends)):
        while current is not None and current["r"] <= stamp:
            if last is not None:
                delta = current["r"] - last["r"]
                if delta < 0:
                    raise ValueError("Out of order venue receipt")
                if delta > max_gap:
                    segment += 1
            last = current
            current = next(stream, None)
        if last is not None and stamp - last["r"] <= max_age:
            points[stamp] = segment, last
    for start, end in zip(starts, ends, strict=True):
        if start in points and end in points and points[start][0] == points[end][0]:
            yield points[start][1], points[end][1]
        else:
            yield None


def _midpoint(row, anchor, gum):
    if not isinstance(row.get("t"), int) or not anchor - 1000 <= row["t"] <= row["r"]:
        return nan
    try:
        bid, ask = (
            (row["bids"][0][0], row["asks"][0][0]) if gum else (row["bid"], row["ask"])
        )
        if 0 < bid < ask and isfinite(ask):
            return (bid + ask) / 2
    except (TypeError, KeyError, IndexError):
        return nan
    return nan


def _divergence(events, coinbase, gum):
    """Signed residual in basis points still unsupported by either book.

    Compare changes since the pre-jump quote, not levels across instruments.
    A positive score requires the original impulse to persist in the oracle.
    """
    starts = events["prev_at"].to_numpy()
    ends = np.minimum(
        events["decision_at"].to_numpy(), events["decision"].to_numpy() - 1
    )
    cb = _pairs(coinbase, starts, ends, 1000, 2000)
    perps = _pairs(gum, starts, ends, 1000, 2000)
    values = np.full(len(events), nan)
    for i, (e, a, b) in enumerate(zip(events.itertuples(), cb, perps, strict=True)):
        if (
            a is None
            or b is None
            or not (
                e.prev_at < e.at <= e.decision_at <= e.decision
                and e.decision - e.decision_at <= 1000
                and e.at - e.prev_at <= 1000
                and e.sign in (-1, 1)
                and 0 < e.start < np.inf
                and 0 < e.decision_price < np.inf
            )
        ):
            continue
        before, after = starts[i], ends[i]
        c0, c1 = _midpoint(a[0], before, False), _midpoint(a[1], after, False)
        g0, g1 = _midpoint(b[0], before, True), _midpoint(b[1], after, True)
        if not all(map(isfinite, (c0, c1, g0, g1))):
            continue
        if any(abs(x["t"] - y["t"]) > 500 for x, y in zip(a, b, strict=True)):
            continue
        signed = e.sign * 10_000
        strongest = max(0, signed * (c1 / c0 - 1), signed * (g1 / g0 - 1))
        values[i] = max(0, signed * (e.decision_price / e.start - 1) - strongest)
    return values


def _oi_proxy(events, rows):
    """Fractional loss of GUM base OI over 15 s. No attribution or side is known."""
    decision = events["decision"].to_numpy()
    pairs = _pairs(rows, decision - 15_000, decision - 1, 3000, 4500)
    values = np.full(len(events), nan)
    for i, pair in enumerate(pairs):
        if pair is None:
            continue
        before, after = pair
        if not all(
            row.get("status") == "active"
            and isinstance(row.get("venueTime"), (int, float))
            and 0 <= row["r"] - 1000 * row["venueTime"] <= 4000
            and isinstance(row.get("updatedMs"), (int, float))
            and 0 <= row["updatedMs"] <= 3000
            and isinstance(row.get("openInterestBase"), (int, float))
            and 0 <= row["openInterestBase"] < np.inf
            for row in pair
        ):
            continue
        # The venue timestamp is coarse. Require evidence of a post-jump poll.
        if after["venueTime"] * 1000 < events["at"].iat[i]:
            continue
        initial = before["openInterestBase"]
        if initial > 0:
            values[i] = max(0, 1 - after["openInterestBase"] / initial)
    return values


def _covered(stops, coverage):
    """Accept only whole trailing windows inside a union of half-open spans."""
    valid = np.zeros(len(stops), dtype=bool)
    left = right = None
    for a, b in sorted(coverage):
        if not (isinstance(a, Integral) and isinstance(b, Integral) and a < b):
            raise ValueError("Expected increasing UTC millisecond coverage bounds")
        if right is None or a > right:
            left = a
        right = max(b, right) if right is not None else b
        valid |= (stops - WINDOW >= left) & (stops <= right)
    return valid


def archived_cascade(
    events: pd.DataFrame,
    prints: pd.DataFrame,
    coverage: Iterable[tuple[int, int]],
    lag_ms: int,
) -> pd.Series:
    """Sum notional when two or more distinct reports reinforce the impulse.

    Supply a single instrument/venue and affirmative [start,end) feed coverage.
    Mandatory columns are t (exchange ms), side (forced buy/sell), usd and id.
    The modeled receipt rule is t + lag_ms < decision. The five-second count
    ends strictly before that decision. A report ID may be a conservative
    fingerprint. Separate reports need not represent different positions.
    """
    if not isinstance(lag_ms, Integral) or lag_ms < 0:
        raise ValueError("Expected a nonnegative millisecond publication delay")
    stops = events["decision"].to_numpy(dtype=np.int64) - int(lag_ms)
    signs = events["sign"].to_numpy()
    valid = _covered(stops, coverage) & np.isin(signs, [-1, 1])
    scores = np.where(valid, 0.0, nan)
    if not valid.any() or prints.empty:
        return pd.Series(scores, index=events.index, name="cascade")
    if not pd.api.types.is_integer_dtype(prints["t"]) or prints["t"].isna().any():
        raise ValueError("Expected exchange times as UTC milliseconds")
    trades = prints.loc[prints["t"] < stops.max(), ["t", "side", "usd", "id"]].copy()
    trades = trades.sort_values("t", kind="stable")
    trades["id"] = trades["id"].astype("string").str.strip()
    trades["usd"] = pd.to_numeric(trades["usd"], errors="coerce")
    # Exact retransmissions are harmless. A conflicting trade ID invalidates
    # its window from the point the conflict could have been observed.
    trades = trades.drop_duplicates()
    good = (
        trades["id"].notna()
        & (trades["id"] != "")
        & ~trades["id"].duplicated()
        & trades["side"].isin(["buy", "sell"])
        & (trades["usd"] > 0)
        & (trades["usd"] < np.inf)
    ).fillna(False)

    def bounds(times):
        return np.searchsorted(times, stops - WINDOW), np.searchsorted(times, stops)

    lo, hi = bounds(trades.loc[~good, "t"].to_numpy())
    scores[hi > lo] = nan
    for sign, side in ((1, "buy"), (-1, "sell")):
        aligned = trades[good & (trades["side"] == side)]
        lo, hi = bounds(aligned["t"].to_numpy())
        take = np.isfinite(scores) & (signs == sign) & (hi - lo >= 2)
        total = np.r_[0.0, aligned["usd"].to_numpy(dtype=float).cumsum()]
        scores[take] = total[hi[take]] - total[lo[take]]
    return pd.Series(scores, index=events.index, name="cascade")


def _direct_cascade(events, rows, symbol):
    """Optional local, normalized forced-liquidations stream.

    Require instrument and venue consistency. Receipt heartbeats are explicit
    evidence of capture, with at most a second between them. Gap rows interrupt
    coverage. The clock for the score is local arrival, without modeled delay.
    """
    spans = []
    orders = []
    left = last = venue = previous = None
    stop = events["decision"].max()
    for row in rows:
        r = row["r"]
        if r >= stop:
            break
        if previous is not None and r < previous:
            raise ValueError("Out of order forced trade receipt")
        previous = r
        if row.get("symbol") != symbol or not row.get("venue"):
            raise ValueError("Mismatched instrument or unknown liquidation venue")
        if venue and venue != row["venue"]:
            raise ValueError("Mixed liquidation venues")
        venue = row["venue"]
        if row["kind"] == "gap":
            if left is not None:
                spans.append((left, min(last + 1000, r)))
            left = last = None
        elif row["kind"] == "heartbeat":
            if last is None or r - last > 1000:
                if last is not None:
                    spans.append((left, last + 1000))
                left = r
            last = r
        elif row["kind"] == "liquidation":
            if not 0 <= r - row["t"] <= 1000:
                raise ValueError("Invalid forced trade receipt latency")
            orders.append((r, row["side"], row["usd"], row["id"]))
        else:
            raise ValueError("Unknown liquidation record")
    if last is not None:
        spans.append((left, last + 1000))
    frame = pd.DataFrame(orders, columns=["t", "side", "usd", "id"])
    return archived_cascade(events, frame, spans, 0)


def features(
    root: Path, symbol: str, events: pd.DataFrame, end_hour: str
) -> pd.DataFrame:
    """Return causal divergence, direct cascade and independent proxy scores."""

    def read(name):
        return records(root, symbol, name, end_hour)

    return pd.DataFrame(
        {
            "divergence": _divergence(events, read("coinbase-book"), read("gum-book")),
            "cascade": _direct_cascade(events, read("forced-liquidations"), symbol),
            "oi_proxy": _oi_proxy(events, read("perps-book")),
        },
        index=events.index,
    )
