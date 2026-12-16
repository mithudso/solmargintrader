"""Offline, walk-forward experiments for trade selection.

At decision close t use only features observed by t. Labels are *net fractional*
returns from open t+1 to open t+1+h, including both fills. NaN means unknown.
The caller must supply point-in-time, out-of-sample base strategy signals and
preserve the original bar grid, including non-candidate rows. Never use label
availability to define the decision mask. These models have no execution path.
"""

from __future__ import annotations

from math import lgamma

import numpy as np
import pandas as pd


def _ordered(index: pd.Index) -> None:
    if not index.is_unique or not index.is_monotonic_increasing or index.hasnans:
        raise ValueError("unique increasing index required")


def _check(
    features: pd.DataFrame, outcomes: pd.Series | pd.DataFrame, horizon: int
) -> None:
    _ordered(features.index)
    if not features.index.equals(outcomes.index):
        raise ValueError("feature and outcome rows must align exactly")
    if not features.shape[1] or not features.columns.is_unique:
        raise ValueError("named, distinct feature columns required")
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError("positive integer holding horizon required")


def _mask(series: pd.Series, index: pd.Index) -> np.ndarray:
    if not series.index.equals(index) or not pd.api.types.is_bool_dtype(series.dtype):
        raise ValueError("use an aligned, decision-time boolean mask")
    return series.to_numpy(dtype=bool, na_value=False)


def market_state(returns: pd.Series) -> pd.DataFrame:
    """Causal volatility filter on per-bar log returns, reset on gaps.

    HMM emissions are zero-mean Gaussian with 0.7x/2x prior 24-bar
    volatility, sticky transitions 0.98/0.95. anomaly_z uses the same prior
    observations. A separate Bayesian online change-point filter estimates
    the probability of a new variance segment starting on this observation.
    Its zero-mean Gaussian variance has an inverse-gamma(2,1) prior in units
    of initial variance. Constant hazard 1/64, run lengths truncated at 256.
    These are fixed experimental parameters, not asset-fitted probabilities.
    """
    _ordered(returns.index)
    x = returns.astype(float)
    x = x.where(np.isfinite(x))
    history = x.shift().rolling(24)
    sigma = history.std(ddof=0).clip(lower=1e-9)
    z = ((x - history.mean()) / sigma).to_numpy()
    scale = sigma.to_numpy()
    high = np.full(len(x), np.nan)
    change = high.copy()
    # Student-t predictive density up to a factor independent of run length.
    alpha = 2 + np.arange(256) / 2
    coefficient = np.array([lgamma(a + 0.5) - lgamma(a) for a in alpha])
    hazard = 1 / 64
    p = 0.2
    prior_scale = None
    prob = np.empty(0)
    sums = np.empty(0)
    for i, r in enumerate(x.to_numpy()):
        if not np.isfinite(z[i]):
            prior_scale = None
            continue
        if prior_scale is None:
            prior_scale = scale[i]
            prob = np.empty(0)
            sums = np.empty(0)
            p = 0.2
        predicted = 0.95 * p + 0.02 * (1 - p)
        standardized = np.clip(r / scale[i], -100, 100)
        ratio = (2 / 0.7) * np.exp(-0.5 * standardized**2 * (1 / 0.7**2 - 1 / 2**2))
        p = predicted / (predicted + (1 - predicted) * ratio)
        high[i] = p
        # Reset before observing r, then incorporate its likelihood under
        # the prior vs each surviving run's posterior predictive density.
        weights = np.r_[hazard, (1 - hazard) * prob[:255]]
        sums = np.r_[0.0, sums[:255]]
        squared = (r / prior_scale) ** 2
        beta = 1 + sums / 2
        k = len(beta)
        ll = (
            coefficient[:k]
            - 0.5 * np.log(beta)
            - (alpha[:k] + 0.5) * np.log1p(squared / (2 * beta))
        )
        weights *= np.exp(ll - ll.max())
        prob = weights / weights.sum()
        sums += squared
        if k > 1:
            change[i] = prob[0]
    return pd.DataFrame(
        {"high_vol_probability": high, "change_probability": change, "anomaly_z": z},
        index=x.index,
    )


