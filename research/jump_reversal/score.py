"""Fixed chronological comparison. Each signal competes on its own covered events."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .prepare import COINS
from .replay import FEATURES
from .venues import archived_cascade

CONTINUOUS = ("refill", "exhaustion", "divergence", "oi_proxy", "scaled", "forecast")
FORCED = ("cascade", "cascade2", "cascade5", "kraken", "direct")
TARGETS = ["mark_bp", "bust", "net"]


def predict(data):
    """Fit three ridge outputs using early, fully observed events only."""
    use = np.isfinite(data[FEATURES]).all(axis=1)
    train = (data.period == "train") & use
    if train.sum() < 100:
        raise ValueError("At least 100 usable training events required per asset")
    x = data.loc[train, FEATURES].to_numpy()
    mean = x.mean(axis=0)
    scale = np.maximum(x.std(axis=0), 1e-9)
    x = np.clip((x - mean) / scale, -5, 5)
    y = data.loc[train, TARGETS].to_numpy()
    if not np.isfinite(y).all():
        raise ValueError("Missing training outcomes")
    center = y.mean(axis=0)
    offset = x.mean(axis=0)
    x = x - offset
    coefficients = np.linalg.solve(
        x.T @ x + len(x) * 0.05 * np.eye(x.shape[1]), x.T @ (y - center)
    )
    features = np.clip((data[FEATURES].to_numpy() - mean) / scale, -5, 5) - offset
    prediction = features @ coefficients + center
    prediction[~use] = np.nan
    prediction[:, 1] = np.clip(prediction[:, 1], 0, 1)
    for k, name in enumerate(["pred_move", "pred_bust", "forecast"]):
        data[name] = prediction[:, k]
        data["base_" + name] = center[k]
    return {
        "n": len(y),
        "feature_names": FEATURES,
        "targets": TARGETS,
        "center": center.tolist(),
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "offset": offset.tolist(),
        "coefficients": coefficients.tolist(),
    }


def train_gates(data):
    limits = {}
    for name in CONTINUOUS:
        x = data.loc[(data.period == "train") & np.isfinite(data[name]), name]
        limit = float(x.quantile(0.8)) if len(x) >= 100 else None
        limits[name] = {"n": len(x), "q80": limit}
        data["keep_" + name] = False
        if limit is None:
            data[name] = np.nan
        else:
            keep = data[name] >= limit
            data["keep_" + name] = (
                keep if name == "forecast" else keep & (data[name] > 0)
            )
    for name in FORCED:
        data["keep_" + name] = data[name] > 0
    return limits


def checked_reports(base, symbol):
    """Do not turn missing, edited or unverified forced-trade history into zeros."""
    source = base / f"{symbol}.csv.gz"
    windows = base / "coverage.json"
    manifest = json.loads((base / "manifest.json").read_text())
    if base.name == "okx":
        expected = {
            source: manifest["symbols"][symbol]["sha256"],
            windows: manifest["coverage_sha256"],
        }
    else:
        expected = {p: manifest["digests"][p.name] for p in [source, windows]}
    for path, digest in expected.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Changed liquidation input {path.name}")
    return pd.read_csv(source, dtype={"id": str}), json.loads(windows.read_text())[
        symbol
    ]


def attach_reports(data, folder, symbol):
    data["direct"] = data.pop("cascade")
    for stream, name in [("okx", "cascade"), ("kraken", "kraken")]:
        base = folder / stream
        source = base / f"{symbol}.csv.gz"
        lags = (1, 2, 5) if stream == "okx" else (1,)
        for seconds in lags:
            key = name if seconds == 1 else name + str(seconds)
            data[key] = np.nan
        if not source.exists():
            continue
        trades, coverage = checked_reports(base, symbol)
        for seconds in lags:
            key = name if seconds == 1 else name + str(seconds)
            data[key] = archived_cascade(data, trades, coverage, seconds * 1000)


def intervals(df, keep):
    """Paired block bootstrap of selected and baseline means, shared across coins."""
    missing = [None, None]
    if df.loc[keep, "hour"].nunique() < 8:
        return missing, missing
    _, group = np.unique(df.hour, return_inverse=True)
    net = df.net.to_numpy()
    denominator = np.bincount(group)
    hits = np.bincount(group, weights=keep)
    totals = np.bincount(group, weights=net)
    gains = np.bincount(group, weights=np.where(keep, net, 0))
    h = len(hits)
    take = np.random.default_rng(723).integers(h, size=(2000, h))
    ok = hits[take].sum(axis=1) > 0
    take = take[ok]
    avg = gains[take].sum(1) / hits[take].sum(1)
    diff = avg - totals[take].sum(1) / denominator[take].sum(1)
    return tuple(np.quantile(v, [0.025, 0.975]).tolist() for v in [avg, diff])


def evaluate(data, name, symbol, period):
    base = data[np.isfinite(data[name])]
    keep = base["keep_" + name].to_numpy(dtype=bool)
    selected = base[keep]
    ci, delta_ci = intervals(base, keep)
    out = {
        "name": name,
        "symbol": symbol,
        "period": period,
        "eligible": len(base),
        "n": len(selected),
        "ci": ci,
        "delta_ci": delta_ci,
        "baseline": float(base.net.mean()) if len(base) else None,
    }
    for col in ["net", "trend", "slow", "longer", "bust", "retraced"]:
        factor = 100 if col in ("bust", "retraced") else 1
        out[col] = float(selected[col].mean()) * factor if len(selected) else None
    out["delta"] = out["net"] - out["baseline"] if len(selected) else None
    out["asset_matched_delta"] = out["delta"]
    if symbol == "pooled" and len(selected):
        matched = selected.symbol.map(base.groupby("symbol").net.mean())
        out["asset_matched_delta"] = float((selected.net - matched).mean())
    out["win"] = float((selected.net > 0).mean() * 100) if len(selected) else None
    out["median"] = float(selected.net.median()) if len(selected) else None
    out["hours"] = int(selected.hour.nunique())
    out["per_opportunity"] = (
        float(selected.net.sum() / len(base)) if len(base) else None
    )
    return out


def errors(data, symbol, period):
    test = data[np.isfinite(data.forecast)]
    positive = test[test.forecast > 0]
    out = {
        "symbol": symbol,
        "period": period,
        "n": len(test),
        "positive": len(positive),
        "positive_net": float(positive.net.mean()) if len(positive) else None,
    }
    for prefix in ["", "base_"]:
        error = test.mark_bp - test[prefix + "pred_move"]
        out[prefix + "rmse"] = float(np.sqrt((error**2).mean())) if len(test) else None
        out[prefix + "mae"] = float(error.abs().mean()) if len(test) else None
        out[prefix + "brier"] = (
            float(((test.bust - test[prefix + "pred_bust"]) ** 2).mean())
            if len(test)
            else None
        )
    if len(test):
        # Exploratory risk-only screen, using the bottom fifth of early
        # model scores. Keep this separate from the original return ranking.
        low = test[test.low_risk]
        out["low_risk_n"] = len(low)
        out["low_risk_bust"] = float(low.bust.mean() * 100) if len(low) else None
        out["low_risk_net"] = float(low.net.mean()) if len(low) else None
        out["all_bust"] = float(test.bust.mean() * 100)
        block = test[["hour"]].copy()
        block["net"] = (test.bust - test.pred_bust) ** 2 - (
            test.bust - test.base_pred_bust
        ) ** 2
        out["brier_delta_ci"] = intervals(block, np.ones(len(block), dtype=bool))[0]
        block["net"] = (test.mark_bp - test.pred_move).abs() - (
            test.mark_bp - test.base_pred_move
        ).abs()
        out["mae_delta_ci"] = intervals(block, np.ones(len(block), dtype=bool))[0]
    return out


def score(folder: Path):
    sample = json.loads((folder / "sample.json").read_text())
    results = {
        "sample": sample,
        "models": {},
        "limits": {},
        "rows": [],
        "predictions": [],
    }
    frames = []
    for symbol in COINS:
        file = folder / f"{symbol}.csv.gz"
        if (
            hashlib.sha256(file.read_bytes()).hexdigest()
            != sample["assets"][symbol]["sha256"]
        ):
            raise ValueError("Changed event tape")
        df = pd.read_csv(file)
        if (
            not df.symbol.eq(symbol).all()
            or not df["at"].diff().dropna().ge(60000).all()
        ):
            raise ValueError("Wrong asset or overlapping signals")
        attach_reports(df, folder, symbol)
        results["models"][symbol] = predict(df)
        cutoff = float(df.loc[df.period == "train", "pred_bust"].quantile(0.2))
        results["models"][symbol]["risk_cutoff"] = cutoff
        df["low_risk"] = df.pred_bust <= cutoff
        results["limits"][symbol] = train_gates(df)
        frames.append(df)
    all_data = pd.concat(frames, ignore_index=True)
    for period in ["later", "extra"]:
        test = all_data[all_data.period == period]
        for symbol in ["pooled", *COINS]:
            group = test if symbol == "pooled" else test[test.symbol == symbol]
            results["predictions"].append(errors(group, symbol, period))
            for name in (*CONTINUOUS, *FORCED):
                results["rows"].append(evaluate(group, name, symbol, period))
    all_data.to_csv(
        folder / "decisions.csv.gz",
        index=False,
        compression={"method": "gzip", "mtime": 0},
    )
    (folder / "results.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n"
    )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    for row in score(parser.parse_args().folder)["rows"]:
        if row["period"] == "later" and row["symbol"] == "pooled":
            print(row["name"], row["eligible"], row["n"], row["net"], row["ci"])
