"""Point-in-time spot execution checks shared by historical replay and paper trials."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal, localcontext
from typing import Any

BPS = Decimal(10_000)
ZERO = Decimal(0)
ONE = Decimal(1)
HISTORICAL_SIGNAL_SOURCE = "registered-candle-reconstruction"


class EvidenceError(ValueError):
    """The trial cannot safely use the supplied evidence."""


def shape(item: Any, required: set[str], label: str) -> None:
    if not isinstance(item, dict) or item.keys() != required:
        raise EvidenceError(f"{label} must have exactly: {', '.join(sorted(required))}")


def number(value: Any, name: str, *, minimum: str = "0", maximum: str = "1000000000000") -> Decimal:
    if type(value) not in (int, str) or len(str(value)) > 40:
        raise EvidenceError(f"{name} must be a decimal string or integer")
    try:
        parsed = Decimal(value)
    except ArithmeticError as exc:
        raise EvidenceError(f"{name} is not a decimal") from exc
    if not parsed.is_finite() or not Decimal(minimum) <= parsed <= Decimal(maximum):
        raise EvidenceError(f"{name} is out of range")
    if parsed.as_tuple().exponent < -12:
        raise EvidenceError(f"{name} has more than 12 decimal places")
    return parsed


def integer(value: Any, name: str, *, minimum: int = 0, maximum: int = 10**14) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise EvidenceError(f"{name} is out of range")
    return value


def label(value: Any, name: str) -> str:
    if not isinstance(value, str) or not (1 <= len(value.strip()) == len(value) <= 180):
        raise EvidenceError(f"{name} must be a nonempty identifier, at most 180 characters")
    if any(ord(char) < 32 for char in value):
        raise EvidenceError(f"{name} contains a control character")
    return value


def digest(value: Any, name: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise EvidenceError(f"{name} must be a lowercase SHA-256 digest")
    return value


@dataclass(frozen=True)
class Contract:
    study: str
    candidate: str
    strategy_sha256: str
    market: str
    venue: str
    quote_source: str
    reference_source: str
    signal_source: str
    historical_publication_delay_ms: int | None
    history_snapshot_sha256: str | None
    data_grade: str
    start_ms: int
    end_ms: int
    opening_cash: Decimal
    fee_bps: Decimal
    fee_source_sha256: str
    fee_effective_ms: int
    fee_expiry_ms: int
    price_tick: Decimal
    size_step: Decimal
    cash_step: Decimal
    min_notional: Decimal
    max_participation: Decimal
    clock_uncertainty_ms: int
    max_quote_age_ms: int
    max_quote_gap_ms: int
    max_reference_age_ms: int
    max_basis_bps: Decimal
    max_spread_bps: Decimal
    max_signal_age_ms: int
    min_delay_ms: int
    base_impact_bps: Decimal
    stress_delay_ms: int
    stress_impact_bps: Decimal
    stress_fee_bps: Decimal
    min_round_trips: int

    @classmethod
    def parse(cls, data: Any) -> Contract:
        """Require a native spot-product contract with explicit economics and clocks."""
        shape(data, set(cls.__dataclass_fields__), "contract")
        read = dict(data)
        for name in ("study", "candidate", "market", "venue", "quote_source", "reference_source", "signal_source"):
            read[name] = label(read[name], name)
        if read["quote_source"] == read["reference_source"]:
            raise EvidenceError("quote and independent price reference must have different sources")
        if read["data_grade"] not in ("synthetic", "observed"):
            raise EvidenceError("data_grade must be synthetic or observed")
        for name in ("strategy_sha256", "fee_source_sha256"):
            read[name] = digest(read[name], name)
        for name in ("start_ms", "end_ms", "fee_effective_ms", "fee_expiry_ms"):
            read[name] = integer(read[name], name, minimum=1)
        for name in ("max_quote_age_ms", "max_quote_gap_ms", "max_reference_age_ms", "max_signal_age_ms", "min_delay_ms",
                     "stress_delay_ms", "clock_uncertainty_ms", "min_round_trips"):
            read[name] = integer(read[name], name, minimum=0 if name == "clock_uncertainty_ms" else 1)
        for name in ("opening_cash", "price_tick", "size_step", "cash_step", "min_notional"):
            read[name] = number(read[name], name, minimum="0.000000000001")
        for name in ("fee_bps", "max_basis_bps", "max_spread_bps", "base_impact_bps",
                     "stress_impact_bps", "stress_fee_bps"):
            read[name] = number(read[name], name, maximum="1000")
        read["max_participation"] = number(read["max_participation"], "max_participation",
                                           minimum="0.000000000001", maximum="1")
        if read["signal_source"] == HISTORICAL_SIGNAL_SOURCE:
            delay = read["historical_publication_delay_ms"]
            read["history_snapshot_sha256"] = digest(read["history_snapshot_sha256"], "history_snapshot_sha256")
            read["historical_publication_delay_ms"] = integer(
                delay, "historical_publication_delay_ms", maximum=read["max_signal_age_ms"] - 1
            )
        elif read["historical_publication_delay_ms"] is not None or read["history_snapshot_sha256"] is not None:
            raise EvidenceError("only reconstructed targets have a historical clock and bar snapshot")
        cfg = cls(**read)
        if not cfg.fee_effective_ms <= cfg.start_ms < cfg.end_ms < cfg.fee_expiry_ms:
            raise EvidenceError("fee schedule must cover the entire fixed test window")
        if not cfg.clock_uncertainty_ms < cfg.min_delay_ms <= cfg.stress_delay_ms < cfg.max_signal_age_ms:
            raise EvidenceError("latency scenarios must be ordered within the decision lifetime")
        if cfg.stress_impact_bps < cfg.base_impact_bps or cfg.stress_fee_bps < cfg.fee_bps:
            raise EvidenceError("stress costs must be at least base costs")
        if cfg.opening_cash % cfg.cash_step or cfg.min_notional > cfg.opening_cash:
            raise EvidenceError("opening cash violates the market amount constraints")
        return cfg


def parse_event(raw: Any, cfg: Contract) -> dict:
    if not isinstance(raw, dict) or raw.get("kind") not in ("target", "quote"):
        raise EvidenceError("event kind must be target or quote")
    common = {"kind", "id", "market", "venue", "source", "event_ms", "seen_ms", "capture_sha256"}
    raw = dict(raw)
    if raw["kind"] == "target":
        shape(raw, common | {"target", "strategy_sha256"}, "target event")
        if raw["source"] != cfg.signal_source or raw["strategy_sha256"] != cfg.strategy_sha256:
            raise EvidenceError("target provenance differs from the frozen strategy")
        raw["target"] = number(raw["target"], "target", maximum="1")
    else:
        quote_fields = {"bid", "ask", "bid_qty", "ask_qty", "reference_mid", "reference_ms", "reference_seen_ms",
                        "reference_source", "fee_bps", "fee_seen_ms"}
        shape(raw, common | quote_fields, "quote event")
        if raw["source"] != cfg.quote_source or raw["reference_source"] != cfg.reference_source:
            raise EvidenceError("quote provenance differs from the frozen sources")
        for name in ("bid", "ask", "reference_mid"):
            raw[name] = number(raw[name], name, minimum="0.000000000001")
        for name in ("bid_qty", "ask_qty"):
            raw[name] = number(raw[name], name)
        raw["fee_bps"] = number(raw["fee_bps"], "fee_bps", maximum="1000")
        for name in ("reference_ms", "reference_seen_ms", "fee_seen_ms"):
            raw[name] = integer(raw[name], name, minimum=1)
        if not raw["reference_ms"] <= raw["reference_seen_ms"]:
            raise EvidenceError("reference price became visible before its source timestamp")
    if raw["market"] != cfg.market or raw["venue"] != cfg.venue:
        raise EvidenceError("event is for another native market")
    raw["id"] = label(raw["id"], "event id")
    raw["capture_sha256"] = digest(raw["capture_sha256"], "capture_sha256")
    raw["event_ms"] = integer(raw["event_ms"], "event_ms", minimum=cfg.start_ms, maximum=cfg.end_ms)
    raw["seen_ms"] = integer(raw["seen_ms"], "seen_ms", minimum=raw["event_ms"], maximum=cfg.end_ms)
    if raw["kind"] == "target" and cfg.historical_publication_delay_ms is not None:
        if raw["seen_ms"] - raw["event_ms"] != cfg.historical_publication_delay_ms:
            raise EvidenceError("reconstructed target differs from the frozen publication delay")
        if raw["capture_sha256"] != cfg.history_snapshot_sha256:
            raise EvidenceError("reconstructed target differs from the frozen bar snapshot")
    return raw


def quote_quality(q: dict, cfg: Contract, available_ms: int) -> str | None:
    """Return the first failed price, fee or timing gate for an observed quote."""
    if q["ask"] < q["bid"] or q["ask"] % cfg.price_tick or q["bid"] % cfg.price_tick:
        return "invalid_market_price"
    if available_ms - q["event_ms"] > cfg.max_quote_age_ms:
        return "stale_quote"
    if q["reference_seen_ms"] > q["seen_ms"] or available_ms - q["reference_ms"] > cfg.max_reference_age_ms:
        return "unavailable_reference"
    if not cfg.fee_effective_ms <= q["fee_seen_ms"] <= q["seen_ms"] or q["fee_bps"] != cfg.fee_bps:
        return "fee_schedule_mismatch"
    mid = (q["ask"] + q["bid"]) / 2
    if (q["ask"] - q["bid"]) * BPS > mid * cfg.max_spread_bps:
        return "spread_exceeds_limit"
    if abs(mid - q["reference_mid"]) * BPS > q["reference_mid"] * cfg.max_basis_bps:
        return "reference_divergence"
    return None


def floor_step(amount: Decimal, step: Decimal) -> Decimal:
    return amount // step * step


def ceil_step(amount: Decimal, step: Decimal) -> Decimal:
    return (amount / step).to_integral_value(rounding=ROUND_CEILING) * step


@dataclass
class Book:
    cash: Decimal
    fee_bps: Decimal
    impact_bps: Decimal
    delay_ms: int
    qty: Decimal = ZERO
    round_trips: int = 0
    fees: Decimal = ZERO
    impact: Decimal = ZERO
    fills: list[dict] = field(default_factory=list)
    pending: tuple[str, Decimal, int, int] | None = None
    peak: Decimal = ZERO
    max_drawdown: Decimal = ZERO

    def fee(self, notional: Decimal, cfg: Contract) -> Decimal:
        return ceil_step(notional * self.fee_bps / BPS, cfg.cash_step)

    def executable_price(self, touch: Decimal, buy: bool, cfg: Contract) -> Decimal:
        adjustment = self.impact_bps / BPS
        if buy:
            return ceil_step(touch * (ONE + adjustment), cfg.price_tick)
        return floor_step(touch * (ONE - adjustment), cfg.price_tick)

    def exit_value(self, bid: Decimal, cfg: Contract) -> Decimal:
        notional = floor_step(self.qty * self.executable_price(bid, False, cfg), cfg.cash_step)
        return max(ZERO, notional - self.fee(notional, cfg))

    def request(self, target_id: str, target: Decimal, event_ms: int, available_ms: int) -> None:
        self.pending = target_id, target, event_ms, available_ms

    def on_quote(self, q: dict, available_ms: int, cfg: Contract) -> str | None:
        """Fill only at a quote that exists after the decision and modeled latency."""
        if self.pending is None:
            return None
        target_id, target, signal_ms, decision_ms = self.pending
        if available_ms - signal_ms > cfg.max_signal_age_ms:
            self.pending = None
            return "signal_expired"
        if q["event_ms"] - cfg.clock_uncertainty_ms < decision_ms + self.delay_ms:
            return "quote_before_order_arrival"

        mid = (q["ask"] + q["bid"]) / 2
        equity = self.cash + self.qty * mid
        desired = max(ZERO, floor_step(equity * target / mid, cfg.size_step))
        change = desired - self.qty
        if not change:
            self.pending = None
            return "already_at_target"

        buy = change > 0
        touch, depth = (q["ask"], q["ask_qty"]) if buy else (q["bid"], q["bid_qty"])
        qty, price = abs(change), self.executable_price(touch, buy, cfg)
        if price <= 0:
            return "invalid_executable_price"
        if buy:
            # Reserve both upward quote-unit roundings before choosing a tradable size.
            budget = max(ZERO, self.cash - 2 * cfg.cash_step)
            qty = min(qty, floor_step(budget / (price * (ONE + self.fee_bps / BPS)), cfg.size_step))
        if qty == 0 or qty * price < cfg.min_notional:
            return "below_minimum_notional"
        if qty > depth * cfg.max_participation:
            return "insufficient_displayed_depth"

        notional = ceil_step(qty * price, cfg.cash_step) if buy else floor_step(qty * price, cfg.cash_step)
        fee = self.fee(notional, cfg)
        if not buy and notional < fee:
            return "fee_exceeds_proceeds"
        self.cash += -notional - fee if buy else notional - fee
        self.qty += qty if buy else -qty
        if self.qty == 0 and not buy:
            self.round_trips += 1
        self.fees += fee
        self.impact += abs(price - touch) * qty
        self.pending = None
        self.fills.append({
            "target_id": target_id, "quote_id": q["id"], "decision_ms": decision_ms,
            "quote_ms": q["event_ms"], "filled_ms": available_ms,
            "side": "buy" if buy else "sell", "qty": qty, "touch": touch, "price": price,
            "fee": fee, "notional": notional, "remaining_qty": self.qty, "remaining_cash": self.cash,
        })
        return "filled"

    def mark(self, bid: Decimal, cfg: Contract) -> Decimal:
        equity = self.cash + self.exit_value(bid, cfg)
        self.peak = max(self.peak, equity, cfg.opening_cash)
        self.max_drawdown = max(self.max_drawdown, ONE - equity / self.peak)
        return equity


def replay(cfg: Contract, events: list[tuple[dict, int]], *, as_of_ms: int) -> dict[str, Any]:
    """Reconstruct both execution scenarios and like-for-like cash and hold comparisons."""
    with localcontext() as context:
        context.prec = 48
        return _replay(cfg, events, as_of_ms=as_of_ms)


def _replay(cfg: Contract, events: list[tuple[dict, int]], *, as_of_ms: int) -> dict[str, Any]:
    scenarios = {
        "base": (cfg.fee_bps, cfg.base_impact_bps, cfg.min_delay_ms),
        "stress": (cfg.stress_fee_bps, cfg.stress_impact_bps, cfg.stress_delay_ms),
    }
    candidates = {name: Book(cfg.opening_cash, *rules) for name, rules in scenarios.items()}
    holds = {name: Book(cfg.opening_cash, *rules) for name, rules in scenarios.items()}
    diagnostics: Counter = Counter()
    last_quote = None
    marks: dict[str, list] = {name: [] for name in scenarios}
    signal_count = 0
    last_good_ms = cfg.start_ms
    max_gap_ms = 0

    for event, admitted_ms in events:
        if admitted_ms > as_of_ms:
            break
        if event["kind"] == "target":
            if admitted_ms - event["event_ms"] > cfg.max_signal_age_ms:
                diagnostics["late_target"] += 1
                continue
            signal_count += 1
            for book in candidates.values():
                if book.pending is not None:
                    diagnostics["superseded_target"] += 1
                book.request(event["id"], event["target"], event["event_ms"], admitted_ms)
            for hold in holds.values():
                if not hold.fills and (hold.pending is None
                                       or admitted_ms - hold.pending[2] > cfg.max_signal_age_ms):
                    hold.request(event["id"], ONE, event["event_ms"], admitted_ms)
            continue
        failure = quote_quality(event, cfg, admitted_ms)
        if failure:
            diagnostics[failure] += 1
            continue
        last_quote = event
        max_gap_ms = max(max_gap_ms, event["event_ms"] - last_good_ms)
        last_good_ms = event["event_ms"]
        for name, group in (("candidate", candidates), ("hold", holds)):
            for scenario, book in group.items():
                outcome = book.on_quote(event, admitted_ms, cfg)
                if outcome:
                    diagnostics[f"{name}.{scenario}.{outcome}"] += 1
                book.mark(event["bid"], cfg)
        for scenario, book in candidates.items():
            hold = holds[scenario]
            marks[scenario].append({
                "available_ms": admitted_ms, "quote_ms": event["event_ms"],
                "candidate_equity": book.cash + book.exit_value(event["bid"], cfg),
                "hold_equity": hold.cash + hold.exit_value(event["bid"], cfg),
            })

    endpoint_fresh = last_quote is not None and quote_quality(last_quote, cfg, as_of_ms) is None
    max_gap_ms = max(max_gap_ms, as_of_ms - last_good_ms)
    findings = []
    if cfg.data_grade == "synthetic":
        findings.append("synthetic_inputs")
    if as_of_ms < cfg.end_ms:
        findings.append("window_open")
    if not endpoint_fresh:
        findings.append("missing_fresh_endpoint_quote")
    if max_gap_ms > cfg.max_quote_gap_ms:
        findings.append("quote_coverage_gap")
    if endpoint_fresh and any(book.qty > last_quote["bid_qty"] * cfg.max_participation
                              for group in (candidates, holds) for book in group.values()):
        findings.append("endpoint_inventory_exceeds_depth")
    if candidates["stress"].round_trips < cfg.min_round_trips:
        findings.append("insufficient_completed_round_trips")
    if not holds["stress"].fills:
        findings.append("benchmark_unfilled")
    results = {}
    for scenario, book in candidates.items():
        hold = holds[scenario]
        bid = last_quote["bid"] if endpoint_fresh else None
        equity = book.mark(bid, cfg) if bid is not None else None
        hold_equity = hold.mark(bid, cfg) if bid is not None else None
        results[scenario] = {
            "net_return": equity / cfg.opening_cash - ONE if equity is not None else None,
            "hold_return": hold_equity / cfg.opening_cash - ONE if hold_equity is not None else None,
            "excess_over_hold": (equity - hold_equity) / cfg.opening_cash if equity is not None else None,
            "cash_return": ZERO, "fees_paid": book.fees, "price_impact": book.impact,
            "cash": book.cash, "inventory": book.qty, "max_drawdown": book.max_drawdown,
            "completed_round_trips": book.round_trips, "fills": book.fills, "hold_fills": hold.fills,
            "marks": marks[scenario],
        }

    status = "needs_evidence"
    if not findings:
        stress = results["stress"]
        status = "eligible_for_statistical_review" if min(stress["net_return"], stress["excess_over_hold"]) > 0 else "failed_stress_screen"
    return {"status": status, "findings": findings, "signals": signal_count, "diagnostics": dict(diagnostics),
            "as_of_ms": as_of_ms, "end_ms": cfg.end_ms, "max_quote_gap_ms": max_gap_ms, "results": results}