def _boost(x: np.ndarray, y: np.ndarray, test: np.ndarray) -> np.ndarray:
    """Gradient-boosted decision stumps, logistic and pinball objectives.

    Split candidates use training quartiles only. Fit depth-one trees by
    least squares on negative loss gradients, with exact residual quantile
    leaf updates for pinball loss. Constants and tiny leaves are excluded.
    """
    joint = np.vstack([x, test])
    cuts = np.quantile(x, [0.25, 0.5, 0.75], axis=0)
    conditions = (joint[:, None, :] <= cuts).reshape(len(joint), -1)
    left = conditions[: len(x)].sum(axis=0)
    valid = (left >= 5) & (len(x) - left >= 5)
    conditions = conditions[:, valid]
    design = conditions[: len(x)].astype(float).T.copy()
    left = left[valid]
    right = len(x) - left
    columns = []
    win = (y > 0).astype(float)
    for quantile in (None, 0.1, 0.9):
        initial = (
            np.log(win.sum() / (len(win) - win.sum()))
            if quantile is None
            else np.quantile(y, quantile)
        )
        value = np.full(len(joint), initial)
        for _ in range(16):
            if not len(left):
                break
            fit = value[: len(x)]
            gradient = (
                win - 1 / (1 + np.exp(-fit))
                if quantile is None
                else quantile - (y <= fit)
            )
            lsum = np.einsum("ij,j->i", design, gradient)
            rsum = gradient.sum() - lsum
            split = np.argmax(lsum**2 / left + rsum**2 / right)
            group = conditions[:, split]
            if quantile is None:
                a, b = lsum[split] / left[split], rsum[split] / right[split]
            else:
                which = group[: len(x)]
                residual = y - fit
                a = np.quantile(residual[which], quantile)
                b = np.quantile(residual[~which], quantile)
            value += 0.25 * np.where(group, a, b)
        columns.append(value[len(x) :])
    probability, lower, upper = columns
    return np.column_stack(
        (
            1 / (1 + np.exp(-probability)),
            np.minimum(lower, upper),
            np.maximum(lower, upper),
        )
    )


def _sequence(
    x: np.ndarray, y: np.ndarray, test: np.ndarray, architecture: str
) -> np.ndarray:
    """Small research networks. Only the last time step is read out."""
    import torch
    from torch import nn

    mean = x.mean(axis=(0, 1))
    std = np.maximum(x.std(axis=(0, 1)), 1e-8)
    data = torch.tensor(
        ((np.concatenate((x, test)) - mean) / std).clip(-8, 8), dtype=torch.float32
    )
    targets = torch.tensor(y > 0, dtype=torch.float32)
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(562)
        if architecture == "tcn":
            # Left-only padding keeps the two dilated convolutions causal.
            net = nn.Sequential(
                nn.ConstantPad1d((4, 0), 0),
                nn.Conv1d(x.shape[-1], 16, 5),
                nn.ReLU(),
                nn.ConstantPad1d((12, 0), 0),
                nn.Conv1d(16, 8, 5, dilation=3),
                nn.ReLU(),
                nn.Conv1d(8, 1, 1),
            )
            data = data.transpose(1, 2)
        else:
            position = torch.linspace(-1, 0, x.shape[1])[:, None].expand(
                len(data), -1, 1
            )
            data = torch.cat((data, position), dim=-1)
            # Full attention is restricted to the trailing window ending at t.
            net = nn.Sequential(
                nn.Linear(x.shape[-1] + 1, 16),
                nn.TransformerEncoderLayer(16, 2, 32, dropout=0, batch_first=True),
                nn.Linear(16, 1),
            )
        optimizer = torch.optim.Adam(net.parameters(), lr=0.005)
        loss = nn.BCEWithLogitsLoss()
        for _ in range(8):
            optimizer.zero_grad()
            scores = net(data[: len(y)]).reshape(len(y), -1)[:, -1]
            loss(scores, targets).backward()
            optimizer.step()
        net.eval()
        with torch.no_grad():
            # Single-window evaluation keeps results invariant to appended rows.
            prob = [
                net(row[None]).flatten()[-1].sigmoid().item() for row in data[len(y) :]
            ]
    return np.asarray(prob)


