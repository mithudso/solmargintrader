"""Exploratory Coinbase ZEC-USD rule 2 timing tests on inspected hourly bars."""

from __future__ import annotations

from itertools import product

import numpy as np
import pandas as pd

from .__main__ import histories
from .paired_study import DRAWS, SEED, bands, omit_best
from .replay import Costs, replay
from .signals import STRATEGIES, exposure
from .validation import metrics


def timing(frame, signal, entry, exit_delay, *, retest=False):
    """Close-time target for next open. Delays count additional completed bars.

    Require an uninterrupted positive signal while waiting for entry. Wait
    for consecutive flat signals to exit, cancelling the exit on recovery.
    Missing signals always reset to cash. Retests require a later low at or
    below the original 12-bar ceiling and a close back above it while active.
    The entry clock then starts at the confirmation close.
    """
    if not frame.index.equals(signal.index) or any(
        type(d) is not int or d not in range(4) for d in (entry, exit_delay)
    ):
        raise ValueError("aligned signal and 0..3 extra bars required")
    ceiling = frame.high.shift().rolling(12).max()
    invested = False
    start = ready = None
    flats = 0
    targets = []
    for i, value in enumerate(signal):
        if pd.isna(value):
            invested = False
            start = ready = None
            flats = 0
        elif value <= 0:
            start = ready = None
            flats += 1
            if flats > exit_delay:
                invested = False
        else:
            flats = 0
            if start is None:
                start = i
            if ready is None and (
                not retest
                or (
                    i > start
                    and frame.low.iat[i] <= ceiling.iat[start] < frame.close.iat[i]
                )
            ):
                ready = i
            if ready is not None and i - ready >= entry:
                invested = True
        targets.append(float(invested))
    return pd.Series(targets, index=signal.index)


def _results(frame, target, paths, delay=1):
    rows = []
    for multiplier in (1, 2, 3):
        costs = Costs(25 * multiplier, 2 * multiplier)
        path = replay(frame, target, delay=delay, costs=costs)
        stats = metrics(path)
        rows.append(
            {
                "one_way_bp": multiplier * 27,
                "episodes": stats["episodes"],
                "omit_two_recompounded_pct": round(omit_best(path), 6),
                **{
                    name: round(float(stats[name]), 6)
                    for name in (
                        "net_pct",
                        "max_drawdown_pct",
                        "without_two_best_pp",
                        "mean_weight",
                    )
                },
            }
        )
        paths.append((rows[-1], path.equity.to_numpy()))
    return rows


def run():
    """Return all cells, including inactive comparisons and delayed controls."""
    segments = []
    for source, asset, frame in histories():
        if (source, asset) != ("coinbase", "ZEC") or (
            frame.index[1] - frame.index[0] != pd.Timedelta(hours=1)
        ):
            continue
        signal = exposure(frame)[STRATEGIES[1]]
        rows, paths = [], []
        for entry, exit_delay in product(range(4), repeat=2):
            target = timing(frame, signal, entry, exit_delay)
            rows.append(
                {
                    "entry_extra": entry,
                    "exit_extra": exit_delay,
                    "costs": _results(frame, target, paths),
                }
            )
        segments.append(
            {
                "first_open": frame.index[0].isoformat(),
                "last_open": frame.index[-1].isoformat(),
                "bars": len(frame),
                "active_spells": int(signal.gt(0).astype(int).diff().eq(1).sum()),
                "timing": rows,
                "retest_next_open": _results(
                    frame, timing(frame, signal, 0, 0, retest=True), paths
                ),
                "uncancelled_shift_two_extra": _results(frame, signal, paths, delay=3),
            }
        )
        # The first three paths are the unmodified rule at matching costs.
        baseline = {r["one_way_bp"]: equity for r, equity in paths[:3]}
        diffs = np.column_stack(
            [
                np.diff(np.log(eq / baseline[r["one_way_bp"]]), prepend=0) * 10000
                for r, eq in paths[3:]
            ]
        )
        for (row, _), mean, interval in zip(
            paths[3:], diffs.mean(axis=0), bands(diffs, 168), strict=True
        ):
            row["paired_log_bp_per_hour"] = round(float(mean), 6)
            row["local_95_log_bp_per_hour"] = interval.round(6).tolist()
    if not segments:
        raise ValueError("no ZEC hourly segments")
    return {
        "seed": SEED,
        "draws": DRAWS,
        "block_hours": 168,
        "market": "Coinbase ZEC-USD spot 1h",
        "status": "exploratory",
        "segments": segments,
    }
