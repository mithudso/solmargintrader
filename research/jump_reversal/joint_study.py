"""Registered, offline comparison of five forecasts and a joint decision.

All returns describe separate fixed stakes. No portfolio or order adapter.
"""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import (
    joint_metrics,
    joint_model,
    joint_paths,
    path_stress,
    risk_validation,
    score,
)
from .prepare import COINS
from .replay import FEATURES, SPLIT

WINDOWS = {
    **risk_validation.WINDOWS,
    "pilot": ("2026-12-20T15:00Z", "2026-12-20T15:10Z"),
    "forward": ("2026-12-20T15:25Z", "2026-12-20T15:40Z"),
}
HISTORY = "20261220T13"
PILOT_SHA = "685830f1f8398e2b4ddab3d2f9f2758f58f6772df401d98af240cc9e310f32ff"
REFERENCE_SHA = "b4f2c0be50ebb2e6c8257702b9d3e1fead52493f01fb2883bdbf1b319140a95a"
KEY = ["period", "symbol", "at"]
OBSERVATIONS = (3, 6)


def _historical(pair):
    root, symbol, observation = pair
    events = joint_paths.build(root, symbol, HISTORY, observation)
    mature = (events["at"] + joint_model.PURGE_MS < SPLIT) & events.period.eq("train")
    model = joint_model.fit(events[mature])
    evaluation = [
        risk_validation.window(events, *bounds).assign(period=name)
        for name, bounds in risk_validation.WINDOWS.items()
    ]
    return model, pd.concat(evaluation, ignore_index=True)


def freeze(path, models):
    """A repeat run may reproduce the fit, never silently replace it."""
    payload = json.dumps(models, sort_keys=True, allow_nan=False).encode()
    digest = hashlib.sha256(payload).hexdigest()
    if path.exists():
        risk_validation.verify(path, digest)
    else:
        with path.open("xb") as stream:
            stream.write(payload)
    return digest


def _capture(root, folder, name, frames):
    start, end = WINDOWS[name]
    if pd.Timestamp(end) > datetime.now(UTC):
        raise ValueError("Observation window is still open")
    until = pd.Timestamp(end).strftime("%Y%m%dT%H%M")
    with risk_validation.forward_snapshot(root, folder, until) as (source, receipt):
        for symbol in COINS:
            for observation in OBSERVATIONS:
                events = joint_paths.build(
                    source, symbol, receipt["end_hour"], observation
                )
                if not events.empty:
                    frame = risk_validation.window(events, start, end)
                    if not frame.empty:
                        frames.append(frame.assign(period=name))
        return receipt


def old_risk(frame, model):
    """Reproduce the frozen three-second risk score without auxiliary feeds."""
    if model["feature_names"] != FEATURES or model["targets"] != score.TARGETS:
        raise ValueError("Unexpected prior model")
    x = frame[FEATURES].to_numpy(float)
    z = np.clip((x - model["mean"]) / model["scale"], -5, 5) - model["offset"]
    y = z @ np.asarray(model["coefficients"]) + model["center"]
    risk = np.clip(y[:, 1], 0, 1)
    if not np.isfinite(risk).all():
        raise ValueError("Nonfinite prior prediction")
    return risk, risk <= model["risk_cutoff"]


def evaluate(data, models, prior):
    """One eligibility mask for every rule within an observation time."""
    if data.duplicated(["symbol", "at", "observation"]).any():
        raise ValueError("Duplicate opportunity")
    use = np.isfinite(data[FEATURES].to_numpy(float)).all(axis=1)
    frames = []
    for (symbol, observation), group in data[use].groupby(["symbol", "observation"]):
        model = models[f"{symbol}-{observation}"]
        estimates = joint_model.predict(model, group)
        for target, value in model["means"].items():
            estimates["mean_" + target] = value
        # Exploratory duration controls only. Derive these from stored training
        # labels without changing the frozen forecasts or entry rules.
        times = np.asarray(model["neighbors"]["y"])[
            :, model["targets"].index("remaining_sec")
        ]
        active = times[times > 0]
        estimates["active_mean"] = np.mean(active) if active.size else np.nan
        estimates["active_median"] = np.median(active) if active.size else np.nan
        if observation == 3:
            risk, keep = old_risk(group, prior[symbol])
            estimates["prior_bust"] = risk
            estimates["keep_old_risk"] = keep
        frames.append(pd.concat([group, estimates], axis=1))
    if not frames:
        raise ValueError("No scorable opportunities")
    return pd.concat(frames, ignore_index=True).sort_values(
        ["observation", "at", "symbol"]
    )


