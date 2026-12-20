"""Chronological, per-asset stacking of joint paper reversal forecasts."""

from itertools import pairwise

import numpy as np
import pandas as pd

from .replay import FEATURES, SPLIT

TARGETS = ["early_bust", "touch_even", "mfe_bp", "remaining_sec", "net"]
LOWER_BETTER = {"early_bust", "remaining_sec"}
NEIGHBORS = 80
PURGE_MS = 60_000


def _features(data):
    return data.reindex(columns=FEATURES).to_numpy(dtype=float, na_value=np.nan)


def _neighbors(x, y):
    if len(x) < NEIGHBORS:
        raise ValueError("Need 80 earlier, fully observed neighbors after purging")
    mean = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), 1e-9)
    return {
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "x": np.clip((x - mean) / scale, -5, 5).tolist(),
        "y": y.tolist(),
    }


def _forecast(neighbors, queries):
    """Average all five outcomes on the same neighbors, breaking ties by time."""
    x = np.asarray(neighbors["x"])
    y = np.asarray(neighbors["y"])
    standardized = np.clip((queries - neighbors["mean"]) / neighbors["scale"], -5, 5)
    predictions = np.empty((len(queries), len(TARGETS)))
    for i, query in enumerate(standardized):
        difference = x - query
        distance = np.einsum("ij,ij->i", difference, difference)
        earlier = np.argsort(distance, kind="stable")[:NEIGHBORS]
        predictions[i] = y[earlier].mean(axis=0)
    return predictions


def _ridge(x, net, drop=None):
    """Standardize only on this fit's predictions and leave the intercept unpenalized."""
    columns = [j for j, name in enumerate(TARGETS) if name != drop]
    raw = x[:, columns]
    mean = raw.mean(axis=0)
    scale = np.maximum(raw.std(axis=0), 1e-9)
    z = (raw - mean) / scale
    intercept = float(net.mean())
    weights = np.linalg.solve(
        z.T @ z + 0.05 * len(z) * np.eye(len(columns)), z.T @ (net - intercept)
    )
    return {
        "columns": columns,
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "intercept": intercept,
        "weights": weights.tolist(),
    }


def _expected(ridge, estimates):
    z = (estimates[:, ridge["columns"]] - ridge["mean"]) / ridge["scale"]
    return ridge["intercept"] + np.sum(z * ridge["weights"], axis=1)


