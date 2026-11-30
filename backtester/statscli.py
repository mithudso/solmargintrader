"""Statistical gates from the command line: ledger, Sharpe test, FDR gate, sealed holdout.

    python -m backtester.statscli ledger summary study.jsonl
    python -m backtester.statscli ledger verify study.jsonl
    python -m backtester.statscli compare-hold --strategy net.csv --benchmark hold.csv --periods-per-year 8760
    python -m backtester.statscli fdr submit gate.json candidate-1 --p 0.001
    python -m backtester.statscli fdr status gate.json
    python -m backtester.statscli holdout status holdout-dir

Every command prints JSON. Nothing here touches the network, fetches data or places an
order. `ledger verify` and `fdr`/`holdout status` change nothing; `fdr submit` appends one
decision to the gate file, once per candidate id. Spending a sealed holdout is a library
call (`SealedHoldout.spend`), not a CLI command, so it cannot happen by accident.

Exit codes: 0 ok, 1 a check found a problem (a broken ledger), 2 bad arguments or input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

from .core.holdout import HoldoutError, SealedHoldout
from .core.online_fdr import FdrError, PromotionGate
from .core.sharpe_tests import SharpeTestError, compare_to_hold
from .core.trial_ledger import LedgerError, TrialLedger


def _emit(obj: Any) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False, default=str))


def _read_column(path: Path, column: str | None) -> np.ndarray:
    frame = pd.read_csv(path)
    if column is None:
        if frame.shape[1] != 1:
            raise ValueError(f"{path} has {frame.shape[1]} columns; name one with --column")
        series = frame.iloc[:, 0]
    else:
        if column not in frame.columns:
            raise ValueError(f"{path} has no column {column!r}; columns are {list(frame.columns)}")
        series = frame[column]
    return series.to_numpy(dtype="float64")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    ledger = sub.add_parser("ledger", help="inspect a trial ledger")
    ledger.add_argument("action", choices=("summary", "verify"))
    ledger.add_argument("path", type=Path)

    cmp_ = sub.add_parser("compare-hold", help="test a strategy's Sharpe against a benchmark's")
    cmp_.add_argument("--strategy", type=Path, required=True, help="CSV of per-bar net returns")
    cmp_.add_argument("--benchmark", type=Path, required=True, help="CSV of per-bar benchmark returns")
    cmp_.add_argument("--strategy-column")
    cmp_.add_argument("--benchmark-column")
    cmp_.add_argument("--periods-per-year", type=float)
    cmp_.add_argument("--alpha", type=float, default=0.05)
    cmp_.add_argument("--n-boot", type=int, default=2000)
    cmp_.add_argument("--block", type=int)
    cmp_.add_argument("--seed", type=int, default=0)

    fdr = sub.add_parser("fdr", help="the online false-discovery promotion gate")
    fdr_sub = fdr.add_subparsers(dest="action", required=True)
    status = fdr_sub.add_parser("status")
    status.add_argument("path", type=Path)
    submit = fdr_sub.add_parser("submit")
    submit.add_argument("path", type=Path)
    submit.add_argument("candidate_id")
    value = submit.add_mutually_exclusive_group(required=True)
    value.add_argument("--e", type=float, dest="e_value")
    value.add_argument("--p", type=float, dest="p_value")
    submit.add_argument("--alpha", type=float, default=0.05, help="only used when creating the gate")
    submit.add_argument("--note", default="")

    holdout = sub.add_parser("holdout", help="inspect a sealed holdout (never spends it)")
    holdout.add_argument("action", choices=("status",))
    holdout.add_argument("path", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "ledger":
            ledger = TrialLedger.open_existing(args.path) if args.action == "summary" else None
            if args.action == "summary":
                _emit(ledger.summary())  # type: ignore[union-attr]
                return 0
            problems = _verify(args.path)
            _emit({"path": str(args.path), "ok": not problems, "problems": problems})
            return 0 if not problems else 1
        if args.command == "compare-hold":
            result = compare_to_hold(
                _read_column(args.strategy, args.strategy_column),
                _read_column(args.benchmark, args.benchmark_column),
                periods_per_year=args.periods_per_year, alpha=args.alpha, n_boot=args.n_boot,
                block=args.block, seed=args.seed,
            )
            _emit(result.to_dict())
            return 0
        if args.command == "fdr":
            if args.action == "status":
                if not args.path.is_file():
                    raise FdrError(f"no gate at {args.path}")
                state = json.loads(args.path.read_text(encoding="utf-8"))
                _emit(PromotionGate.open(args.path, alpha=state["alpha"], method=state["method"],
                                         assume_independent=state["method"] == "lord++").status())
                return 0
            gate = PromotionGate.open(args.path, alpha=args.alpha)
            _emit(gate.submit(args.candidate_id, e_value=args.e_value, p_value=args.p_value,
                              note=args.note).__dict__)
            return 0
        if args.command == "holdout":
            _emit(SealedHoldout.open(args.path).status())
            return 0
    except (LedgerError, SharpeTestError, FdrError, HoldoutError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


def _verify(path: Path) -> list[str]:
    ledger = TrialLedger(path, study="")          # verify() reads the file; no header needed
    return ledger.verify()


if __name__ == "__main__":
    raise SystemExit(main())
