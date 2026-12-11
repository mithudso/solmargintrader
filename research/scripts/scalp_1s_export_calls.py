"""Export the recorded one-second bars with the window's call at each second, for the paper-strategy backtest.

The backtest (extension/tools/scalp-backtest.mjs) drives the window's own AutoTrader over these, so a backtested paper
trade follows exactly the code the window runs. The call is the weighted grid of sixteen tiles, replayed second by
second without looking ahead (scalp_1s_experiments.call_series, as in the shadow and shape studies), at the 30 second
horizon the window uses by default. Prior hit rates are learned on the first 60% of the base recording, or on the whole
of it for the live recordings.

One JSON line per contiguous stretch (gzipped): {"set", "group", "coin", "time": [...], "high", "low", "close", "score", "ready"}.
Every figure is from recorded prices. Nothing trades or reads the network.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

from research import scalp_1s_experiments as X
from research import scalp_1s_features as F
from research import scalp_1s_study as S


def frames_out(name, series, frames, lo=None, hi=None, span=None, coins=None):
    for row, fr in zip(series, frames):
        time = fr["time"]
        keep = slice(None)
        if span is not None:
            a = span[0] + lo * (span[1] - span[0])
            b = span[0] + hi * (span[1] - span[0])
            idx = [i for i, t in enumerate(time) if a <= t < b]
            if len(idx) < 400:
                continue
            keep = slice(idx[0], idx[-1] + 1)
        yield {
            "set": name,
            "group": int(row["group"]),
            "coin": coins[int(row["group"])] if coins else None,
            "time": [int(t) for t in time[keep]],
            "high": [float(v) for v in fr["high"][keep]],
            "low": [float(v) for v in fr["low"][keep]],
            "close": [float(v) for v in fr["close"][keep]],
            "score": [round(float(v), 5) for v in row["weighted"][keep]],
            "ready": [bool(v) for v in row["ready"][keep]],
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
    parser.add_argument(
        "--out", type=Path, required=True, help="gzipped JSON lines to write"
    )
    args = parser.parse_args(argv)
    slot_ids = [F.TILE_VARIANTS[key] for key, _, _ in S.TILES]

    def prior(table):
        return {
            key: (rows[S.HORIZON][0] if rows[S.HORIZON][0] is not None else 0.5)
            for key, rows in table.items()
        }

    count = 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(args.out, "wt", encoding="utf-8") as out:
        whole_prior = None
        if args.base:
            base = {a: S.frames(t) for a, t in S.read_base(args.base).items()}
            flat = [fr for frs in base.values() for fr in frs]
            X.variant_votes(flat)
            span = (
                min(fr["time"][0] for fr in flat),
                max(fr["time"][-1] for fr in flat),
            )
            train = X.experiment_table(flat, 0.0, S.SPLIT[0], span)
            whole_prior = prior(X.experiment_table(flat))
            groups = list(base.values())
            series = X.call_series(groups, slot_ids, prior(train), S.HORIZON)
            ordered = [fr for frs in groups for fr in frs]
            for name, (lo, hi) in {
                "base_first_60pct": (0.0, S.SPLIT[0]),
                "base_after_60pct": (S.SPLIT[0], 1.0),
            }.items():
                for line in frames_out(name, series, ordered, lo, hi, span, list(base)):
                    out.write(json.dumps(line) + "\n")
                    count += 1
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
            for line in frames_out(
                path.name,
                series,
                [fr for frs in groups for fr in frs],
                coins=list(live),
            ):
                out.write(json.dumps(line) + "\n")
                count += 1
    print(
        json.dumps(
            {
                "written": str(args.out),
                "stretches": count,
                "strong": X.WEIGHTED_STRONG,
                "lean": X.WEIGHTED_LEAN,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
