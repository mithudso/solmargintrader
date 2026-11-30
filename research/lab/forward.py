"""Paper-forward test of one frozen rule on bars that did not exist when it was frozen.

No network, no orders: `tick` reads the local CSV cache that
`python -m backtester.core.fetch` refreshes, decides the target exposure for every new
closed bar after the freeze, and appends it to `decisions.jsonl`. Earlier decisions are
recomputed on every tick and must match what was recorded: a rule whose past
decisions change when new bars arrive is repainting (DI-01), and the tick stops.

`report` scores the forward bars against cash, buy-and-hold and the random-entry null at
stress cost, and says how far the trial is from its pre-registered exit target. For
hourly Coinbase cohorts with commit-before-candle guarantees use
`ecosystem/meta_forward.py`; this tester is the cache-based counterpart for any
registered rule and interval.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from backtester.core.engine import run_backtest
from backtester.core.types import INTERVAL_SECONDS

from . import evaluate as ev
from .protocol import DISCLAIMER, PASS_RULE, _jsonable, load
from .space import describe, make, spec_id, validate_spec

FROZEN = "frozen.json"
DECISIONS = "decisions.jsonl"


class ForwardError(RuntimeError):
    pass


def _code_hashes() -> dict[str, str]:
    from backtester.core import engine
    roots = [Path(engine.__file__).parent, Path(__file__).parent]
    out: dict[str, str] = {}
    for root in roots:
        for p in sorted(root.rglob("*.py")):
            out[f"{root.name}/{p.relative_to(root)}"] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def freeze(directory: str | Path, spec: dict[str, Any], *, asset: str, interval: str, data: str | Path,
           fee_bps: float, slippage_bps: float, stress_bps: float, min_exits: int = PASS_RULE["min_exits"],
           bars_per_exit: float | None = None, source: str = "manual") -> dict[str, Any]:
    """Write the frozen contract. Everything a reading needs is fixed here, before any forward bar."""
    out = Path(directory)
    if (out / FROZEN).exists():
        raise ForwardError(f"{out / FROZEN} exists; a frozen rule is never re-frozen (start a new directory)")
    validate_spec(spec)
    arrays, checksum = load(data, asset, interval, run="latest")
    freeze_ts = int(arrays["ts"][-1])
    warm = int(make(spec)().warmup_bars())
    if arrays["ts"].size < warm:
        raise ForwardError(f"the cache holds {arrays['ts'].size} gap-free bars; the rule needs {warm} to warm up")
    step = INTERVAL_SECONDS[interval]
    expected_days = (min_exits * bars_per_exit * step / 86400.0) if bars_per_exit else None
    frozen = {
        "spec": spec, "spec_id": spec_id(spec), "label": describe(spec), "asset": asset, "interval": interval,
        "data": Path(data).name, "freeze_ts": freeze_ts,
        "freeze_utc": datetime.fromtimestamp(freeze_ts, UTC).isoformat(),
        "history_checksum": checksum, "warmup_hash": _warm_hash(arrays, int(arrays["ts"].size), warm), "costs": {"base": [fee_bps, slippage_bps], "stress": [stress_bps, 0.0]},
        "pass_rule": {**PASS_RULE, "evidence_level": "paper-forward",
                      "note": "frozen before the first forward bar; reading before the exit target is reached is a progress check, not a verdict"},
        "exit_target": min_exits, "expected_days_to_target": expected_days, "source": source,
        "code": _code_hashes(), "disclaimer": DISCLAIMER,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / FROZEN).write_text(json.dumps(_jsonable(frozen), indent=2, sort_keys=True) + "\n")
    return frozen


def _warm_hash(arrays: dict[str, np.ndarray], first: int, warm: int) -> str:
    """Hash of the warm-up bars the first forward decision depends on.

    Decisions are recomputed from these bars on every tick, so a rewritten pre-freeze
    history would change forward results without changing any recorded decision.
    """
    digest = hashlib.sha256()
    for key in ("ts", "open", "high", "low", "close", "volume"):
        digest.update(np.ascontiguousarray(arrays[key][max(0, first - warm):first]).tobytes())
    return digest.hexdigest()


def _check_history(frozen: dict[str, Any], arrays: dict[str, np.ndarray], first: int) -> None:
    warm = int(make(frozen["spec"])().warmup_bars())
    if first - warm < 0:
        raise ForwardError("the cache does not hold enough history before the freeze to warm the rule up")
    if "warmup_hash" in frozen and _warm_hash(arrays, first, warm) != frozen["warmup_hash"]:
        raise ForwardError("the bars before the freeze differ from those frozen: the cache was rewritten "
                           "or refetched from another source (DI-37); this forward test is void")


def _frozen(directory: Path) -> dict[str, Any]:
    path = directory / FROZEN
    if not path.exists():
        raise ForwardError(f"no {FROZEN} in {directory}; run forward-freeze first")
    return json.loads(path.read_text())


def _decisions(directory: Path) -> list[dict[str, Any]]:
    path = directory / DECISIONS
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _forward_run(frozen: dict[str, Any], data: str | Path, cost: str):
    arrays, _ = load(data, frozen["asset"], frozen["interval"], run="latest")
    ts = arrays["ts"]
    first = int(np.searchsorted(ts, frozen["freeze_ts"], side="right"))
    _check_history(frozen, arrays, first)
    if first >= ts.size:
        return arrays, first, None
    cfg = ev.config(frozen["interval"], *frozen["costs"][cost])
    seg = ev.run_segment(make(frozen["spec"]), arrays, first, ts.size, cfg) if ts.size - first >= 3 else None
    return arrays, first, seg


def tick(directory: str | Path, data: str | Path) -> dict[str, Any]:
    """Append decisions for new forward bars; refuse if any recorded decision changed."""
    out = Path(directory)
    frozen = _frozen(out)
    current = _code_hashes()
    note = ""
    if frozen.get("code", current) != current:
        # Recorded, not fatal: a fix elsewhere in the engine is normal, and the repaint
        # check below catches any change that alters this rule's past decisions.
        changed = sorted(k for k in set(frozen["code"]) | set(current) if frozen["code"].get(k) != current.get(k))
        note = f"engine or lab code changed since the freeze: {changed[:5]}"
    arrays, _ = load(data, frozen["asset"], frozen["interval"], run="latest")
    ts = arrays["ts"]
    first = int(np.searchsorted(ts, frozen["freeze_ts"], side="right"))
    factory = make(frozen["spec"])
    warm = int(factory().warmup_bars())
    _check_history(frozen, arrays, first)
    lead = first - warm
    if first >= ts.size:
        return {"new": 0, "recorded": len(_decisions(out)), "note": note or "no bar after the freeze yet"}
    sub = {k: v[lead:] for k, v in arrays.items()}
    res = run_backtest(factory(), sub, ev.config(frozen["interval"], *frozen["costs"]["stress"]), close_at_end=False)
    targets = {int(t): float(e) for t, e in zip(sub["ts"][warm:], res.exposure[warm:])}
    recorded = _decisions(out)
    for row in recorded:
        now = targets.get(row["ts"])
        if now is None or abs(now - row["exposure"]) > 1e-9:
            raise ForwardError(f"decision for bar {row['ts']} changed from {row['exposure']} to {now}: "
                               "the rule repaints or the cached history was rewritten (DI-01, DI-37)")
    seen = {row["ts"] for row in recorded}
    new = [{"ts": t, "exposure": e, "recorded_utc": datetime.now(UTC).isoformat()}
           for t, e in sorted(targets.items()) if t not in seen]
    if new:
        with (out / DECISIONS).open("a", encoding="utf-8") as handle:
            for row in new:
                handle.write(json.dumps(row, sort_keys=True) + "\n")
    return {"new": len(new), "recorded": len(recorded) + len(new), "note": note}


def report(directory: str | Path, data: str | Path, *, null_draws: int = 200, seed: int = 0) -> dict[str, Any]:
    out = Path(directory)
    frozen = _frozen(out)
    verdict_path = out / "verdict.json"
    if verdict_path.exists():
        # The verdict is written once, at the first reading that reaches the exit
        # target; re-reading later would let the status flip (optional stopping).
        return json.loads(verdict_path.read_text())
    arrays, first, seg = _forward_run(frozen, data, "stress")
    if seg is None or not seg.usable:
        result = {"status": "waiting", "forward_bars": max(0, len(arrays["ts"]) - first)}
    else:
        cfg = ev.config(frozen["interval"], *frozen["costs"]["stress"])
        bh = ev.buy_and_hold(arrays, first, len(arrays["ts"]), cfg)
        warm = int(make(frozen["spec"])().warmup_bars())
        null = ev.random_entry_null(arrays, seg, warm, cfg, draws=null_draws, seed=seed)
        pct = float(np.mean(null < seg.total_return)) if null.size else float("nan")
        lb = ev.bootstrap_mean_lower(seg.episodes, seed=seed)
        target = frozen["exit_target"]
        reached = seg.exits >= target
        passes = reached and math.isfinite(lb) and lb > 0 and seg.total_return > max(0.0, bh.total_return) \
            and math.isfinite(pct) and pct >= PASS_RULE["min_random_entry_percentile"]
        status = ("pass (paper-forward)" if passes else "fail (paper-forward)") if reached else \
            f"running ({seg.exits}/{target} exits; progress check only)"
        result = {
            "status": status, "forward_bars": int(seg.returns.size), "exits": seg.exits,
            "return_stress": seg.total_return, "buy_and_hold_stress": bh.total_return,
            "mean_trade": float(np.mean(seg.episodes)) if seg.episodes else float("nan"),
            "mean_trade_lower95": lb, "random_entry_percentile": pct,
            "exposure_share": float(np.mean(np.abs(seg.exposure) > 1e-12)),
        }
    summary = {"label": frozen["label"], "asset": frozen["asset"], "interval": frozen["interval"],
               "freeze_utc": frozen["freeze_utc"], "decisions_recorded": len(_decisions(out)),
               "disclaimer": DISCLAIMER, **result}
    (out / "forward_report.json").write_text(json.dumps(_jsonable(summary), indent=2, sort_keys=True) + "\n")
    if summary["status"].startswith(("pass", "fail")):
        verdict_path.write_text(json.dumps(_jsonable(summary), indent=2, sort_keys=True) + "\n")
    return summary
