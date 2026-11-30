"""The lab's bridge to the one trial counter: `backtester.core.trial_ledger`.

The lab keeps a per-study log (`ledger.jsonl`: contract hash, admissions, looks, the
holdout receipt). That log is about the *protocol* and stays as it is. What it must not do
is own the **count** the Deflated Sharpe is deflated by: two counters drift apart, and the
repository already caught one DSR that moved with whichever N a study chose to report.

So every scored trial is mirrored into one core ledger per asset and interval,
`<root>/global/<asset>-<interval>.jsonl`, and the lab reads its N and trial-Sharpe variance
back from it. The core ledger is hash-chained, counts a repeat once, and pools the variance
over every trial that counts, which is the pair of numbers `deflated_sharpe` needs.

* **Identity.** A trial is (spec, data window, stress cost). The same spec scored on the
  same bars under another seed or study is the same trial and counts once; a new window or
  cost is a new trial.
* **Admitted but not scored** (too few trades in any block) still spent a look at the data,
  so it is recorded as `unscored`: it adds to N and stays out of the Sharpe pool.
* **Backfill** reads every *closed* lab study under the root and mirrors what is missing,
  so studies run before this existed (`research/json/lab/*`) count too. It is idempotent.
  An open study's admitted candidates count as `pending` until it closes, so N never dips.

What this does not do: it does not count the repository's other sweeps (the 6,048 ZEC
configurations, the 1,707 templates). Those enter with `TrialLedger.record_sweep` once
their Sharpe mean and variance are read from their result files; none is invented here.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from backtester.core.trial_ledger import LedgerError as CoreLedgerError
from backtester.core.trial_ledger import TrialLedger as CoreLedger
from backtester.core.trial_ledger import trial_identity

LAB_LEDGER = "ledger.jsonl"
GLOBAL_DIR = "global"


def global_path(root: str | Path, asset: str, interval: str) -> Path:
    return Path(root) / GLOBAL_DIR / f"{asset}-{interval}.jsonl"


def open_global(root: str | Path, asset: str, interval: str) -> CoreLedger:
    return CoreLedger.open(global_path(root, asset, interval), f"lab-global-{asset}-{interval}")


def _window(contract: dict[str, Any]) -> dict[str, Any]:
    return {"asset": contract["asset"], "interval": contract["interval"],
            "first_ts": contract["first_ts"], "last_ts": contract["last_ts"],
            "data_checksum": contract["data_checksum"], "discovery": contract["discovery"]}


def _paths_bars(contract: dict[str, Any]) -> int:
    """Bars in one CPCV test path: the n_obs behind a per-period Sharpe."""
    cp = contract["cpcv"]
    return int(contract["discovery"][1] * cp["k_test"] // cp["n_groups"])


def _identity(contract: dict[str, Any], trial_id: str, spec: dict[str, Any]):
    return _window(contract), contract["costs"]["stress"], {"spec": spec, "lab_id": trial_id}


def mirror(core: CoreLedger, contract: dict[str, Any], trial_id: str, spec: dict[str, Any],
           result: dict[str, Any] | None) -> bool:
    """Record one trial in the core ledger; True when it was new there.

    `result` is the lab's `trial` event (or `None` for an admitted trial never scored). A
    trial without a finite stress per-period Sharpe is recorded `unscored`.
    """
    window, cost, config = _identity(contract, trial_id, spec)
    # Same population the lab's own trial variance used: every finite stress per-period
    # Sharpe, including blocks flagged `insufficient`, whose noisy medians make the variance
    # (and so the Deflated Sharpe's benchmark) larger, the conservative direction.
    sharpe = None if result is None else result["stress"].get("per_period_median")
    n_obs = _paths_bars(contract)
    if sharpe is not None and math.isfinite(sharpe) and n_obs >= 2:
        _, new = core.record(config, data_window=window, cost_scenario=cost,
                             sharpe=float(sharpe), n_obs=n_obs,
                             note=f"lab study {contract['seed']}: {result.get('label', '')}"[:200])
        return new
    _, new = core.record_unscored(config, data_window=window, cost_scenario=cost,
                                  note="admitted by a lab study but not scored")
    return new


def _read_events(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


NEEDED = ("asset", "interval", "first_ts", "last_ts", "data_checksum", "discovery", "cpcv", "costs")
CLOSING = ("holdout_result", "study_closed")


def _studies(root: str | Path, asset: str, interval: str):
    """`(events, contract)` of every lab study under `root` for this asset and interval."""
    for path in sorted(Path(root).rglob(LAB_LEDGER)):
        if GLOBAL_DIR in path.relative_to(root).parts:
            continue
        events = _read_events(path)
        contract = next((e["contract"] for e in events if e["event"] == "contract"), None)
        if contract and contract.get("asset") == asset and contract.get("interval") == interval:
            yield events, contract


def backfill(root: str | Path, asset: str, interval: str) -> int:
    """Mirror every closed lab study under `root` for this asset and interval; return trials added.

    An open study is left alone: its admitted candidates are still being scored, and
    recording one `unscored` early would keep it that way after the study resumes. They
    count as `pending` until the study closes. A study whose contract lacks what a mirror
    needs is never mirrored; its admissions stay `pending` so they are not lost.
    """
    core = open_global(root, asset, interval)
    added = 0
    for events, contract in _studies(root, asset, interval):
        if not all(k in contract for k in NEEDED) or not any(e["event"] in CLOSING for e in events):
            continue
        scored = {e["id"]: e for e in events if e["event"] == "trial"}
        for e in events:
            if e["event"] == "admit":
                added += int(mirror(core, contract, e["id"], e["spec"], scored.get(e["id"])))
    return added


def pending(root: str | Path, asset: str, interval: str, core: CoreLedger | None = None) -> int:
    """Admitted candidates not yet in the core ledger (open or unmirrorable studies).

    A candidate an open study has already mirrored is in the core ledger, so it is not
    counted twice.
    """
    core = core or open_global(root, asset, interval)
    total = 0
    for events, contract in _studies(root, asset, interval):
        closed = any(e["event"] in CLOSING for e in events)
        mirrorable = all(k in contract for k in NEEDED)
        if closed and mirrorable:
            continue
        for tid in {e["id"] for e in events if e["event"] == "admit"}:
            spec = next(e["spec"] for e in events if e["event"] == "admit" and e["id"] == tid)
            if mirrorable:
                window, cost, config = _identity(contract, tid, spec)
                if core.get(trial_identity(config, window, cost)) is not None:
                    continue
            total += 1
    return total


def global_stats(root: str | Path, asset: str, interval: str) -> dict[str, Any]:
    """N and the pooled trial-Sharpe variance for one asset and interval.

    `n_total` is the core ledger's count plus candidates still pending, so a study that has
    admitted candidates it has not yet scored never lowers N.
    """
    backfill(root, asset, interval)
    core = open_global(root, asset, interval)
    wait = pending(root, asset, interval, core)
    out: dict[str, Any] = {"n_raw": core.raw_trials, "pending": wait,
                           "n_total": core.raw_trials + wait, "scored": 0,
                           "variance": float("nan"), "mean": float("nan"),
                           "path": str(core.path), "head_hash": core.head_hash,
                           "n_entries": core.n_entries}
    try:
        mean, variance, scored = core.trial_sharpe_stats()
    except CoreLedgerError:
        return out
    out.update({"mean": mean, "variance": variance, "scored": scored})
    return out
