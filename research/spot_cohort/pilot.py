"""Freeze and feed the paired BTC-USD spot cohort."""
from __future__ import annotations

import csv
import fcntl
import io
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

from research.validation import journal, replay

from . import feeds

CLOCK_MS = 500
DELAY_MS = 1_000
SIGNAL_MS = 180_000
QUOTE_MS = 3_000
ARMS = ("trend", "cost-gated-trend")
PAIR_SKEW_MS = 250


def _runtime() -> dict[str, str]:
    return {p.name: journal.sha256(p.read_bytes()) for p in sorted(Path(__file__).parent.glob("*.py"))}


def _book(capture: feeds.Capture) -> tuple[int, Decimal, Decimal, Decimal, Decimal]:
    data = capture.body_object()["pricebook"]
    if data["product_id"] != feeds.MARKET:
        raise replay.EvidenceError("Coinbase book is for another product")
    bid, ask = data["bids"][0], data["asks"][0]
    return (feeds.timestamp(data["time"]), replay.number(bid["price"], "bid", minimum="0.01"),
            replay.number(ask["price"], "ask", minimum="0.01"), replay.number(bid["size"], "bid size"),
            replay.number(ask["size"], "ask size"))


def _reference(capture: feeds.Capture) -> tuple[int, Decimal]:
    data = capture.body_object()
    ts = data["microtimestamp"]
    if not isinstance(ts, str) or not ts.isdigit() or len(ts) != 16:
        raise replay.EvidenceError("missing Bitstamp microtimestamp")
    b = replay.number(data["bids"][0][0], "reference bid", minimum="0.01")
    a = replay.number(data["asks"][0][0], "reference ask", minimum="0.01")
    if a < b:
        raise replay.EvidenceError("Bitstamp book is crossed")
    return int(ts) // 1000, (a + b) / 2


def sample(root: Path, cfg: replay.Contract, fee: feeds.Capture, getter=feeds.get, *, product_digest: str) -> dict:
    """Return an admissible sample with content-addressed source evidence."""
    if fee.source != feeds.FEE or Decimal(feeds.fee_bps(fee)) != cfg.fee_bps:
        raise replay.EvidenceError("Coinbase spot fee differs from the frozen rate")
    fee_hash = feeds.store(root, fee)
    time = getter(feeds.TIME)
    clock_hash = feeds.store(root, time)
    bound = feeds.clock_bound(time)
    if bound > cfg.clock_uncertainty_ms:
        raise replay.EvidenceError("Coinbase clock uncertainty exceeds frozen tolerance")
    reference = getter(feeds.REFERENCE)
    rhash = feeds.store(root, reference)
    book = getter(feeds.BOOK)
    bhash = feeds.store(root, book)
    when, bid, ask, bid_size, ask_size = _book(book)
    ref_when, ref_mid = _reference(reference)
    evidence = feeds.encode({"book": bhash, "reference": rhash, "coinbase_time": clock_hash,
                             "clock_bound_ms": bound, "fee": fee_hash, "product": product_digest})
    digest = journal.sha256(evidence)
    feeds.write_once(root / "samples" / f"{digest}.json", evidence)
    event = {"kind": "quote", "id": f"book-{when}", "market": cfg.market, "venue": cfg.venue,
             "source": cfg.quote_source, "event_ms": when, "seen_ms": book.seen_ms, "capture_sha256": digest,
             "bid": str(bid), "ask": str(ask), "bid_qty": str(bid_size), "ask_qty": str(ask_size),
             "reference_mid": str(ref_mid), "reference_ms": ref_when, "reference_seen_ms": reference.seen_ms,
             "reference_source": cfg.reference_source, "fee_bps": str(cfg.fee_bps), "fee_seen_ms": fee.seen_ms}
    parsed = replay.parse_event(event, cfg)
    fault = replay.quote_quality(parsed, cfg, book.seen_ms)
    if fault:
        raise replay.EvidenceError(f"quote rejected: {fault}")
    return event


