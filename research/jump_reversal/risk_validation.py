"""Test a frozen risk screen against six reversal rules. No trading interface."""

import argparse
import gzip
import hashlib
import json
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import path_stress, prepare, score
from .replay import FEATURES
from .seal import HOUR, STREAMS, seal

# Bind the original decisions and coefficients before opening any new outcomes.
ORIGINAL = "f081f48a303f961c585c31d2cdac7f799c28d0e7919d630f2b14839532598496"
DECISIONS = "c86f6ef0595051f1f968cbe3101b4b1e4c12545b98a8592e0aa19aa75626ca3f"
RULES = (
    "all",
    "refill",
    "exhaustion",
    "divergence",
    "cascade",
    "scaled",
    "forecast",
    "kraken",
)
WINDOWS = {
    "historical": ("2026-12-18T00:00Z", "2026-12-20T08:00Z"),
    "later": ("2026-12-20T10:00Z", "2026-12-20T14:00Z"),
}
FORWARD_START = "20261220T15"
STRESS = ("net_fast", "net_slow", "net_cost", "net_slip", "net_no_flat", "net_gross")


def verify(path, expected):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError(f"Changed input {path.name}")


def apply_frozen(data, model, limits):
    """Predict only from information observed by decision time. Never refit."""
    if model["feature_names"] != FEATURES or model["targets"] != score.TARGETS:
        raise ValueError("Unexpected frozen model")
    raw = data[FEATURES].to_numpy(float)
    use = np.isfinite(raw).all(axis=1)
    x = np.clip((raw - model["mean"]) / model["scale"], -5, 5) - model["offset"]
    y = x @ np.asarray(model["coefficients"]) + model["center"]
    if not np.isfinite(y[use]).all():
        raise ValueError("Invalid prediction")
    y[~use] = np.nan
    data["pred_move"] = y[:, 0]
    data["base_pred_move"] = float(model["center"][0])
    data["pred_bust"] = np.clip(y[:, 1], 0, 1)
    data["base_pred_bust"] = float(model["center"][1])
    data["forecast"] = y[:, 2]
    data["base_forecast"] = float(model["center"][2])
    data["low_risk"] = data.pred_bust <= model["risk_cutoff"]
    for name in RULES:
        if name == "all":
            keep = np.ones(len(data), dtype=bool)
        elif name in ("cascade", "kraken"):
            keep = data[name] > 0
        else:
            threshold = limits[name]["q80"]
            if threshold is None or not np.isfinite(threshold):
                raise ValueError(f"No frozen threshold for {name}")
            keep = data[name] >= threshold
            if name != "forecast":
                keep &= data[name] > 0
        data["keep_" + name] = keep if name == "all" else keep & np.isfinite(data[name])


