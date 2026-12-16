"""Local paper-forward protocol for one fixed spot rule, with no interim scores.

freeze LEDGER CSV --strategy 15 --bars 90
record LEDGER CSV
final LEDGER CSV
receipt LEDGER

Each CSV must contain all prior bytes plus any new closed bars, with timestamp
(Unix seconds at bar open), open, high, low, close, volume and optional numeric
point-in-time inputs. The source owner must ensure information was available
at each close. Exclude the bar already under way at registration. Start in
cash, first possible entry at the second forward open. The last close marks
open holdings without charging a hypothetical sale.

Local timestamps and hashes identify a replay. They cannot authenticate an
exchange feed, prove registration to independent observers, stop the owner
copying/resetting the database, or attest that an order could actually fill.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from . import replay, signals


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _runtime() -> dict:
    return {
        "code": {
            p.name: _sha(p.read_bytes())
            for p in (Path(__file__), Path(replay.__file__), Path(signals.__file__))
        },
        "pandas": pd.__version__,
        "numpy": np.__version__,
    }


def _read(source: Path) -> tuple[bytes, pd.DataFrame]:
    raw = Path(source).read_bytes()
    parsed = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
    names = next(parsed, [])
    required = {"timestamp", "open", "high", "low", "close", "volume"}
    rows = list(parsed)
    if (
        not required.issubset(names)
        or len(names) != len(set(names))
        or len(rows) < 2
        or any(len(row) != len(names) for row in rows)
    ):
        raise ValueError("expected regular timestamped OHLCV CSV")
    frame = pd.DataFrame(rows, columns=names)
    stamp = frame.pop("timestamp")
    if not stamp.str.fullmatch("[0-9]{1,10}").all():
        raise ValueError("integer Unix seconds required")
    frame.index = pd.to_datetime(stamp.astype("int64"), unit="s", utc=True)
    frame = frame.astype(float)
    replay.validate(frame)
    if not np.isfinite(frame.to_numpy()).all():
        raise ValueError("nonfinite auxiliary inputs")
    return raw, frame


def _source(raw: bytes, frame: pd.DataFrame) -> dict:
    return {
        "bytes": len(raw),
        "sha256": _sha(raw),
        "rows": len(frame),
        "last_open": int(frame.index[-1].timestamp()),
    }


def _append(db, kind: str, data: dict, previous: str) -> str:
    payload = json.dumps(
        {
            "kind": kind,
            "data": data,
            "previous": previous,
            "recorded_at": int(time.time()),
        },
        sort_keys=True,
        allow_nan=False,
    )
    digest = _sha(payload.encode())
    db.execute("INSERT INTO journal(payload,digest) VALUES(?,?)", (payload, digest))
    return digest


def _history(db):
    previous = ""
    history = []
    for payload, digest in db.execute("SELECT payload,digest FROM journal ORDER BY id"):
        event = json.loads(payload)
        if event["previous"] != previous or _sha(payload.encode()) != digest:
            raise ValueError("changed forward registration or journal")
        previous = digest
        history.append(event)
    if not history or history[0]["kind"] != "freeze":
        raise ValueError("no registration")
    return history, previous


def _connect(ledger: Path, mode: str):
    return sqlite3.connect(Path(ledger).resolve().as_uri() + "?mode=" + mode, uri=True)


def freeze(ledger: Path, source: Path, *, strategy: str | int, bars: int) -> dict:
    """Record the exploratory prefix, fixed costs, code and future boundary."""
    name = str(strategy)
    if name.isdecimal() and 1 <= int(name) <= len(signals.STRATEGIES):
        name = signals.STRATEGIES[int(name) - 1]
    if name not in signals.STRATEGIES or name in signals.HEDGED:
        raise ValueError("select one registered spot rule by name or 1-based number")
    if type(bars) is not int or bars < 2:
        raise ValueError("at least two future bars required")
    raw, frame = _read(source)
    if not np.isfinite(signals.exposure(frame)[name].iloc[-1]):
        raise ValueError("insufficient history, input fields or unsupported cadence")
    step = int((frame.index[1] - frame.index[0]).total_seconds())
    history = _source(raw, frame)
    first = history["last_open"] + 2 * step
    now = int(time.time())
    if not first - step <= now < first:
        raise ValueError("registration needs latest closed bar, no open bars")
    protocol = {
        "strategy": name,
        "bars": bars,
        "step": step,
        "source": history,
        "registered_at": now,
        "first_open": first,
        "terminal_close": first + bars * step,
        "costs": asdict(replay.DEFAULT_COSTS),
        "runtime": _runtime(),
    }
    with Path(ledger).open("xb"):
        pass
    with closing(_connect(ledger, "rw")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE journal(id INTEGER PRIMARY KEY,payload TEXT NOT NULL,digest TEXT NOT NULL)"
        )
        digest = _append(db, "freeze", protocol, "")
        if time.time() >= first:
            raise ValueError("registration crossed the forward boundary")
    return {"status": "frozen", "registration_sha256": digest, **protocol}


def _target_hash(target: pd.Series) -> str:
    # Explicit missing-value sentinel lies outside the permitted exposure range.
    return _sha(target.to_numpy(dtype="<f8", na_value=-1.0).tobytes())


def _terminal(frame: pd.DataFrame, target: pd.Series) -> dict:
    """Score only the final window, with identical first eligible open."""
    runs = {}
    for label, rule in [
        (target.name, target),
        ("buy_hold", pd.Series(1.0, index=frame.index)),
    ]:
        path = replay.replay(frame, rule, settle=False)
        wealth = np.r_[1.0, path.equity.to_numpy()]
        runs[label] = {
            "net_pct": float(100 * (wealth[-1] - 1)),
            "drawdown_pct": float(
                100 * (1 - wealth / np.maximum.accumulate(wealth)).max()
            ),
            "turnover": float(path.turnover.sum()),
            "ending_weight": float(path.weight.iloc[-1]),
        }
    return {
        "status": "terminal",
        "cash_net_pct": 0.0,
        "marked_at_close": runs,
        "missing_decisions": int(target.iloc[:-1].isna().sum()),
        "note": "Paper observation only. Open holdings marked without sale. No promotion.",
    }


def _advance(ledger: Path, source: Path, *, terminal: bool) -> dict:
    with closing(_connect(ledger, "rw")) as db, db:
        # Serialize the read/check/append sequence, including final evaluation.
        db.execute("BEGIN IMMEDIATE")
        events, tip = _history(db)
        if events[-1]["kind"] == "final":
            raise ValueError("terminal evaluation already recorded")
        spec = events[0]["data"]
        previous = events[-1]["data"]
        if (
            _runtime() != spec["runtime"]
            or asdict(replay.DEFAULT_COSTS) != spec["costs"]
        ):
            raise ValueError("frozen code, environment or costs changed")
        raw, frame = _read(source)
        old = previous["source"]
        length = old["bytes"]
        if (
            _sha(raw[:length]) != old["sha256"]
            or len(frame) < old["rows"]
            or (
                len(raw) > length
                and raw[length - 1 : length] not in (b"\n", b"\r")
                and raw[length : length + 1] not in (b"\n", b"\r")
            )
        ):
            raise ValueError("source history rewritten or truncated")
        current = _source(raw, frame)
        if current["last_open"] + spec["step"] > time.time():
            raise ValueError("only closed bars may be recorded")
        start = spec["source"]["rows"] + 1
        n = max(0, min(len(frame) - start, spec["bars"]))
        recorded = previous.get("recorded", 0)
        if terminal and recorded != spec["bars"]:
            raise ValueError("record through the frozen terminal close first")
        digest = previous.get("decisions_sha256", _sha(b""))
        # Give each new decision only its closed prefix. Comparing the old
        # prefix again detects any repainting, including within batch updates.
        for i in range(recorded, n):
            target = signals.exposure(frame.iloc[: start + i + 1])[
                spec["strategy"]
            ].iloc[start:]
            if _target_hash(target.iloc[:-1]) != digest:
                raise ValueError("a prior decision changed")
            digest = _target_hash(target)
        if terminal:
            ending = frame.iloc[: start + n]
            target = signals.exposure(ending)[spec["strategy"]].iloc[start:]
            if _target_hash(target) != digest:
                raise ValueError("decision digest changed")
            result = {
                **_terminal(ending.iloc[start:], target),
                "protocol": spec,
                "source": current,
                "record_tip": tip,
            }
            _append(db, "final", result, tip)
            return result
        if current != old:
            _append(
                db,
                "record",
                {"source": current, "decisions_sha256": digest, "recorded": n},
                tip,
            )
        return {
            "status": "ready" if n == spec["bars"] else "collecting",
            "recorded": n,
            "required": spec["bars"],
            "source": current,
        }


def record(ledger: Path, source: Path) -> dict:
    """Advance sealed observations. Return progress without any scores."""
    return _advance(ledger, source, terminal=False)


def final(ledger: Path, source: Path) -> dict:
    """Evaluate exactly once on the registered complete forward interval."""
    return _advance(ledger, source, terminal=True)


def receipt(ledger: Path) -> dict:
    """Retrieve the already-computed result without evaluating again."""
    with closing(_connect(ledger, "ro")) as db:
        events, _ = _history(db)
    if events[-1]["kind"] != "final":
        raise ValueError("no terminal receipt")
    return events[-1]["data"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("freeze", "record", "final", "receipt"):
        command = commands.add_parser(action)
        command.add_argument("ledger", type=Path)
        if action != "receipt":
            command.add_argument("source", type=Path)
        if action == "freeze":
            command.add_argument("--strategy", required=True)
            command.add_argument("--bars", type=int, required=True)
    values = vars(parser.parse_args())
    function = {"freeze": freeze, "record": record, "final": final, "receipt": receipt}[
        values.pop("action")
    ]
    try:
        print(json.dumps(function(**values), sort_keys=True, indent=2, allow_nan=False))
    except (OSError, ValueError, sqlite3.Error, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