def contract(product: feeds.Capture, fee: feeds.Capture, start: int, end: int, arm: str) -> dict:
    bps = Decimal(feeds.fee_bps(fee))
    identity = {"runtime": _runtime(), "arm": arm, "hours": 24, "edge_buffer_bps": 10,
                "signal": "latest closed BTC-USD candle vs previous 24 close mean"}
    if start <= fee.seen_ms or end <= start:
        raise replay.EvidenceError("freeze must precede the prospective window")
    return {
        "study": f"btc-usd-spot-{start}", "candidate": arm, "strategy_sha256": journal.sha256(feeds.encode(identity)),
        "venue": feeds.VENUE, "market": feeds.MARKET, "quote_source": "coinbase-advanced-book",
        "reference_source": "bitstamp-btcusd-book", "signal_source": "observed-coinbase-hourly-spot",
        "historical_publication_delay_ms": None, "history_snapshot_sha256": None, "data_grade": "observed",
        "start_ms": start, "end_ms": end, "opening_cash": "25", "fee_bps": str(bps),
        "fee_source_sha256": journal.sha256(fee.envelope()), "fee_effective_ms": fee.seen_ms,
        "fee_expiry_ms": end + 1, **feeds.rules(product), "max_participation": "0.1", "clock_uncertainty_ms": CLOCK_MS,
        "max_quote_age_ms": QUOTE_MS, "max_reference_age_ms": QUOTE_MS, "max_quote_gap_ms": 180_000,
        "max_basis_bps": "25", "max_spread_bps": "15", "max_signal_age_ms": SIGNAL_MS,
        "min_delay_ms": DELAY_MS, "base_impact_bps": "1", "stress_delay_ms": 2 * DELAY_MS,
        "stress_impact_bps": "3", "stress_fee_bps": str(bps * Decimal("1.5")), "min_round_trips": 1,
    }


def prepare(root: Path, start: int, end: int, getter=feeds.get, fee_reader=feeds.fee_read,
            clock: Callable[[], int] = journal.utc_ms) -> dict:
    """Pin both journals before an explicitly bounded engineering window."""
    if (end - start > 86_400_000 or start >= end or end - start < 3_600_000
            or start % 3_600_000 or end % 3_600_000):
        raise replay.EvidenceError("use UTC-hour boundaries for a window from one hour to one day")
    draft = root / "pilot-draft.json"
    if not draft.exists():
        product, fee = getter(feeds.PRODUCT), fee_reader()
        initial = {"runtime": _runtime(), "product_sha256": feeds.store(root, product),
                   "fee_sha256": feeds.store(root, fee),
                   "contracts": {arm: contract(product, fee, start, end, arm) for arm in ARMS}}
        feeds.write_once(draft, feeds.encode(initial))
    planned = journal.decode(draft.read_text())
    if planned["runtime"] != _runtime() or any(
        (body["start_ms"], body["end_ms"]) != (start, end) for body in planned["contracts"].values()
    ):
        raise replay.EvidenceError("cohort setup already belongs to another frozen runtime or window")
    evidence = (root / "sources" / f"{planned['fee_sha256']}.json").read_bytes()
    contracts = {}
    for arm, body in planned["contracts"].items():
        receipt = journal.freeze(root / arm / "trial.sqlite", body, evidence, mode="paper", clock=clock)
        contracts[arm] = {"contract": body, "sha256": receipt["contract_sha256"]}
    result = planned | {"contracts": contracts}
    feeds.write_once(root / "pilot.json", feeds.encode(result))
    return result


def _targets(root: Path, plan: dict, quote: dict, end_sec: int, getter) -> dict[str, dict]:
    capture, candles = feeds.candle_capture(getter, end_sec, 25)
    if capture.seen_ms - min(quote["event_ms"], quote["reference_ms"]) > QUOTE_MS:
        return {}
    evidence = feeds.encode({"candles": feeds.store(root, capture), "quote": quote["capture_sha256"]})
    key = journal.sha256(evidence)
    feeds.write_once(root / "signals" / f"{key}.json", evidence)
    average = sum(row["close"] for row in candles[:-1]) / 24
    score = (candles[-1]["close"] / average - 1) * replay.BPS
    bid, ask = Decimal(quote["bid"]), Decimal(quote["ask"])
    cost = Decimal(quote["fee_bps"]) * 2 + (ask - bid) * 2 / (ask + bid) * replay.BPS + 12
    values = (int(score > 0), int(score > cost))
    return {arm: {"kind": "target", "id": f"hour-{end_sec}", "market": feeds.MARKET, "venue": feeds.VENUE,
                  "source": info["contract"]["signal_source"], "event_ms": end_sec * 1000,
                  "seen_ms": capture.seen_ms, "capture_sha256": key, "target": value,
                  "strategy_sha256": info["contract"]["strategy_sha256"]}
            for (arm, info), value in zip(((arm, plan["contracts"][arm]) for arm in ARMS), values, strict=True)}


