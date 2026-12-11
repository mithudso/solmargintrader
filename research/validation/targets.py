"""Build historical, causally ordered targets from the registered strategy library."""
from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path

from . import journal
from .replay import HISTORICAL_SIGNAL_SOURCE, Contract, EvidenceError

COLUMNS = ("ts", "open", "high", "low", "close", "volume")


def strategy_fingerprint(spec: dict) -> str:
    """Bind the canonical parameters, adapter and exact strategy implementation."""
    from backtester.core import types
    from research.lab import space

    space.make(spec)()
    root = Path(types.__file__).parent
    sources = {str(p.relative_to(root)): journal.sha256(p.read_bytes())
               for p in sorted(root.rglob("*.py"))}
    sources["lab.space"] = journal.sha256(Path(space.__file__).read_bytes())
    sources["validation.targets"] = journal.sha256(Path(__file__).read_bytes())
    return journal.sha256(journal.canonical({"spec": spec, "sources": sources}))


def generate(cfg: Contract, spec: dict, archive: Path, interval: str) -> Iterator[dict]:
    """Use only immutable bars closed by the decision clock; classify the clock as reconstructed."""
    import numpy as np

    from backtester.core import history_store
    from backtester.core.types import INTERVAL_SECONDS, BarWindow
    from research.lab import space

    delay = cfg.historical_publication_delay_ms
    snapshot = cfg.history_snapshot_sha256
    if cfg.signal_source != HISTORICAL_SIGNAL_SOURCE or delay is None or snapshot is None:
        raise EvidenceError("the contract must identify the historical signal reconstruction")
    if strategy_fingerprint(spec) != cfg.strategy_sha256:
        raise EvidenceError("registered strategy fingerprint differs from the contract")
    if interval not in INTERVAL_SECONDS:
        raise EvidenceError("unknown bar interval")
    step = INTERVAL_SECONDS[interval]
    step_ms = step * 1_000
    first_close = (cfg.start_ms + step_ms - 1) // step_ms * step
    last_close = (cfg.end_ms - delay) // step_ms * step
    strategy = space.make(spec)()
    warm = strategy.warmup_bars()
    first_bar_open = first_close - step
    last_bar_open = last_close - step
    if first_bar_open > last_bar_open:
        raise EvidenceError("the frozen window contains no complete bars")
    info, rows = history_store.read_history(archive, snapshot, first_bar_open - warm * step, last_bar_open)
    if (info["instrument"], info["venue"], info["interval_seconds"]) != (cfg.market, cfg.venue, step):
        raise EvidenceError("history snapshot market, venue or interval differs from the contract")
    arrays = [np.asarray(col, dtype=np.int64 if name == "ts" else np.float64)
              for name, col in zip(COLUMNS, zip(*rows, strict=True), strict=True)]
    for i in range(warm, len(rows)):
        target = float(strategy.on_bar(BarWindow(*arrays, i)))
        if not math.isfinite(target) or not 0 <= target <= 1:
            raise EvidenceError("strategy emitted a non-finite or unsupported spot target")
        closed_ms = (rows[i][0] + step) * 1_000
        yield {
            "kind": "target", "id": f"bar-{closed_ms}", "market": cfg.market, "venue": cfg.venue,
            "source": cfg.signal_source, "event_ms": closed_ms, "seen_ms": closed_ms + delay,
            "capture_sha256": snapshot, "strategy_sha256": cfg.strategy_sha256,
            "target": f"{target:.12f}",
        }
