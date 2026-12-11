"""Command line for the offline strategy validation engine."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path

from . import inbox, journal
from .replay import Contract


def _events(path: Path) -> Iterator[dict]:
    with path.open("rb") as handle:
        yield from inbox.events(iter(lambda: handle.readline(inbox.MAX_ROW_BYTES + 1), b""))


def main(argv: list[str] | None = None) -> int:
    """Freeze, ingest or verify an offline historical or paper trial."""
    cli = argparse.ArgumentParser(prog="python -m research.validation", description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    freeze = sub.add_parser("freeze", help="freeze a contract before admitting trial data")
    freeze.add_argument("--db", required=True, type=Path)
    freeze.add_argument("--contract", required=True, type=Path)
    freeze.add_argument("--fee-evidence", required=True, type=Path)
    freeze.add_argument("--mode", required=True, choices=("historical", "paper"))
    ingest = sub.add_parser("ingest", help="verify and admit a JSONL batch as one transaction")
    ingest.add_argument("--db", required=True, type=Path)
    ingest.add_argument("--events", required=True, type=Path)
    consume = sub.add_parser("consume", help="resume an ordered paper capture inbox")
    consume.add_argument("--db", required=True, type=Path)
    consume.add_argument("--inbox", required=True, type=Path)
    consume.add_argument("--max-batches", type=int, default=32)
    report = sub.add_parser("report", help="verify the journal and replay the frozen trial")
    report.add_argument("--db", required=True, type=Path)
    report.add_argument("--expect-head")
    report.add_argument("--details", action="store_true", help="include event-level fills and timestamped equity marks")
    fingerprint = sub.add_parser("fingerprint", help="hash a registered strategy specification and code")
    fingerprint.add_argument("--spec", required=True, type=Path)
    targets = sub.add_parser("targets", help="emit historical target JSONL from a verified bar snapshot")
    targets.add_argument("--contract", required=True, type=Path)
    targets.add_argument("--spec", required=True, type=Path)
    targets.add_argument("--archive", required=True, type=Path)
    targets.add_argument("--interval", required=True)
    args = cli.parse_args(argv)

    try:
        if args.action == "freeze":
            result = journal.freeze(args.db, journal.decode(args.contract.read_text(encoding="utf-8")),
                                    args.fee_evidence.read_bytes(), mode=args.mode)
        elif args.action == "ingest":
            result = journal.ingest(args.db, _events(args.events))
        elif args.action == "consume":
            result = inbox.consume(args.db, args.inbox, max_batches=args.max_batches)
        elif args.action == "report":
            result = journal.report(args.db, expected_head=args.expect_head)
            if not args.details:
                for row in result.get("results", {}).values():
                    for field in ("fills", "hold_fills", "marks"):
                        row[field] = len(row[field])
        else:
            from .targets import generate, strategy_fingerprint

            spec = journal.decode(args.spec.read_text(encoding="utf-8"))
            if args.action == "targets":
                cfg = Contract.parse(journal.decode(args.contract.read_text(encoding="utf-8")))
                for event in generate(cfg, spec, args.archive, args.interval):
                    print(journal.canonical(event))
                return 0
            result = {"strategy_sha256": strategy_fingerprint(spec)}
    except (ValueError, OSError, ArithmeticError, RuntimeError, KeyError, TypeError, sqlite3.Error) as exc:
        print(f"validation: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(journal.decode(journal.canonical(result)), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
