"""Measure one candidate on one segment, with its controls and its statistics.

Every number the protocol gates on is computed here, from the backtester's own engine
(fills at the next bar's open, costs in the P&L path) so the lab cannot disagree with
the rest of the repository about what a trade earned.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from backtester.core.cpcv import cpcv_evaluate
from backtester.core.engine import EngineConfig, run_backtest
from backtester.core.strategies import build
from backtester.core.types import CostConfig, periods_per_year


def config(interval: str, fee_bps: float, slippage_bps: float) -> EngineConfig:
    """Spot, long-only, next-open fills. Perps wait for the W1 cost model (docs/STRATEGY-LAB.md)."""
    return EngineConfig(interval=interval, fill_delay=1,
                        costs=CostConfig(fee_bps=fee_bps, slippage_bps=slippage_bps))


@dataclass
class Segment:
    """Per-bar net returns and held exposure for bars [start, end) of the full series."""

    start: int
    end: int
    returns: np.ndarray
    exposure: np.ndarray
    usable: bool = True
    reason: str = ""
    episodes: list[float] = field(default_factory=list)   # closed round trips, net
    lengths: list[int] = field(default_factory=list)      # bars held, all episodes

    @property
    def total_return(self) -> float:
        return float(np.prod(1.0 + self.returns) - 1.0) if self.returns.size else 0.0

    @property
    def exits(self) -> int:
        return len(self.episodes)


def episodes_of(returns: np.ndarray, exposure: np.ndarray) -> tuple[list[float], list[int]]:
    """Round trips from the held-exposure curve: each maximal run of nonzero exposure.

    The exit bar (exposure back to zero) is included because the closing fee and
    slippage land on it. A run still open at the segment end is a forced close, not an
    independent exit: its length is kept for the random-entry null, its return is not
    counted as a trade.
    """
    held = np.abs(exposure) > 1e-12
    closed: list[float] = []
    lengths: list[int] = []
    i, n = 0, held.size
    while i < n:
        if not held[i]:
            i += 1
            continue
        j = i
        while j < n and held[j]:
            j += 1
        lengths.append(j - i)
        if j < n:
            closed.append(float(np.prod(1.0 + returns[i:j + 1]) - 1.0))
        i = j + 1
    return closed, lengths


def run_segment(make: Callable[[], Any], arrays: dict[str, np.ndarray], start: int, end: int,
                cfg: EngineConfig) -> Segment:
    """Run bars [start, end), warmed up on the bars before `start` (past data, not look-ahead)."""
    warm = int(make().warmup_bars())
    lead = start - warm
    if lead < 0:
        return Segment(start, end, np.zeros(0), np.zeros(0), False, f"needs {warm} warm-up bars")
    sub = {key: value[lead:end] for key, value in arrays.items()}
    res = run_backtest(make(), sub, cfg)
    equity = res.equity[warm:]
    if equity.size < 3:
        return Segment(start, end, np.zeros(0), np.zeros(0), False, "segment too short")
    # One return per measured bar, aligned with that bar's held exposure: returns[t]
    # is equity[t] over equity[t-1]. `simple_returns` drops the first bar, which
    # shifted every round trip by one bar (entry fee lost, a flat bar added).
    full = np.asarray(res.equity, dtype="float64")
    start_equity = float(full[warm - 1]) if warm > 0 else float(cfg.initial_capital)
    prev = np.concatenate([[start_equity], full[warm:-1]])
    returns = np.where(prev > 0, equity / np.where(prev > 0, prev, 1.0) - 1.0, 0.0)
    exposure = np.asarray(res.exposure[warm:], dtype="float64")
    seg = Segment(start, end, returns, exposure)
    seg.episodes, seg.lengths = episodes_of(returns, exposure)
    return seg


class ScheduledExposure:
    """A strategy that holds on a fixed schedule: the random-entry null's engine adapter."""

    def __init__(self, schedule: np.ndarray, warm: int) -> None:
        self.schedule = schedule
        self.warm = warm
        self.name = "random_entry"
        self.params: dict[str, Any] = {}

    def warmup_bars(self) -> int:
        return self.warm

    def on_bar(self, history) -> float:
        return float(self.schedule[history.i])


def random_entry_null(arrays: dict[str, np.ndarray], seg: Segment, warm: int, cfg: EngineConfig,
                      draws: int, seed: int) -> np.ndarray:
    """Total returns of random long entries with the candidate's trade count and holding times.

    Same bars, same costs, same number of entries and the same holding lengths,
    placed at random without overlap. A rule that cannot beat this has timing no
    better than chance; one that trades rarely in a falling market looks good against
    zero but not against this (ST-20).
    """
    lengths = list(seg.lengths)
    n = seg.end - seg.start
    if not lengths or sum(lengths) + len(lengths) + 1 > n:
        return np.zeros(0)
    rng = np.random.default_rng(seed)
    out = np.empty(draws)
    free = n - sum(lengths) - len(lengths) - 1
    for d in range(draws):
        order = rng.permutation(lengths)
        gaps = rng.multinomial(free, np.full(len(order) + 1, 1.0 / (len(order) + 1)))
        schedule = np.zeros(warm + n)
        # Start one bar in: a target set on the last warm-up bar may never be read.
        pos = warm + 1 + int(gaps[0])
        for k, length in enumerate(order):
            # A target set at bar i is held from bar i+1 (fill at the next open).
            schedule[max(pos - 1, 0):pos - 1 + length] = 1.0
            pos += int(length) + 1 + int(gaps[k + 1])
        null = run_segment(lambda s=schedule: ScheduledExposure(s, warm), arrays, seg.start, seg.end, cfg)
        out[d] = null.total_return if null.usable else np.nan
    return out[np.isfinite(out)]


