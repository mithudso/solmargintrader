"""Data firewall and lookahead checks for anything an LLM or a new signal touches.

CLAUDE.md already requires "a test that would catch a one-bar leak" for every change to
signal generation or fill timing. This module is that test, plus the controls the
LLM-backtest literature shows matter:

* `slice_as_of` / `PointInTimeView`: a hard firewall. Asking for data dated after
  `as_of` raises, so a prompt-building step cannot hand a model tomorrow's bar.
* `join_events_to_bars`: join news, filings or LLM labels to bars by **publication
  time**, and trade only the first bar that opens strictly after it. Joining by calendar
  date turned a -6.7 bp rule into +32.0 bp per trade in one published benchmark.
* `replay_check`: re-run a strategy with everything after a cut perturbed; any decision
  before the cut that changes used the future. Cuts should sit on decision bars. A check
  that cuts only at fixed fractions missed every one-day leak in the published study.
* `ForwardOnlyStore`: an append-only feature store that refuses backfill, so an LLM-made
  label cannot be regenerated later with hindsight and slipped in as if it were then.
* `model_cutoff_status`: an LLM result on a window the model may have seen is skill and
  memory in one number; the report card needs to say which side of the cutoff it is on.

None of these proves a strategy is free of lookahead; `replay_check` detects leaks in the
code path it exercises and certifies nothing by passing. Memorised outcomes inside a
model's weights are invisible to it: for those, only a window after the model's cutoff, or
a forward test, is a valid control.
"""

from __future__ import annotations

import fcntl
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np


class LookaheadError(ValueError):
    """Data from after the decision time was requested or used."""


def slice_as_of(
    timestamps: Sequence[float] | np.ndarray,
    values: Sequence[Any] | np.ndarray,
    as_of: float,
) -> tuple[np.ndarray, np.ndarray]:
    """The rows of `values` with `timestamp <= as_of`. Timestamps must be non-decreasing."""
    ts = np.asarray(timestamps, dtype="float64")
    vals = np.asarray(values)
    if ts.ndim != 1 or len(ts) != len(vals):
        raise ValueError("timestamps must be 1-D and match values in length")
    if len(ts) > 1 and np.any(np.diff(ts) < 0):
        raise ValueError("timestamps must be non-decreasing")
    n = int(np.searchsorted(ts, as_of, side="right"))
    return ts[:n], vals[:n]


class PointInTimeView:
    """A read-only view of a series as it was known at `as_of`.

    `visible()` returns only rows at or before `as_of`; `at(t)` raises `LookaheadError`
    for a `t` after it. Hand the view, never the raw arrays, to anything that builds a
    prompt or a feature.
    """

    def __init__(self, timestamps: Sequence[float] | np.ndarray,
                 values: Sequence[Any] | np.ndarray, as_of: float) -> None:
        self._ts, self._values = slice_as_of(timestamps, values, as_of)
        self.as_of = float(as_of)

    def visible(self) -> tuple[np.ndarray, np.ndarray]:
        return self._ts.copy(), self._values.copy()

    def at(self, timestamp: float) -> Any:
        if timestamp > self.as_of:
            raise LookaheadError(f"timestamp {timestamp} is after as_of {self.as_of}")
        i = int(np.searchsorted(self._ts, timestamp, side="right")) - 1
        if i < 0:
            raise LookaheadError(f"no data at or before {timestamp}")
        return self._values[i]


def join_events_to_bars(
    event_times: Sequence[float] | np.ndarray,
    bar_open_times: Sequence[float] | np.ndarray,
) -> np.ndarray:
    """Index of the first bar that **opens strictly after** each event was published.

    That is the earliest bar a trader could have filled at the open on the news. An
    event published after the last bar's open gets `len(bar_open_times)`, meaning "no
    tradable bar", never a wrapped index. Bar open times must be increasing.
    """
    opens = np.asarray(bar_open_times, dtype="float64")
    events = np.asarray(event_times, dtype="float64")
    if len(opens) > 1 and np.any(np.diff(opens) <= 0):
        raise ValueError("bar_open_times must be strictly increasing")
    return np.searchsorted(opens, events, side="right")


def assert_available_before(available_at: float, decision_time: float, *, what: str = "input") -> None:
    """Raise `LookaheadError` unless `available_at <= decision_time`."""
    if available_at > decision_time:
        raise LookaheadError(
            f"{what} became available at {available_at}, after the decision at {decision_time}"
        )


@dataclass(frozen=True)
class LeakReport:
    passed: bool
    cuts_checked: int
    failures: tuple[int, ...] = ()       # cut positions where an earlier decision changed
    first_changed_index: dict[int, int] = field(default_factory=dict)

    def raise_if_failed(self) -> None:
        if not self.passed:
            cut = self.failures[0]
            raise LookaheadError(
                f"decision {self.first_changed_index[cut]} changed when only data from bar "
                f"{cut} onward was altered: the strategy used the future"
            )