def window(data, start, end):
    """Exclude warm-up data and events lacking a full minute inside the cohort."""
    lo, hi = [pd.Timestamp(t).value // 1_000_000 for t in [start, end]]
    return data[
        (data["at"] >= lo) & (data["at"] + 60_000 < hi) & (data.close_at < hi)
    ].copy()


def compare_history(history, model, limits):
    copy = history.copy()
    apply_frozen(copy, model, limits)
    for name in [
        "forecast",
        "base_forecast",
        "pred_move",
        "base_pred_move",
        "pred_bust",
        "base_pred_bust",
        "low_risk",
        *["keep_" + s for s in RULES if s != "all"],
    ]:
        if not np.allclose(
            history[name], copy[name], rtol=1e-11, atol=1e-11, equal_nan=True
        ):
            raise ValueError(f"Frozen replay drift in {name}")
    return copy


def block_ci(frame, values):
    """Paired percentile interval on the SAME original signals, cash included."""
    if frame.hour.nunique() < 8:
        return [None, None]
    block = frame[["hour"]].copy()
    block["net"] = np.asarray(values)
    return score.intervals(block, np.ones(len(block), dtype=bool))[0]


def mean(series):
    return float(series.mean()) if len(series) else None


def pct(series):
    return 100.0 * float(series.mean()) if len(series) else None


def summarize(data, period, symbol, name):
    original = data[data["keep_" + name]]
    f = original[np.isfinite(original.pred_bust)]
    accepted = f[f.low_risk]
    skipped = f[~f.low_risk]
    cash = f.net.where(f.low_risk, 0.0)
    risk_error = (f.pred_bust - f.bust) ** 2
    prior_error = (f.base_pred_bust - f.bust) ** 2
    right = f.mark_bp > 0
    available = len(data) if name == "all" else int(np.isfinite(data[name]).sum())
    row = {
        "period": period,
        "symbol": symbol,
        "name": name,
        "events": len(data),
        "available": available,
        "n": len(f),
        "kept": len(accepted),
        "missing": len(original) - len(f),
        "hours": int(f.hour.nunique()),
        "base": mean(f.net),
        "exit_mae_bp": mean((f.pred_move - f.mark_bp).abs()),
        "base_exit_mae_bp": mean((f.base_pred_move - f.mark_bp).abs()),
        "positive_forecast_count": int((f.forecast > 0).sum()),
        "positive_forecast_net": mean(f.loc[f.forecast > 0, "net"]),
        "net": mean(accepted.net),
        "rejected": mean(skipped.net),
        "per_signal": mean(cash),
        "delta": mean(cash - f.net),
        "ci": block_ci(f, cash - f.net),
        "bust": pct(f.bust),
        "low_bust": pct(accepted.bust),
        "win": pct(f.net > 0),
        "low_win": pct(accepted.net > 0),
        "forecast_risk": pct(f.pred_bust),
        "brier": mean(risk_error),
        "base_brier": mean(prior_error),
        "brier_ci": block_ci(f, risk_error - prior_error),
        "touch_pct": pct(f.touch_even),
        "right_way": int(right.sum()),
        "profitable": int((f.net > 0).sum()),
        "too_small": int((right & (f.bust == 0) & (f.net <= 0)).sum()),
        "busted_before_exit": int((right & (f.bust == 1)).sum()),
        "mae_bp": mean(f.mae_bp),
        "mfe_bp": mean(f.mfe_bp),
        "median_bust_sec": float(f.seconds_to_bust.median()) if f.bust.any() else None,
        "cash_return": 0.0,
        "calibration": [],
        "accepted_stress": {},
    }
    # Secondary control after observing the first extension. The expected
    # mean under random thinning is exact, with the selected count per asset.
    # This is a retrospective comparator, not an implementable selection rule.
    benchmark = accepted.symbol.map(f.groupby("symbol").net.mean())
    row["random_matched_net"] = mean(benchmark)
    row["selection_edge"] = mean(accepted.net - benchmark)
    for key in STRESS:
        row[key] = mean(f[key])
        row["accepted_stress"][key] = mean(accepted[key])
    # Fixed bins include p=1. No outcome-defined quantile boundaries.
    for lo, hi in zip((0, 0.1, 0.2, 0.3, 0.5), (0.1, 0.2, 0.3, 0.5, 1.0), strict=True):
        bin_rows = f[
            (f.pred_bust >= lo)
            & ((f.pred_bust < hi) if hi < 1 else (f.pred_bust <= hi))
        ]
        row["calibration"].append(
            {
                "lo": lo,
                "hi": hi,
                "n": len(bin_rows),
                "expected": pct(bin_rows.pred_bust),
                "actual": pct(bin_rows.bust),
            }
        )
    return row


def new_events(source, folder, symbol, model, limits, bounds):
    df = window(pd.read_csv(source), *bounds)
    if not df.symbol.eq(symbol).all() or not df["at"].diff().dropna().ge(60_000).all():
        raise ValueError("Wrong asset or overlapping events")
    score.attach_reports(df, folder, symbol)
    apply_frozen(df, model, limits)
    return df


def summarize_cohorts(frame, windows):
    rows = []
    for period in windows:
        group = frame[frame.period == period]
        for symbol in ("pooled", *prepare.COINS):
            part = group if symbol == "pooled" else group[group.symbol == symbol]
            for name in RULES:
                rows.append(summarize(part, period, symbol, name))
    return rows


def read_snapshot(bundle, snapshot, until):
    """Only accept the exact ordered census of public shards that seal writes."""
    hour = datetime.strptime(FORWARD_START, "%Y%m%dT%H").replace(tzinfo=UTC) - HOUR
    end = datetime.strptime(until, "%Y%m%dT%H%M").replace(tzinfo=UTC)
    if not hour + HOUR < end <= datetime.now(UTC):
        raise ValueError("Invalid forward window")
    digest = hashlib.sha256()
    expected = ["receipt.json"]
    count = 0
    with ZipFile(bundle) as z:
        receipt = json.loads(z.read("receipt.json"))
        if receipt["start"] != FORWARD_START or receipt["until"] != until:
            raise ValueError("Forward cutoff mismatch")
        while hour < end:
            for symbol in prepare.COINS:
                for stream in STREAMS:
                    name = f"{symbol}/{stream}/{hour:%Y-%m-%d}/{symbol}-{stream}-{hour:%Y%m%dT%H}.jsonl.gz"
                    expected.append(name)
                    target = snapshot / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    material = z.read(name)
                    with target.open("xb") as dest:
                        dest.write(material)
                    with gzip.open(target, "rb") as records:
                        count += sum(1 for _ in records)
                    digest.update(
                        f"{hashlib.sha256(material).hexdigest()}  {name}\n".encode()
                    )
            hour += HOUR
        if (
            sorted(z.namelist()) != sorted(expected)
            or receipt["shards"] != len(expected) - 1
            or receipt["rows"] != count
            or receipt["end_hour"] != (hour - HOUR).strftime("%Y%m%dT%H")
            or receipt["sha256"] != digest.hexdigest()
        ):
            raise ValueError("Forward snapshot integrity failure")
    return receipt


@contextmanager
def forward_snapshot(root, folder, until):
    """Seal an append-only prefix once, then require identical archived input."""
    bundle = folder / "snapshot.zip"
    with TemporaryDirectory() as temp:
        snapshot = Path(temp) / "snapshot"
        if not bundle.exists():
            raw = Path(temp) / "raw"
            receipt = seal(root, raw, FORWARD_START, until)
            with ZipFile(bundle, "x") as z:
                z.writestr("receipt.json", json.dumps(receipt, sort_keys=True))
                for path in sorted(raw.rglob("*.jsonl.gz")):
                    z.write(path, path.relative_to(raw).as_posix())
        receipt = read_snapshot(bundle, snapshot, until)
        yield snapshot, receipt


def run(root, prior, folder, until=None):
    verify(prior / "results.json", ORIGINAL)
    verify(prior / "decisions.csv.gz", DECISIONS)
    saved = json.loads((prior / "results.json").read_text())
    earlier = pd.read_csv(prior / "decisions.csv.gz")
    sample = json.loads((folder / "sample.json").read_text())
    if sample["end_hour"] != "20261220T13":
        raise ValueError("Expected evaluation tape through the 13 UTC shard")
    windows = WINDOWS.copy()
    frames = []
    for symbol in prepare.COINS:
        model, limits = saved["models"][symbol], saved["limits"][symbol]
        source = folder / f"{symbol}.csv.gz"
        verify(source, sample["assets"][symbol]["sha256"])
        old = earlier[(earlier.symbol == symbol) & (earlier.period == "later")]
        past = compare_history(window(old, *windows["historical"]), model, limits)
        later = new_events(source, folder, symbol, model, limits, windows["later"])
        combined = pd.concat(
            [past.assign(period="historical"), later.assign(period="later")],
            ignore_index=True,
        )
        stress = path_stress.augment(root, symbol, combined, sample["end_hour"])
        frames.append(pd.concat([combined, stress], axis=1))
    receipt = None
    if until:
        forward = folder / "forward"
        forward.mkdir(mode=0o700, exist_ok=True)
        end = datetime.strptime(until, "%Y%m%dT%H%M").replace(tzinfo=UTC)
        windows["forward"] = ("2026-12-20T15:00Z", end.strftime("%Y-%m-%dT%H:%MZ"))
        with forward_snapshot(root, forward, until) as (snapshot, receipt):
            for symbol in prepare.COINS:
                hour = receipt["end_hour"]
                _, stats = prepare.extract(
                    (snapshot, symbol, hour, snapshot), allow_quiet=True
                )
                if not stats["usable"]:
                    continue
                frame = new_events(
                    snapshot / f"{symbol}.csv.gz",
                    forward,
                    symbol,
                    saved["models"][symbol],
                    saved["limits"][symbol],
                    windows["forward"],
                )
                stress = path_stress.augment(snapshot, symbol, frame, hour)
                frames.append(
                    pd.concat([frame.assign(period="forward"), stress], axis=1)
                )
    frame = pd.concat(frames, ignore_index=True)
    if frame.duplicated(["symbol", "at"]).any():
        raise ValueError("Repeated event")
    output = {
        "periods": {p: {"start": a, "end": b} for p, (a, b) in windows.items()},
        "rows": summarize_cohorts(frame, windows),
        "breakeven_bp": path_stress.breakeven_bp(),
        "forward": receipt,
        "frozen_model_sha256": ORIGINAL,
        "prior_decisions_sha256": DECISIONS,
        "input_digests": {
            str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
            for part in (["", "forward"] if until else [""])
            for name in (
                "sample.json",
                "okx/manifest.json",
                "kraken/manifest.json",
                "snapshot.zip",
            )
            if (path := folder / part / name).is_file()
        },
    }
    encoded = json.dumps(output, allow_nan=False, indent=2)
    frame.to_csv(
        folder / "validation.csv.gz",
        index=False,
        compression={"method": "gzip", "mtime": 0},
    )
    (folder / "summary.json").write_text(encoded + "\n")
    for row in output["rows"]:
        if row["symbol"] == "pooled":
            print(
                row["period"],
                row["name"],
                row["n"],
                row["kept"],
                row["base"],
                row["net"],
                row["per_signal"],
            )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("archive", "prior", "study"):
        p.add_argument(key, type=Path)
    p.add_argument(
        "--until",
        help="Include a sealed post-freeze sample, exclusive UTC YYYYMMDDTHHMM",
    )
    args = p.parse_args()
    run(args.archive, args.prior, args.study, args.until)


if __name__ == "__main__":
    main()
