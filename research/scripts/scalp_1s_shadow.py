"""The signal shadow: after a strong call, how long does price keep going its way, and how far?

The owner's question (2026-11-29): instead of looking only at the 30 second mark after a strong call, how long after it is
price more likely to go its way, and how long and how strong is that shadow after one strong call, two, three, four?

A strong call here is the window's own call (the weighted grid of sixteen tiles, |score| >= 0.75), replayed second by
second without looking ahead (scalp_1s_experiments.call_series). An onset is the first second of a run of strong
seconds one way. Onsets the same way follow one another into a streak while each comes within STREAK_GAP_S seconds of
the one before and no strong call the other way comes between; the first onset of a streak is number 1, the next 2, and
so on. For each onset and each lag the move is signed by the call: positive when price went its way. Two clocks:
from the call itself, and from ENTRY_DELAY_S later, when a paper entry lands.

Every figure is a count over recorded prices. Nothing here trades or reads the network. Seconds overlap, so the error
bars treat each 30 seconds of onsets as one observation, as the main study does.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

from research import scalp_1s_experiments as X
from research import scalp_1s_features as F
from research import scalp_1s_study as S

LAGS = (1, 2, 3, 5, 7, 10, 15, 20, 25, 30, 40, 45, 60, 90, 120, 180, 240, 300)
STREAK_GAP_S = 120
ENTRY_DELAY_S = 5
BUCKETS = ("1", "2", "3", "4", "5+", "all")
BLOCK_S = 30
MIN_ONSETS = 30


def bucket(position: int) -> str:
    return str(position) if position <= 4 else "5+"


def onsets(direction: np.ndarray) -> list:
    """(index, side, position in its streak) for every first strong second of a run."""
    out, last_t, last_side, position = [], None, 0, 0
    for t in range(direction.size):
        side = direction[t]
        if side == 0 or (t > 0 and direction[t - 1] == side):
            continue
        same = last_side == side and last_t is not None and t - last_t <= STREAK_GAP_S
        position = position + 1 if same else 1
        out.append((t, int(side), position))
        last_t, last_side = t, side
    return out


def signed_moves(close: np.ndarray, t: int, side: int, delay: int) -> dict:
    """Signed move in bp from close[t + delay] to each lag later, for the lags that fall inside the frame."""
    start = t + delay
    if start >= close.size or not close[start] > 0:
        return {}
    out = {}
    for lag in LAGS:
        end = start + lag
        if end < close.size and close[end] > 0:
            out[lag] = side * (close[end] / close[start] - 1.0) * 1e4
    return out


def shadow(series, frames, lo=0.0, hi=1.0, span=None) -> dict:
    """The shadow curves by streak position, from the call and from the entry landing."""
    tally = {
        clock: {
            name: {lag: {"moves": [], "blocks": set()} for lag in LAGS}
            for name in BUCKETS
        }
        for clock in ("from_call", "from_entry")
    }
    counts = {name: 0 for name in BUCKETS}
    for row, fr in zip(series, frames):
        score = row["weighted"]
        direction = np.where(
            row["ready"] & (np.abs(score) >= X.WEIGHTED_STRONG), np.sign(score), 0.0
        )
        # An onset counts only when its longest lag also falls inside the slice.
        inside = X._window(
            {"time": fr["time"]}, max(LAGS) + ENTRY_DELAY_S, lo, hi, span
        )
        close = fr["close"]
        for t, side, position in onsets(direction):
            if not inside[t]:
                continue
            names = (bucket(position), "all")
            for name in names:
                counts[name] += 1
            block = (row["group"], int(fr["time"][t]) // BLOCK_S)
            for clock, delay in (("from_call", 0), ("from_entry", ENTRY_DELAY_S)):
                for lag, move in signed_moves(close, t, side, delay).items():
                    for name in names:
                        cell = tally[clock][name][lag]
                        cell["moves"].append(move)
                        cell["blocks"].add(block)
    result = {"onsets": counts}
    for clock, by_name in tally.items():
        result[clock] = {}
        for name, by_lag in by_name.items():
            curve = []
            for lag, cell in by_lag.items():
                moves = np.array(cell["moves"])
                if moves.size < MIN_ONSETS:
                    curve.append({"lag_s": lag, "n": int(moves.size)})
                    continue
                up, down = int((moves > 0).sum()), int((moves < 0).sum())
                blocks = max(1, len(cell["blocks"]))
                rate = up / (up + down) if up + down else None
                curve.append(
                    {
                        "lag_s": lag,
                        "n": int(moves.size),
                        "independent": blocks,
                        "with_call": rate,
                        "se": math.sqrt(0.25 / blocks),
                        "mean_bp": float(moves.mean()),
                        "mean_se_bp": float(moves.std(ddof=1) / math.sqrt(blocks))
                        if moves.size > 1
                        else None,
                        "median_bp": float(np.median(moves)),
                    }
                )
            result[clock][name] = {"curve": curve, **summarize(curve)}
    return result


def summarize(curve) -> dict:
    """Peak of the average move, and the last lag at which price went the call's way clearly more than half the time."""
    rated = [row for row in curve if row.get("with_call") is not None]
    if not rated:
        return {
            "peak_mean_bp": None,
            "peak_lag_s": None,
            "clear_until_s": None,
            "above_half_until_s": None,
        }
    peak = max(rated, key=lambda row: row["mean_bp"])
    clear = [row["lag_s"] for row in rated if row["with_call"] - 2 * row["se"] > 0.5]
    above = [row["lag_s"] for row in rated if row["with_call"] > 0.5]
    return {
        "peak_mean_bp": peak["mean_bp"],
        "peak_lag_s": peak["lag_s"],
        # The longest lag whose rate is more than two standard errors above a coin flip, and the longest above it at all.
        "clear_until_s": max(clear) if clear else None,
        "above_half_until_s": max(above) if above else None,
    }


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
        "question": "After a strong call, how long and how far does price keep going its way, by the call's place in a streak?",
        "strong_threshold": X.WEIGHTED_STRONG,
        "streak_gap_s": STREAK_GAP_S,
        "entry_delay_s": ENTRY_DELAY_S,
        "lags_s": list(LAGS),
        "block_s": BLOCK_S,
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
        summary["base_span"] = [int(span[0]), int(span[1])]
        summary["inputs"] = S.input_receipt(args.base, None)
        summary["sets"]["base_first_60pct"] = shadow(
            series, ordered, 0.0, S.SPLIT[0], span
        )
        summary["sets"]["base_after_60pct"] = shadow(
            series, ordered, S.SPLIT[0], 1.0, span
        )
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
        summary["sets"][path.name] = shadow(
            series, [fr for frs in groups for fr in frs]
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
