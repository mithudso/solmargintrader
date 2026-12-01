"""Immutable validation contracts and a transactional, replayable event journal."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

from . import replay

SCHEMA_VERSION = 1
GENESIS = "0" * 64
SCHEMA = """
CREATE TABLE IF NOT EXISTS frozen (
    slot INTEGER PRIMARY KEY CHECK (slot = 1),
    body TEXT NOT NULL,
    digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS batch (
    sequence INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL,
    event_count INTEGER NOT NULL,
    event_head TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event (
    sequence INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    body TEXT NOT NULL,
    admitted_ms INTEGER NOT NULL,
    digest TEXT NOT NULL
);
"""


def canonical(obj: object) -> str:
    def convert(value: object) -> str:
        if isinstance(value, Decimal):
            return str(value)
        raise TypeError(f"cannot serialize {type(value).__name__}")

    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False, default=convert)


def sha256(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise replay.EvidenceError(f"duplicated JSON field: {key}")
        result[key] = value
    return result


def decode(text: str) -> object:
    return json.loads(text, object_pairs_hook=_unique)


def runtime_hashes() -> dict[str, str]:
    return {p.name: sha256(p.read_bytes()) for p in sorted(Path(__file__).parent.glob("*.py"))}


def utc_ms() -> int:
    return time.time_ns() // 1_000_000


@contextmanager
def connect(path: Path, *, write: bool) -> Iterator[sqlite3.Connection]:
    uri = path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    db = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=20)
    try:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def freeze(path: Path, raw_contract: dict, fee_evidence: bytes, *, mode: str,
           clock: Callable[[], int] = utc_ms) -> dict:
    contract = replay.Contract.parse(raw_contract)
    if mode not in ("historical", "paper"):
        raise replay.EvidenceError("mode must be historical or paper")
    if sha256(fee_evidence) != contract.fee_source_sha256:
        raise replay.EvidenceError("fee evidence bytes differ from the frozen SHA-256")
    if not fee_evidence:
        raise replay.EvidenceError("fee evidence is empty")
    if mode == "paper" and (contract.data_grade != "observed" or contract.signal_source == replay.HISTORICAL_SIGNAL_SOURCE):
        raise replay.EvidenceError("a paper trial requires a prospective signal source and observed inputs")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    if path.stat().st_mode & 0o077:
        raise replay.EvidenceError("the trial journal must have private file permissions")
    with connect(path, write=True) as db:
        for statement in SCHEMA.split(";"):
            if statement.strip():
                db.execute(statement)
        row = db.execute("SELECT body, digest FROM frozen WHERE slot = 1").fetchone()
        if row is not None:
            current, current_hash, _ = _frozen(db)
            if current["contract"] != raw_contract or current["mode"] != mode:
                raise replay.EvidenceError("journal already belongs to another frozen trial")
            return current | {"contract_sha256": current_hash}

        now = clock()
        if mode == "paper" and now + contract.clock_uncertainty_ms >= contract.start_ms:
            raise replay.EvidenceError("paper trial must be frozen before the start boundary")
        frozen = {"version": SCHEMA_VERSION, "mode": mode, "contract": raw_contract,
                  "frozen_ms": now if mode == "paper" else None, "runtime": runtime_hashes()}
        body = canonical(frozen)
        hash_ = sha256(body)
        db.execute("INSERT INTO frozen VALUES (1, ?, ?)", (body, hash_))
        return frozen | {"contract_sha256": hash_}


def _frozen(db: sqlite3.Connection) -> tuple[dict, str, replay.Contract]:
    row = db.execute("SELECT body, digest FROM frozen WHERE slot = 1").fetchone()
    if row is None or sha256(row[0]) != row[1]:
        raise replay.EvidenceError("frozen contract is missing or corrupt")
    frozen = decode(row[0])
    if frozen["version"] != SCHEMA_VERSION or frozen["runtime"] != runtime_hashes():
        raise replay.EvidenceError("frozen runtime differs; reopen with the recorded version")
    return frozen, row[1], replay.Contract.parse(frozen["contract"])


def event_digest(parent: str, event_id: str, body: str, admitted_ms: int) -> str:
    return sha256(canonical([parent, event_id, body, admitted_ms]))


def _read(db: sqlite3.Connection, contract_hash: str, contract: replay.Contract) -> tuple[list, str]:
    head = event_digest(GENESIS, "contract", contract_hash, 0)
    records = []
    for expected, row in enumerate(db.execute("SELECT * FROM event ORDER BY sequence"), 1):
        seq, event_id, body, admitted_ms, hash_ = row
        new_head = event_digest(head, event_id, body, admitted_ms)
        if seq != expected or hash_ != new_head:
            raise replay.EvidenceError(f"event chain verification failed at sequence {expected}")
        raw = decode(body)
        event = replay.parse_event(raw, contract)
        if event["id"] != event_id or not event["seen_ms"] <= admitted_ms <= contract.end_ms:
            raise replay.EvidenceError(f"invalid event identity or admission clock at sequence {expected}")
        if records and admitted_ms < records[-1][1]:
            raise replay.EvidenceError(f"admission clock moved backward at sequence {expected}")
        records.append((event, admitted_ms))
        head = new_head
    return records, head


def next_batch(path: Path) -> int:
    """Return the next ordered inbox file number for a paper trial."""
    with connect(path, write=False) as db:
        frozen, _, _ = _frozen(db)
        if frozen["mode"] != "paper":
            raise replay.EvidenceError("an ordered inbox is reserved for paper trials")
        return db.execute("SELECT COALESCE(MAX(sequence), 0) + 1 FROM batch").fetchone()[0]


def ingest(path: Path, source: Iterable[dict], *, clock: Callable[[], int] = utc_ms,
           batch: tuple[int, str] | None = None) -> dict:
    """Append one batch atomically; byte-equivalent event IDs are safe to retry."""
    with connect(path, write=True) as db:
        frozen, hash_, contract = _frozen(db)
        history, head = _read(db, hash_, contract)
        last = history[-1][1] if history else 0
        if batch is not None:
            seq, capture_hash = batch
            if frozen["mode"] != "paper":
                raise replay.EvidenceError("an ordered inbox is reserved for paper trials")
            old = db.execute("SELECT sha256, event_count, event_head FROM batch WHERE sequence = ?", (seq,)).fetchone()
            if old is not None:
                if capture_hash != old[0]:
                    raise replay.EvidenceError("a consumed inbox batch changed")
                return {"admitted": 0, "repeated": 0, "events": old[1],
                        "head_sha256": old[2], "contract_sha256": hash_, "batch_repeated": True}
            if seq != db.execute("SELECT COALESCE(MAX(sequence), 0) + 1 FROM batch").fetchone()[0]:
                raise replay.EvidenceError("inbox batch sequence is out of order")
        last_per_kind: dict[str, int] = {}
        for event, _ in history:
            last_per_kind[event["kind"]] = event["event_ms"]
        applied = repeated = 0
        for raw in source:
            event = replay.parse_event(raw, contract)
            body = canonical(raw)
            event_id = event["id"]
            previous = db.execute("SELECT body FROM event WHERE event_id = ?", (event_id,)).fetchone()
            if previous is not None:
                if previous[0] != body:
                    raise replay.EvidenceError("previously admitted event changed; use a new trial for corrections")
                repeated += 1
                continue
            admitted = event["seen_ms"] if frozen["mode"] == "historical" else clock()
            if not event["seen_ms"] <= admitted <= contract.end_ms:
                raise replay.EvidenceError("capture was not available by admission or the trial window closed")
            if admitted < last:
                raise replay.EvidenceError("admission clock moved backward; retry only after clock recovery")
            if event["event_ms"] <= last_per_kind.get(event["kind"], 0):
                raise replay.EvidenceError("source event clock is out of order; prior targets and quotes are immutable")
            if (frozen["mode"] == "paper" and event["kind"] == "target"
                    and admitted - event["event_ms"] > contract.max_signal_age_ms):
                raise replay.EvidenceError("paper target arrived after its decision window")
            head = event_digest(head, event_id, body, admitted)
            db.execute("INSERT INTO event VALUES (?, ?, ?, ?, ?)",
                       (len(history) + applied + 1, event_id, body, admitted, head))
            last_per_kind[event["kind"]] = event["event_ms"]
            last = admitted
            applied += 1
        if batch is not None:
            if applied == 0:
                raise replay.EvidenceError("inbox batch must admit at least one new event")
            db.execute("INSERT INTO batch VALUES (?, ?, ?, ?)", (*batch, len(history) + applied, head))
        return {"admitted": applied, "repeated": repeated, "events": len(history) + applied,
                "head_sha256": head, "contract_sha256": hash_, "last_admitted_ms": last}


def report(path: Path, *, expected_head: str | None = None, clock: Callable[[], int] = utc_ms) -> dict:
    """Verify frozen content and reconstruct outcomes without changing the trial."""
    with connect(path, write=False) as db:
        frozen, hash_, contract = _frozen(db)
        events, head = _read(db, hash_, contract)
        last_batch_event = batch_count = 0
        for expected, row in enumerate(
            db.execute(
                "SELECT b.sequence, b.sha256, b.event_count, b.event_head, e.digest "
                "FROM batch b LEFT JOIN event e ON b.event_count = e.sequence ORDER BY b.sequence"
            ), 1
        ):
            sequence, digest, event_count, batch_head, event_head = row
            replay.digest(digest, "batch source SHA-256")
            if sequence != expected or event_count <= last_batch_event or batch_head != event_head:
                raise replay.EvidenceError(f"inbox receipt verification failed for batch {expected}")
            batch_count, last_batch_event = sequence, event_count
        if expected_head is not None and head != expected_head:
            raise replay.EvidenceError("journal head differs from the independent receipt")
        paper = frozen["mode"] == "paper"
        if paper:
            now = clock()
            if events and now < events[-1][1]:
                raise replay.EvidenceError("report clock precedes the last admitted paper event")
            as_of = min(now, contract.end_ms)
        else:
            as_of = contract.end_ms
        if paper and as_of < contract.end_ms:
            # Read no returns or fill breakdown while the prospective outcome is open.
            result = {"status": "window_open", "as_of_ms": as_of, "end_ms": contract.end_ms}
        else:
            result = replay.replay(contract, events, as_of_ms=as_of)
        timing = "venue_capture_availability"
        if paper:
            timing = "prospective_journal_admission"
        elif contract.historical_publication_delay_ms is not None:
            timing = "reconstructed_bar_publication"
        return {"trial": frozen["contract"]["study"], "candidate": contract.candidate, "mode": frozen["mode"],
                "market": contract.market, "venue": contract.venue, "events": len(events), "contract_sha256": hash_,
                "head_sha256": head, "receipt_checked": expected_head is not None,
                "consumed_batches": batch_count, "signal_timing": timing,
                "historical_publication_delay_ms": contract.historical_publication_delay_ms} | result
