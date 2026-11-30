"""Forecast calibration and skill against the base rate.

The research plan names Brier and reliability checks as gates for the oracle's up, down and
flat calls, and no result has been reported. This module supplies the scoring; the oracle
adapter lives in `research/scripts/oracle_calibration.py`, because the backtester does not
import the oracle.

Two kinds of forecast, two entry points:

* **Probabilistic** forecasts (a vector of class probabilities per case): `brier_score`,
  `ranked_probability_score` (classes ordered down < flat < up), `log_score`,
  `reliability_table` and `skill_score`, which compares a forecast with climatology (the
  base rate) and puts a block-bootstrap interval on the skill.
* **Categorical** calls with no probability (the oracle's strategies vote -1, 0 or +1):
  `directional_skill` compares the hit rate with always calling the majority direction.
  A categorical call has no probability to calibrate, so a Brier score of it would measure
  nothing but its hit rate; this does the honest version.

Skill is `1 - score / score_of_baseline` for a loss-type score (lower is better), so 0 means
no better than the base rate and negative means worse. **A source is useful only if the
lower end of the skill interval is above zero.** Proper scoring rules reward honest
probabilities and cannot be improved by hedging, which is why they, not accuracy, are the
gate for a forecast that claims a probability.

The default baseline is the sample's own class frequencies. That is slightly generous to the
baseline (it saw the outcomes), which makes a positive skill harder to earn and so errs the
safe way. Pass `base_rates` from a training period to remove the advantage entirely.

Overlapping forecast horizons make outcomes serially dependent; resampling is in blocks, and
`block` should be at least the number of consecutive cases a single outcome spans.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .resample import circular_block_indices, default_block_length


class CalibrationError(ValueError):
    """Forecasts or outcomes cannot be scored."""


def _validate(probs: Sequence[Sequence[float]] | np.ndarray,
              outcomes: Sequence[int] | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    p = np.asarray(probs, dtype="float64")
    y = np.asarray(outcomes)
    if p.ndim != 2 or p.shape[1] < 2:
        raise CalibrationError("probs must be a 2-D array with at least two classes")
    if y.ndim != 1 or y.shape[0] != p.shape[0]:
        raise CalibrationError("outcomes must be 1-D with one entry per forecast row")
    if p.shape[0] < 2:
        raise CalibrationError("need at least 2 forecasts")
    if not np.all(np.isfinite(p)) or np.any(p < 0):
        raise CalibrationError("probabilities must be finite and non-negative")
    if not np.allclose(p.sum(axis=1), 1.0, atol=1e-6):
        raise CalibrationError("each forecast row must sum to 1")
    if not np.issubdtype(y.dtype, np.integer):
        raise CalibrationError("outcomes must be integer class indices")
    if y.min() < 0 or y.max() >= p.shape[1]:
        raise CalibrationError(f"outcome classes must lie in 0..{p.shape[1] - 1}")
    return p, y.astype("int64")


def _brier_rows(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    onehot = np.zeros_like(p)
    onehot[np.arange(len(y)), y] = 1.0
    return np.sum((p - onehot) ** 2, axis=1)


def _rps_rows(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    onehot = np.zeros_like(p)
    onehot[np.arange(len(y)), y] = 1.0
    cum = np.cumsum(p, axis=1)[:, :-1] - np.cumsum(onehot, axis=1)[:, :-1]
    return np.sum(cum**2, axis=1) / (p.shape[1] - 1)


def _log_rows(p: np.ndarray, y: np.ndarray, eps: float = 1e-12) -> np.ndarray:
    return -np.log(np.clip(p[np.arange(len(y)), y], eps, 1.0))


_ROWS = {"brier": _brier_rows, "rps": _rps_rows, "log": _log_rows}


def brier_score(probs: Sequence[Sequence[float]] | np.ndarray,
                outcomes: Sequence[int] | np.ndarray) -> float:
    """Mean multiclass Brier score (sum of squared errors over classes). Lower is better."""
    p, y = _validate(probs, outcomes)
    return float(_brier_rows(p, y).mean())


def ranked_probability_score(probs: Sequence[Sequence[float]] | np.ndarray,
                             outcomes: Sequence[int] | np.ndarray) -> float:
    """Mean ranked probability score for ordered classes, scaled to [0, 1]. Lower is better.

    Classes must be ordered (for the oracle: 0 = down, 1 = flat, 2 = up). It punishes
    putting mass on "up" when the outcome was "down" more than on "flat".
    """
    p, y = _validate(probs, outcomes)
    return float(_rps_rows(p, y).mean())


def log_score(probs: Sequence[Sequence[float]] | np.ndarray,
              outcomes: Sequence[int] | np.ndarray) -> float:
    """Mean negative log-likelihood of the realised class. Lower is better; heavy on overconfidence."""
    p, y = _validate(probs, outcomes)
    return float(_log_rows(p, y).mean())


def climatology(outcomes: Sequence[int] | np.ndarray, n_classes: int,
                base_rates: Sequence[float] | None = None) -> np.ndarray:
    """The no-skill forecast: class frequencies in `outcomes`, or the supplied `base_rates`."""
    if base_rates is not None:
        b = np.asarray(base_rates, dtype="float64")
        if b.shape != (n_classes,) or np.any(b < 0) or not math.isclose(b.sum(), 1.0, abs_tol=1e-6):
            raise CalibrationError("base_rates must be n_classes non-negative values summing to 1")
        return b
    counts = np.bincount(np.asarray(outcomes, dtype="int64"), minlength=n_classes).astype("float64")
    return counts / counts.sum()


@dataclass(frozen=True)
class SkillResult:
    score_name: str
    n: int
    score_forecast: float
    score_baseline: float
    skill: float
    ci: tuple[float, float]
    p_value: float              # one-sided: share of block resamples with skill <= 0
    baseline: tuple[float, ...]

    @property
    def useful(self) -> bool:
        """True only when the whole skill interval is above zero."""
        return self.ci[0] > 0.0


def skill_score(
    probs: Sequence[Sequence[float]] | np.ndarray,
    outcomes: Sequence[int] | np.ndarray,
    *,
    score: str = "brier",
    base_rates: Sequence[float] | None = None,
    n_boot: int = 2000,
    block: int | None = None,
    level: float = 0.95,
    seed: int = 0,
) -> SkillResult:
    """Skill of a probabilistic forecast over climatology, with a block-bootstrap interval."""
    if score not in _ROWS:
        raise CalibrationError(f"score must be one of {sorted(_ROWS)}")
    if n_boot < 200 or not 0 < level < 1:
        raise CalibrationError("n_boot must be >= 200 and level in (0, 1)")
    p, y = _validate(probs, outcomes)
    base = climatology(y, p.shape[1], base_rates)
    loss_f = _ROWS[score](p, y)
    loss_b = _ROWS[score](np.tile(base, (len(y), 1)), y)
    mean_b = float(loss_b.mean())
    if not mean_b > 0:
        raise CalibrationError("the baseline forecast is perfect on this sample; skill is undefined")
    skill = 1.0 - float(loss_f.mean()) / mean_b
    n = len(y)
    block = default_block_length(n) if block is None else max(1, int(block))
    rng = np.random.default_rng(seed)
    draws = np.empty(n_boot)
    for i in range(n_boot):
        idx = circular_block_indices(n, block, rng)
        denom = loss_b[idx].mean()
        draws[i] = 1.0 - loss_f[idx].mean() / denom if denom > 0 else np.nan
    draws = draws[np.isfinite(draws)]
    alpha = (1.0 - level) / 2.0
    lo, hi = np.quantile(draws, [alpha, 1.0 - alpha])
    p_value = (1 + int(np.sum(draws <= 0.0))) / (draws.size + 1)
    return SkillResult(
        score_name=score, n=n, score_forecast=float(loss_f.mean()), score_baseline=mean_b,
        skill=skill, ci=(float(lo), float(hi)), p_value=float(p_value),
        baseline=tuple(float(b) for b in base),
    )


def reliability_table(
    forecast: Sequence[float] | np.ndarray,
    happened: Sequence[int] | np.ndarray,
    *,
    n_bins: int = 10,
    strategy: str = "quantile",
) -> dict[str, object]:
    """Reliability (calibration) table for one binary event, plus expected calibration error.

    `forecast` is the probability given to the event, `happened` is 0 or 1. Bins are equal
    count (`quantile`, so every bin has a usable sample) or equal width (`uniform`). Each
    row gives the mean forecast and the observed frequency; a calibrated forecast has them
    equal. `ece` is the count-weighted mean absolute gap. A bin with few cases is noisy:
    read `n` beside every gap.
    """
    f = np.asarray(forecast, dtype="float64")
    h = np.asarray(happened)
    if f.ndim != 1 or f.shape != h.shape or f.size < n_bins:
        raise CalibrationError("forecast and happened must be 1-D, equal length, >= n_bins long")
    if np.any((f < 0) | (f > 1)) or not np.all(np.isfinite(f)):
        raise CalibrationError("forecast probabilities must lie in [0, 1]")
    if not set(np.unique(h)).issubset({0, 1}):
        raise CalibrationError("happened must be 0 or 1")
    if strategy == "quantile":
        edges = np.quantile(f, np.linspace(0, 1, n_bins + 1))
    elif strategy == "uniform":
        edges = np.linspace(0.0, 1.0, n_bins + 1)
    else:
        raise CalibrationError("strategy must be 'quantile' or 'uniform'")
    edges = np.unique(edges)
    if len(edges) == 1:         # a constant forecast: one bin holding every case
        edges = np.array([edges[0], edges[0]])
    which = np.clip(np.searchsorted(edges, f, side="right") - 1, 0, len(edges) - 2)
    rows = []
    ece = 0.0
    for b in range(len(edges) - 1):
        mask = which == b
        n = int(mask.sum())
        if n == 0:
            continue
        mean_f, freq = float(f[mask].mean()), float(h[mask].mean())
        ece += n * abs(mean_f - freq)
        rows.append({"bin": b, "lo": float(edges[b]), "hi": float(edges[b + 1]), "n": n,
                     "mean_forecast": mean_f, "observed_frequency": freq})
    return {"rows": rows, "ece": ece / f.size, "n": int(f.size)}


@dataclass(frozen=True)
class DirectionalSkill:
    n_calls: int
    hit_rate: float
    baseline_hit_rate: float        # always calling the majority direction of the same cases
    edge: float                     # hit_rate - baseline_hit_rate
    ci: tuple[float, float]
    p_value: float                  # one-sided: share of block resamples with edge <= 0

    @property
    def useful(self) -> bool:
        return self.ci[0] > 0.0


def directional_skill(
    directions: Sequence[int] | np.ndarray,
    outcomes: Sequence[int] | np.ndarray,
    *,
    n_boot: int = 2000,
    block: int | None = None,
    level: float = 0.95,
    seed: int = 0,
) -> DirectionalSkill:
    """Do -1/+1 calls beat always calling the majority direction? (0 calls are skipped.)

    A call is a hit when the realised outcome equals it; an outcome of 0 (flat) is a miss for
    a directional call. The baseline is the hit rate of calling whichever of up or down was
    more frequent in the same cases, recomputed inside every resample so that picking the
    better constant is charged to the baseline, not to the forecaster.
    """
    d = np.asarray(directions)
    o = np.asarray(outcomes)
    if d.ndim != 1 or d.shape != o.shape:
        raise CalibrationError("directions and outcomes must be 1-D and the same length")
    if not (set(np.unique(d)) <= {-1, 0, 1} and set(np.unique(o)) <= {-1, 0, 1}):
        raise CalibrationError("directions and outcomes must be -1, 0 or +1")
    if n_boot < 200 or not 0 < level < 1:
        raise CalibrationError("n_boot must be >= 200 and level in (0, 1)")
    keep = d != 0
    d, o = d[keep], o[keep]
    n = int(d.size)
    if n < 20:
        raise CalibrationError(f"need >= 20 directional calls, got {n}")
    hit = (d == o).astype("float64")
    up = (o == 1).astype("float64")
    down = (o == -1).astype("float64")

    def edge(idx: np.ndarray | slice) -> float:
        return float(hit[idx].mean() - max(up[idx].mean(), down[idx].mean()))

    point = edge(slice(None))
    block = default_block_length(n) if block is None else max(1, int(block))
    rng = np.random.default_rng(seed)
    draws = np.array([edge(circular_block_indices(n, block, rng)) for _ in range(n_boot)])
    alpha = (1.0 - level) / 2.0
    lo, hi = np.quantile(draws, [alpha, 1.0 - alpha])
    p_value = (1 + int(np.sum(draws <= 0.0))) / (n_boot + 1)
    return DirectionalSkill(
        n_calls=n, hit_rate=float(hit.mean()),
        baseline_hit_rate=float(max(up.mean(), down.mean())), edge=point,
        ci=(float(lo), float(hi)), p_value=float(p_value),
    )