def buy_and_hold(arrays: dict[str, np.ndarray], start: int, end: int, cfg: EngineConfig) -> Segment:
    return run_segment(lambda: build("buy_and_hold"), arrays, start, end, cfg)


# -- statistics -------------------------------------------------------------------

def bootstrap_mean_lower(values: list[float] | np.ndarray, draws: int = 2000, seed: int = 0,
                         level: float = 0.95) -> float:
    """One-sided lower bound on the mean per-trade return (percentile bootstrap).

    Trades are resampled independently. Round trips of one long-only rule do not
    overlap, so this is the textbook case; serial dependence between consecutive
    trades is not modelled and would widen the interval.
    """
    arr = np.asarray(values, dtype="float64")
    if arr.size < 2:
        return float("nan")
    rng = np.random.default_rng(seed)
    means = arr[rng.integers(0, arr.size, size=(draws, arr.size))].mean(axis=1)
    return float(np.quantile(means, 1.0 - level))


def paired_difference(a: np.ndarray, b: np.ndarray, block: int, draws: int = 2000,
                      seed: int = 0) -> dict[str, float]:
    """Mean per-bar difference a-b with a circular block bootstrap interval and an MDE.

    MDE is the gap detectable at 80% power and 5% two-sided: (1.96 + 0.84) times the
    bootstrap standard error. When the observed gap is smaller than the MDE the test
    cannot tell it from zero, and the verdict is `undecidable`, not `no change` (OP-10).
    """
    diff = np.asarray(a, dtype="float64") - np.asarray(b, dtype="float64")
    n = diff.size
    if n < 4:
        return {"mean": float("nan"), "lo": float("nan"), "hi": float("nan"), "se": float("nan"), "mde": float("nan")}
    block = max(1, min(block, n // 2))
    rng = np.random.default_rng(seed)
    n_blocks = math.ceil(n / block)
    starts = rng.integers(0, n, size=(draws, n_blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(draws, -1)[:, :n] % n
    means = diff[idx].mean(axis=1)
    se = float(np.std(means, ddof=1))
    return {"mean": float(diff.mean()), "lo": float(np.quantile(means, 0.025)),
            "hi": float(np.quantile(means, 0.975)), "se": se, "mde": 2.8 * se}


def lower_tail_score(block_sharpes: np.ndarray, share: float = 0.3) -> float:
    """Mean of the worst `share` of block Sharpes (OP-11). The 30% is author-set."""
    arr = np.sort(np.asarray(block_sharpes, dtype="float64")[np.isfinite(block_sharpes)])
    if arr.size == 0:
        return float("nan")
    return float(arr[:max(1, math.ceil(share * arr.size))].mean())


def james_stein(sharpes: np.ndarray, selected: float, n_obs: int) -> float:
    """Shrink the selected per-period Sharpe toward the mean of all k candidates (OP-05).

    estimate = mean + s * (selected - mean), s = max(0, 1 - ((k-2)/n) / sum((SR_i - mean)^2)).
    Source: arXiv 2606.01650 (single source, independent normal returns; low
    confidence in its pack). Reported beside the raw figure, never instead of it.
    """
    arr = np.asarray(sharpes, dtype="float64")
    arr = arr[np.isfinite(arr)]
    k = arr.size
    if k < 3 or n_obs <= 0:
        return float("nan")
    mean = float(arr.mean())
    spread = float(((arr - mean) ** 2).sum())
    if spread <= 0:
        return mean
    shrink = max(0.0, 1.0 - ((k - 2) / n_obs) / spread)
    return mean + shrink * (selected - mean)


def per_period_sharpe(returns: np.ndarray) -> float:
    if returns.size < 2:
        return float("nan")
    sd = float(np.std(returns, ddof=1))
    return 0.0 if sd <= 1e-15 else float(np.mean(returns) / sd)


def discovery(spec_make: Callable[[], Any], label: str, arrays: dict[str, np.ndarray], end: int,
              cfg: EngineConfig, n_groups: int, k_test: int, min_trades: int) -> dict[str, Any]:
    """CPCV on the discovery span only; returns what selection and PBO may read."""
    disc = {key: value[:end] for key, value in arrays.items()}
    res = cpcv_evaluate(label, spec_make, disc, cfg, n_groups=n_groups, k_test=k_test,
                        min_total_trades=min_trades)
    ppy = periods_per_year(cfg.interval)
    usable = [b for b in res.blocks if b.usable]
    return {
        "insufficient": bool(res.insufficient),
        "reason": res.reason,
        "trades": int(res.total_trades),
        "usable_blocks": int(res.usable_blocks),
        "median_sharpe": float(res.median_sharpe) if res.n_paths else float("nan"),
        "q1_sharpe": float(res.q1_sharpe) if res.n_paths else float("nan"),
        "frac_positive": float(res.frac_positive) if res.n_paths else float("nan"),
        "lower_tail": lower_tail_score(res.block_sharpes),
        "per_period_median": (float(res.median_sharpe) / math.sqrt(ppy)) if res.n_paths else float("nan"),
        # Keyed by block index: the first block can never warm up, so PBO compares
        # candidates on the blocks they all have rather than demanding all eight.
        "_blocks": {b.index: b.returns for b in usable},
    }
