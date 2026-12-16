"""Shared exploratory sensitivity diagnostics for long-only portfolio paths."""

import numpy as np

from backtester.core.resample import circular_block_indices

DRAWS = 1999
SEED = 20261216


def omit_best(path):
    """Replay in cash during the two best completed episodes by return.

    Proportional fees and fractional positions make the other wealth factors
    scale invariant. This hindsight stress is never a candidate entry rule.
    """
    ends = path.equity[path.giveback.notna()].to_numpy()
    if not len(ends):
        return 0.0
    factors = ends / np.r_[1.0, ends[:-1]]
    best = np.argsort(factors)[-2:]
    factors[best] = np.minimum(1, factors[best])
    return float(100 * (np.prod(factors) - 1))


def bands(differences, block=60):
    """Simultaneous centered max-deviation bands within one history.

    Resample the paired per-bar log growth differences together across all
    timing and fee choices. No extrapolation to unseen markets or periods.
    """
    n = len(differences)
    rng = np.random.default_rng(SEED)
    center = differences.mean(axis=0)
    draws = np.array(
        [
            differences[circular_block_indices(n, block, rng)].mean(axis=0)
            for _ in range(DRAWS)
        ]
    )
    radius = np.quantile(np.max(np.abs(draws - center), axis=1), 0.95)
    return np.stack([center - radius, center + radius], axis=1)
