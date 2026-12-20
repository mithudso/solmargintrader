"""Post-trade labels for delayed Jupiter Classic fills on recorded oracle marks.

These columns use the realized price path. They must never be decision inputs.
All returns are percentage points of the initial stake, all moves in basis points.
"""

from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd

from . import replay
from .archive import records

_COLUMNS = (
    "net_fast",
    "net_slow",
    "net_slip",
    "net_cost",
    "mae_bp",
    "mfe_bp",
    "seconds_to_bust",
    "net_no_flat",
    "net_gross",
    "touch_even",
)


def breakeven_bp() -> float:
    """First-tier zero net move under the Classic fee curve at 1,000×."""
    # After the 0.2 bp deadband, 97% of adjusted profit covers the flat 10%.
    a = 0.97 * 900
    return 0.2 + 10_000 * (0.1 + sqrt(0.01 + 4 * a * 0.1 * replay.CURVE)) / (2 * a)


def _marks(root, symbol, end_hour):
    for row in records(root, symbol, "oracle", end_hour):
        if row["a"] != symbol:
            raise ValueError("Wrong oracle asset")
        yield row["e"], row["r"], row["p"]


def _check_events(events, expected, symbol):
    """Match by trigger time, allowing any subset or ordering of the prior replay."""
    if "symbol" in events and not events.symbol.eq(symbol).fillna(False).all():
        raise ValueError("Wrong event asset")
    if (
        expected.empty
        or "at" not in events
        or not events["at"].isin(expected["at"]).all()
    ):
        raise ValueError("Missing or ineligible oracle event")
    reference = expected.set_index("at").loc[events["at"]]
    for name in (
        "prev_at",
        "received",
        "decision",
        "decision_at",
        "entry_at",
        "close_at",
        "sign",
        "bust",
    ):
        if name not in events or not np.array_equal(events[name], reference[name]):
            raise ValueError(f"Replay mismatch for {name}")
    for name in (
        "start",
        "price",
        "decision_price",
        "entry",
        "exit_mark",
        "mark_bp",
        "net",
    ):
        if name not in events or not np.allclose(
            events[name], reference[name], rtol=1e-12, atol=1e-9
        ):
            raise ValueError(f"Replay mismatch for {name}")


def _delayed_net(times, prices, decision, side, delay_ms):
    # Select the first mark at or beyond each deadline. The hold begins at fill.
    entry = times.searchsorted(decision + delay_ms)
    close = times.searchsorted(times[entry] + 15_000 + delay_ms)
    path = side * (prices[entry : close + 1] / prices[entry] - 1) * 10_000
    return replay.settle(path)[0]


def _labels(times, prices, event):
    side = -event.sign
    entry, close = times.searchsorted([event.entry_at, event.close_at])
    marks = prices[entry : close + 1]
    path = side * (marks / marks[0] - 1) * 10_000
    hits = np.flatnonzero((path <= -7 + 1e-9) | (replay.adjusted(path) >= 30))
    last = int(hits[0]) if hits.size else len(path) - 1
    observed = path[: last + 1]

    # Change both execution prices. Re-evaluate every barrier from the worse
    # entry price, including the slipped exit. Keep interim oracle marks intact.
    slip = side * 0.5 / 10_000
    slipped = marks.copy()
    slipped[-1] *= 1 - slip
    slipped_bp = side * (slipped / (marks[0] * (1 + slip)) - 1) * 10_000
    return (
        _delayed_net(times, prices, event.decision, side, 1_000),
        _delayed_net(times, prices, event.decision, side, 5_000),
        replay.settle(slipped_bp)[0],
        event.net - 1.0,  # external spend applies even to a lost stake
        max(0.0, -observed.min()),
        max(0.0, observed.max()),
        (times[entry + last] - event.entry_at) / 1_000 if event.bust else np.nan,
        event.net if event.bust else event.net + 10.0,
        -100.0 if event.bust else min(3_000.0, observed[-1] * 10),
        bool(observed.max() >= breakeven_bp() - 1e-9),
    )


def augment(
    root: Path, symbol: str, events: pd.DataFrame, end_hour: str
) -> pd.DataFrame:
    """Revalidate events and return execution stresses and path labels in input order.

    Fast and slow vary both delays. Slippage costs 0.5 bp per fill. The gross
    control retains the observed absorption horizon, pays 10% per favorable bp
    symmetrically and caps profit at 30 stakes. Excursions use observed marks
    through the first absorbing barrier or scheduled close, whichever came first.
    """
    if events.empty:
        return pd.DataFrame(index=events.index, columns=_COLUMNS, dtype=float).astype(
            {"touch_even": bool}
        )
    rows = np.fromiter(
        _marks(root, symbol, end_hour), dtype=[("e", "i8"), ("r", "i8"), ("p", "f8")]
    )
    times, prices = rows["e"].copy(), rows["p"].copy()
    expected, _ = replay.build_events(times, rows["r"], prices)
    _check_events(events, expected, symbol)
    return pd.DataFrame(
        (_labels(times, prices, event) for event in events.itertuples(index=False)),
        columns=_COLUMNS,
        index=events.index,
    )
