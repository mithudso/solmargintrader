"""Command line for the strategy lab.

    python -m research.lab study --data /abs/path/data/SOL_1h.csv --asset SOL --interval 1h \
        --budget 60 --seed 7 --out research/json/lab/sol-1h-s7
    python -m research.lab freeze --study research/json/lab/sol-1h-s7 --data ... --out research/json/lab-forward/sol-1h-s7
    python -m research.lab tick --forward research/json/lab-forward/sol-1h-s7 --data ...
    python -m research.lab report --forward research/json/lab-forward/sol-1h-s7 --data ...

`data/` is a gitignored cache in the main checkout; pass an absolute path from a
worktree. Refresh it with `python -m backtester.core.fetch` before a tick.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import forward
from .ledger import TrialLedger
from .protocol import DEFAULT_FAMILIES, run_study


def _add_costs(p: argparse.ArgumentParser) -> None:
    # Defaults: Jupiter-like 6 bps taker plus 2 bps slippage; 25 bps per fill is the
    # plan's stress scenario. Coinbase simple trades need --stress-bps 60.
    p.add_argument("--fee-bps", type=float, default=6.0)
    p.add_argument("--slippage-bps", type=float, default=2.0)
    p.add_argument("--stress-bps", type=float, default=25.0)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m research.lab", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("study", help="generate, discover, validate and open the holdout once")
    s.add_argument("--data", required=True)
    s.add_argument("--asset", required=True)
    s.add_argument("--interval", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--budget", type=int, default=60, help="trials admitted to the ledger (the search size)")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--families", default=",".join(DEFAULT_FAMILIES))
    s.add_argument("--gate-share", type=float, default=0.3, help="share of candidates gated by a regime rule")
    s.add_argument("--start")
    s.add_argument("--end")
    s.add_argument("--ledger-root", help="directory whose lab ledgers count toward the global trial number")
    s.add_argument("--null-draws", type=int, default=200)
    _add_costs(s)

    f = sub.add_parser("freeze", help="freeze a promoted finalist (or --spec JSON) for paper-forward")
    f.add_argument("--out", required=True)
    f.add_argument("--data", required=True)
    f.add_argument("--study", help="study directory whose finalist to freeze")
    f.add_argument("--spec", help="JSON spec instead of a study finalist")
    f.add_argument("--source", default="manual spec", help="why this rule is frozen, e.g. a pre-registered lead")
    f.add_argument("--asset")
    f.add_argument("--interval")
    f.add_argument("--allow-unpromoted", action="store_true",
                   help="freeze a finalist the study did not promote (label it exploratory)")
    _add_costs(f)

    for name in ("tick", "report"):
        t = sub.add_parser(name)
        t.add_argument("--forward", required=True)
        t.add_argument("--data", required=True)

    a = ap.parse_args(argv)
    if a.cmd == "study":
        args = vars(a) | {"families": tuple(x for x in a.families.split(",") if x)}
        summary = run_study(args)
        print(json.dumps({k: summary.get(k) for k in ("verdict", "status", "finalist", "checks", "note")},
                         indent=2, default=str))
        print(f"report: {Path(a.out).resolve() / 'report.md'}")
        return 0
    if a.cmd == "freeze":
        source = "manual"
        bars_per_exit = None
        if a.study:
            summary = json.loads((Path(a.study) / "summary.json").read_text())
            if not summary.get("finalist"):
                print("the study has no finalist to freeze", file=sys.stderr)
                return 2
            promoted = summary["verdict"].startswith("promoted")
            if not promoted and not a.allow_unpromoted:
                print(f"refused: verdict is {summary['verdict']!r}; pass --allow-unpromoted to freeze it "
                      "as an exploratory forward test", file=sys.stderr)
                return 2
            spec, asset, interval = summary["finalist"]["spec"], summary["asset"], summary["interval"]
            # Forward-test at the study's own costs, never the flag defaults.
            costs = TrialLedger(a.study).contract["costs"]
            a.fee_bps, a.slippage_bps = costs["base"]
            a.stress_bps = costs["stress"][0]
            held = summary.get("holdout", {})
            if held.get("exits"):
                bars_per_exit = held["bars"] / held["exits"]
            source = f"study {Path(a.study).name} ({'promoted' if promoted else 'exploratory, not promoted'})"
        else:
            if not (a.spec and a.asset and a.interval):
                print("--spec needs --asset and --interval", file=sys.stderr)
                return 2
            spec, asset, interval = json.loads(a.spec), a.asset, a.interval
            source = a.source
        frozen = forward.freeze(a.out, spec, asset=asset, interval=interval, data=a.data, fee_bps=a.fee_bps,
                                slippage_bps=a.slippage_bps, stress_bps=a.stress_bps,
                                bars_per_exit=bars_per_exit, source=source)
        print(json.dumps({k: frozen[k] for k in ("label", "freeze_utc", "exit_target", "expected_days_to_target", "source")},
                         indent=2))
        return 0
    if a.cmd == "tick":
        print(json.dumps(forward.tick(a.forward, a.data), indent=2))
        return 0
    print(json.dumps(forward.report(a.forward, a.data), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
