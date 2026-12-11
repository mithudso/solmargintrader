"""Run the registered HYPE scorer once after a frozen trial becomes terminal."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from ecosystem import hype_forward as hf

SCORE_COMMIT = "412e4c52de8540244cfc6d0df90964f5f04061d3"
SCORE_SHA256 = "cda51fc782ac7591d8a07d46902ad05e542c94f9ab4a7a4afa289e48f7826ced"
START = datetime(2026, 12, 11, 13, tzinfo=UTC).timestamp()
REPORT = "hype_forward_per_bar_readout_2026-12-11.json"


def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def trial_state(path):
    # Unlike the trial's reporting helper, this connection never attempts journal recovery.
    if path.is_symlink():
        raise ValueError("refusing a symlink trial store")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("BEGIN")
        if db.execute("PRAGMA application_id").fetchone()[0] != hf.APP_ID:
            raise ValueError("foreign trial store")
        status, = db.execute("SELECT status FROM state").fetchone()
        bounds = {key: json.loads(value) for key, value in db.execute(
            "SELECT key,value FROM metadata WHERE key IN ('implementation','last_sample_bar','expires_at')"
        )}
    if bounds["implementation"] != hf.implementation():
        raise ValueError("installed HYPE implementation differs from the trial freeze")
    if bounds["last_sample_bar"] + hf.STEP != START:
        raise ValueError("the store does not match the scheduled sample")
    return status, bounds["expires_at"]


def original_readout(trial):
    if trial["status"] != "completed":
        return {"verdict": "no verdict"}
    books = {a["id"]: a["latest"]["metrics"] for a in trial["accounts"]}
    strict, hold = books["rsi-fill2-fee25"], books["hold-fee10"]
    round_trips = strict["trades"] // 2
    if round_trips < 8:
        verdict = "inconclusive"
    elif strict["total_return"] <= 0:
        verdict = "not supported"
    else:
        verdict = "supported" if strict["total_return"] > hold["total_return"] else "mixed"
    return {"verdict": verdict, "strict_round_trips": round_trips,
            "strict_return": strict["total_return"], "hold_return": hold["total_return"]}


def run(args):
    if not args.preflight and time.time() < START:
        return
    scorer = args.scorer.resolve()
    if sha256(scorer) != SCORE_SHA256:
        raise ValueError("scorer differs from the registered, merged script")
    import pandas  # noqa: F401 - preflight the isolated runtime's strategy dependency

    store = hf._path(args.home)
    status, expires = trial_state(store)
    if args.preflight:
        print(f"Verified frozen runtime and scorer. Trial state: {status}.")
        return

    destination = args.output / REPORT
    with (args.output / "readout.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if destination.exists():
            return
        attempt = args.output / "scoring-started.json"
        if attempt.exists():
            raise ValueError("the scoring attempt already started; inspect the receipt before any retry")
        while status not in hf.TERMINAL:
            if time.time() >= expires + 300:
                raise ValueError("recorder did not commit a terminal state by expiry plus five minutes")
            time.sleep(30)
            status, expires = trial_state(store)
        # Score a byte-identical terminal copy. The source stays read-only even if the
        # inherited scorer opens a recovery connection to its own input.
        with tempfile.TemporaryDirectory(dir=args.output) as scratch:
            scratch = Path(scratch)
            if any(store.with_name(store.name + tail).exists() for tail in ("-wal", "-shm", "-journal")):
                raise ValueError("terminal database still has a SQLite sidecar")
            input_home = scratch / "input"
            input_home.mkdir()
            snapshot = input_home / store.name
            shutil.copyfile(store, snapshot)
            digest = sha256(snapshot)
            if sha256(store) != digest or trial_state(snapshot)[0] != status:
                raise ValueError("terminal copy does not match the observed store")
            # Check the conventional read-out before marking the single scoring attempt.
            conventional = original_readout(hf.report(input_home))
            attempt.write_text(json.dumps({"started_utc": datetime.now(UTC).isoformat(),
                                           "script_sha256": SCORE_SHA256, "store_sha256": digest}) + "\n")
            candidate = scratch / "score.json"
            subprocess.run([sys.executable, "-IB", str(scorer), "--home", str(input_home), "--out", str(candidate)],
                           stdout=subprocess.DEVNULL, check=True, timeout=900)
            report = json.loads(candidate.read_text())
            provenance = report["provenance"]
            if provenance["store_sha256"] != digest or provenance["script_sha256"] != SCORE_SHA256:
                raise ValueError("scorer did not attest to the pinned inputs")
            provenance["verified_script_commit"] = SCORE_COMMIT
            report["original_readout"] = conventional
            if not report["checks"]["last_snapshot_matches_status"]:
                report["label"] = "No verdict"
                report["label_reason"] = "terminal snapshot and recorded status do not agree"
            candidate.write_text(json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")
            candidate.replace(destination)
            print(f"Read-out written to {destination}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--scorer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.home.resolve()):
        parser.error("output must be outside the trial home")
    try:
        run(args)
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"scheduled HYPE read-out: {exc}\n")


if __name__ == "__main__":
    main()