def _online(
    features: pd.DataFrame, y: np.ndarray, eligible: np.ndarray, horizon: int
) -> np.ndarray:
    """Immediate logistic gradient update whenever a label becomes observable."""
    past = features.shift().rolling(64, min_periods=16)
    scaled = ((features - past.mean()) / past.std(ddof=0).clip(lower=1e-8)).clip(-4, 4)
    x = np.column_stack(
        [np.ones(len(features)), scaled.to_numpy(dtype=float, na_value=np.nan)]
    )
    valid = eligible & np.isfinite(x).all(axis=1)
    coefficients = np.zeros(x.shape[1])
    scores = np.full(len(x), np.nan)
    counts = np.zeros(2, dtype=int)
    for t in range(len(x)):
        j = t - 1 - horizon
        if j >= 0 and valid[j] and np.isfinite(y[j]):
            win = int(y[j] > 0)
            counts[win] += 1
            fitted = 1 / (1 + np.exp(-np.clip(x[j] @ coefficients, -50, 50)))
            coefficients += 0.1 * (win - fitted) * x[j] / (x[j] @ x[j])
        if valid[t] and counts.sum() >= 40 and counts.min() >= 5:
            scores[t] = 1 / (1 + np.exp(-np.clip(x[t] @ coefficients, -50, 50)))
    return scores


def predictions(
    features: pd.DataFrame,
    returns: pd.Series,
    horizon: int = 1,
    *,
    candidates: pd.Series | None = None,
    model: str = "boost",
) -> pd.DataFrame:
    """Predict success of base trades, fitting only fully matured net outcomes.

    Except for online logistic SGD with rolling normalization and delayed
    label updates, refit on a fixed 32-bar clock with at least 40 examples
    (five per class) and at most 512. Optional 'tcn'/'transformer' use the last
    16 rows and require PyTorch. Only boosting supplies conditional quantiles.

    Online calibration groups earlier out-of-sample scores into three fixed
    bins (<0.4, 0.4 to <0.6, >=0.6). Within a bin, count non-overlapping
    outcomes only, withhold estimates until 16 are available, and report the
    Laplace-smoothed win rate and empirical net return. These estimates still
    require evaluation on independent data. No decision relies on y[t].
    """
    if not isinstance(returns, pd.Series):
        raise TypeError("supply one Series of net returns")
    _check(features, returns, horizon)
    if model not in {"boost", "online", "tcn", "transformer"}:
        raise ValueError("unsupported model")
    x = features.to_numpy(dtype=float, na_value=np.nan)
    y = returns.to_numpy(dtype=float, na_value=np.nan)
    n = len(y)
    eligible = np.isfinite(x).all(axis=1)
    if model in {"tcn", "transformer"}:
        lagged = np.pad(x, ((15, 0), (0, 0)), constant_values=np.nan)
        x = (
            np.lib.stride_tricks.sliding_window_view(lagged, 16, axis=0).transpose(
                0, 2, 1
            )
            if n
            else lagged[:0]
        )
        eligible = np.isfinite(x).reshape(n, 16 * features.shape[1]).all(axis=1)
    if candidates is not None:
        eligible &= _mask(candidates, features.index)
    raw = np.full((n, 3), np.nan)
    complete = eligible & np.isfinite(y)
    completed_rows = np.flatnonzero(complete)
    blocks = range(0, n, 32)
    if model == "online":
        raw[:, 0] = _online(features, y, eligible, horizon)
        blocks = ()
    for start in blocks:
        # Last usable entry j satisfies j+1+h <= start.
        end = np.searchsorted(completed_rows, start - horizon)
        train = completed_rows[max(0, end - 512) : end]
        now = start + np.flatnonzero(eligible[start : start + 32])
        if len(train) < 40 or not len(now):
            continue
        wins = np.count_nonzero(y[train] > 0)
        if min(wins, len(train) - wins) < 5:
            continue
        if model == "boost":
            raw[now] = _boost(x[train], y[train], x[now])
        else:
            raw[now, 0] = _sequence(x[train], y[train], x[now], model)
    estimates = np.full((n, 4), np.nan)
    count = np.zeros(3, dtype=int)
    won = np.zeros(3, dtype=int)
    net = np.zeros(3)
    next_allowed = np.zeros(3, dtype=int)
    buckets = np.searchsorted([0.4, 0.6], raw[:, 0], side="right")
    for t in range(n):
        j = t - horizon - 1
        if j >= 0 and complete[j] and np.isfinite(raw[j, 0]):
            b = buckets[j]
            if j >= next_allowed[b]:
                count[b] += 1
                won[b] += int(y[j] > 0)
                net[b] += y[j]
                next_allowed[b] = j + horizon
        if np.isfinite(raw[t, 0]):
            b = buckets[t]
            estimates[t, 2] = count[b]
            if count[b] >= 16:
                estimates[t, 0] = (won[b] + 1) / (count[b] + 2)
                estimates[t, 1] = net[b] / count[b]
                estimates[t, 3] = (won.sum() + 1) / (count.sum() + 2)
    return pd.DataFrame(
        np.hstack((estimates, raw)),
        index=features.index,
        columns=[
            "probability",
            "expected_net",
            "n_calibration",
            "base_probability",
            "raw_probability",
            "q10",
            "q90",
        ],
    )


