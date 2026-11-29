"""Chart shapes on one-second bars: what followed each shape over 5, 10, 15, 20, 30 and 60 seconds.

The owner asked (2026-11-29) for the shape-aware study's "graph shape" analysis (shape_study.detect_shapes; research/
papers/SHAPE-AWARE-SPOT.md) on the 1s scalp window's timeframes. This labels every second of the recorded Jupiter
oracle bars with the shape of the last W seconds, for each W, and counts how often price was higher W seconds later.

It also writes the parity fixture that checks the window's JavaScript port (extension/src/1000x/scalp-shapes.js)
against this detector, and the recorded rates the window quotes beside each label.

Every figure is a count over recorded prices. Seconds overlap, so error bars count each 30 seconds as one observation.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from research import scalp_1s_study as S
from research import shape_study as Z

WINDOWS = (5, 10, 15, 20, 30, 60)
BLOCK_S = 30
MIN_INDEPENDENT = 30
FIXTURE_POINTS = 40


def labels(fr: dict, window: int) -> np.ndarray:
    frame = pd.DataFrame(
        {
            "timestamp": fr["time"],
            "high": fr["high"],
            "low": fr["low"],
            "close": fr["close"],
        }
    )
    shapes = Z.detect_shapes(frame, window, min_window=5)["shape"].to_numpy()
    # The window's port needs one bar before the window for the one-bar noise; the first full value is at index window.
    shapes[:window] = "unknown"
    return shapes


def tally(frames, window: int, lo=0.0, hi=1.0, span=None) -> dict:
    rows: dict = {}
    for group, fr in frames:
        if fr["close"].size <= window + 1:
            continue
        shape = labels(fr, window)
        close, time = fr["close"], fr["time"]
        n = close.size
        if span is not None:
            a = span[0] + lo * (span[1] - span[0])
            b = span[0] + hi * (span[1] - span[0])
            inside = (time >= a) & (time + window < b)
        else:
            inside = np.ones(n, dtype=bool)
        for t in range(window, n - window):
            if not inside[t] or shape[t] == "unknown":
                continue
            move = (close[t + window] / close[t] - 1.0) * 1e4
            row = rows.setdefault(
                shape[t], {"n": 0, "up": 0, "down": 0, "bp": 0.0, "blocks": set()}
            )
            row["n"] += 1
            row["up"] += int(move > 0)
            row["down"] += int(move < 0)
            row["bp"] += move
            row["blocks"].add((group, int(time[t]) // BLOCK_S))
    total = sum(row["n"] for row in rows.values())
    out = {}
    for shape, row in sorted(rows.items()):
        decided = row["up"] + row["down"]
        independent = len(row["blocks"])
        out[shape] = {
            "n": row["n"],
            "share": row["n"] / total if total else None,
            "up": row["up"] / decided if decided else None,
            "bp": row["bp"] / row["n"],
            "independent": independent,
            "se": math.sqrt(0.25 / independent) if independent else None,
        }
    return out


def fixture(frames) -> dict:
    """Recorded bars and the detector's label at chosen seconds, for the JavaScript parity test."""
    _group, fr = max(frames, key=lambda item: item[1]["close"].size)
    take = min(fr["close"].size, 400)
    bars = [
        {
            "time": int(fr["time"][i]),
            "high": float(fr["high"][i]),
            "low": float(fr["low"][i]),
            "close": float(fr["close"][i]),
        }
        for i in range(take)
    ]
    cut = {key: fr[key][:take] for key in ("time", "high", "low", "close")}
    points = []
    for window in WINDOWS:
        shape = labels(cut, window)
        idx = np.linspace(window + 1, take - 1, FIXTURE_POINTS).astype(int)
        points += [
            {"window": window, "index": int(i), "shape": str(shape[i])} for i in idx
        ]
    return {"bars": bars, "points": points}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--base", type=Path, help="folder of hourly dual-quote captures"
    )
    parser.add_argument(
        "--live",
        type=Path,
        action="append",
        default=[],
        help="a live tick recording; repeatable",
    )
    parser.add_argument("--out", type=Path, required=True, help="summary JSON to write")
    parser.add_argument("--js", type=Path, help="the window's data module to write")
    parser.add_argument("--fixture", type=Path, help="the parity fixture to write")
    args = parser.parse_args(argv)
    summary = {
        "windows": list(WINDOWS),
        "block_s": BLOCK_S,
        "min_independent": MIN_INDEPENDENT,
        "horizon": "the same seconds as the window",
        "sets": {},
    }
    base_frames = []
    if args.base:
        base = {a: S.frames(t) for a, t in S.read_base(args.base).items()}
        base_frames = [(g, fr) for g, frs in enumerate(base.values()) for fr in frs]
        flat = [fr for _, fr in base_frames]
        span = (min(fr["time"][0] for fr in flat), max(fr["time"][-1] for fr in flat))
        summary["inputs"] = S.input_receipt(args.base, None)
        for name, (lo, hi) in {
            "base": (0.0, 1.0),
            "base_first_60pct": (0.0, S.SPLIT[0]),
            "base_after_60pct": (S.SPLIT[0], 1.0),
        }.items():
            summary["sets"][name] = {
                str(w): tally(base_frames, w, lo, hi, span) for w in WINDOWS
            }
    live_frames = []
    for path in args.live:
        live = {a: S.frames(t) for a, t in S.read_live(path).items()}
        frames = [(g, fr) for g, frs in enumerate(live.values()) for fr in frs]
        live_frames += frames
        summary["sets"][path.name] = {str(w): tally(frames, w) for w in WINDOWS}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(summary, indent=1, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    if args.js and "base" in summary["sets"]:
        data = {
            "version": 1,
            "windows": list(WINDOWS),
            "min_independent": MIN_INDEPENDENT,
            "source": "research/json/scalp-1s-shapes-20261129/summary.json (base recording, whole)",
            "measured": {
                w: {
                    shape: {
                        key: (
                            round(row[key], 4)
                            if isinstance(row[key], float)
                            else row[key]
                        )
                        for key in ("share", "up", "bp", "independent")
                    }
                    for shape, row in rows.items()
                }
                for w, rows in summary["sets"]["base"].items()
            },
        }
        args.js.write_text(
            "// Generated by research/scripts/scalp_1s_shapes.py. Do not edit by hand.\n"
            f"export const SCALP_SHAPES = Object.freeze({json.dumps(data, sort_keys=True)});\n",
            encoding="utf-8",
        )
    if args.fixture and (live_frames or base_frames):
        args.fixture.write_text(
            json.dumps(fixture(live_frames or base_frames)) + "\n", encoding="utf-8"
        )
    print(json.dumps({"written": str(args.out), "sets": sorted(summary["sets"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
