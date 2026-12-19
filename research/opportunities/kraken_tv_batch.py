"""Run only the fixed community snapshot in a private macOS sandbox."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .kraken_tv_data import SPLIT
from .kraken_tv_pyne import MINUTES, PERIODS

PYNE_REV = "13f6388d7d95144bb828f8881bede77cf2008ea7"
DIGESTS = {
    "scripts": "e5a6bce85e62d362d63d7897fd9a2f64dc4c5cc3794e2569dc11f68ddb53262f",
    "assets": "d84584e78c4a0197a1dd343d647a998f8ed7a8059ae09319e6b1dfb15249d6b4",
}


def check(root):
    for name, digest in DIGESTS.items():
        base = root / name
        actual = hashlib.sha256()
        for f in sorted(base.rglob("*")):
            if f.is_symlink():
                raise ValueError("unexpected symlink")
            if f.is_file():
                actual.update(
                    str(f.relative_to(base)).encode()
                    + b"\0"
                    + hashlib.sha256(f.read_bytes()).digest()
                )
        if actual.hexdigest() != digest:
            raise ValueError(f"expected original {name} tree at {PYNE_REV}")


def run(
    work, python, jobs, daily, destination, secondary=False, minutes=False, retry=False
):
    worker = Path(__file__).with_name("kraken_tv_pyne.py").resolve()
    source = work / "pynecore-strategies" / "scripts"
    prefix = python.resolve().parents[1]
    with tempfile.TemporaryDirectory(dir="/private/tmp") as d:
        paths = [
            source,
            worker,
            python.parents[1],
            prefix,
            Path.home() / ".local/share/uv/python",
        ]
        if secondary or minutes or retry:
            paths.append(work / "feeds")
        allow = " ".join(f"(subpath {json.dumps(str(p))})" for p in paths)
        profile = f"""(version 1)
        (allow default)
        (deny network* file-write* appleevent-send)
        (allow network* (local unix-socket (subpath "{d}")) (remote unix-socket (subpath "{d}")))
        (deny file-read-data (subpath "/Users") (subpath "/private/tmp") (subpath "/private/var/folders"))
        (allow file-read-data {allow})
        (allow file-read-data file-write* (subpath "{d}") (literal "/dev/null"))"""
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": d,
            "TMPDIR": d,
            "TZ": "UTC",
            "PYNE_NO_LOGO": "1",
            "PYNE_SAVE_SCRIPT_TOML": "0",
        }
        cmd = [
            "/usr/bin/sandbox-exec",
            "-p",
            profile,
            str(python),
            "-I",
            "-B",
            str(worker),
            str(source),
        ]
        if secondary or minutes or retry:
            cmd.append(str(work / "feeds"))
        if minutes or retry:
            cmd.append("--retry" if retry else "--minutes")
        with (
            destination.open("x") as stream,
            destination.with_suffix(".log").open("w") as log,
        ):
            subprocess.run(
                cmd,
                input=json.dumps(jobs) + "\n" + daily + "\n",
                text=True,
                cwd=d,
                env=env,
                stdout=stream,
                stderr=log,
                check=True,
            )


def records(folder):
    for batch in sorted(folder.glob("*.jsonl")):
        with batch.open() as f:
            for line in f:
                rec = json.loads(line)
                yield (rec["file"], rec["coin"], rec["length"]), rec


def available(key, rec, minutes=False):
    m = re.search(r"symbol='([^']+)', timeframe='([^']+)'", rec.get("reason", ""))
    periods = MINUTES if minutes else (*PERIODS, "D", "M", "W")
    return bool(m and m[1] == f"KRAKEN:{key[1]}USD" and m[2] in periods)


def retryable(key, rec):
    """Only failed charts that timed out or were missing a now-supported feed."""
    return rec.get("reason") == "Isolated worker exited with status 14" or any(
        available(key, rec, minutes) for minutes in (False, True)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("python", type=Path)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--prefix", action="store_true")
    stage = parser.add_mutually_exclusive_group()
    stage.add_argument("--secondary", action="store_true")
    stage.add_argument("--minutes", action="store_true")
    stage.add_argument("--retry", action="store_true")
    args = parser.parse_args()
    work = args.work.resolve()
    root = work / "pynecore-strategies"
    check(root)
    daily = (work / "daily.json").read_text().strip()
    data = json.loads(daily)
    size = SPLIT if args.prefix else len(data["BTC"])
    dest = work / ("prefix" if args.prefix else "signals")
    dest.mkdir(exist_ok=True)
    files = sorted(root.joinpath("scripts").glob("*.py"), reverse=True)
    jobs = [
        (f.name, c, size) for f in files for c in data if not args.prefix or c == "BTC"
    ]
    if args.retry:
        jobs = [
            k for k, r in records(work / (dest.name + "_minutes")) if retryable(k, r)
        ]
        dest = work / (dest.name + "_retry")
        dest.mkdir(exist_ok=True)
    elif args.secondary or args.minutes:
        scanned = dict(records(dest))
        if args.minutes:
            scanned.update(records(work / (dest.name + "_secondary")))
            if any(
                not (work / "feeds" / f"{size}_{coin}_{tf}.ohlcv").is_file()
                for coin in (["BTC"] if args.prefix else data)
                for tf in MINUTES
            ):
                raise ValueError("missing minute feed")
        missing = {
            key for key, rec in scanned.items() if available(key, rec, args.minutes)
        }
        jobs = [j for j in jobs if j in missing]
        dest = work / (dest.name + ("_minutes" if args.minutes else "_secondary"))
        dest.mkdir(exist_ok=True)
    left = set(jobs)
    for key, _ in records(dest):
        left.remove(key)
    jobs = [j for j in jobs if j in left]
    print(len(jobs), "remaining chart runs", flush=True)
    offset = max((int(f.stem) for f in dest.glob("*.jsonl")), default=-1) + 1
    with ThreadPoolExecutor(args.workers) as pool:
        running = [
            pool.submit(
                run,
                work,
                args.python.absolute(),
                jobs[i :: args.workers],
                daily,
                dest / f"{offset + i:04}.jsonl",
                args.secondary,
                args.minutes,
                args.retry,
            )
            for i in range(min(len(jobs), args.workers))
        ]
        for task in running:
            task.result()


if __name__ == "__main__":
    os.umask(0o077)
    main()