def barrier_outcomes(
    bars: pd.DataFrame, horizon: int, *, stop: float = 0.02, target: float = 0.04
) -> pd.DataFrame:
    """Retrospective long-only duration and classification labels, never features.

    Enter at next open and watch the following horizon bars, including the
    entry bar. Same-bar double touches without a resolving opening gap are
    events of unknown type. Stop first = +1, target or expiry = -1. Exclude
    unknowns from classification and report their count. Feed stop_label to
    predictions with the same horizon to estimate P(stop first | resolved).
    Durations stop at data gaps and sample end, with right censoring.
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError("positive integer holding horizon required")
    if not (0 < stop < 1 and np.isfinite(target) and target > 0):
        raise ValueError("invalid fractional barrier distance")
    _ordered(bars.index)
    values = bars[["open", "low", "high"]].to_numpy(dtype=float, na_value=np.nan)
    labels = np.full((len(bars), 3), np.nan)
    valid = (
        np.isfinite(values).all(axis=1)
        & (values[:, 1] > 0)
        & (values[:, 1] <= values[:, 0])
        & (values[:, 0] <= values[:, 2])
    )
    for t in range(len(bars) - 1):
        entry = values[t + 1, 0]
        floor = entry * (1 - stop)
        ceiling = entry * (1 + target)
        for bar in range(t + 1, min(t + 1 + horizon, len(bars))):
            if not valid[bar]:
                break
            opening, low, high = values[bar]
            if opening <= floor or (low <= floor and high < ceiling):
                labels[t] = bar - t, 1, 1
                break
            if opening >= ceiling or high >= ceiling:
                labels[t] = (
                    bar - t,
                    1,
                    -1 if opening >= ceiling or low > floor else np.nan,
                )
                break
            labels[t] = bar - t, 0, -1 if bar - t == horizon else np.nan
    return pd.DataFrame(
        labels, index=bars.index, columns=["duration", "event", "stop_label"]
    )


def survival(outcomes: pd.DataFrame) -> pd.DataFrame:
    """Kaplan-Meier probability neither barrier has fired by each duration.

    Given a *completed* sample, describe observed holding times only. Rows
    sharing bars can be dependent. Censoring must be independent to infer
    survival of the underlying population. No forward trading signal here.
    """
    data = outcomes[["duration", "event"]].dropna(how="all")
    if (
        not data["event"].isin([0, 1]).all()
        or not (data["duration"] > 0).all()
        or not (data["duration"] % 1 == 0).all()
    ):
        raise ValueError("invalid event or duration")
    table = data.groupby("duration")["event"].agg(events="sum", observations="size")
    table["at_risk"] = table.observations[::-1].cumsum()[::-1]
    table["censored"] = table.observations - table.events
    table["survival"] = (1 - table.events / table.at_risk).cumprod()
    return table[["at_risk", "events", "censored", "survival"]]


def allocation(
    features: pd.DataFrame,
    rewards: pd.DataFrame,
    available: pd.DataFrame,
    horizon: int = 1,
    *,
    policy: str = "linucb",
) -> pd.Series:
    """Paper-only single-arm selection with delayed bandit feedback and cash.

    Supply bounded, contemporaneous features and boolean eligibility for each
    qualified arm. The reward is that arm's whole-horizon net return. Rebalance
    every h+1 bars to avoid overlapping payoffs. Only the selected arm's result
    is used, at maturity. A missing selected payoff ends this replay. NA marks
    inter-decision rows and any halted tail. Never execute exploratory actions.

    LinUCB uses disjoint ridge models. Q-learning uses feature signs as states,
    0.1 epsilon-greedy exploration and a discounted sum of fractional returns.
    This simulator assumes an exogenous market and negligible action impact.
    """
    _check(features, rewards, horizon)
    if policy not in {"linucb", "q_learning"}:
        raise ValueError("unknown allocation policy")
    arms = list(rewards.columns)
    if (
        not arms
        or "cash" in arms
        or not all(isinstance(s, str) and s for s in arms)
        or not rewards.columns.is_unique
        or not rewards.columns.equals(available.columns)
    ):
        raise ValueError("use distinct named strategies and aligned availability")
    can = np.column_stack([_mask(available[name], features.index) for name in arms])
    choices = pd.Series(pd.NA, index=features.index, dtype="string", name=policy)
    x = features.to_numpy(dtype=float, na_value=np.nan)
    net = rewards.to_numpy(dtype=float, na_value=np.nan)
    d = x.shape[1] + 1
    precision = np.tile(np.eye(d), (len(arms), 1, 1))
    response = np.zeros((len(arms), d))
    q = {}
    rng = np.random.default_rng(667)
    cash = len(arms)
    last = cash
    previous_state = None
    previous_context = None
    stride = horizon + 1
    for t in range(0, len(features), stride):
        valid = np.isfinite(x[t]).all()
        allowed = [*np.flatnonzero(can[t] & valid), cash]
        state = tuple(np.sign(x[t])) if valid else ()
        context = np.r_[1.0, np.tanh(x[t])] if valid else None
        if policy == "q_learning":
            q.setdefault(state, np.zeros(cash + 1))
        if t:
            r = 0.0 if last == cash else net[t - stride, last]
            if not np.isfinite(r):
                break
            if policy == "q_learning":
                target_value = r + 0.9 * q[state][allowed].max()
                q[previous_state][last] += 0.2 * (
                    target_value - q[previous_state][last]
                )
            elif last != cash:
                precision[last] += np.outer(previous_context, previous_context)
                response[last] += r * previous_context
        last = cash
        if valid and policy == "linucb":
            best = 0.0
            for arm in allowed[:-1]:
                v = np.linalg.solve(precision[arm], context)
                score = response[arm] @ v + 0.01 * np.sqrt(max(0.0, context @ v))
                if score > best:
                    last, best = arm, score
        elif valid:
            if rng.random() < 0.1:
                last = rng.choice(allowed)
            else:
                last = allowed[np.argmax(q[state][allowed])]
        choices.iat[t] = "cash" if last == cash else arms[last]
        previous_context, previous_state = context, state
    return choices
