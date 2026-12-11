"""Trial ledger: the count of everything tried, so the Deflated Sharpe has a real N.

`deflated_sharpe.py` needs `n_trials` and the cross-sectional variance of trial Sharpes.
Without a record of what was run, both are guesses, and the guess has always been too
small: the repository's own audit found DSR figures that moved with the N a study chose
to report (0.564 vs 0.573 for one row). This module is that record.

What it guarantees:

* **Append-only and tamper-evident.** One JSON line per entry, each carrying the hash of
  the previous line. `verify()` finds an edited or reordered line, and a dropped line that
  later lines still follow. **Dropping the newest lines cannot be seen from the file
  alone**, because a shorter chain is still a valid chain. Record `head_hash` and
  `n_entries` (the report card and `summary()` carry them) somewhere the file's writer
  cannot reach, and pass them to `verify(expected_head=..., expected_entries=...)`.
* **Repeats do not count twice.** A trial's identity is the hash of (config, data window,
  cost scenario). Re-running the same thing, with another seed or another day, returns
  the existing record. A published audit of LLM-trading papers found 13 of 23 quoted
  "trial counts" were repeated seeds, not strategies.
* **Big sweeps are countable without storing every row.** `record_sweep` takes the
  number of configurations and the mean and variance of their Sharpes, so a
  100-million-row grid still adds 100 million to N.
* **Effective N never goes below the evidence.** Identical return streams collapse to
  one trial (`effective_trials`). Highly correlated but different streams do not: that is
  the conservative direction, as in `deflated_sharpe.effective_trials`.

All Sharpes here are **per observation**, never annualized, because the DSR needs them
that way (see `deflated_sharpe.deannualise`).

Concurrency: appends take an exclusive `flock`, and each writer re-reads what other
writers added before it computes the next link.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from .deflated_sharpe import DeflatedSharpeError, DsrResult, deflated_sharpe_ratio

SCHEMA = "solmargintrader-trial-ledger/v1"
GENESIS = "0" * 64

EVIDENCE_LEVELS = ("in-sample", "out-of-sample", "paper-forward", "live")


class LedgerError(ValueError):
    """The ledger refused an entry, or its file is not a valid ledger."""


def canonical_json(obj: Any) -> str:
    """Stable JSON: sorted keys, no spaces, no NaN. Equal objects give equal text."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def config_hash(config: Mapping[str, Any]) -> str:
    """Hash of a strategy configuration; the same config always hashes the same."""
    try:
        return sha256_hex(canonical_json(config))
    except (TypeError, ValueError) as exc:
        raise LedgerError(f"config is not JSON-serialisable with finite numbers: {exc}") from exc


def trial_identity(config: Mapping[str, Any], data_window: Mapping[str, Any], cost_scenario: Any) -> str:
    """The id of a trial: its configuration, data window and cost scenario, hashed.

    Public so a caller that mirrors trials from another log can tell whether one is already
    counted without writing it.
    """
    return sha256_hex(
        canonical_json({"config": config_hash(config), "window": data_window, "cost": cost_scenario})
    )


def returns_hash(returns: Sequence[float] | np.ndarray) -> str:
    """Hash of a return stream's exact float64 bytes (little-endian)."""
    arr = np.ascontiguousarray(np.asarray(returns, dtype="<f8"))
    return hashlib.sha256(arr.tobytes()).hexdigest()


def sharpe_moments(returns: Sequence[float] | np.ndarray) -> dict[str, float | int]:
    """Per-observation Sharpe, skew and non-excess kurtosis of a return series.

    Raises on fewer than 3 finite observations or zero variance: a Sharpe of a constant
    series is undefined, and silently recording 0.0 would pollute the trial variance.
    """
    arr = np.asarray(returns, dtype="float64")
    if arr.ndim != 1:
        raise LedgerError("returns must be one-dimensional")
    if not np.all(np.isfinite(arr)):
        raise LedgerError("returns contain NaN or infinity; clean them before recording")
    n = int(arr.size)
    if n < 3:
        raise LedgerError(f"need >= 3 return observations, got {n}")
    mean = float(arr.mean())
    sd = float(arr.std(ddof=1))
    # A constant series has float std ~1e-18, not 0, so compare against the data's scale.
    if not sd > 1e-12 * float(np.max(np.abs(arr))):
        raise LedgerError("return series has zero variance; its Sharpe is undefined")
    centred = arr - mean
    m2 = float(np.mean(centred**2))
    skew = float(np.mean(centred**3) / m2**1.5)
    kurt = float(np.mean(centred**4) / m2**2)
    return {"sharpe": mean / sd, "n_obs": n, "skew": skew, "kurtosis": kurt}


