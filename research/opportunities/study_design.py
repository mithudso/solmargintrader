"""Paired development diagnostics for the four opportunity tests.

The independent unit is a block of calendar time, never a bar, fill or asset.
An inspected pilot can size a future study but cannot pass it.
"""

from __future__ import annotations

import numpy as np

from research.zec_cycles import holm

# Positive is always favorable. Portfolio units are annualized log bp.
ENDPOINTS = {
    "regime": ("UTC week", 200.0),
    "exposure": ("60 days", 200.0),
    "volatility": ("session", 0.25),
    "book": ("UTC day", 0.25),
}
MIN_BLOCKS = 14
DRAWS = 4999
ALPHA = 0.05 / len(ENDPOINTS)
SEED = 20261216


def _means(centered: np.ndarray, size: int, rng: np.random.Generator) -> np.ndarray:
    """Draw empirical block means in batches without storing long simulated tapes."""
    if size > len(centered):
        # Drawing multiplicities keeps even very large planning sizes tractable.
        probabilities = np.full(len(centered), 1 / len(centered))
        return np.concatenate(
            [
                (
                    rng.multinomial(size, probabilities, size=min(128, DRAWS - i))
                    * centered
                ).sum(axis=1)
                / size
                for i in range(0, DRAWS, 128)
            ]
        )
    return np.concatenate(
        [
            rng.choice(centered, size=(min(128, DRAWS - i), size)).mean(axis=1)
            for i in range(0, DRAWS, 128)
        ]
    )


def _plan(centered: np.ndarray, margin: float, rng: np.random.Generator) -> dict:
    """Test a true effect of 2m against m, at a fixed one-sided family budget."""
    size = MIN_BLOCKS
    while size <= 2**30:
        noise = _means(centered, size, rng)
        threshold = np.quantile(noise, 1 - ALPHA, method="higher")
        # Under the alternative the centered statistic shifts by one margin.
        power = float(np.mean(noise + margin > threshold))
        if power >= 0.80:
            return {"grid_blocks": size, "power": round(power, 4)}
        size *= 2
    return {"grid_blocks": None, "reason": "outside planning grid"}


def diagnostics(samples: dict, portfolio_checks: dict) -> dict:
    """Retain unmeasured hypotheses in the Holm denominator with p=1."""
    if samples.keys() - ENDPOINTS.keys():
        raise ValueError("unregistered endpoint")
    reports, p_values = {}, []
    for i, (key, (unit, margin)) in enumerate(ENDPOINTS.items()):
        x = np.asarray(samples.get(key, []), dtype=float)
        if x.ndim != 1 or not np.isfinite(x).all():
            raise ValueError(f"{key}: invalid block differences")
        row = reports[key] = {
            "unit": unit,
            "blocks": len(x),
            "minimum_bp": margin,
            "mean_gain_bp": float(x.mean()) if len(x) else None,
            "limits": [],
        }
        limits = row["limits"]
        if key in ("regime", "exposure"):
            checks = portfolio_checks[key]
            if checks["minimum_trips"] < 30:
                limits.append("fewer than 30 trips in at least one arm")
            if checks["drawdown_increased"]:
                limits.append("larger drawdown")
        if len(x) < MIN_BLOCKS or np.ptp(x) == 0:
            limits.append("too few blocks or no variation")
            p_values.append(1.0)
            continue
        centered = x - x.mean()
        rng = np.random.default_rng([SEED, i])
        noise = _means(centered, len(x), rng)
        p_values.append(
            (1 + np.count_nonzero(noise >= x.mean() - margin)) / (DRAWS + 1)
        )
        lo, hi = np.quantile(noise, [ALPHA, 1 - ALPHA])
        row["one_sided_lower_bp"] = float(x.mean() - hi)
        row["one_sided_upper_bp"] = float(x.mean() - lo)
        row["planning"] = _plan(centered, margin, rng)
        if (row["planning"]["grid_blocks"] or np.inf) > len(x):
            limits.append("below planning size")
    for row, p_value in zip(reports.values(), holm(p_values), strict=True):
        if "planning" in row:
            row["holm_p"] = float(p_value)
    return reports
