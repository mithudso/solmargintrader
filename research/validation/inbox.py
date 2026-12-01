"""Resume an ordered, atomically published paper-capture inbox."""
from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from . import journal
from .replay import EvidenceError

MAX_ROW_BYTES = 32_768
MAX_BATCH_BYTES = 16 * 1024 * 1024


def events(records: Iterable[bytes]) -> Iterator[dict]:
    for seq, line in enumerate(records, 1):
        if len(line) > MAX_ROW_BYTES:
            raise EvidenceError(f"event row {seq} exceeds {MAX_ROW_BYTES} bytes")
        try:
            yield journal.decode(line.decode())
        except (UnicodeError, ValueError) as exc:
            raise EvidenceError(f"invalid JSON at event row {seq}: {exc}") from exc


def _read_staged(path: Path) -> bytes:
    with path.open("rb") as handle:
        data = handle.read(MAX_BATCH_BYTES + 1)
    if not data or len(data) > MAX_BATCH_BYTES or not data.endswith(b"\n"):
        raise EvidenceError("inbox file must be complete newline-terminated JSONL within 16 MiB")
    return data


def consume(path: Path, directory: Path, *, max_batches: int = 32,
            clock: Callable[[], int] = journal.utc_ms, pause: Callable[[float], None] = time.sleep) -> dict:
    """Resume from durable batch sequence; leave gaps and invalid batches in place."""
    if not directory.is_dir() or not 1 <= max_batches <= 256:
        raise EvidenceError("inbox requires a directory and a batch limit from 1 to 256")
    receipts = []
    for _ in range(max_batches):
        seq = journal.next_batch(path)
        batch_path = directory / f"{seq:09}.jsonl"
        try:
            payload = _read_staged(batch_path)
        except FileNotFoundError:
            return {"status": "waiting_for_batch", "next_batch": seq, "receipts": receipts}
        for delay in (0.25, 1.0, None):
            try:
                receipt = journal.ingest(path, events(payload.splitlines(keepends=True)), clock=clock,
                                         batch=(seq, journal.sha256(payload)))
                receipts.append({"batch": seq, "source_sha256": journal.sha256(payload)} | receipt)
                break
            except sqlite3.OperationalError as exc:
                if delay is None or getattr(exc, "sqlite_errorcode", None) not in (
                    sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED,
                ):
                    raise
                pause(delay)
    return {"status": "batch_limit_reached", "next_batch": journal.next_batch(path), "receipts": receipts}
