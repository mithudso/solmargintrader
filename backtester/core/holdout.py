"""Chronological splits and a sealed, spend-once holdout.

A holdout that is looked at twice is a validation set. Reusing it for selection is the
documented way research agents overfit: with k adaptively chosen queries the bias grows
like sqrt(k/n), and a Sharpe-2.94 survivor fell to 0.26 on its single holdout use. This
module makes the second look impossible rather than discouraged.

* `chronological_splits` cuts discovery / validation / holdout in time order, with a
  `gap` of bars between them. The gap is the purge: labels that look `h` bars ahead
  overlap the next split unless `gap >= h`.
* `SealedHoldout` stores the holdout data once, with its SHA-256, and lets `spend` run
  exactly one evaluation of at most `max_candidates` (default 3) pre-named candidates.
  The receipt is written with `O_EXCL` and fsynced **before** the evaluation runs, so a
  crash mid-evaluation still consumes the holdout. That is deliberate: a holdout whose
  result was seen and then discarded has been spent.
* `LadderFeedback` is what an agent that searches on the validation set may see: one bit,
  "improved on the running best by more than `eta`" (Blum and Hardt's Ladder). It never
  returns the score or the best so far.

The seal is procedural, not cryptographic: a process that can read the holdout file can
read the array. Run agents that propose or tune strategies without read access to the
sealed directory, and let only the evaluation step open it.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

SCHEMA = "solmargintrader-sealed-holdout/v1"


class HoldoutError(RuntimeError):
    """A sealed-holdout rule was broken (spent twice, wrong data, too many candidates)."""


class HoldoutSpent(HoldoutError):
    """The holdout has already been used."""


def chronological_splits(
    n_obs: int,
    fractions: Sequence[float] = (0.6, 0.2, 0.2),
    *,
    gap: int = 0,
    names: Sequence[str] = ("discovery", "validation", "holdout"),
) -> dict[str, tuple[int, int]]:
    """Time-ordered `[start, stop)` index ranges, separated by `gap` unused bars.

    `gap` bars are dropped after every split but the last. Pass at least the label
    horizon (and any indicator look-back that leaks across the boundary) so a sample at
    the end of one split cannot see the start of the next.
    """
    if len(fractions) != len(names) or len(fractions) < 2:
        raise ValueError("need one fraction per name and at least two splits")
    if any(not (f > 0) for f in fractions) or not math.isclose(sum(fractions), 1.0, abs_tol=1e-9):
        raise ValueError("fractions must be positive and sum to 1")
    if gap < 0 or not isinstance(n_obs, int) or isinstance(n_obs, bool):
        raise ValueError("n_obs must be an int and gap >= 0")
    usable = n_obs - gap * (len(fractions) - 1)
    if usable < len(fractions):
        raise ValueError(f"{n_obs} observations cannot hold {len(fractions)} splits with gap {gap}")
    out: dict[str, tuple[int, int]] = {}
    cursor = 0
    done = 0       # observations already assigned to earlier splits (gaps excluded)
    cumulative = 0.0
    for i, (name, frac) in enumerate(zip(names, fractions, strict=True)):
        cumulative += frac
        boundary = usable if i == len(fractions) - 1 else round(usable * cumulative)
        size = boundary - done
        if size < 1:
            raise ValueError(f"split {name!r} would be empty")
        out[name] = (cursor, cursor + size)
        done = boundary
        cursor += size + gap
    return out


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    _fsync_dir(path.parent)


def _array_sha256(arr: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(arr, dtype="<f8").tobytes()).hexdigest()


class SealedHoldout:
    """One sealed holdout in its own directory: manifest, data, receipt, result."""

    def __init__(self, directory: Path) -> None:
        self.dir = Path(directory)
        self._manifest_path = self.dir / "manifest.json"
        self._data_path = self.dir / "holdout.npy"
        self._receipt_path = self.dir / "receipt.json"
        self._result_path = self.dir / "result.json"

    # ------------------------------------------------------------------ create / open

    @classmethod
    def seal(
        cls,
        directory: str | Path,
        data: Sequence[float] | np.ndarray,
        *,
        description: Mapping[str, Any],
        max_candidates: int = 3,
        clock: Callable[[], str] = _now,
    ) -> "SealedHoldout":
        """Store `data` (a 1-D float array, e.g. per-bar returns) and freeze its hash.

        `description` must say what the data is (asset, window, interval, cost): it is
        frozen in the manifest next to the hash.
        """
        arr = np.asarray(data, dtype="float64")
        if arr.ndim != 1 or arr.size < 2 or not np.all(np.isfinite(arr)):
            raise HoldoutError("holdout data must be a finite 1-D array of at least 2 values")
        if not description:
            raise HoldoutError("description is required")
        if not isinstance(max_candidates, int) or isinstance(max_candidates, bool) or max_candidates < 1:
            raise HoldoutError("max_candidates must be an int >= 1")
        holdout = cls(Path(directory))
        holdout.dir.mkdir(parents=True, exist_ok=True)
        if holdout._manifest_path.exists():
            raise HoldoutError(f"{holdout.dir} already holds a sealed holdout; seal a new directory")
        np.save(holdout._data_path, arr)
        os.chmod(holdout._data_path, 0o400)
        manifest = {
            "schema": SCHEMA, "n_obs": int(arr.size), "data_sha256": _array_sha256(arr),
            "description": dict(description), "max_candidates": max_candidates,
            "sealed_at": clock(),
        }
        _atomic_write(holdout._manifest_path, json.dumps(manifest, sort_keys=True, indent=2))
        return holdout

    @classmethod
    def open(cls, directory: str | Path) -> "SealedHoldout":
        holdout = cls(Path(directory))
        if not holdout._manifest_path.exists():
            raise HoldoutError(f"no sealed holdout in {holdout.dir}")
        return holdout

    @property
    def manifest(self) -> dict[str, Any]:
        return json.loads(self._manifest_path.read_text(encoding="utf-8"))

    @property
    def spent(self) -> bool:
        return self._receipt_path.exists()

    def status(self) -> dict[str, Any]:
        """Manifest facts plus whether it was spent. Never returns the data or a result."""
        man = self.manifest
        return {
            "n_obs": man["n_obs"], "data_sha256": man["data_sha256"],
            "description": man["description"], "max_candidates": man["max_candidates"],
            "sealed_at": man["sealed_at"], "spent": self.spent,
            "result_written": self._result_path.exists(),
        }

    # ------------------------------------------------------------------ spend once

    def spend(
        self,
        candidates: Sequence[str],
        evaluate: Callable[[np.ndarray, Sequence[str]], Mapping[str, Any]],
        *,
        clock: Callable[[], str] = _now,
    ) -> dict[str, Any]:
        """Evaluate pre-named `candidates` on the holdout, exactly once, ever.

        `candidates` are the trial ids (from the trial ledger) frozen before the look;
        at most `max_candidates` and no duplicates. `evaluate(data, candidates)` returns a
        JSON-serialisable mapping, stored in `result.json`. If it raises, the holdout
        stays spent and the exception propagates.
        """
        man = self.manifest
        names = list(candidates)
        if not names or len(set(names)) != len(names) or not all(isinstance(c, str) and c for c in names):
            raise HoldoutError("candidates must be a non-empty list of distinct non-empty strings")
        if len(names) > man["max_candidates"]:
            raise HoldoutError(
                f"{len(names)} candidates exceed the {man['max_candidates']} this holdout allows; "
                "shortlist harder before looking"
            )
        data = np.load(self._data_path)
        if _array_sha256(data) != man["data_sha256"]:
            raise HoldoutError("holdout data no longer matches its sealed hash")
        receipt = {"schema": SCHEMA, "candidates": names, "spent_at": clock(),
                   "data_sha256": man["data_sha256"]}
        try:
            fd = os.open(self._receipt_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as exc:
            raise HoldoutSpent(f"{self.dir} was already spent; open a new holdout on new data") from exc
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(receipt, sort_keys=True, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        _fsync_dir(self.dir)
        result = dict(evaluate(data, names))
        record = {"receipt": receipt, "result": result}
        _atomic_write(self._result_path, json.dumps(record, sort_keys=True, indent=2, allow_nan=False))
        return record

    def read_result(self) -> dict[str, Any]:
        """The stored result, available only after the holdout was spent."""
        if not self._result_path.exists():
            raise HoldoutError("no result: the holdout was not spent, or its evaluation crashed")
        return json.loads(self._result_path.read_text(encoding="utf-8"))


class LadderFeedback:
    """Give a searching agent one bit per submission, and nothing else.

    `submit(score)` returns `True` only when `score` beats the best seen by more than
    `eta`, and then the best moves up; otherwise `False` and nothing changes. The best
    and the scores are not readable through the public interface. Higher is better.
    """

    def __init__(self, eta: float) -> None:
        if not (math.isfinite(eta) and eta >= 0):
            raise ValueError(f"eta must be finite and >= 0, got {eta!r}")
        self._eta = eta
        self._best = -math.inf
        self.submissions = 0

    def submit(self, score: float) -> bool:
        if not math.isfinite(score):
            raise ValueError(f"score must be finite, got {score!r}")
        self.submissions += 1
        if score > self._best + self._eta:
            self._best = score
            return True
        return False