def verify_comparator(frame, reference):
    """Check the exact prior population, payouts and decisions before comparison."""
    old = reference[reference.pred_bust.notna()].copy()
    old["period"] = old.period.replace({"forward": "pilot"})
    new = frame[(frame.observation == 3) & frame.period.ne("forward")]
    old, new = (f.set_index(KEY).sort_index() for f in (old, new))
    if (
        not old.index.equals(new.index)
        or not np.allclose(old.net, new.net, atol=1e-8, rtol=0)
        or not np.allclose(old.pred_bust, new.prior_bust, atol=1e-10, rtol=0)
        or not np.array_equal(old.low_risk, new.keep_old_risk)
    ):
        raise ValueError("Prior comparison failed")


def diagnostics(frame):
    """Path outcomes and forecast errors for still-active jumps, for diagnosis only."""
    mean = risk_validation.mean
    details = []
    for (period, observation), cohort in frame.groupby(["period", "observation"]):
        for symbol in ("pooled", *COINS):
            f = cohort if symbol == "pooled" else cohort[cohort.symbol == symbol]
            active = f[f.remaining_sec > 0]
            touched = f[f.touch_even.astype(bool)]
            details.append(
                {
                    "period": period,
                    "observation": int(observation),
                    "symbol": symbol,
                    "n": len(f),
                    "touches": len(touched),
                    "survived": int((touched.net > 0).sum()),
                    "late_busts": int((f.bust - f.early_bust).sum()),
                    "active": len(active),
                    "capped": int(f.censored.sum()),
                    "active_mean_sec": mean(active.remaining_sec),
                    "active_mae": mean(
                        (active.pred_remaining_sec - active.remaining_sec).abs()
                    ),
                    "active_baseline_mae": mean(
                        (active.mean_remaining_sec - active.remaining_sec).abs()
                    ),
                    "active_mean_mae": mean(
                        (active.active_mean - active.remaining_sec).abs()
                    )
                    if active.active_mean.notna().all()
                    else None,
                    "active_median_mae": mean(
                        (active.active_median - active.remaining_sec).abs()
                    )
                    if active.active_median.notna().all()
                    else None,
                }
            )
    return details


def run(root, prior, risk, output, forward=False):
    risk_validation.verify(prior / "results.json", risk_validation.ORIGINAL)
    risk_validation.verify(risk / "validation.csv.gz", REFERENCE_SHA)
    risk_validation.verify(risk / "forward" / "snapshot.zip", PILOT_SHA)
    old = json.loads((prior / "results.json").read_text())["models"]
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not forward and (output / "snapshot.zip").exists():
        raise ValueError("Use --forward to preserve the sealed evaluation")
    pairs = [(root, symbol, sec) for symbol in COINS for sec in OBSERVATIONS]
    with ProcessPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_historical, pairs))
    models = {
        f"{symbol}-{sec}": model
        for (_, symbol, sec), (model, _) in zip(pairs, results, strict=True)
    }
    sha = freeze(output / "models.json", models)
    print("Frozen paper models", sha, flush=True)
    frames = [frame for _, frame in results]
    receipts = {"pilot": _capture(root, risk / "forward", "pilot", frames)}
    if forward:
        receipts["forward"] = _capture(root, output, "forward", frames)
    raw = pd.concat(frames, ignore_index=True)
    scored = evaluate(raw, models, old)
    verify_comparator(scored, pd.read_csv(risk / "validation.csv.gz"))
    periods = {
        name: {"start": a, "end": b}
        for name, (a, b) in WINDOWS.items()
        if name != "forward" or forward
    }
    summary = {
        "periods": periods,
        "snapshots": receipts,
        "model_sha256": sha,
        "mode": "offline-paper",
        "break_even_bp": path_stress.breakeven_bp(),
        "training": {name: model["n"] for name, model in models.items()},
        "eligible": len(raw),
        "scored": len(scored),
        "diagnostics": diagnostics(scored),
        **joint_metrics.summarize(scored),
    }
    archive = output / "predictions.csv.gz"
    scored.to_csv(archive, index=False, compression={"method": "gzip", "mtime": 0})
    summary["predictions_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "prior", "risk", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--forward",
        action="store_true",
        help="Include the registered 15:25–15:40 UTC paper window",
    )
    result = run(**vars(parser.parse_args()))
    for row in result["rows"]:
        if row["symbol"] == "pooled" and row["name"] == "joint":
            print(
                row["period"],
                row["observation"],
                row["kept"],
                "of",
                row["n"],
                "mean net %",
                row["net"],
            )


if __name__ == "__main__":
    main()
