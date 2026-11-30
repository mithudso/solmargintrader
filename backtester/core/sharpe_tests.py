"""Is the strategy's Sharpe ratio really different from buy-and-hold's?

The repository's central comparison is a strategy against holding the same asset, and so
far it has been read by eye. Two Sharpe ratios estimated on the same bars are strongly
correlated, so comparing their confidence intervals separately is wrong: the interval for
their *difference* is what matters, and it is narrower when the returns move together.

Two tests, both on **per-observation** returns of equal length and aligned in time:

* `memmel_test`: the Jobson-Korkie test with Memmel's (2003) correction, a z-test from a
  closed-form variance. Assumes i.i.d. returns that are roughly normal. Quick, and wrong
  when returns are fat-tailed or autocorrelated (crypto returns are both). Treat it as a
  first look.
* `ledoit_wolf_test`: Ledoit and Wolf's (2008) studentised circular block bootstrap. It
  uses a HAC standard error and resamples in blocks, so it allows fat tails and serial
  dependence. This is the one to report.

`compare_to_hold` runs both and returns one record with the per-period and annualised
Sharpe of each side. It says "no detectable difference" far more often than eyeballing
does: with a few hundred bars a Sharpe gap of 0.5 (annualised) is usually noise.

A significant difference says the two Sharpe ratios differ in this sample. It does not
say the strategy will keep its edge, and when the strategy was picked from many it is
still subject to selection bias: deflate it with the trial ledger first.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from statistics import NormalDist
from typing import Any, Sequence

import numpy as np

from .resample import circular_block_indices, default_block_length

_NORMAL = NormalDist()


class SharpeTestError(ValueError):
    """Inputs cannot support a Sharpe-difference test."""


def _pair(a: Sequence[float] | np.ndarray, b: Sequence[float] | np.ndarray) -> np.ndarray:
    x = np.asarray(a, dtype="float64")
    y = np.asarray(b, dtype="float64")
    if x.ndim != 1 or x.shape != y.shape:
        raise SharpeTestError("both return series must be 1-D and the same length")
    if x.size < 20:
        raise SharpeTestError(f"need >= 20 aligned observations, got {x.size}")
    if not (np.all(np.isfinite(x)) and np.all(np.isfinite(y))):
        raise SharpeTestError("returns contain NaN or infinity")
    if not (x.std() > 0 and y.std() > 0):
        raise SharpeTestError("a return series has zero variance; its Sharpe is undefined")
    return np.column_stack([x, y])


def sharpe(r: np.ndarray) -> float:
    """Per-observation Sharpe with the sample (ddof=1) standard deviation."""
    return float(np.mean(r) / np.std(r, ddof=1))


@dataclass(frozen=True)
class MemmelResult:
    n: int
    sharpe_a: float
    sharpe_b: float
    difference: float
    correlation: float
    z: float
    p_two_sided: float
    p_a_greater: float


def memmel_test(a: Sequence[float] | np.ndarray, b: Sequence[float] | np.ndarray) -> MemmelResult:
    """Jobson-Korkie / Memmel z-test of `SR(a) - SR(b)`.

    Var(SR_a - SR_b) ~ (1/T) [ 2(1 - rho) + (SR_a^2 + SR_b^2 - 2 SR_a SR_b rho^2) / 2 ],
    with the Sharpe ratios per observation and rho the correlation of the two series.
    """
    data = _pair(a, b)
    n = data.shape[0]
    sa, sb = sharpe(data[:, 0]), sharpe(data[:, 1])
    rho = float(np.corrcoef(data[:, 0], data[:, 1])[0, 1])
    var = (2.0 * (1.0 - rho) + 0.5 * (sa**2 + sb**2 - 2.0 * sa * sb * rho**2)) / n
    if not var > 0:
        raise SharpeTestError(
            "the two series are (nearly) identical, so their Sharpe difference has no variance"
        )
    diff = sa - sb
    z = diff / math.sqrt(var)
    return MemmelResult(
        n=n, sharpe_a=sa, sharpe_b=sb, difference=diff, correlation=rho, z=z,
        p_two_sided=2.0 * (1.0 - _NORMAL.cdf(abs(z))), p_a_greater=1.0 - _NORMAL.cdf(z),
    )


def _gradient(mu: np.ndarray, gamma: np.ndarray) -> np.ndarray:
    """Gradient of SR_a - SR_b with respect to (mu_a, mu_b, gamma_a, gamma_b)."""
    var = gamma - mu**2
    if np.any(var <= 0):
        raise SharpeTestError("a (resampled) return series has zero variance")
    d = var ** 1.5
    return np.array([
        gamma[0] / d[0], -gamma[1] / d[1],
        -mu[0] / (2.0 * d[0]), mu[1] / (2.0 * d[1]),
    ])


def _moment_series(data: np.ndarray) -> np.ndarray:
    return np.column_stack([data[:, 0], data[:, 1], data[:, 0] ** 2, data[:, 1] ** 2])


def _hac_se(y: np.ndarray) -> float:
    """Newey-West (Bartlett) standard error of the mean of the series `y`."""
    n = y.size
    lag = max(1, int(4.0 * (n / 100.0) ** (2.0 / 9.0)))
    yc = y - y.mean()
    psi = float(yc @ yc) / n
    for k in range(1, min(lag, n - 1) + 1):
        psi += 2.0 * (1.0 - k / (lag + 1.0)) * float(yc[k:] @ yc[:-k]) / n
    if not psi > 0:
        raise SharpeTestError("HAC variance is not positive; the series are degenerate")
    return math.sqrt(psi / n)


@dataclass(frozen=True)
class LedoitWolfResult:
    n: int
    difference: float           # from the moment form (population variance); the test's own delta
    se: float
    p_value: float              # two-sided, studentised block bootstrap
    ci95: tuple[float, float]   # bootstrap-t interval for the difference
    block: int
    n_boot: int


def ledoit_wolf_test(
    a: Sequence[float] | np.ndarray,
    b: Sequence[float] | np.ndarray,
    *,
    n_boot: int = 2000,
    block: int | None = None,
    seed: int = 0,
) -> LedoitWolfResult:
    """Ledoit-Wolf (2008) studentised circular block bootstrap for `SR(a) - SR(b)`.

    The statistic is `|Delta| / SE` with a Newey-West SE; each bootstrap draw recentres on
    the sample difference and uses its own block-based SE, which is what keeps the test
    valid under serial dependence and heavy tails. `block` defaults to n^(1/3); give the
    label or holding horizon when you know it. The p-value has the +1 correction.
    """
    data = _pair(a, b)
    n = data.shape[0]
    if n_boot < 200:
        raise SharpeTestError("n_boot must be >= 200")
    block = default_block_length(n) if block is None else int(block)
    if block < 1:
        raise SharpeTestError("block must be >= 1")
    block = min(block, n)

    def estimate(sample: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
        v = _moment_series(sample)
        mean = v.mean(axis=0)               # (mu_a, mu_b, gamma_a, gamma_b)
        grad = _gradient(mean[:2], mean[2:])
        sr_a = mean[0] / math.sqrt(mean[2] - mean[0] ** 2)
        sr_b = mean[1] / math.sqrt(mean[3] - mean[1] ** 2)
        return sr_a - sr_b, (v - mean) @ grad, mean

    delta, y, _ = estimate(data)
    se = _hac_se(y)
    rng = np.random.default_rng(seed)
    n_blocks = n // block
    t_star = np.empty(n_boot)
    for i in range(n_boot):
        idx = circular_block_indices(n, block, rng)
        try:
            d_star, y_star, _ = estimate(data[idx])
        except SharpeTestError:
            # A strategy that is flat most of the time can draw an all-flat resample; skip
            # it here and let the 90% guard below decide whether too many were lost.
            t_star[i] = math.nan
            continue
        if n_blocks >= 1:
            sums = y_star[: n_blocks * block].reshape(n_blocks, block).sum(axis=1)
            psi = float(np.mean(sums**2)) / block
        else:
            psi = float(np.mean(y_star**2))
        se_star = math.sqrt(psi / n) if psi > 0 else math.nan
        t_star[i] = (d_star - delta) / se_star if se_star and math.isfinite(se_star) else math.nan
    t_star = t_star[np.isfinite(t_star)]
    if t_star.size < n_boot * 0.9:
        raise SharpeTestError("too many degenerate bootstrap resamples; use a shorter block")
    d_obs = abs(delta) / se
    p = (1 + int(np.sum(np.abs(t_star) >= d_obs))) / (t_star.size + 1)
    lo_q, hi_q = np.quantile(t_star, [0.025, 0.975])
    return LedoitWolfResult(
        n=n, difference=float(delta), se=float(se), p_value=float(p),
        ci95=(float(delta - hi_q * se), float(delta - lo_q * se)),
        block=block, n_boot=int(t_star.size),
    )


@dataclass(frozen=True)
class SharpeComparison:
    """Strategy against a benchmark, with both tests and a plain-words verdict."""

    n: int
    periods_per_year: float | None
    sharpe_strategy: float
    sharpe_benchmark: float
    sharpe_strategy_annual: float | None
    sharpe_benchmark_annual: float | None
    difference: float
    difference_annual: float | None
    total_return_strategy: float
    total_return_benchmark: float
    memmel: MemmelResult
    ledoit_wolf: LedoitWolfResult
    alpha: float
    verdict: str

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["memmel"] = asdict(self.memmel)
        out["ledoit_wolf"] = asdict(self.ledoit_wolf)
        return out


def compare_to_hold(
    strategy_returns: Sequence[float] | np.ndarray,
    benchmark_returns: Sequence[float] | np.ndarray,
    *,
    periods_per_year: float | None = None,
    alpha: float = 0.05,
    n_boot: int = 2000,
    block: int | None = None,
    seed: int = 0,
) -> SharpeComparison:
    """Test a strategy's per-bar net returns against buy-and-hold's on the same bars.

    `difference` is the plain `sharpe_strategy - sharpe_benchmark` (sample standard
    deviation); the Ledoit-Wolf record carries its own moment-based delta, which differs by
    O(1/n). Verdict, from the Ledoit-Wolf p-value (the Memmel z is reported, not used):
    `strategy_better`, `benchmark_better` or `no_detectable_difference` at level `alpha`.
    Total returns are compounded from the simple per-bar returns.
    """
    if not 0 < alpha < 1:
        raise SharpeTestError("alpha must be in (0, 1)")
    data = _pair(strategy_returns, benchmark_returns)
    mem = memmel_test(data[:, 0], data[:, 1])
    lw = ledoit_wolf_test(data[:, 0], data[:, 1], n_boot=n_boot, block=block, seed=seed)
    scale = math.sqrt(periods_per_year) if periods_per_year else None
    if lw.p_value < alpha:
        verdict = "strategy_better" if lw.difference > 0 else "benchmark_better"
    else:
        verdict = "no_detectable_difference"
    return SharpeComparison(
        n=data.shape[0], periods_per_year=periods_per_year,
        sharpe_strategy=mem.sharpe_a, sharpe_benchmark=mem.sharpe_b,
        sharpe_strategy_annual=mem.sharpe_a * scale if scale else None,
        sharpe_benchmark_annual=mem.sharpe_b * scale if scale else None,
        difference=mem.difference,
        difference_annual=mem.difference * scale if scale else None,
        total_return_strategy=float(np.prod(1.0 + data[:, 0]) - 1.0),
        total_return_benchmark=float(np.prod(1.0 + data[:, 1]) - 1.0),
        memmel=mem, ledoit_wolf=lw, alpha=alpha, verdict=verdict,
    )
