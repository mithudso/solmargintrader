"""Prepare and feed a read-only Coinbase Advanced engineering pilot."""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from research.validation import journal, replay

from . import feeds, pilot


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Private cohort workspace")
    sub = parser.add_subparsers(dest="command", required=True)
    probe = sub.add_parser("probe", help="Archive a bounded live feed preflight without a trial")
    probe.add_argument("--samples", type=int, default=5)
    hist = sub.add_parser("history", help="Archive and partition native hourly candles")
    hist.add_argument("--days", type=int, default=90)
    hist.add_argument("--end-epoch-seconds", type=int, required=True)
    freeze = sub.add_parser("prepare", help="Freeze both paper arms before a known UTC window")
    freeze.add_argument("--start-epoch-ms", type=int, required=True)
    freeze.add_argument("--end-epoch-ms", type=int, required=True)
    sub.add_parser("tick", help="Admit one common observed quote and any newly eligible signal")
    sub.add_parser("run", help="Collect through the fixed close, including a last-ten-second sample burst")
    sub.add_parser("status", help="Verify both journals and report their current state")
    args = parser.parse_args()
    root = args.root
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.stat().st_mode & 0o077:
            raise replay.EvidenceError("cohort workspace must have private permissions")
        if args.command == "probe":
            result = _probe(root, args.samples)
        elif args.command == "history":
            result = pilot.history(root, args.end_epoch_seconds, args.days)
        elif args.command == "prepare":
            result = pilot.prepare(root, args.start_epoch_ms, args.end_epoch_ms)
        elif args.command == "tick":
            result = pilot.tick(root)
        elif args.command == "run":
            result = _run(root)
        else:
            from .pilot import ARMS

            receipts = sorted((root / "batches").glob("*.receipt.json"))
            observed = [journal.decode(path.read_text()) for path in receipts]
            latest = observed[-1] if observed else None
            unpaired = [row["sequence"] for row in observed if not row["timing_comparable"]]
            result = {"unpaired_decision_batches": unpaired, "arms": {arm: journal.report(
                root / arm / "trial.sqlite",
                expected_head=latest["heads"][arm]["head_sha256"] if latest else None
            ) for arm in ARMS}}
            if (root / "halt.json").exists():
                result["halt"] = journal.decode((root / "halt.json").read_text())
    except (ValueError, KeyError, TypeError, IndexError, OSError, subprocess.TimeoutExpired, sqlite3.Error) as exc:
        print(f"spot cohort: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(journal.decode(journal.canonical(result)), indent=2, sort_keys=True))
    return 0


def _run(root: Path) -> dict:
    plan = journal.decode((root / "pilot.json").read_text())
    cfg = replay.Contract.parse(plan["contracts"]["trend"]["contract"])
    if not cfg.start_ms <= journal.utc_ms() < cfg.end_ms:
        return {"status": "outside_window", "start_ms": cfg.start_ms, "end_ms": cfg.end_ms}
    counts = {"admitted": 0, "skipped": 0, "failed": 0}
    while (remaining := cfg.end_ms - journal.utc_ms()) > 0:
        try:
            outcome = pilot.tick(root)
            counts["admitted" if "heads" in outcome else "skipped"] += 1
        except (replay.EvidenceError, OSError, subprocess.TimeoutExpired) as exc:
            if (root / "halt.json").exists():
                raise
            counts["failed"] += 1
            print(f"spot cohort intake skipped: {type(exc).__name__}: {exc}", file=sys.stderr)
        remaining = cfg.end_ms - journal.utc_ms()
        if remaining > 0:
            delay = max(0, min(60_000, remaining - 10_000)) if remaining > 10_000 else min(500, remaining)
            time.sleep(delay / 1000)
    return {"status": "window_closed", **counts}


def _probe(root: Path, count: int) -> dict:
    if not 1 <= count <= 12:
        raise replay.EvidenceError("request 1 to 12 probe observations")
    product, fee = feeds.get(feeds.PRODUCT), feeds.fee_read()
    product_hash = feeds.store(root, product)
    b = fee.seen_ms
    template = pilot.contract(product, fee, b + 1, b + 60_000, "trend")
    cfg = replay.Contract.parse(template | {"start_ms": b})
    samples = []
    faults = []
    for index in range(count):
        if index:
            time.sleep(1)
        try:
            quote = pilot.sample(root, cfg, fee, product_digest=product_hash)
        except replay.EvidenceError as exc:
            faults.append(str(exc))
            continue
        if samples and quote["event_ms"] <= samples[-1]["event_ms"]:
            faults.append("nonadvancing_book")
            continue
        samples.append(quote)
    result = {"status": "observed_preflight", "observed_ms": b, "product_sha256": product_hash,
              "fee_sha256": template["fee_source_sha256"], "pairs": samples, "rejected": faults}
    feeds.write_once(root / f"preflight-{b}.json", feeds.encode(result))
    if not samples:
        raise replay.EvidenceError("preflight did not admit any live quote pairs")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
