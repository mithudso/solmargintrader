"""Seal recorded public marks through an exclusive UTC cutoff for offline replay."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import shutil
import stat
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from .prepare import COINS

STREAMS = (
    "oracle",
    "coinbase-depth",
    "coinbase-trades",
    "coinbase-book",
    "gum-book",
    "perps-book",
)
HOUR = timedelta(hours=1)


def _stamp(value: str, fmt: str) -> datetime:
    parsed = datetime.strptime(value, fmt).replace(tzinfo=UTC)
    if parsed.strftime(fmt) != value:
        raise ValueError("Expected an exact compact UTC timestamp")
    return parsed


def _lines(source: BinaryIO, size: int | None) -> Iterator[bytes]:
    """Read exactly the size observed on opening a live append-only file."""
    while size is None or size > 0:
        line = source.readline(-1 if size is None else size)
        if not line:
            if size is not None:
                raise EOFError("Recorder shard shrank during snapshot")
            return
        if size is not None:
            size -= len(line)
        if not line.endswith(b"\n"):
            if size == 0:
                return  # An active writer can still be appending the final row.
            raise EOFError("Truncated recorder row")
        yield line


def _copy(
    source: BinaryIO,
    size: int | None,
    output: BinaryIO,
    symbol: str,
    stream: str,
    lower: int,
    upper: int,
) -> int:
    count = 0
    last_r = last_e = 0
    for line in _lines(source, size):
        row = json.loads(line)
        r = row.get("r") if isinstance(row, dict) else None
        if type(r) is not int or r <= 0 or r < last_r:
            raise ValueError("Invalid receipt clock")
        last_r = r
        if not lower <= r < upper:
            continue
        if stream == "oracle":
            e, p = row.get("e"), row.get("p")
            if (
                row.get("a") != symbol
                or type(e) is not int
                or not last_e < e <= r
                or type(p) not in (int, float)
                or not math.isfinite(p)
                or p <= 0
            ):
                raise ValueError("Invalid oracle record")
            last_e = e
        output.write(line)
        count += 1
    return count


def _shard(
    root: Path,
    dest: Path,
    symbol: str,
    stream: str,
    hour: datetime,
    lower: int,
    stop: int,
) -> tuple[str, int, str]:
    name = f"{symbol}-{stream}-{hour:%Y%m%dT%H}.jsonl"
    rel = Path(symbol) / stream / f"{hour:%Y-%m-%d}" / name
    plain, packed = root / rel, root / f"{rel}.gz"
    compressed = packed.exists()
    if compressed == plain.exists():
        raise ValueError(f"Expected exactly one source for {name}")
    src = packed if compressed else plain
    if src.is_symlink() or not src.resolve().is_relative_to(root) or not src.is_file():
        raise ValueError(f"Invalid input shard {name}")
    target = dest / f"{rel}.gz"
    target.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as raw, target.open("xb") as out:
        info = os.fstat(raw.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Expected a regular file")
        reader = (
            gzip.GzipFile(fileobj=raw, mode="rb") if compressed else nullcontext(raw)
        )
        with (
            reader as source,
            gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as writer,
        ):
            count = _copy(
                source,
                None if compressed else info.st_size,
                writer,
                symbol,
                stream,
                lower,
                stop,
            )
        final = os.fstat(raw.fileno())
        if final.st_size < info.st_size or (
            compressed and final.st_size != info.st_size
        ):
            raise EOFError("Recorder shard changed during snapshot")
    if not count and stream == "oracle":
        raise ValueError(f"No usable oracle records in {name}")
    with target.open("rb") as saved:
        return str(rel) + ".gz", count, hashlib.file_digest(saved, "sha256").hexdigest()


def seal(root: Path, output: Path, start: str, until: str) -> dict:
    """Copy the preceding hour and [start, until) into a new private directory.

    Recorder timestamps are UTC milliseconds. The caller must exclude warm-up
    events from scoring and keep separate copies of any external liquidation feeds.
    """
    begin = _stamp(start, "%Y%m%dT%H")
    end = _stamp(until, "%Y%m%dT%H%M")
    if not begin < end <= datetime.now(UTC):
        raise ValueError("Require start < until <= now in UTC")
    root = root.resolve(strict=True)
    if output.resolve().is_relative_to(root):
        raise ValueError("Snapshot must be outside the recorder archive")
    hour = begin - HOUR
    lower, stop = int(hour.timestamp() * 1000), int(end.timestamp() * 1000)
    digest = hashlib.sha256()
    shards = rows = 0
    # The destination must be new. Do not remove a pre-existing directory.
    output.mkdir(mode=0o700)
    try:
        while hour < end:
            for symbol in COINS:
                for stream in STREAMS:
                    name, count, sha = _shard(
                        root, output, symbol, stream, hour, lower, stop
                    )
                    digest.update(f"{sha}  {name}\n".encode())
                    rows += count
                    shards += 1
            hour += HOUR
    except BaseException:
        shutil.rmtree(output)
        raise
    return {
        "start": start,
        "until": until,
        "end_hour": (hour - HOUR).strftime("%Y%m%dT%H"),
        "shards": shards,
        "rows": rows,
        "sha256": digest.hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path, help="New private snapshot directory")
    parser.add_argument(
        "--start", required=True, help="First evaluation hour YYYYMMDDTHH"
    )
    parser.add_argument(
        "--until", required=True, help="First excluded UTC minute YYYYMMDDTHHMM"
    )
    args = parser.parse_args()
    print(json.dumps(seal(args.root, args.output, args.start, args.until)))


if __name__ == "__main__":
    main()
