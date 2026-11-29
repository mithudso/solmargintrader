"""The signal shadow by context: does the slope before a strong call, or the shape it comes out of, change how long
and how strongly price keeps going its way?

The owner's questions (2026-11-29): with a strong or Very strong call, if the slope before it was in its favour, does the
shadow last longer than if it was against it? If the chart is a V and price is in its last third, does that change how a
strong buy or sell performs? What about both together?

Builds on scalp_1s_shadow.py (the onsets of the window's strong call, replayed without look-ahead, and the signed move
after each at 18 lags, from the call and from a 5 second entry) and adds, for each onset, what the bars up to it show:

- slopes: the least-squares slope of the closes over the trailing 10, 30 and 60 seconds (the window's slope ladder),
  and over the 30 seconds that ended 10 seconds before the call (the trend the signal came out of). Each is with the
  call, against it, or flat.
- shapes: shape_study.detect_shapes over the trailing 10, 30 and 60 seconds, with where the last close sits in that
  window's range. "V late" is a V rebound with price back in the top third of its range for an up call, or an inverted V
  with price in the bottom third for a down call: the V's last third, its move after the turn nearly done.
- Very strong: as the window defines it but without the crowd, which the recordings do not hold: a strong call with
  the 5 and 10 second slopes and the 30 second shape all pointing its way.

Every figure is a count over recorded prices. Nothing trades or reads the network. Seconds overlap, so error bars count
each 30 seconds of onsets as one observation.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from research import scalp_1s_experiments as X
from research import scalp_1s_features as F
from research import scalp_1s_shadow as H
from research import scalp_1s_study as S
from research import shape_study as Z

SLOPE_WINDOWS = (5, 10, 30, 60)
PRIOR = (40, 10)  # the 30 seconds from 40 to 10 seconds before the call
SHAPE_WINDOWS = (10, 30, 60)
UP_SHAPES = {"trend_up", "v_rebound", "bowl"}
DOWN_SHAPES = {"trend_down", "inverted_v", "cap"}
SUMMARY_LAGS = (5, 10, 30, 60)
ENTRY_LAGS = (10, 30)
MIN_INDEPENDENT = 30


def slope_sign(close: np.ndarray, end: int, window: int) -> int:
    """Sign of the least-squares slope of close[end - window + 1 .. end]; 0 when flat or out of range."""
    start = end - window + 1
    if start < 0 or end >= close.size:
        return 0
    y = close[start : end + 1]
    x = np.arange(window) - (window - 1) / 2
    slope = float(np.dot(x, y - y.mean()) / np.dot(x, x)) / y[-1] * 1e4
    return 1 if slope > 1e-9 else -1 if slope < -1e-9 else 0


def shape_frame(fr: dict, window: int) -> pd.DataFrame | None:
    if fr["close"].size <= window + 1:
        return None
    frame = pd.DataFrame(
        {
            "timestamp": fr["time"],
            "high": fr["high"],
            "low": fr["low"],
            "close": fr["close"],
        }
    )
    out = Z.detect_shapes(frame, window, min_window=5)[
        ["shape", "range_position"]
    ].copy()
    out.loc[: window - 1, "shape"] = "unknown"
    return out


def relation(sign: int, side: int) -> str:
    return "flat" if sign == 0 else "with" if sign == side else "against"


def shape_class(shape: str, position: float, side: int) -> str:
    """Where this shape stands against a call of this side, with the V's third for the two V shapes."""
    if shape in ("unknown", "range", "compression"):
        return "neutral"
    own_v, other_v = (
        ("v_rebound", "inverted_v") if side > 0 else ("inverted_v", "v_rebound")
    )
    third = (
        "late"
        if (position > 2 / 3 if side > 0 else position < 1 / 3)
        else "early"
        if (position < 1 / 3 if side > 0 else position > 2 / 3)
        else "middle"
    )
    if shape == own_v:
        return f"v_{third}"
    if shape == other_v:
        return "v_against"
    return "with" if (shape in UP_SHAPES) == (side > 0) else "against"