@dataclass(frozen=True)
class TrialRecord:
    """One recorded trial (`kind == "trial"`) or one counted sweep (`kind == "sweep"`)."""

    seq: int
    kind: str
    trial_id: str
    n_configs: int
    config: Mapping[str, Any]
    data_window: Mapping[str, Any]
    cost_scenario: Any
    sharpe: float          # per observation; for a sweep, the mean of the sweep's Sharpes
    sharpe_variance: float # 0 for a single trial; the sweep's cross-sectional variance
    n_obs: int
    skew: float
    kurtosis: float
    returns_hash: str | None
    evidence_level: str
    note: str
    recorded_at: str

    @classmethod
    def from_body(cls, seq: int, body: Mapping[str, Any]) -> "TrialRecord":
        return cls(
            seq=seq,
            kind=body["kind"],
            trial_id=body["trial_id"],
            n_configs=int(body["n_configs"]),
            config=body["config"],
            data_window=body["data_window"],
            cost_scenario=body["cost_scenario"],
            sharpe=float(body["sharpe"]),
            sharpe_variance=float(body["sharpe_variance"]),
            n_obs=int(body["n_obs"]),
            skew=float(body["skew"]),
            kurtosis=float(body["kurtosis"]),
            returns_hash=body.get("returns_hash"),
            evidence_level=body["evidence_level"],
            note=body.get("note", ""),
            recorded_at=body["recorded_at"],
        )


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class TrialLedger:
    """An append-only trial ledger stored as one JSONL file.

    Open with `TrialLedger.open(path, study)`. `clock` is injectable so tests (and
    replays) can fix the timestamps; it must return an ISO-8601 UTC string.
    """

    def __init__(self, path: Path, study: str, clock: Callable[[], str] = _now) -> None:
        self.path = Path(path)
        self.study = study
        self._clock = clock
        self._offset = 0
        self._last_hash = GENESIS
        self._next_seq = 0
        self._records: list[TrialRecord] = []
        self._by_id: dict[str, TrialRecord] = {}
        self._header: dict[str, Any] | None = None

    # ------------------------------------------------------------------ open / read

    @classmethod
    def open(cls, path: str | Path, study: str, clock: Callable[[], str] = _now) -> "TrialLedger":
        if not study or not isinstance(study, str):
            raise LedgerError("study must be a non-empty string")
        ledger = cls(Path(path), study, clock)
        ledger.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(ledger.path, os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, "r+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                ledger._refresh(handle)
                if ledger._header is None:
                    ledger._append_locked(
                        handle, {"kind": "header", "schema": SCHEMA, "study": study,
                                 "created_at": clock()}
                    )
                elif ledger._header.get("study") != study:
                    raise LedgerError(
                        f"{ledger.path} belongs to study {ledger._header.get('study')!r}, "
                        f"not {study!r}; one ledger per study keeps N honest"
                    )
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
        return ledger

    @classmethod
    def open_existing(cls, path: str | Path, clock: Callable[[], str] = _now) -> "TrialLedger":
        """Open a ledger that must already exist, taking its study name from its header."""
        p = Path(path)
        if not p.is_file():
            raise LedgerError(f"no ledger at {p}")
        try:
            with p.open("r", encoding="utf-8") as handle:
                header = json.loads(handle.readline())["body"]
            study = header["study"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise LedgerError(f"{p} does not start with a ledger header") from exc
        return cls.open(p, study, clock)

    def _refresh(self, handle: Any) -> None:
        """Read lines other writers appended since the last read, verifying the chain."""
        handle.seek(self._offset)
        data = handle.read()
        if not data:
            return
        if not data.endswith(b"\n"):
            raise LedgerError(f"{self.path}: truncated final line (crashed writer?)")
        for raw in data.decode("utf-8").splitlines():
            entry = json.loads(raw)
            body = entry["body"]
            expected = sha256_hex(self._last_hash + canonical_json(body))
            if entry.get("prev") != self._last_hash or entry.get("hash") != expected:
                raise LedgerError(f"{self.path}: hash chain broken at seq {entry.get('seq')}")
            if entry.get("seq") != self._next_seq:
                raise LedgerError(f"{self.path}: out-of-order seq {entry.get('seq')}")
            if body["kind"] == "header":
                if self._header is not None:
                    raise LedgerError(f"{self.path}: second header")
                self._header = body
            else:
                if self._header is None:
                    raise LedgerError(f"{self.path}: entry before header")
                rec = TrialRecord.from_body(entry["seq"], body)
                self._records.append(rec)
                self._by_id.setdefault(rec.trial_id, rec)
            self._last_hash = entry["hash"]
            self._next_seq += 1
        self._offset += len(data)

    def _append_locked(self, handle: Any, body: dict[str, Any]) -> None:
        entry = {
            "seq": self._next_seq,
            "prev": self._last_hash,
            "hash": sha256_hex(self._last_hash + canonical_json(body)),
            "body": body,
        }
        line = (canonical_json(entry) + "\n").encode("utf-8")
        handle.seek(0, os.SEEK_END)
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())
        self._refresh(handle)

    def _with_lock(self, fn: Callable[[Any], Any]) -> Any:
        fd = os.open(self.path, os.O_RDWR)
        with os.fdopen(fd, "r+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                self._refresh(handle)
                return fn(handle)
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def refresh(self) -> None:
        """Pick up entries other processes appended."""
        self._with_lock(lambda handle: None)

    # ------------------------------------------------------------------ writing

    def record(
        self,
        config: Mapping[str, Any],
        *,
        data_window: Mapping[str, Any],
        cost_scenario: Any,
        returns: Sequence[float] | np.ndarray | None = None,
        sharpe: float | None = None,
        n_obs: int | None = None,
        skew: float = 0.0,
        kurtosis: float = 3.0,
        evidence_level: str = "in-sample",
        note: str = "",
    ) -> tuple[TrialRecord, bool]:
        """Record one evaluated configuration. Returns `(record, is_new)`.

        Give either `returns` (preferred: Sharpe, skew and kurtosis are computed and the
        return stream is hashed for duplicate detection) or `sharpe` and `n_obs`.
        Evaluating the same (config, window, cost) again returns the first record with
        `is_new=False`: a repeat is not a new hypothesis.
        """
        if evidence_level not in EVIDENCE_LEVELS:
            raise LedgerError(f"evidence_level must be one of {EVIDENCE_LEVELS}, got {evidence_level!r}")
        if not data_window:
            raise LedgerError("data_window is required (start, end, asset, interval ...)")
        r_hash: str | None = None
        if returns is not None:
            if sharpe is not None or n_obs is not None:
                raise LedgerError("give returns, or sharpe and n_obs, not both")
            m = sharpe_moments(returns)
            sharpe, n_obs, skew, kurtosis = (
                float(m["sharpe"]), int(m["n_obs"]), float(m["skew"]), float(m["kurtosis"]),
            )
            r_hash = returns_hash(returns)
        else:
            if sharpe is None or n_obs is None:
                raise LedgerError("give returns, or both sharpe and n_obs")
            if not math.isfinite(sharpe):
                raise LedgerError(f"sharpe must be finite, got {sharpe!r}")
            if not isinstance(n_obs, int) or isinstance(n_obs, bool) or n_obs < 2:
                raise LedgerError(f"n_obs must be an int >= 2, got {n_obs!r}")
            if not (math.isfinite(skew) and math.isfinite(kurtosis)):
                raise LedgerError("skew and kurtosis must be finite")
        trial_id = trial_identity(config, data_window, cost_scenario)

        def write(handle: Any) -> tuple[TrialRecord, bool]:
            existing = self._by_id.get(trial_id)
            if existing is not None:
                return existing, False
            body = {
                "kind": "trial", "trial_id": trial_id, "n_configs": 1,
                "config": dict(config), "data_window": dict(data_window),
                "cost_scenario": cost_scenario, "sharpe": float(sharpe),
                "sharpe_variance": 0.0, "n_obs": int(n_obs), "skew": float(skew),
                "kurtosis": float(kurtosis), "returns_hash": r_hash,
                "evidence_level": evidence_level, "note": note, "recorded_at": self._clock(),
            }
            self._append_locked(handle, body)
            return self._records[-1], True

        return self._with_lock(write)

    def record_sweep(
        self,
        family: Mapping[str, Any],
        *,
        n_configs: int,
        sharpe_mean: float,
        sharpe_variance: float,
        n_obs: int,
        data_window: Mapping[str, Any],
        cost_scenario: Any,
        evidence_level: str = "in-sample",
        note: str = "",
    ) -> tuple[TrialRecord, bool]:
        """Count a sweep of `n_configs` configurations without storing each row.

        `family` describes the grid (axes, ranges). `sharpe_mean` and `sharpe_variance`
        are the per-observation mean and cross-sectional variance (ddof=1) of the
        sweep's Sharpes. The sweep adds `n_configs` to N, and it is never discounted for
        duplicates: nothing here proves the rows distinct, so the count stays whole.
        """
        if evidence_level not in EVIDENCE_LEVELS:
            raise LedgerError(f"evidence_level must be one of {EVIDENCE_LEVELS}, got {evidence_level!r}")
        if not isinstance(n_configs, int) or isinstance(n_configs, bool) or n_configs < 1:
            raise LedgerError(f"n_configs must be an int >= 1, got {n_configs!r}")
        if not (math.isfinite(sharpe_mean) and math.isfinite(sharpe_variance)) or sharpe_variance < 0:
            raise LedgerError("sharpe_mean must be finite and sharpe_variance finite and >= 0")
        if n_configs == 1 and sharpe_variance != 0:
            raise LedgerError("a one-configuration sweep has no cross-sectional variance")
        if not isinstance(n_obs, int) or isinstance(n_obs, bool) or n_obs < 2:
            raise LedgerError(f"n_obs must be an int >= 2, got {n_obs!r}")
        if not data_window:
            raise LedgerError("data_window is required")
        trial_id = sha256_hex(
            canonical_json({"sweep": dict(family), "n": n_configs, "window": data_window,
                            "cost": cost_scenario})
        )

        def write(handle: Any) -> tuple[TrialRecord, bool]:
            existing = self._by_id.get(trial_id)
            if existing is not None:
                return existing, False
            body = {
                "kind": "sweep", "trial_id": trial_id, "n_configs": n_configs,
                "config": dict(family), "data_window": dict(data_window),
                "cost_scenario": cost_scenario, "sharpe": float(sharpe_mean),
                "sharpe_variance": float(sharpe_variance), "n_obs": n_obs, "skew": 0.0,
                "kurtosis": 3.0, "returns_hash": None, "evidence_level": evidence_level,
                "note": note, "recorded_at": self._clock(),
            }
            self._append_locked(handle, body)
            return self._records[-1], True

        return self._with_lock(write)

    def record_unscored(
        self,
        config: Mapping[str, Any],
        *,
        data_window: Mapping[str, Any],
        cost_scenario: Any,
        evidence_level: str = "in-sample",
        note: str = "",
    ) -> tuple[TrialRecord, bool]:
        """Count a configuration that was tried but produced no usable Sharpe.

        A candidate that was admitted and then could not be scored (too few trades, a
        crash) still spent a look at the data, so it adds to N. It carries no Sharpe and is
        left out of the pooled mean and variance, which describe only what was measured.
        """
        if evidence_level not in EVIDENCE_LEVELS:
            raise LedgerError(f"evidence_level must be one of {EVIDENCE_LEVELS}, got {evidence_level!r}")
        if not data_window:
            raise LedgerError("data_window is required")
        trial_id = trial_identity(config, data_window, cost_scenario)

        def write(handle: Any) -> tuple[TrialRecord, bool]:
            existing = self._by_id.get(trial_id)
            if existing is not None:
                return existing, False
            body = {
                "kind": "unscored", "trial_id": trial_id, "n_configs": 1, "config": dict(config),
                "data_window": dict(data_window), "cost_scenario": cost_scenario, "sharpe": 0.0,
                "sharpe_variance": 0.0, "n_obs": 0, "skew": 0.0, "kurtosis": 3.0,
                "returns_hash": None, "evidence_level": evidence_level, "note": note,
                "recorded_at": self._clock(),
            }
            self._append_locked(handle, body)
            return self._records[-1], True

        return self._with_lock(write)

    # ------------------------------------------------------------------ reading

    @property
    def head_hash(self) -> str:
        """Hash of the newest entry. Store it elsewhere to make truncation detectable."""
        return self._last_hash

    @property
    def n_entries(self) -> int:
        """Number of entries in the chain, the header included."""
        return self._next_seq

    @staticmethod
    def repair_truncated(path: str | Path) -> int:
        """Cut a partial final line left by a crash mid-append; return the bytes removed.

        An explicit, logged repair: `open` refuses a ledger whose last line is incomplete
        rather than guess. Only a final line with no newline is removed, and the removed
        text is appended to `<path>.repair.log`. A ledger damaged anywhere else is not
        touched and must be investigated by hand.
        """
        p = Path(path)
        data = p.read_bytes()
        if not data or data.endswith(b"\n"):
            return 0
        keep = data.rfind(b"\n") + 1
        removed = data[keep:]
        with p.with_name(p.name + ".repair.log").open("ab") as log:
            log.write(canonical_json({"at": _now(), "removed_bytes": len(removed)}).encode() + b"\n")
            log.write(removed + b"\n")
        with p.open("r+b") as handle:
            handle.truncate(keep)
            handle.flush()
            os.fsync(handle.fileno())
        return len(removed)

    @property
    def records(self) -> list[TrialRecord]:
        return list(self._records)

    def get(self, trial_id: str) -> TrialRecord | None:
        return self._by_id.get(trial_id)

    @property
    def raw_trials(self) -> int:
        """Every counted configuration, repeats excluded, nothing else discounted."""
        return sum(r.n_configs for r in self._unique_records())

    def _unique_records(self) -> list[TrialRecord]:
        seen: set[str] = set()
        out: list[TrialRecord] = []
        for r in self._records:
            if r.trial_id not in seen:
                seen.add(r.trial_id)
                out.append(r)
        return out

    def effective_trials(self) -> float:
        """Trials with identical return streams merged; sweeps and the rest stay whole."""
        hashes: set[str] = set()
        total = 0
        for r in self._unique_records():
            if r.kind == "trial" and r.returns_hash is not None:
                if r.returns_hash in hashes:
                    continue
                hashes.add(r.returns_hash)
            total += r.n_configs
        return float(total)

    def trial_sharpe_stats(self) -> tuple[float, float, int]:
        """Pooled `(mean, variance, count)` of all scored trial Sharpes, sweeps included.

        Unscored trials count toward N but have no Sharpe, so `count` is the scored count.

        Sample variance (ddof=1) by the law of total variance: within-sweep variance plus
        the spread of the group means. A single trial is a group of size 1, variance 0.
        """
        groups = [(r.n_configs, r.sharpe, r.sharpe_variance)
                  for r in self._unique_records() if r.kind != "unscored"]
        n_total = sum(g[0] for g in groups)
        if n_total < 2:
            raise LedgerError(f"need >= 2 scored trials to estimate trial variance, have {n_total}")
        mean = sum(n * m for n, m, _ in groups) / n_total
        ss = sum((n - 1) * v + n * (m - mean) ** 2 for n, m, v in groups)
        return mean, ss / (n_total - 1), n_total

    def deflate(
        self,
        sharpe: float,
        n_obs: int,
        *,
        skew: float = 0.0,
        kurtosis: float = 3.0,
        use_effective: bool = True,
    ) -> DsrResult:
        """DSR of `sharpe` against this ledger's N and Sharpe variance.

        `use_effective=False` uses the raw count, which is the stricter test.
        Raises `DeflatedSharpeError` when the ledger holds fewer than 2 trials.
        """
        _, variance, _ = self.trial_sharpe_stats()
        n = self.effective_trials() if use_effective else float(self.raw_trials)
        if n < 2:
            raise DeflatedSharpeError(
                f"effective trial count is {n}; every counted trial had the same return stream"
            )
        return deflated_sharpe_ratio(
            sharpe, n_obs, n, variance, trial_mean=0.0, skew=skew, kurtosis=kurtosis
        )

    def deflate_record(self, trial_id: str, *, use_effective: bool = True) -> DsrResult:
        rec = self._by_id.get(trial_id)
        if rec is None:
            raise LedgerError(f"unknown trial id {trial_id!r}")
        if rec.kind != "trial":
            raise LedgerError(f"a {rec.kind} record has no single Sharpe to deflate")
        return self.deflate(rec.sharpe, rec.n_obs, skew=rec.skew, kurtosis=rec.kurtosis,
                            use_effective=use_effective)

    def summary(self) -> dict[str, Any]:
        recs = self._unique_records()
        out: dict[str, Any] = {
            "study": self.study,
            "path": str(self.path),
            "entries": len(recs),
            "raw_trials": self.raw_trials,
            "effective_trials": self.effective_trials(),
            "sweeps": sum(1 for r in recs if r.kind == "sweep"),
            "unscored": sum(1 for r in recs if r.kind == "unscored"),
            "by_evidence_level": {
                lvl: sum(r.n_configs for r in recs if r.evidence_level == lvl)
                for lvl in EVIDENCE_LEVELS
            },
            "first_recorded_at": recs[0].recorded_at if recs else None,
            "last_recorded_at": recs[-1].recorded_at if recs else None,
            "head_hash": self._last_hash,
            "n_entries": self._next_seq,
        }
        scored = [r for r in recs if r.kind != "unscored"]
        if sum(r.n_configs for r in scored) >= 2:
            mean, var, _ = self.trial_sharpe_stats()
            out["trial_sharpe_mean"] = mean
            out["trial_sharpe_variance"] = var
        if scored:
            out["max_trial_sharpe"] = max(r.sharpe for r in scored)
        return out

    # ------------------------------------------------------------------ integrity

    def verify(self, *, expected_head: str | None = None,
               expected_entries: int | None = None) -> list[str]:
        """Re-read the whole file from the start; return a list of problems (empty = ok).

        With `expected_head` and `expected_entries` (stored when the ledger was last
        relied on) it also detects dropped newest entries and a rewritten history.
        """
        problems: list[str] = []
        prev = GENESIS
        expected_seq = 0
        try:
            lines = self.path.read_bytes().decode("utf-8").split("\n")
        except OSError as exc:
            return [f"cannot read {self.path}: {exc}"]
        if lines and lines[-1] == "":
            lines.pop()
        else:
            problems.append("file does not end with a newline (truncated final line)")
        for i, raw in enumerate(lines):
            try:
                entry = json.loads(raw)
                body = entry["body"]
            except (ValueError, KeyError, TypeError):
                problems.append(f"line {i}: not a valid ledger entry")
                break
            if entry.get("seq") != expected_seq:
                problems.append(f"line {i}: seq {entry.get('seq')} != {expected_seq}")
            if entry.get("prev") != prev:
                problems.append(f"line {i}: prev hash does not match the line before")
            if entry.get("hash") != sha256_hex(prev + canonical_json(body)):
                problems.append(f"line {i}: hash does not match its body (edited?)")
            prev = entry.get("hash", prev)
            expected_seq += 1
        if not lines:
            problems.append("empty ledger file (no header)")
        if expected_entries is not None and expected_entries != expected_seq:
            problems.append(f"{expected_seq} entries on disk, {expected_entries} expected "
                            "(newest entries were dropped, or more were appended)")
        if expected_head is not None and expected_head != prev:
            problems.append("head hash differs from the one recorded")
        return problems