def _perturbations(values: np.ndarray, cut: int, rng: np.random.Generator) -> list[np.ndarray]:
    """Two altered futures for rows `cut` onward, both anchored on the last visible row.

    * a reflection (every later move reversed), which flips any rule whose decision
      depends on the direction of a later move;
    * a rescaling of each later deviation by an independent log-normal factor, which
      changes magnitudes, ranges and volatilities that a reflection leaves unchanged.

    Rows before `cut` are untouched. `values` should be a close series (or columns that
    stay consistent under reflection about the anchor); OHLC callers should pass closes.
    """
    anchor = values[cut - 1]
    tail = values[cut:] - anchor
    reflected = np.array(values, dtype="float64", copy=True)
    reflected[cut:] = anchor - tail
    scaled = np.array(values, dtype="float64", copy=True)
    scaled[cut:] = anchor + tail * np.exp(rng.normal(0.0, 0.6, size=tail.shape))
    return [reflected, scaled]


def replay_check(
    strategy: Callable[[np.ndarray, np.ndarray], np.ndarray],
    timestamps: Sequence[float] | np.ndarray,
    values: Sequence[Any] | np.ndarray,
    *,
    cuts: Sequence[int] | None = None,
    n_cuts: int = 12,
    warmup: int = 0,
    seed: int = 0,
) -> LeakReport:
    """Detect a strategy whose decision at bar `i` depends on data after bar `i`.

    `strategy(timestamps, values)` returns one decision per row (position, signal or
    score). For each cut `c`, the rows from `c` onward are replaced by two altered futures
    (reflected, and randomly rescaled) and the strategy is run again on each; decisions
    `[0, c)` must be identical to the original run (NaN equals NaN). A decision at `c` itself may use row `c`, so it is not compared.

    `cuts` default to `n_cuts` random decision bars at or after `warmup`. Pass every bar
    for a small series. A leak that only matters on rare bars needs those bars as cuts.
    """
    ts = np.asarray(timestamps, dtype="float64")
    vals = np.asarray(values, dtype="float64")
    n = len(ts)
    if len(vals) != n or n < 4:
        raise ValueError("need matching timestamps and values with at least 4 rows")
    base = np.asarray(strategy(ts, vals), dtype="float64")
    if base.shape[0] != n:
        raise ValueError("strategy must return one decision per row")
    rng = np.random.default_rng(seed)
    if cuts is None:
        lo = max(1, warmup + 1)
        if lo >= n:
            raise ValueError("warmup leaves no bar to cut at")
        pool = np.arange(lo, n)
        cuts = sorted(int(c) for c in rng.choice(pool, size=min(n_cuts, len(pool)), replace=False))
    failures: list[int] = []
    first: dict[int, int] = {}
    for c in cuts:
        if not 1 <= c < n:
            raise ValueError(f"cut {c} outside 1..{n - 1}")
        for variant in _perturbations(vals, c, rng):
            altered = np.asarray(strategy(ts, variant), dtype="float64")
            same = (base[:c] == altered[:c]) | (np.isnan(base[:c]) & np.isnan(altered[:c]))
            if not np.all(same):
                failures.append(c)
                first[c] = int(np.argmin(same))
                break
    return LeakReport(passed=not failures, cuts_checked=len(list(cuts)),
                      failures=tuple(failures), first_changed_index=first)


def _utc_now_ts() -> float:
    return datetime.now(timezone.utc).timestamp()


class ForwardOnlyStore:
    """Append-only store of labels (for example LLM scores) that refuses backfill.

    Each record carries `as_of` (the time the label describes) and `recorded_at` (when it
    was written, from the clock). Rules:

    * `as_of` may not be in the future of `recorded_at`;
    * per key, `as_of` must strictly increase: nothing can be inserted into the past;
    * `known_at(key, t)` returns only records written by time `t`, so a replay sees what
      was known then, not labels generated afterwards.
    """

    def __init__(self, path: str | Path, clock: Callable[[], float] = _utc_now_ts) -> None:
        self.path = Path(path)
        self._clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)

    def _read(self) -> list[dict[str, Any]]:
        rows = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows

    def append(self, key: str, as_of: float, value: Any) -> dict[str, Any]:
        if not key:
            raise ValueError("key is required")
        now = self._clock()
        if as_of > now:
            raise LookaheadError(f"as_of {as_of} is in the future of the write time {now}")
        # The read, the "as_of must increase" check and the write must be one step, or two
        # writers can both pass the check and one of them backfills.
        fd = os.open(self.path, os.O_RDWR | os.O_APPEND)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            rows = [r for r in self._read() if r["key"] == key]
            if rows and as_of <= rows[-1]["as_of"]:
                raise LookaheadError(
                    f"{key!r}: as_of {as_of} is not after the latest stored {rows[-1]['as_of']}; "
                    "backfilling a label with hindsight is refused"
                )
            record = {"key": key, "as_of": float(as_of), "recorded_at": now, "value": value}
            os.write(fd, (json.dumps(record, sort_keys=True, allow_nan=False) + "\n").encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        return record

    def known_at(self, key: str, t: float) -> list[dict[str, Any]]:
        """Records for `key` that had been written by time `t`, oldest first."""
        return [r for r in self._read() if r["key"] == key and r["recorded_at"] <= t]


def model_cutoff_status(test_start: float, model_cutoff: float | None) -> str:
    """`after_cutoff`, `overlaps_training` or `unknown`, for the report card.

    A test that starts after the model's training cutoff cannot be memorised. One that
    starts before it mixes skill with recall and is observationally equivalent to either.
    """
    if model_cutoff is None:
        return "unknown"
    return "after_cutoff" if test_start > model_cutoff else "overlaps_training"