def _timing(db, rows: list[dict], cfg: replay.Contract) -> dict:
    quote = replay.parse_event(rows[0], cfg)
    seq, received = db.execute(
        "SELECT sequence, admitted_ms FROM event WHERE event_id = ?", (quote["id"],)
    ).fetchone()
    prior = db.execute(
        "SELECT body, admitted_ms FROM event WHERE event_id LIKE 'hour-%' AND sequence < ? ORDER BY sequence DESC LIMIT 1",
        (seq,)
    ).fetchone()
    arrival = []
    if prior:
        target, decision = journal.decode(prior[0]), prior[1]
        timely = received - target["event_ms"] <= cfg.max_signal_age_ms
        arrival = [timely and quote["event_ms"] - cfg.clock_uncertainty_ms >= decision + delay
                   for delay in (cfg.min_delay_ms, cfg.stress_delay_ms)]
    next_decision = None
    if len(rows) == 2:
        next_decision = db.execute("SELECT admitted_ms FROM event WHERE event_id = ?", (rows[1]["id"],)).fetchone()[0]
    return {"quote_admitted_ms": received, "quote_quality_fault": replay.quote_quality(quote, cfg, received),
            "arrivals_eligible": arrival, "new_decision_ms": next_decision}


def _commit(root: Path, sequence: int, rows: dict[str, list[dict]], batch_sha: str, cfg: replay.Contract, clock) -> dict:
    result, timing = {}, {}
    for arm in ARMS:
        db_path = root / arm / "trial.sqlite"
        result[arm] = journal.ingest(db_path, rows[arm], batch=(sequence, batch_sha), clock=clock)
        with journal.connect(db_path, write=False) as db:
            timing[arm] = _timing(db, rows[arm], cfg)
    first, second = (timing[arm] for arm in ARMS)
    difference = abs(first["new_decision_ms"] - second["new_decision_ms"]) if first["new_decision_ms"] is not None else None
    quote_skew = abs(first["quote_admitted_ms"] - second["quote_admitted_ms"])
    comparable = (quote_skew <= PAIR_SKEW_MS and (difference is None or difference <= PAIR_SKEW_MS)
                  and first["quote_quality_fault"] == second["quote_quality_fault"]
                  and first["arrivals_eligible"] == second["arrivals_eligible"])
    receipt = {"sequence": sequence, "batch_sha256": batch_sha, "timing": timing,
               "decision_skew_ms": difference, "quote_skew_ms": quote_skew, "timing_comparable": comparable,
               "heads": {arm: {key: row[key] for key in ("events", "head_sha256", "contract_sha256")}
                         for arm, row in result.items()}}
    feeds.write_once(root / "batches" / f"{sequence:06}.receipt.json", feeds.encode(receipt))
    return receipt


