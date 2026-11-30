"""Do the oracle's strategy calls beat the base rate? Read-only, per strategy.

    python -m research.scripts.oracle_calibration --archive ~/.local/share/solmargintrader/oracle/history.sqlite3

The oracle's strategies vote down (-1), flat (0) or up (+1); they carry no probability, so
this scores them with `backtester.core.calibration.directional_skill`: the hit rate of the
directional calls against always calling the majority direction of the same cases, with a
block-bootstrap interval. A strategy is reported `useful` only when the lower end of that
interval is above zero. Probabilistic scores (Brier, RPS, reliability) belong to a source
that issues probabilities; the report says so instead of inventing them.

The archive is opened read-only (`mode=ro`). Nothing is written, no feed is started and no
order permission is involved. Forecasts that share a target window overlap in time, so the
resampling block should be at least the number of consecutive forecasts one move spans;
`--block` sets it, and the default is a rule of thumb that probably understates it for
fast-issuing strategies. Read an interval that only just clears zero as unproven.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from backtester.core.calibration import CalibrationError, directional_skill

QUERY = """
SELECT f.strategy, f.version, f.direction, r.outcome
FROM forecasts AS f JOIN resolutions AS r ON r.forecast = f.id
WHERE r.outcome IS NOT NULL
ORDER BY f.strategy, f.version, f.issued
"""


def collect(archive: Path) -> dict[tuple[str, str], tuple[np.ndarray, np.ndarray]]:
    """Resolved calls per `(strategy, version)`, in issue order: `(directions, outcomes)`."""
    uri = archive.resolve().as_uri() + "?mode=ro"
    grouped: dict[tuple[str, str], list[tuple[int, int]]] = {}
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
        for strategy, version, direction, outcome in db.execute(QUERY):
            grouped.setdefault((strategy, version), []).append((int(direction), int(outcome)))
    return {
        key: (np.array([d for d, _ in rows]), np.array([o for _, o in rows]))
        for key, rows in grouped.items()
    }


def report(archive: Path, *, n_boot: int, block: int | None, seed: int,
           strategy: str | None = None) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for (name, version), (directions, outcomes) in sorted(collect(archive).items()):
        if strategy and name != strategy:
            continue
        entry: dict[str, Any] = {"strategy": name, "version": version,
                                 "resolved": int(len(directions))}
        try:
            res = directional_skill(directions, outcomes, n_boot=n_boot, block=block, seed=seed)
        except CalibrationError as exc:
            entry["status"] = f"not scored: {exc}"
        else:
            entry.update({
                "status": "useful" if res.useful else "not shown to beat the base rate",
                "directional_calls": res.n_calls, "hit_rate": res.hit_rate,
                "baseline_hit_rate": res.baseline_hit_rate, "edge": res.edge,
                "edge_ci95": list(res.ci), "p_value": res.p_value,
            })
        rows.append(entry)
    return {
        "archive": str(archive), "n_boot": n_boot, "block": block, "seed": seed,
        "note": "Directional calls only; no probability is issued, so no Brier or reliability "
                "score exists for these strategies.",
        "strategies": rows,
    }


def to_markdown(result: dict[str, Any]) -> str:
    lines = ["| strategy | version | resolved | calls | hit rate | baseline | edge | 95% interval | status |",
             "|---|---|---:|---:|---:|---:|---:|---|---|"]
    for r in result["strategies"]:
        if "hit_rate" not in r:
            lines.append(f"| {r['strategy']} | {r['version']} | {r['resolved']} | | | | | | {r['status']} |")
            continue
        lines.append(
            f"| {r['strategy']} | {r['version']} | {r['resolved']} | {r['directional_calls']} | "
            f"{r['hit_rate']:.3f} | {r['baseline_hit_rate']:.3f} | {r['edge']:+.3f} | "
            f"[{r['edge_ci95'][0]:+.3f}, {r['edge_ci95'][1]:+.3f}] | {r['status']} |")
    return "\n".join(lines) + "\n\n" + result["note"] + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--archive", type=Path, required=True, help="oracle history.sqlite3 (opened read-only)")
    parser.add_argument("--strategy", help="only this strategy id")
    parser.add_argument("--n-boot", type=int, default=2000)
    parser.add_argument("--block", type=int, default=None, help="resampling block length (default n^(1/3))")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = parser.parse_args(argv)
    if not args.archive.is_file():
        print(f"no such archive: {args.archive}", file=sys.stderr)
        return 2
    try:
        result = report(args.archive, n_boot=args.n_boot, block=args.block, seed=args.seed,
                        strategy=args.strategy)
    except sqlite3.Error as exc:
        print(f"cannot read the archive: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True) if args.json else to_markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