def collect(series, frames, lo=0.0, hi=1.0, span=None) -> list:
    """Every strong onset in the slice, with its context and its signed moves on both clocks."""
    out = []
    for row, fr in zip(series, frames):
        score = row["weighted"]
        direction = np.where(
            row["ready"] & (np.abs(score) >= X.WEIGHTED_STRONG), np.sign(score), 0.0
        )
        inside = X._window(
            {"time": fr["time"]}, max(H.LAGS) + H.ENTRY_DELAY_S, lo, hi, span
        )
        close = fr["close"]
        shapes = {w: shape_frame(fr, w) for w in SHAPE_WINDOWS}
        for t, side, position in H.onsets(direction):
            if not inside[t]:
                continue
            slopes = {w: relation(slope_sign(close, t, w), side) for w in SLOPE_WINDOWS}
            slopes["prior"] = relation(
                slope_sign(close, t - PRIOR[1], PRIOR[0] - PRIOR[1]), side
            )
            shape = {}
            for w, frame in shapes.items():
                if frame is None:
                    shape[w] = "neutral"
                else:
                    shape[w] = shape_class(
                        frame["shape"].iat[t],
                        float(frame["range_position"].iat[t]),
                        side,
                    )
            very = (
                slopes[5] == "with"
                and slopes[10] == "with"
                and shape[30] in ("with", "v_early", "v_middle", "v_late")
            )
            out.append(
                {
                    "block": (row["group"], int(fr["time"][t]) // H.BLOCK_S),
                    "streak": position,
                    "slope": slopes,
                    "shape": shape,
                    "very": very,
                    "call": H.signed_moves(close, t, side, 0),
                    "entry": H.signed_moves(close, t, side, H.ENTRY_DELAY_S),
                }
            )
    return out


def aligned(s: str) -> bool:
    return s in ("with", "v_early", "v_middle", "v_late")


def shape_is(window: int, cls: str):
    """A test for one shape class at one window, with both bound now."""

    def test(onset: dict) -> bool:
        return onset["shape"][window] == cls

    return test


CONDITIONS = (
    ("all strong", lambda o: True),
    ("Very strong (no crowd)", lambda o: o["very"]),
    ("strong, not Very strong", lambda o: not o["very"]),
    ("10 s slope with", lambda o: o["slope"][10] == "with"),
    ("10 s slope against", lambda o: o["slope"][10] == "against"),
    ("30 s slope with", lambda o: o["slope"][30] == "with"),
    ("30 s slope against", lambda o: o["slope"][30] == "against"),
    ("60 s slope with", lambda o: o["slope"][60] == "with"),
    ("60 s slope against", lambda o: o["slope"][60] == "against"),
    ("prior 30 s (ended 10 s before) with", lambda o: o["slope"]["prior"] == "with"),
    (
        "prior 30 s (ended 10 s before) against",
        lambda o: o["slope"]["prior"] == "against",
    ),
    *[
        (
            f"{w} s shape: {label}",
            shape_is(w, cls),
        )
        for w in SHAPE_WINDOWS
        for label, cls in (
            ("V in its last third", "v_late"),
            ("V, middle third", "v_middle"),
            ("V, first third", "v_early"),
            ("V the other way", "v_against"),
            ("other shape with", "with"),
            ("other shape against", "against"),
            ("range or compression", "neutral"),
        )
    ],
    (
        "V in its last third at 10, 30 or 60 s",
        lambda o: "v_late" in o["shape"].values(),
    ),
    (
        "60 s slope with + 30 s shape with the call",
        lambda o: o["slope"][60] == "with" and aligned(o["shape"][30]),
    ),
    (
        "60 s slope against + 30 s shape with the call",
        lambda o: o["slope"][60] == "against" and aligned(o["shape"][30]),
    ),
    (
        "60 s slope with + V in its last third (any window)",
        lambda o: o["slope"][60] == "with" and "v_late" in o["shape"].values(),
    ),
    (
        "60 s slope against + V in its last third (any window)",
        lambda o: o["slope"][60] == "against" and "v_late" in o["shape"].values(),
    ),
    (
        "prior slope against + V in its last third (any window)",
        lambda o: o["slope"]["prior"] == "against" and "v_late" in o["shape"].values(),
    ),
    ("Very strong + 60 s slope with", lambda o: o["very"] and o["slope"][60] == "with"),
    (
        "Very strong + 60 s slope against",
        lambda o: o["very"] and o["slope"][60] == "against",
    ),
)


def curve(onsets: list, clock: str) -> list:
    rows = []
    for lag in H.LAGS:
        moves = np.array([o[clock][lag] for o in onsets if lag in o[clock]])
        blocks = len({o["block"] for o in onsets if lag in o[clock]})
        if moves.size < MIN_INDEPENDENT:
            rows.append({"lag_s": lag, "n": int(moves.size)})
            continue
        up, down = int((moves > 0).sum()), int((moves < 0).sum())
        rows.append(
            {
                "lag_s": lag,
                "n": int(moves.size),
                "independent": blocks,
                "with_call": up / (up + down) if up + down else None,
                "se": math.sqrt(0.25 / max(blocks, 1)),
                "mean_bp": float(moves.mean()),
                "mean_se_bp": float(moves.std(ddof=1) / math.sqrt(max(blocks, 1)))
                if moves.size > 1
                else None,
            }
        )
    return rows


def conditions(onsets: list) -> dict:
    out = {}
    for name, test in CONDITIONS:
        chosen = [o for o in onsets if test(o)]
        independent = len({o["block"] for o in chosen})
        entry = {"n": len(chosen), "independent": independent}
        if independent >= MIN_INDEPENDENT:
            for clock in ("call", "entry"):
                rows = curve(chosen, clock)
                entry[clock] = {"curve": rows, **H.summarize(rows)}
        out[name] = entry
    return out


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
    args = parser.parse_args(argv)
    slot_ids = [F.TILE_VARIANTS[key] for key, _, _ in S.TILES]
    summary = {
        "question": "Does the slope before a strong call, or the shape it comes out of, change its shadow?",
        "slope_windows_s": list(SLOPE_WINDOWS),
        "prior_slope_s": list(PRIOR),
        "shape_windows_s": list(SHAPE_WINDOWS),
        "very_strong": "strong call + 5 s and 10 s slopes + 30 s shape with it; no crowd (not recorded)",
        "min_independent": MIN_INDEPENDENT,
        "sets": {},
    }

    def prior(table):
        return {
            key: (rows[S.HORIZON][0] if rows[S.HORIZON][0] is not None else 0.5)
            for key, rows in table.items()
        }

    whole_prior = None
    if args.base:
        base = {a: S.frames(t) for a, t in S.read_base(args.base).items()}
        flat = [fr for frs in base.values() for fr in frs]
        X.variant_votes(flat)
        span = (min(fr["time"][0] for fr in flat), max(fr["time"][-1] for fr in flat))
        train = X.experiment_table(flat, 0.0, S.SPLIT[0], span)
        whole_prior = prior(X.experiment_table(flat))
        groups = list(base.values())
        series = X.call_series(groups, slot_ids, prior(train), S.HORIZON)
        ordered = [fr for frs in groups for fr in frs]
        summary["inputs"] = S.input_receipt(args.base, None)
        for name, (lo, hi) in {
            "base_first_60pct": (0.0, S.SPLIT[0]),
            "base_after_60pct": (S.SPLIT[0], 1.0),
        }.items():
            summary["sets"][name] = conditions(collect(series, ordered, lo, hi, span))
    for path in args.live:
        live = {a: S.frames(t) for a, t in S.read_live(path).items()}
        flat = [fr for frs in live.values() for fr in frs]
        X.variant_votes(flat)
        groups = list(live.values())
        series = X.call_series(
            groups,
            slot_ids,
            whole_prior or {v["id"]: 0.5 for v in F.VARIANTS},
            S.HORIZON,
        )
        summary["sets"][path.name] = conditions(
            collect(series, [fr for frs in groups for fr in frs])
        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(summary, indent=1, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"written": str(args.out), "sets": sorted(summary["sets"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
