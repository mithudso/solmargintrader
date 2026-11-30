"""Append-only trial ledger with a contract hash and a one-time holdout receipt.

Why a ledger: the deflated Sharpe ratio needs the number of configurations tried,
and every untracked trial makes the best result look better by chance. The study's
contract (data, splits, costs, pass rule, budget) is hashed before the first
proposal, so a change of any of them is a new study, not a silent re-run (OP-09).
The holdout is opened by writing a receipt first; a second open is refused even if
the first crashed after the receipt (a crash still consumes it).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .space import canonical

LEDGER = "ledger.jsonl"


class LedgerError(RuntimeError):
    pass


def contract_hash(contract: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(contract).encode()).hexdigest()


class TrialLedger:
    """One study's ledger: `<dir>/ledger.jsonl`, one JSON event per line."""

    def __init__(self, directory: str | Path) -> None:
        self.dir = Path(directory)
        self.path = self.dir / LEDGER
        self.events: list[dict[str, Any]] = []
        if self.path.exists():
            with self.path.open(encoding="utf-8") as handle:
                self.events = [json.loads(line) for line in handle if line.strip()]

    def _append(self, event: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        line = json.dumps(event, sort_keys=True, allow_nan=False, default=float)
        # Append and fsync: a ledger that loses its last line after a crash would
        # undercount trials, which is the one error a ledger exists to prevent.
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.events.append(event)

    # -- contract -----------------------------------------------------------
    def open(self, contract: dict[str, Any]) -> str:
        digest = contract_hash(contract)
        existing = [e for e in self.events if e["event"] == "contract"]
        if existing:
            if existing[0]["hash"] != digest:
                raise LedgerError(
                    "this ledger was opened under a different contract; a change of data, "
                    "splits, costs, pass rule or budget is a new study (use a new --out)")
            return digest
        self._append({"event": "contract", "hash": digest, "contract": contract})
        return digest

    @property
    def contract(self) -> dict[str, Any]:
        for event in self.events:
            if event["event"] == "contract":
                return event["contract"]
        raise LedgerError("ledger has no contract")

    # -- trials -------------------------------------------------------------
    def trials(self) -> list[dict[str, Any]]:
        return [e for e in self.events if e["event"] == "trial"]

    def admitted(self) -> set[str]:
        return {e["id"] for e in self.events if e["event"] == "admit"}

    def admit(self, trial_id: str, spec: dict[str, Any], budget: int) -> bool:
        """Record a candidate before it is scored; refuse duplicates and over-budget."""
        seen = self.admitted()
        if trial_id in seen:
            self._append({"event": "refused", "id": trial_id, "reason": "duplicate"})
            return False
        if len(seen) >= budget:
            raise LedgerError(f"trial budget of {budget} is spent")
        self._append({"event": "admit", "id": trial_id, "spec": spec})
        return True

    def record(self, trial_id: str, result: dict[str, Any]) -> None:
        self._append({"event": "trial", "id": trial_id, **result})

    def look(self, trial_id: str, stage: str, bit: bool) -> None:
        """A validation look reveals one bit to the selector (OP-07); count it (ST-25)."""
        self._append({"event": "look", "id": trial_id, "stage": stage, "bit": bool(bit)})

    def looks(self) -> int:
        return sum(1 for e in self.events if e["event"] == "look")

    # -- holdout ------------------------------------------------------------
    def holdout_opened(self) -> bool:
        return any(e["event"] == "holdout_receipt" for e in self.events)

    def open_holdout(self, trial_id: str) -> None:
        if self.holdout_opened():
            raise LedgerError("the holdout was already opened for this study; it cannot select again")
        self._append({"event": "holdout_receipt", "id": trial_id})

    def holdout_result(self) -> dict[str, Any] | None:
        for event in self.events:
            if event["event"] == "holdout_result":
                return event
        return None


def global_trial_count(root: str | Path, asset: str, interval: str) -> int:
    """Admitted trials across every lab ledger under `root` for one asset and interval.

    The deflated Sharpe ratio is deflated by this count, not by the study's own, so
    that running a second study on the same data does not reset the search burden.
    """
    total = 0
    for path in Path(root).rglob(LEDGER):
        ledger = TrialLedger(path.parent)
        try:
            contract = ledger.contract
        except LedgerError:
            continue
        if contract.get("asset") == asset and contract.get("interval") == interval:
            total += len(ledger.admitted())
    return total


def spent_holdouts(root: str | Path, asset: str, interval: str) -> list[tuple[int, int]]:
    """Timestamp ranges of holdouts already opened for one asset and interval.

    A holdout gates one decision. A second study whose bars include a spent holdout
    would select on it, so `run_study` refuses one before writing its contract.
    """
    spans: list[tuple[int, int]] = []
    for path in Path(root).rglob(LEDGER):
        ledger = TrialLedger(path.parent)
        try:
            contract = ledger.contract
        except LedgerError:
            continue
        if contract.get("asset") == asset and contract.get("interval") == interval \
                and ledger.holdout_opened() and "holdout_ts" in contract:
            spans.append((int(contract["holdout_ts"][0]), int(contract["holdout_ts"][1])))
    return spans
