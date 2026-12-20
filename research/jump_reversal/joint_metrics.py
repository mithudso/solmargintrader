"""Score frozen paper forecasts and filters on identical opportunities.

Net returns are percent of one fresh stake. Win and bust rates are percentages.
Forecast probabilities are fractions. Skipped trades earn zero in per-signal
returns and in paired hour-block comparisons to taking every trade.
"""

import numpy as np
import pandas as pd

from .joint_model import TARGETS
from .prepare import COINS
from .risk_validation import block_ci, mean, pct

_BINARY = ("early_bust", "touch_even")
_RULES = ("all", "old_risk", *TARGETS, "joint", "rank")


def _check(frame):
    """Reject missing predictions rather than quietly changing denominators."""
    if (
        not frame.symbol.isin(COINS).all()
        or not frame.observation.isin((3, 6)).all()
        or frame.period.isna().any()
        or frame.hour.isna().any()
    ):
        raise ValueError("Invalid evaluation cohort")
    columns = [*TARGETS, "pred_joint", "bust", "net_slip", "net_slow", "net_fast"]
    for target in TARGETS:
        columns.extend(["mean_" + target, "pred_" + target, "pred_drop_" + target])
    if not np.isfinite(frame[columns].to_numpy(dtype=float, na_value=np.nan)).all():
        raise ValueError("Expected only complete, scorable events")
    flags = [*_BINARY, "bust", *["keep_" + name for name in _RULES[2:]]]
    three = frame[frame.observation == 3]
    if not frame[flags].isin([0, 1]).all().all() or (
        len(three) and not three.keep_old_risk.isin([0, 1]).all()
    ):
        raise ValueError("Expected binary outcomes and selections")
    for target in _BINARY:
        for prefix in ("pred_", "mean_"):
            if not frame[prefix + target].between(0, 1).all():
                raise ValueError("Invalid forecast probability")


def _rule(f, name, benchmark):
    if name == "old_risk" and len(f) and f.observation.iloc[0] == 6:
        f = f.iloc[:0]
    keep = (
        np.ones(len(f), dtype=bool)
        if name == "all" or f.empty
        else f["keep_" + name].to_numpy(dtype=bool)
    )
    accepted = f[keep]
    cash = f.net.where(keep, 0.0)
    gain = cash - f.net
    return {
        "name": name,
        "n": len(f),
        "kept": len(accepted),
        "base": mean(f.net),
        "net": mean(accepted.net),
        "per_signal": mean(cash),
        "delta": mean(gain),
        "win": pct(accepted.net > 0),
        "bust": pct(accepted.bust),
        "slip": mean(accepted.net_slip),
        "slow": mean(accepted.net_slow),
        "fast": mean(accepted.net_fast),
        # Exact expectation from selecting the same count randomly per asset.
        "matched": mean(accepted.symbol.map(benchmark)),
        "ci": block_ci(f, gain),
    }


def _error(f, target):
    label = "net" if target == "joint" else target
    binary = label in _BINARY
    actual = f[label].astype(float)
    predicted = f["pred_" + target]
    residual = predicted - actual
    # Each row carries its own symbol's training mean, even when pooled.
    baseline = f["mean_" + label] - actual
    return {
        "target": target,
        "n": len(f),
        "metric": "Brier" if binary else "MAE",
        "actual": mean(actual),
        "predicted": mean(predicted),
        "score": mean(residual**2 if binary else residual.abs()),
        "baseline": mean(baseline**2 if binary else baseline.abs()),
        "rmse": None if binary or f.empty else float(np.sqrt((residual**2).mean())),
        "baseline_rmse": None
        if binary or f.empty
        else float(np.sqrt((baseline**2).mean())),
    }


def _ablation(f, dropped):
    pred = f["pred_drop_" + dropped]
    keep = pred > 0
    return {
        "dropped": dropped,
        "n": len(f),
        "mae": mean((pred - f.net).abs()),
        "kept": int(keep.sum()),
        "net": mean(f.net[keep]),
        "per_signal": mean(f.net.where(keep, 0.0)),
    }


def summarize(frame: pd.DataFrame) -> dict:
    """Produce JSON-safe summaries. No fitting or threshold choice occurs here."""
    results = {"rows": [], "errors": [], "ablation": []}
    if frame.empty:
        return results
    _check(frame)
    for period, cohort in frame.groupby("period", sort=False, observed=True):
        for observation in (3, 6):
            data = cohort[cohort.observation == observation]
            benchmark = data.groupby("symbol", observed=True).net.mean()
            for symbol in ("pooled", *COINS):
                f = data if symbol == "pooled" else data[data.symbol == symbol]
                key = {
                    "period": str(period),
                    "symbol": symbol,
                    "observation": observation,
                }
                results["rows"].extend(
                    {**key, **_rule(f, name, benchmark)} for name in _RULES
                )
                results["errors"].extend(
                    {**key, **_error(f, target)} for target in (*TARGETS, "joint")
                )
                results["ablation"].extend(
                    {**key, **_ablation(f, target)} for target in TARGETS
                )
    return results
