"""One-day ZEC touch-flow proxy. Fit before noon relative to capture start."""

import io
import json

import numpy as np

from .microstructure_study import ARCHIVE, MANIFEST, NS, _verified


def flow(touch):
    """Signed best-quote changes divided by total size across both snapshots."""
    price, size = touch[:, :, 0], touch[:, :, 1]
    change = np.diff(price, axis=0) * np.array([1, -1])
    net = np.where(change >= 0, size[1:], 0) - np.where(change <= 0, size[:-1], 0)
    return (net[:, 0] - net[:, 1]) / (size[1:] + size[:-1]).sum(axis=1)


def run():
    manifest = json.loads(MANIFEST.read_bytes())
    info = json.loads(_verified(ARCHIVE, "capture.json", manifest))
    with np.load(
        io.BytesIO(_verified(ARCHIVE, "tape.npz", manifest)), allow_pickle=False
    ) as tape:
        t = tape["quote_ns"]
        q = tape["books"][:, :, 0, :]
    if (
        np.any(np.diff(t) <= 0)
        or not np.isfinite(q).all()
        or np.any(q <= 0)
        or np.any(q[:, 0, 0] >= q[:, 1, 0])
    ):
        raise ValueError("invalid top of book")
    mid = q[:, :, 0].mean(axis=1)
    x = flow(q)
    split = (info["start_ns"] + info["end_ns"]) // 2
    trains, tests = [], []
    for clock in range(info["start_ns"], info["end_ns"] - 40 * NS + 1, 40 * NS):
        i = int(t.searchsorted(clock))
        if not 0 < i < len(t) or t[i] - clock > 2 * NS:
            continue
        j = int(t.searchsorted(t[i] + 5 * NS))
        if (
            j >= len(t)
            or t[j] - t[i] > 7 * NS
            or np.diff(t[i - 1 : j + 1]).max() > 2 * NS
        ):
            continue
        if any(a <= t[j] and b >= t[i - 1] for a, b, _ in info["gaps"]):
            continue
        pair = (x[i - 1], 10000 * (mid[j] / mid[i] - 1))
        if t[j] < split:
            trains.append(pair)
        elif t[i - 1] >= split:
            tests.append(pair)
    a, b = np.array(trains).T
    c, d = np.array(tests).T
    if not a @ a:
        raise ValueError("no flow variation")
    beta = float((a @ b) / (a @ a))
    return {
        "sha256": manifest["artifacts"]["tape.npz"],
        "train": len(a),
        "test": len(c),
        "slope_bp": beta,
        "mid_mae_bp": float(np.abs(d).mean()),
        "flow_mae_bp": float(np.abs(d - beta * c).mean()),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