def tick(root: Path, getter=feeds.get, fee_reader=feeds.fee_read, clock: Callable[[], int] = journal.utc_ms) -> dict:
    """Commit one common quote and at most one newly observable hourly signal."""
    plan = journal.decode((root / "pilot.json").read_text())
    if plan["runtime"] != _runtime():
        raise replay.EvidenceError("spot collector code differs from the frozen pilot")
    base = replay.Contract.parse(plan["contracts"]["trend"]["contract"])
    with (root / "collector.lock").open("a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        cursors = [journal.next_batch(root / arm / "trial.sqlite") for arm in ARMS]
        batches = root / "batches"
        # The immutable pair draft lets either per-arm commit be retried after interruption.
        sequence = min(cursors)
        prev = batches / f"{sequence - 1:06}.json"
        pending = batches / f"{sequence:06}.json"
        if sequence > 1 and not (batches / f"{sequence - 1:06}.receipt.json").exists():
            sequence -= 1
            pending = prev
            prev = batches / f"{sequence - 1:06}.json"
        if pending.exists():
            data = pending.read_bytes()
            return _commit(root, sequence, journal.decode(data.decode()), journal.sha256(data), base, clock)
        now = clock()
        if not base.start_ms <= now < base.end_ms:
            return {"status": "outside_window", "sequence": sequence}

        halt = root / "halt.json"
        if halt.exists():
            raise replay.EvidenceError("cohort halted after observed venue or fee evidence changed")
        current_product = getter(feeds.PRODUCT)
        product_digest = feeds.store(root, current_product)
        try:
            current_rules = feeds.rules(current_product)
            if any(Decimal(value) != getattr(base, key) for key, value in current_rules.items()):
                raise replay.EvidenceError("Coinbase product increments changed after freeze")
        except replay.EvidenceError:
            feeds.write_once(halt, feeds.encode({"reason": "venue_rules_changed", "proof_sha256": product_digest}))
            raise
        fee = fee_reader()
        if Decimal(feeds.fee_bps(fee)) != base.fee_bps:
            proof = feeds.store(root, fee)
            feeds.write_once(halt, feeds.encode({"reason": "fee_changed", "proof_sha256": proof}))
            raise replay.EvidenceError("Coinbase spot fee changed after freeze")
        quote = sample(root, base, fee, getter, product_digest=product_digest)
        earlier = journal.decode(prev.read_text())["trend"] if prev.exists() else []
        if earlier and quote["event_ms"] <= earlier[0]["event_ms"]:
            return {"status": "nonadvancing_book", "sequence": sequence}
        close_sec = now // (feeds.HOUR * 1000) * feeds.HOUR
        signal = {}
        # At most one decision per hour. An expired or unobserved close is never backfilled.
        if base.start_ms <= close_sec * 1000 and now - close_sec * 1000 < SIGNAL_MS:
            for lookback in range(sequence - 1, 0, -1):
                prior = journal.decode((batches / f"{lookback:06}.json").read_text())["trend"]
                if any(e["kind"] == "target" and e["event_ms"] == close_sec * 1000 for e in prior):
                    break
                if prior[0]["seen_ms"] < close_sec * 1000:
                    signal = _targets(root, plan, quote, close_sec, getter)
                    break
            else:
                signal = _targets(root, plan, quote, close_sec, getter)
            # An expiring decision does not prevent the independent quote event from being observed.
            if signal and clock() >= min(base.end_ms, close_sec * 1000 + SIGNAL_MS):
                signal = {}
        rows = {arm: [quote] + ([signal[arm]] if signal else []) for arm in ARMS}
        data = feeds.encode(rows)
        feeds.write_once(pending, data)
        return _commit(root, sequence, rows, journal.sha256(data), base, clock)


def history(root: Path, end_sec: int, days: int, getter=feeds.get) -> dict:
    """Archive exact contiguous candle history without scoring the holdout."""
    if not 1 <= days <= 120 or end_sec % feeds.HOUR:
        raise replay.EvidenceError("history needs whole UTC hours and 1 to 120 days")
    start = end_sec - days * 24 * feeds.HOUR
    parts = []
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["timestamp", "open", "high", "low", "close", "volume"],
                            lineterminator="\n")
    writer.writeheader()
    for first in range(start, end_sec, 300 * feeds.HOUR):
        last = min(end_sec, first + 300 * feeds.HOUR)
        capture, rows = feeds.candle_capture(getter, last, (last - first) // feeds.HOUR)
        parts.append(feeds.store(root, capture))
        writer.writerows(rows)
    data = output.getvalue().encode()
    write = root / "btc-usd-hourly.csv"
    feeds.write_once(write, data)
    count = days * 24
    plan = {"venue": feeds.VENUE, "product": feeds.MARKET, "rows": count, "start_epoch_seconds": start,
            "end_exclusive_epoch_seconds": end_sec, "ohlcv_sha256": journal.sha256(data), "captures": parts,
            "validation_start": start + int(count * 0.6) * feeds.HOUR,
            "holdout_start": start + int(count * 0.8) * feeds.HOUR,
            "evidence_grade": "candle-only, separate quote tape required"}
    feeds.write_once(root / "history.json", feeds.encode(plan))
    return plan
