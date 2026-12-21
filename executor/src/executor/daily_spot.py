"""Narrow the daily TradingView grant inside the wallet's existing swap lock."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal, localcontext
from pathlib import Path

from . import gates
from .authority import TV_ETH_STRATEGY, positive
from .config import Config
from .errors import Refused
from .journal import Journal
from .quote import QuoteReport
from .tokens import ETH_MINT, USDC_MINT, raw_to_ui

ENTRY_CAP_USD = Decimal("10")
MAX_PRICE_DEVIATION = Decimal("0.01")
MAX_SIGNAL_AGE_S = 120


@dataclass(frozen=True)
class DailySpot:
    exit_only: bool
    signal_time: int | None = None
    signal_usd: Decimal | None = None

    def fresh(self, now: float) -> None:
        if self.signal_time is not None and not 0 <= now - self.signal_time <= MAX_SIGNAL_AGE_S:
            raise Refused("daily ETH signal is in the future or older than 120 seconds")

    def bind_admission(self, admission: Callable, clock: Callable) -> Callable:
        """Recheck caller authority and signal age even after the journal writes."""
        if not callable(admission):
            raise Refused("live daily ETH requires direct admission")

        def check() -> None:
            try:
                accepted = admission()
            except Refused:
                raise
            except Exception:
                # A failed final browser or wallet read is a definite no-send.
                raise Refused("daily ETH admission could not be verified") from None
            if accepted is not None and accepted is not True:
                raise Refused("daily ETH admission denied")
            self.fresh(clock())

        return check

    def check_gate_config(self, cfg: Config) -> None:
        if cfg.gates.allow_failed_research_gate:
            raise Refused("daily ETH entries cannot override the research gate")
        if cfg.gates.soak_hours <= 0 or cfg.gates.min_dry_runs <= 0:
            raise Refused("daily ETH entries require a dry-run soak")

    def check_entry(self, cfg: Config, journal: Journal) -> None:
        self.check_gate_config(cfg)
        # Consume once at intent, even on a rejected send or after a complete exit.
        # An exact request replay has already returned under the wallet lock.
        for state in journal.states().values():
            intent = state.get("intent") or {}
            if intent.get("strategy") == TV_ETH_STRATEGY and intent.get("side") == "buy":
                raise Refused("daily ETH entry already used for this wallet, exits only")

    def before_send(self, cfg: Config, root: Path, report: QuoteReport, clock: Callable, killed: Callable) -> None:
        # The final caller admission reads both the wallet and TradingView. A
        # gate change or quote expiry during those reads still vetoes the send.
        if not self.exit_only:
            self.check_gate_config(cfg)
            if (
                not gates.research_status(root, cfg, TV_ETH_STRATEGY)[0]
                or not gates.soak_status(root, cfg, TV_ETH_STRATEGY)[0]
            ):
                raise Refused("daily ETH gate changed before send")
            if killed():
                raise Refused("daily ETH stopped before send")
        now = clock()
        self.fresh(now)
        if not 0 <= now - report.fetched_at <= cfg.rails.max_quote_age_s:
            raise Refused("daily ETH quote expired during admission")

    def verify(self, report: QuoteReport, evidence: dict, now: float) -> None:
        self.fresh(now)
        mark = positive(report.eth_price_usd, "daily ETH price")
        if self.signal_usd is not None and abs(mark - self.signal_usd) > self.signal_usd * MAX_PRICE_DEVIATION:
            raise Refused("Jupiter ETH price differs from the daily signal by more than 1%")
        sol_price = positive(report.sol_price_usd, "SOL price")
        if self.exit_only:
            return
        fee = evidence.get("fee_lamports")
        rent = evidence.get("retained_rent_lamports")
        if type(fee) is not int or fee <= 0 or type(rent) is not int or rent < 0:
            raise Refused("daily ETH entry requires measured network fees and retained rent")
        # Never let a below-par USDC price expand the owner's dollar grant.
        nominal = raw_to_ui(report.quote.in_raw, report.token_in.decimals)
        with localcontext() as ctx:
            ctx.prec, ctx.rounding = 60, ROUND_CEILING
            cost = max(nominal, positive(report.in_usd, "USDC value")) + raw_to_ui(fee + rent, 9) * sol_price
        if cost > ENTRY_CAP_USD:
            raise Refused("daily ETH entry including network fees and retained rent exceeds $10")


def scope(
    strategy: str | None, mint_in: str, mint_out: str, live: bool, exit_only: bool, context: dict | None
) -> DailySpot | None:
    pair = mint_in, mint_out
    if strategy != TV_ETH_STRATEGY:
        if ETH_MINT in pair:
            raise Refused("Portal ETH is reserved for tv-eth-daily")
        return None
    expected = (ETH_MINT, USDC_MINT) if exit_only else (USDC_MINT, ETH_MINT)
    if type(live) is not bool or type(exit_only) is not bool or pair != expected:
        raise Refused("daily ETH requires a USDC to ETH entry or a reduce-only ETH to USDC exit")
    if not live and context is None:
        return DailySpot(exit_only)
    if not isinstance(context, dict) or set(context) != {"event", "signal_time", "signal_usd"}:
        raise Refused("daily ETH requires a signal context")
    if context["event"] != ("close_long" if exit_only else "open_long"):
        raise Refused("daily ETH signal event does not match the swap")
    stamp, price = context["signal_time"], context["signal_usd"]
    if type(stamp) is not int or not 0 < stamp < 2**53:
        raise Refused("daily ETH signal time must be epoch seconds")
    if not isinstance(price, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,12})?", price):
        raise Refused("daily ETH signal price must be a decimal string")
    return DailySpot(exit_only, stamp, positive(price, "daily ETH signal price"))
