"""Strategy lab: generate, test and paper-forward trading rules without fooling yourself.

Research only. Nothing here signs, sends or arms anything; the forward tester reads
local CSV caches that `backtester.core.fetch` writes. See `docs/STRATEGY-LAB.md`.

The design follows the repository's standard test protocol (research/RESEARCH-PLAN.json)
and the deep strategy optimizer's OP family: random search as the generator, every
candidate in an append-only trial ledger before it is scored, selection on discovery
data only, one bit of feedback from validation, a holdout opened once with a receipt,
the pass rule at stress cost against cash, buy-and-hold and a random-entry null, and a
frozen paper-forward test before any money.
"""
from __future__ import annotations

__all__ = ["evaluate", "forward", "ledger", "protocol", "space"]
