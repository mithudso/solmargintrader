"""Online false-discovery control for promoting strategies one at a time.

The repository runs many frozen forward tests that report on different dates (META-FORWARD,
the HYPE RSI trial, the ZEC ensembles, the Volty accounts). Promoting any of them when its
own p-value dips below 0.05 is repeated unadjusted testing: in a published audit it crossed
the line in 94.5% of 3,000 pure-noise paths. An online procedure fixes the budget over
the whole sequence: each test gets a threshold decided from the past only, and the share
of false promotions among all promotions stays at or below `alpha`.

Two procedures:

* `e-lond` (default): the e-value version of LOND (Xu and Ramdas). **It controls the false
  discovery rate under arbitrary dependence between the tests**, which is the right
  assumption here: every candidate is scored against the same market. Needs e-values,
  non-negative statistics with expectation at most 1 under the null. `betting_e_value`
  builds one from per-bar excess returns, and `p_to_e` calibrates a p-value into a (weak)
  e-value when nothing better exists.
* `lord++`: Ramdas et al.'s LORD++ on p-values. Its guarantee holds for **independent**
  p-values only; with positive dependence the rate can exceed `alpha`. It refuses to run
  unless you pass `assume_independent=True`, so the assumption is a decision, not a default.

What a promotion means: the candidate's null (its excess return never positive) was
rejected at a threshold set in advance, with the false-promotion rate controlled. It does
**not** mean the edge persists after promotion: a rule that was profitable and then decayed
passes the gate on old evidence. Keep monitoring after promotion.

Each candidate id is tested once. Re-submitting the same id returns the stored decision and
changes nothing; testing the same candidate again on new data is a new candidate with a new
id, and a new place in the sequence.

State lives in one JSON file, written atomically under a file lock, with the whole test log
kept so the decisions can be audited and replayed.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Sequence

import numpy as np

SCHEMA = "solmargintrader-online-fdr/v1"
E_CAP = 1e300   # an e-value this large is already beyond any threshold; it also keeps JSON finite
METHODS = ("e-lond", "lord++")


class FdrError(ValueError):
    """The gate refused an input or a configuration."""


def lord_gamma(j: int) -> float:
    """LORD++'s spending sequence, `gamma_j = 0.07720838 log(max(j,2)) / (j exp(sqrt(log j)))`.

    Non-negative, non-increasing from j = 2, and summing to 1 (Ramdas et al. 2017).
    """
    if j < 1:
        return 0.0
    return 0.07720838 * math.log(max(j, 2)) / (j * math.exp(math.sqrt(math.log(j))))


def basel_gamma(j: int) -> float:
    """`6 / (pi^2 j^2)`: sums to exactly 1; the usual default for LOND."""
    return 6.0 / (math.pi**2 * j**2) if j >= 1 else 0.0


def p_to_e(p: float, kappa: float = 0.5) -> float:
    """Calibrate a p-value into an e-value: `kappa * p^(kappa - 1)`, for `0 < kappa < 1`.

    Valid for any p-value that is uniform or stochastically larger under the null. It is a
    weak e-value (p = 0.001 gives about 15.8): it keeps the arbitrary-dependence guarantee
    at a large cost in power, which is the honest price of not having a better statistic.
    """
    if not 0 < kappa < 1:
        raise FdrError("kappa must be in (0, 1)")
    if not 0 < p <= 1 or not math.isfinite(p):
        raise FdrError(f"p must be in (0, 1], got {p!r}")
    return kappa * p ** (kappa - 1.0)


def betting_e_value(excess_returns: Sequence[float] | np.ndarray, lam: float, *,
                    loss_bound: float) -> float:
    """E-value for "the mean excess return per bar is not positive", by constant betting.

    `e = prod(1 + lam * x_t)`. If each bar's conditional mean excess return is at most 0
    (so no serial pattern can help), this is a non-negative supermartingale started at 1,
    so its final value is a valid e-value whatever the dependence and whatever the stopping
    rule. Two requirements keep it honest:

    * **`lam` must be fixed before the data is seen.** Choosing it from the data voids the
      guarantee. A good value is about `mean / variance` of the excess return you hope to
      find; too large a `lam` can wipe the bet out, too small wastes power.
    The result is capped at 1e300 so that overwhelming evidence stays a finite number.

    * **`loss_bound`** is the largest one-bar loss you accept as possible (for example 0.5
      for a 50% bar). `lam * loss_bound` must be below 1 so no factor is negative, and any
      bar worse than `-loss_bound` raises: a violated bound means the null cannot be
      treated as bounded and the e-value is undefined.
    """
    x = np.asarray(excess_returns, dtype="float64")
    if x.ndim != 1 or x.size < 1 or not np.all(np.isfinite(x)):
        raise FdrError("excess_returns must be a non-empty finite 1-D array")
    if not (math.isfinite(lam) and lam > 0 and math.isfinite(loss_bound) and loss_bound > 0):
        raise FdrError("lam and loss_bound must be positive and finite")
    if lam * loss_bound >= 1.0:
        raise FdrError(f"lam * loss_bound must be < 1, got {lam * loss_bound:.3g}")
    if x.min() < -loss_bound:
        raise FdrError(f"a bar lost {-x.min():.4g}, beyond the declared loss_bound {loss_bound}")
    log_e = float(np.sum(np.log1p(lam * x)))
    return min(math.exp(min(log_e, 700.0)), E_CAP)     # exp(700) ~ 1e304: no overflow


@dataclass(frozen=True)
class Decision:
    t: int                     # 1-based position in the sequence
    candidate_id: str
    alpha_t: float             # the threshold this test was held to
    statistic: float           # the e-value (e-lond) or p-value (lord++)
    statistic_kind: str        # "e" or "p"
    promoted: bool
    recorded_at: str
    note: str = ""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class PromotionGate:
    """A persistent online-FDR gate. Open one per study with `PromotionGate.open`."""

    def __init__(self, path: Path, state: dict[str, Any], clock: Callable[[], str]) -> None:
        self.path = path
        self._state = state
        self._clock = clock
        # The spending sequence is fixed by the method, and so is never persisted: a
        # sequence that could change mid-run would void the guarantee.
        self._gamma: Callable[[int], float] = (
            basel_gamma if state.get("method", "e-lond") == "e-lond" else lord_gamma
        )

    # ------------------------------------------------------------------ open / persist

    @classmethod
    def open(
        cls,
        path: str | Path,
        *,
        alpha: float = 0.05,
        method: str = "e-lond",
        assume_independent: bool = False,
        clock: Callable[[], str] = _now,
    ) -> "PromotionGate":
        """Create the gate file, or reopen it. A reopened gate keeps its stored settings;
        passing different `alpha` or `method` than the file holds raises, because changing
        the rule mid-sequence voids the guarantee.
        """
        if method not in METHODS:
            raise FdrError(f"method must be one of {METHODS}")
        if not 0 < alpha < 1:
            raise FdrError("alpha must be in (0, 1)")
        if method == "lord++" and not assume_independent:
            raise FdrError(
                "LORD++ is valid only for independent p-values; strategy tests on one market "
                "are not. Use method='e-lond', or pass assume_independent=True to accept that."
            )
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        gate = cls(p, {}, clock)
        with gate._locked(exclusive=True):
            if p.exists():
                state = gate._load()
                if state.get("alpha") != alpha or state.get("method") != method:
                    raise FdrError(
                        f"{p} was opened with alpha={state.get('alpha')} method={state.get('method')}; "
                        "do not change the rule of a running sequence"
                    )
            else:
                state = {"schema": SCHEMA, "alpha": alpha, "method": method,
                         "created_at": clock(), "tests": []}
                gate._store(state)
            gate._state = state
            gate._gamma = basel_gamma if method == "e-lond" else lord_gamma
        return gate

    # The gate file is replaced atomically (temp file, fsync, rename), so a crash leaves
    # either the old file or the new one, never an empty file that would look like a fresh
    # alpha budget. The lock lives on a sidecar file because the rename changes the inode.

    @contextlib.contextmanager
    def _locked(self, *, exclusive: bool) -> Iterator[None]:
        lock_path = self.path.with_name(self.path.name + ".lock")
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            yield
        finally:
            os.close(fd)        # closing releases the lock

    def _load(self) -> dict[str, Any]:
        try:
            text = self.path.read_text(encoding="utf-8")
            state = json.loads(text)
        except (OSError, ValueError) as exc:
            raise FdrError(f"{self.path} is unreadable or corrupt ({exc}); refusing to start a "
                           "fresh alpha budget over an existing sequence") from exc
        if state.get("schema") != SCHEMA or "tests" not in state:
            raise FdrError(f"{self.path} is not a promotion-gate file")
        return state

    def _store(self, state: dict[str, Any]) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(state, sort_keys=True, indent=2, allow_nan=False))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.path)
        dir_fd = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    # ------------------------------------------------------------------ thresholds

    @property
    def alpha(self) -> float:
        return float(self._state["alpha"])

    @property
    def method(self) -> str:
        return str(self._state["method"])

    def _rejection_times(self) -> list[int]:
        return [t["t"] for t in self._state["tests"] if t["promoted"]]

    def next_threshold(self) -> float:
        """The alpha the next candidate will be held to (`alpha_t`)."""
        t = len(self._state["tests"]) + 1
        rej = self._rejection_times()
        g = self._gamma
        if self.method == "e-lond":
            return self.alpha * g(t) * (len(rej) + 1)
        w0 = self.alpha / 2.0
        total = g(t) * w0
        if rej:
            total += (self.alpha - w0) * g(t - rej[0])
            total += self.alpha * sum(g(t - r) for r in rej[1:])
        return total

    # ------------------------------------------------------------------ submit

    def submit(
        self,
        candidate_id: str,
        *,
        e_value: float | None = None,
        p_value: float | None = None,
        note: str = "",
    ) -> Decision:
        """Test one candidate. Returns the stored decision if this id was already tested.

        e-lond takes `e_value` (or a `p_value`, which is calibrated by `p_to_e`); lord++
        takes `p_value` only.
        """
        if not candidate_id or not isinstance(candidate_id, str):
            raise FdrError("candidate_id must be a non-empty string")
        if (e_value is None) == (p_value is None):
            raise FdrError("give exactly one of e_value or p_value")
        if self.method == "lord++" and p_value is None:
            raise FdrError("lord++ tests p-values; pass p_value")

        with self._locked(exclusive=True):
            self._state = self._load()
            for rec in self._state["tests"]:
                if rec["candidate_id"] == candidate_id:
                    return Decision(**rec)
            alpha_t = self.next_threshold()
            if self.method == "e-lond":
                e = float(e_value) if e_value is not None else p_to_e(float(p_value))  # type: ignore[arg-type]
                if math.isnan(e) or e < 0:
                    raise FdrError("e_value must be >= 0 and not NaN")
                e = min(e, E_CAP)
                stat, kind, promoted = e, "e", e >= 1.0 / alpha_t
            else:
                p = float(p_value)  # type: ignore[arg-type]
                if not 0 <= p <= 1:
                    raise FdrError("p_value must be in [0, 1]")
                stat, kind, promoted = p, "p", p <= alpha_t
            decision = Decision(
                t=len(self._state["tests"]) + 1, candidate_id=candidate_id, alpha_t=alpha_t,
                statistic=stat, statistic_kind=kind, promoted=bool(promoted),
                recorded_at=self._clock(), note=note,
            )
            self._state["tests"].append(decision.__dict__.copy())
            self._store(self._state)
            return decision

    def refresh(self) -> None:
        with self._locked(exclusive=False):
            self._state = self._load()

    def decisions(self) -> list[Decision]:
        self.refresh()
        return [Decision(**rec) for rec in self._state["tests"]]

    def status(self) -> dict[str, Any]:
        self.refresh()
        tests = self._state["tests"]
        promoted = [t["candidate_id"] for t in tests if t["promoted"]]
        return {
            "method": self.method, "alpha": self.alpha, "tests": len(tests),
            "promoted": promoted, "next_threshold": self.next_threshold(),
            "guarantee": (
                "FDR <= alpha under arbitrary dependence (valid e-values)" if self.method == "e-lond"
                else "FDR <= alpha for independent p-values only"
            ),
            "scope": "controls false promotions in the past evidence; says nothing about persistence",
        }
