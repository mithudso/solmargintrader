"""Block resampling shared by the statistical gates.

Returns, hit flags and forecast losses are serially dependent, so an i.i.d. bootstrap
understates uncertainty and makes a lucky run look significant. Every interval and
p-value in `sharpe_tests`, `calibration` and `random_entry` resamples in blocks.

Two schemes, both indexing into the original series so callers choose what to gather:

* circular block bootstrap (Politis-Romano 1992): fixed block length, wraps around;
* stationary bootstrap (Politis-Romano 1994): geometric block lengths with a given mean.

No network, no clock: every function takes a `numpy.random.Generator`, so a seed fixes
the result. That matters for a report card that has to be reproducible.
"""

from __future__ import annotations

import math

import numpy as np


def default_block_length(n: int) -> int:
    """The common n^(1/3) rule of thumb, at least 1.

    A heuristic, not an optimum. Callers with a known dependence horizon (a 30 s label
    on 1 s bars overlaps 30 bars) should pass that instead.
    """
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    return max(1, int(round(n ** (1.0 / 3.0))))


def circular_block_indices(n: int, block: int, rng: np.random.Generator) -> np.ndarray:
    """Indices of one circular block-bootstrap resample of a length-`n` series."""
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    if block < 1:
        raise ValueError(f"block must be >= 1, got {block}")
    block = min(block, n)
    n_blocks = math.ceil(n / block)
    starts = rng.integers(0, n, size=n_blocks)
    idx = (starts[:, None] + np.arange(block)[None, :]) % n
    return idx.reshape(-1)[:n]


def stationary_bootstrap_indices(n: int, mean_block: float, rng: np.random.Generator) -> np.ndarray:
    """Indices of one stationary-bootstrap resample (geometric block lengths).

    Vectorised: segment starts are drawn first, then each position is its segment's
    start plus its offset into the segment, modulo `n`.
    """
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    if not mean_block >= 1:
        raise ValueError(f"mean_block must be >= 1, got {mean_block!r}")
    new_segment = rng.random(n) < (1.0 / mean_block)
    new_segment[0] = True
    positions = np.arange(n)
    segment_start_pos = np.maximum.accumulate(np.where(new_segment, positions, 0))
    start_values = rng.integers(0, n, size=n)
    return (start_values[segment_start_pos] + (positions - segment_start_pos)) % n