def _cross_fit(at, x, y):
    """Warm up on 40%, then score three successive fifths with frozen earlier fits."""
    boundaries = [len(at) * k // 5 for k in range(2, 6)]
    warmup = boundaries[0]
    oof = np.empty_like(y)
    nested = []
    folds = []
    for first, end in pairwise(boundaries):
        # The complete observation minute must end strictly before the next trigger.
        cutoff = int(at.searchsorted(at[first] - PURGE_MS))
        fold = _neighbors(x[:cutoff], y[:cutoff])
        oof[first:end] = _forecast(fold, x[first:end])
        # A secondary rank cutoff must also avoid fitting on its own outcomes.
        if first > warmup:
            if cutoff <= warmup:
                raise ValueError("No mature predictions for the nested ridge")
            stack = _ridge(oof[warmup:cutoff], y[warmup:cutoff, -1])
            nested.append(_expected(stack, oof[first:end]))
        folds.append(
            {
                "train_n": cutoff,
                "last_train_at": int(at[cutoff - 1]),
                "first_validation_at": int(at[first]),
                "last_validation_at": int(at[end - 1]),
                "validation_n": end - first,
                "stack_train_n": max(0, cutoff - warmup),
            }
        )
    return oof[warmup:], y[warmup:, -1], np.concatenate(nested), folds


def fit(train: pd.DataFrame) -> dict:
    """Fit one asset and decision horizon using only mature pre-split observations."""
    cohort = {}
    for name in ("symbol", "observation"):
        if name in train:
            values = train[name]
            if values.isna().any() or values.nunique() != 1:
                raise ValueError(f"Fit exactly one {name} at a time")
            if name == "observation" and values.iloc[0] not in (3, 6):
                raise ValueError("Expected a three or six second observation")
            cohort[name] = (
                int(values.iloc[0]) if name == "observation" else str(values.iloc[0])
            )
    ordered = train.sort_values("at", kind="stable")
    at = ordered["at"].to_numpy(dtype=float, na_value=np.nan)
    if (
        not np.isfinite(at).all()
        or np.any(at != np.floor(at))
        or np.any(at + PURGE_MS >= SPLIT)
        or np.any(np.diff(at) <= 0)
    ):
        raise ValueError(
            "Expected distinct trigger milliseconds with mature training labels"
        )
    if "decision" in ordered:
        delay = ordered["decision"].to_numpy(dtype=float, na_value=np.nan) - at
        if not np.isfinite(delay).all() or np.any(
            (delay < 0) | (delay + 30_000 >= PURGE_MS)
        ):
            raise ValueError("Decision clock exceeds the label window")
    x = _features(ordered)
    use = np.isfinite(x).all(axis=1)
    x, at = x[use], at[use].astype(np.int64)
    y = ordered.loc[use, TARGETS].to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(y).all() or not np.isin(y[:, :2], [0, 1]).all():
        raise ValueError(
            "Expected complete training labels and binary event indicators"
        )
    if (y[:, 2:4] < 0).any() or (y[:, 3] > 30).any():
        raise ValueError("Invalid excursion or restricted remaining time")
    if len(x) * 2 // 5 < NEIGHBORS:
        raise ValueError("Insufficient training rows for 80 neighbors in the warmup")
    oof, net, nested, folds = _cross_fit(at, x, y)
    cutoffs = {
        name: float(np.quantile(oof[:, j], 0.2 if name in LOWER_BETTER else 0.8))
        for j, name in enumerate(TARGETS)
    }
    cutoffs["rank"] = float(np.quantile(nested, 0.8))
    return {
        "n": len(at),
        "cohort": cohort,
        "features": FEATURES.copy(),
        "targets": TARGETS.copy(),
        "means": dict(zip(TARGETS, y.mean(axis=0).tolist(), strict=True)),
        "cutoffs": cutoffs,
        "folds": folds,
        "neighbors": _neighbors(x, y),
        "stack": _ridge(oof, net),
        "ablations": {name: _ridge(oof, net, name) for name in TARGETS},
    }


def predict(model: dict, data: pd.DataFrame) -> pd.DataFrame:
    """Score held-out observations only. Missing inputs abstain on every rule."""
    if model["features"] != FEATURES or model["targets"] != TARGETS:
        raise ValueError("Unexpected frozen model columns")
    for name, value in model["cohort"].items():
        if name in data and not data[name].eq(value).fillna(False).all():
            raise ValueError(f"Evaluation {name} differs from training")
    if "at" in data:
        at = data["at"].to_numpy(dtype=float, na_value=np.nan)
        if not np.isfinite(at).all() or (at < SPLIT).any():
            raise ValueError("Evaluation events must follow the training split")
    x = _features(data)
    use = np.isfinite(x).all(axis=1)
    estimates = np.full((len(x), len(TARGETS)), np.nan)
    estimates[use] = _forecast(model["neighbors"], x[use])
    out = {}
    for i, name in enumerate(TARGETS):
        prediction = estimates[:, i]
        threshold = model["cutoffs"][name]
        out["pred_" + name] = prediction
        out["keep_" + name] = (
            prediction <= threshold if name in LOWER_BETTER else prediction >= threshold
        )
        out["pred_drop_" + name] = _expected(model["ablations"][name], estimates)
    joint = _expected(model["stack"], estimates)
    out["pred_joint"] = joint
    out["keep_joint"] = joint > 0
    out["keep_rank"] = joint >= model["cutoffs"]["rank"]
    return pd.DataFrame(out, index=data.index)
