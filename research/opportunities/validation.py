"""Descriptive analysis of previously inspected histories. No promotion gate."""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd

from backtester.core.cpcv import pbo_cscv
from backtester.core.deflated_sharpe import DeflatedSharpeError, deflated_sharpe_ratio


def metrics(path, states=None):
    equity = path.equity.to_numpy()
    values = np.r_[1.0, equity]
    if not np.isfinite(values).all() or min(values) <= 0:
        raise ValueError("invalid equity curve")
    result = {
        "net_pct": (values[-1] - 1) * 100,
        "max_drawdown_pct": (1 - values / np.maximum.accumulate(values)).max() * 100,
        "mean_weight": path.weight.mean(),
    }
    if "turnover" in path:
        result["traded_initial_capital"] = path.turnover.sum()
    if states is not None:
        if not path.index.equals(states.index):
            raise ValueError("misaligned market states")
        # Attribute the change in marked wealth to the state at the previous
        # close, including overnight gaps and trade charges. Additive, not
        # hypothetical conditional strategies. Retain warmup in the residual.
        prior = states.shift()
        groups = {
            "bull": prior.isin(["Strong uptrend", "Weak uptrend"]),
            "bear": prior.isin(["Strong downtrend", "Panic"]),
            "sideways": prior.isin(["Sideways"]),
        }
        groups["other"] = ~np.logical_or.reduce(list(groups.values()))
        for name, mask in groups.items():
            result[f"{name}_bars"] = int(mask.sum())
            result[f"{name}_pp"] = 100 * np.diff(values)[mask].sum()
    if "giveback" in path:
        # Include rebalances and both costs, merge consecutive invested bars into one episode.
        end = np.flatnonzero(path.giveback.notna()) + 1
        gains = np.diff(np.r_[1.0, values[end]])
        result.update(
            episodes=len(end),
            mean_giveback_pct=path.giveback.mean() * 100,
            without_two_best_pp=100
            * (values[-1] - 1 - np.maximum(np.sort(gains)[-2:], 0).sum()),
        )
    for days in [90, 180, 365]:
        span = pd.Timedelta(days=days)
        step = path.index[1] - path.index[0]
        n = span // step
        if span % step == pd.Timedelta(0) and len(values) > n:
            result[f"worst_{days}d_pct"] = 100 * (values[n:] / values[:-n] - 1).min()
    return result


def selection(paths, purge=1):
    """Examine a fixed matrix of marked daily returns, including cash periods.

    CSCV on six contiguous blocks. For a second sensitivity test, select the
    mean-return winner from four blocks excluding a buffer on both sides of
    both test blocks. Score only the excluded blocks. No model refitting.
    Selection is retrospective (may train on later dates). Common history
    and serial dependence remain. Per-bar DSR uses empirical cross-trial
    variance within this matrix only, not the total historical search budget.
    """
    if (
        purge < 1
        or not paths
        or any(
            not p.index.equals(next(iter(paths.values())).index) for p in paths.values()
        )
    ):
        raise ValueError("require aligned paths and positive purge")
    curves = pd.DataFrame({name: p.equity for name, p in paths.items()})
    ret = curves / curves.shift(fill_value=1.0) - 1
    if not np.isfinite(ret).all().all():
        raise ValueError("missing returns")
    matrix = ret.loc[:, ret.std() > 1e-12].T.drop_duplicates().T
    if matrix.shape[1] < 2 or len(ret) < 60:
        return {}
    blocks = np.array_split(np.arange(len(ret)), 6)
    stats = pbo_cscv({k: [v.to_numpy()[b] for b in blocks] for k, v in matrix.items()})
    trials = matrix.mean() / matrix.std()
    scores = []
    ix = np.arange(len(matrix))
    for tests in combinations(blocks, 2):
        train = np.ones(len(matrix), bool)
        for test in tests:
            train &= (ix < test[0] - purge) | (ix > test[-1] + purge)
        if train.sum() < 20:
            scores.clear()
            break
        winner = matrix.loc[train].mean().idxmax()
        scores.append((1 + matrix[winner].iloc[np.concatenate(tests)]).prod() - 1)
    dsrs = []
    for k, sr in trials.items():
        try:
            d = deflated_sharpe_ratio(
                sr,
                len(matrix),
                len(trials),
                trials.var(),
                skew=matrix[k].skew(),
                kurtosis=matrix[k].kurt() + 3,
            )
        except DeflatedSharpeError:
            continue
        dsrs.append(d.deflated_sharpe)
    return {
        **stats,
        "purged_pairs": len(scores),
        "purged_positive": int(np.sum(np.array(scores) > 0)) if scores else None,
        "purge_status": "available" if scores else "insufficient_history",
        "largest_local_dsr": max(dsrs, default=None),
        "tested": len(paths),
    }
