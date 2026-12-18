"""Dedicated SOL/USDC inventory. The existing executor owns quoting through settlement."""

from . import STRATEGY
from .engine import D, require


class Jupiter:
    def __init__(self, scope):
        from executor.registry import Context

        self.scope = scope
        self.ctx = Context.load()
        self.account = self.ctx.cfg.owner

    def _inventory(self, qty):
        from executor import ledger, tokens

        journal = self.ctx.engine.journal
        require(not journal.corrupt_lines(), "Executor journal is corrupt")
        positions = ledger.positions(journal.states(), STRATEGY)
        units = positions.get(tokens.WSOL_MINT, ledger.Position()).qty_raw
        require(units == qty * 10**9, "Executor inventory differs from ledger")

    def reconcile(self, qty, pending):
        from executor import tokens

        engine = self.ctx.engine
        engine.reconcile()
        journal = engine.journal
        require(
            not journal.corrupt_lines() and not journal.unresolved(),
            "Unresolved executor journal",
        )
        if not pending:
            self._inventory(qty)
            return None
        row = engine.authority.status(pending["id"])["request"]
        require(
            row and row["state"] == "terminal" and row["request_id"] == pending["id"],
            "Unresolved executor request",
        )
        if not row["intent_id"] and row["result"]["sent"] is False:
            return 0, 0, 0
        trade = journal.states()[row["intent_id"]]
        intent, outcome = trade["intent"], trade["outcome"]
        require(
            intent["caller_request_id"] == pending["id"]
            and intent["strategy"] == STRATEGY
            and intent["side"] == pending["side"]
            and intent["base_mint"] == tokens.WSOL_MINT,
            "Executor result mismatch",
        )
        if outcome["status"] in ("dropped", "rejected"):
            return 0, 0, 0
        if outcome["status"] == "failed":
            return 0, 0, outcome["fee_usd"]
        require(
            outcome["status"] == "confirmed" and outcome["post_verify_ok"] is True,
            "Executor post-trade check failed",
        )
        return D(outcome["base_raw"]) / 10**9, outcome["quote_usd"], outcome["fee_usd"]

    def plan(self, scope, side, size, clock):
        require(
            scope == self.scope and scope.asset == "SOL", "Unexpected Jupiter scope"
        )
        self._ready(side)
        return {}

    def _ready(self, side):
        from executor.config import load_config

        from executor import gates

        cfg = self.ctx.cfg
        require(cfg == load_config(create=False), "Executor configuration changed")
        if self.scope.mode == "live":
            require(cfg.mode == "live", "Executor disarmed")
            if side == "buy":
                require(
                    not cfg.gates.allow_failed_research_gate
                    and gates.research_status(self.ctx.engine.root, cfg, STRATEGY)[0],
                    "Dedicated executor research gate required",
                )

    def send(self, pending, live, admit):
        from executor.errors import Refused

        sell = pending["side"] == "sell"
        require(live == (self.scope.mode == "live"), "Executor mode changed")

        def admission():
            try:
                admit()
                self._ready(pending["side"])
                self._inventory(D(pending["size"]) if sell else D(0))
            except Exception:  # noqa: BLE001 - normalize to the executor's pre-send refusal
                raise Refused("Sniper admission changed") from None

        response = self.ctx.engine.swap(
            "SOL" if sell else "USDC",
            "USDC" if sell else "SOL",
            pending["size"],
            strategy=STRATEGY,
            live=live,
            exit_only=sell,
            reason=f"Sniper v2 spot {pending['side']} at UTC close {pending['bar']}",
            request_id=pending["id"],
            admission=admission,
        )
        if not live:
            require(
                response["mode"] == "dry-run"
                and response["sent"] is False
                and response["would_send"] is True,
                "Executor simulation refused",
            )
            return None
        require(
            response["request_id"] == pending["id"] and response["sent"] is True,
            "Executor receipt unavailable",
        )
        return response["id"]
