"""Random-entry null: does the rule's timing beat the same trades placed at random?

A strategy that is mostly out of the market looks good in a falling market, and one that
is mostly long looks good in a rising one. The repository's research plan names a
random-entry control for exactly this. The null keeps everything about the rule except
*when* it trades:

* the same number of trades,
* the same holding times,
* the same side of each trade (long or short),

and places them at random, non-overlapping positions in the same series. The p-value is
the share of random placements whose net result is at least as good as the rule's.

What a small p-value says: the rule's entry timing beat random placement of equally long
holdings. What it does not say: that the edge survives costs the null did not charge, that
the rule will keep working, or that one lucky draw among many tried rules is skill: count
the search with the trial ledger and deflate. A large p-value is informative: the
timing added nothing beyond exposure.

Costs: `cost_per_trade` is a fractional round-trip cost charged to every trade, the rule's
and the null's alike (the trade count is equal by construction).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Trade:
    side: int       # +1 long, -1 short
    length: int     # bars held
    start: int      # index of the first bar held


@dataclass(frozen=True)
class RandomEntryResult:
    n_trades: int
    observed: float             # rule's net total log-return-sum (see `statistic`)
    null_mean: float
    null_std: float
    null_quantiles: dict[str, float]
    p_value: float              # P(null >= observed), with the +1 correction
    n_sim: int
    statistic: str

    def to_dict(self) -> dict[str, float | int | str | dict[str, float]]:
        return {
            "n_trades": self.n_trades, "observed": self.observed, "null_mean": self.null_mean,
            "null_std": self.null_std, "null_quantiles": self.null_quantiles,
            "p_value": self.p_value, "n_sim": self.n_sim, "statistic": self.statistic,
        }


def extract_trades(positions: np.ndarray) -> list[Trade]:
    """Runs of constant non-zero position, in order. A flip +1 to -1 is two trades."""
    pos = np.sign(np.asarray(positions, dtype="float64"))
    if np.any(np.isnan(pos)):
        raise ValueError("positions contain NaN")
    trades: list[Trade] = []
    i, n = 0, len(pos)
    while i < n:
        if pos[i] == 0:
            i += 1
            continue
        j = i
        while j < n and pos[j] == pos[i]:
            j += 1
        trades.append(Trade(side=int(pos[i]), length=j - i, start=i))
        i = j
    return trades


def _random_starts(n: int, lengths: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Non-overlapping start indices for trades of the given lengths, uniformly at random.

    Stars and bars: choose k of the `idle + k` slots without replacement and subtract each
    one's rank, which gives a uniformly random non-decreasing count of idle bars before
    every trade. Every non-overlapping arrangement of the runs (in their drawn order) is
    then equally likely; sorting k i.i.d. draws would not be uniform.
    """
    k = len(lengths)
    idle = n - int(lengths.sum())
    slots = np.sort(rng.choice(idle + k, size=k, replace=False))
    idle_before = slots - np.arange(k)        # idle bars before trade i
    return idle_before + np.concatenate(([0], np.cumsum(lengths)[:-1]))


def random_entry_null(
    asset_returns: np.ndarray,
    positions: np.ndarray,
    *,
    cost_per_trade: float = 0.0,
    n_sim: int = 2000,
    seed: int = 0,
) -> RandomEntryResult:
    """Compare a rule's net return with random placement of its own trades.

    `asset_returns[t]` is the asset's simple return over bar `t`, and `positions[t]` the
    position **held over** bar `t` (decided at the close of `t-1`, so already lagged: this
    function does not shift anything). The statistic is the sum over trades of
    `side * sum(asset_returns over the trade) - cost_per_trade`, a first-order measure
    that compares like with like between the rule and its null.
    """
    r = np.asarray(asset_returns, dtype="float64")
    p = np.asarray(positions, dtype="float64")
    if r.ndim != 1 or r.shape != p.shape:
        raise ValueError("asset_returns and positions must be 1-D and the same length")
    if not np.all(np.isfinite(r)):
        raise ValueError("asset_returns contain NaN or infinity")
    if n_sim < 100:
        raise ValueError("n_sim must be >= 100 for a usable p-value")
    if not np.isfinite(cost_per_trade) or cost_per_trade < 0:
        raise ValueError("cost_per_trade must be finite and >= 0")
    trades = extract_trades(p)
    if not trades:
        raise ValueError("the rule made no trades; there is nothing to compare")
    n = len(r)
    lengths_all = np.array([t.length for t in trades], dtype="int64")
    cum = np.concatenate(([0.0], np.cumsum(r)))     # prefix sums: O(1) per trade
    sides = np.array([t.side for t in trades], dtype="float64")
    observed = float(np.sum(
        sides * np.array([cum[t.start + t.length] - cum[t.start] for t in trades])
    )) - cost_per_trade * len(trades)

    rng = np.random.default_rng(seed)
    null = np.empty(n_sim)
    order = np.arange(len(trades))
    for i in range(n_sim):
        rng.shuffle(order)
        lengths = lengths_all[order]
        starts = _random_starts(n, lengths, rng)
        null[i] = float(np.sum(sides[order] * (cum[starts + lengths] - cum[starts])))
    null -= cost_per_trade * len(trades)
    # Prefix-sum rounding makes "equal" results differ in the last bits; a tie is a tie.
    tol = 1e-12 * max(1.0, abs(observed))
    p_value = (1 + int(np.sum(null >= observed - tol))) / (n_sim + 1)
    return RandomEntryResult(
        n_trades=len(trades), observed=float(observed), null_mean=float(null.mean()),
        null_std=float(null.std(ddof=1)),
        null_quantiles={f"q{q:02d}": float(np.quantile(null, q / 100)) for q in (5, 25, 50, 75, 95)},
        p_value=float(p_value), n_sim=n_sim, statistic="sum of side*return over trades, net of cost",
    )
