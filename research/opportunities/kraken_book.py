"""Offline sequential Kraken ZEC-USD test, using the normalized book_tests schema.

Supply observed event causes, aggressor sides and a combined sequence including
heartbeats. Quotes, candles and unlabelled depth alone are insufficient. Market
and execution assumptions are specific to this paper test.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict, deque
from pathlib import Path

import numpy as np

from . import book_tests as book
from .study_design import diagnostics
from .venue_repricing import KRAKEN

MARKET = "Kraken ZEC-USD"
FEE_BP = KRAKEN[0][1]
SLIP_BP = 2


def _update(event, bids, asks):
    """Record signed non-trade flow within 10 bp of the relevant touch."""
    side, cause = event["side"], event["cause"]
    if side not in ("bid", "ask") or cause not in ("add", "cancel", "fill"):
        raise ValueError("explicit depth side and cause required")
    levels, best = (bids, max) if side == "bid" else (asks, min)
    price = book._number(event["price"])
    size = book._number(event["size"], zero=True)
    delta = size - levels.get(price, 0)
    if not delta or (delta > 0) != (cause == "add"):
        raise ValueError("depth cause inconsistent with absolute size")
    touch = best(price, best(levels))
    if size:
        levels[price] = size
    else:
        del levels[price]
    if not levels:
        raise ValueError("empty depth")
    if cause == "fill" or abs(price - touch) > touch / 1000:
        return 0, 0
    return (delta, max(delta, 0)) if side == "bid" else (-delta, 0)


def _observe(w, receipt, venue, mid, bids, asks, delays):
    # A late receipt of an earlier quote cannot establish a post-arrival fill.
    due = w.time + 30_000
    if w.actual is None and due <= venue <= receipt <= due + book.WAIT:
        w.actual = 1e4 * (mid / w.mid - 1)
    for key, delay in delays.items():
        for side, target in (("ask", w.time + delay), ("bid", due + delay)):
            if (
                target <= venue <= receipt <= target + book.WAIT
                and (key, side) not in w.fills
            ):
                buy = side == "ask"
                w.fills[key, side] = book._walk(asks if buy else bids, buy)


def _replay(stream, digest):
    history, pending = deque(), deque()
    train, test, latencies = [], [], []
    counts = Counter()
    delays = {"fixed": 1000}
    previous = seq = split = start = quote = None
    last_slot = -1
    for raw in stream:
        digest.update(raw)
        e = json.loads(raw)
        t, v, n, kind = e["receipt_ms"], e["venue_ms"], e["seq"], e["kind"]
        if (
            e["market"] != MARKET
            or any(type(x) is not int or x < 0 for x in (t, v, n))
            or not 0 <= t - v <= book.WAIT
            or (previous is not None and t < previous)
        ):
            raise ValueError("invalid Kraken market, sequence or receipt clock")
        if split is None:
            if kind != "snapshot":
                raise ValueError("expected first snapshot")
            split = (t // book.DAY + 7) * book.DAY
        if previous is not None and previous < split <= t:
            pending.clear()
            if latencies:
                p90, p99 = np.percentile(latencies, [90, 99])
                delays.update(p90=math.ceil(p90), p99=math.ceil(p99))
        if "latency_ms" in e:
            if e.get("latency_source") != "order":
                raise ValueError("expected measured order latency")
            latency = book._number(e["latency_ms"])
            if t < split:
                latencies.append(latency)
                counts["train_order_delays"] += 1
        if (
            kind == "gap"
            or (seq is not None and n != seq + 1)
            or (start is not None and t - quote > book.WAIT)
        ):
            counts["breaks"] += 1
            start = None
        previous, seq = t, n
        change = signed = added = 0
        if kind == "snapshot":
            bids, asks = book._levels(e["bids"]), book._levels(e["asks"])
            history.clear()
            pending.clear()
            counts["snapshots"] += 1
            start = t
        elif start is None:
            counts["ignored_until_snapshot"] += 1
            continue
        elif kind == "update":
            change, added = _update(e, bids, asks)
        elif kind == "trade":
            if e["side"] not in ("buy", "sell"):
                raise ValueError("aggressor tag required")
            counts["train_trades" if t < split else "test_trades"] += 1
            signed = book._number(e["size"]) * (1 if e["side"] == "buy" else -1)
        elif kind != "heartbeat":
            raise ValueError("unknown event kind")
        bid, ask = max(bids), min(asks)
        if bid >= ask:
            raise ValueError("crossed book")
        mid = (bid + ask) / 2
        history.append((t, (mid, change, signed, added)))
        while history[0][0] <= t - 5000:
            history.popleft()
        if kind == "trade":
            continue
        quote = t
        while (
            pending and t > pending[0].time + 30_000 + max(delays.values()) + book.WAIT
        ):
            pending.popleft()
        for w in pending:
            _observe(w, t, v, mid, bids, asks, delays if t >= split else {})
        slot, offset = divmod(t, book.STRIDE)
        if (
            slot != last_slot
            and 5000 <= offset <= 5000 + book.WAIT
            and t - start >= 5000
        ):
            w = book._decision(t, bids, asks, (r for _, r in history))
            last_slot = slot
            pending.append(w)
            (train if t < split else test).append(w)
    if split is None:
        raise ValueError("empty book tape")
    return split, previous, counts, delays, train, test


def _stress(test, mask, delays):
    selected = [w for w, take in zip(test, mask, strict=True) if take]
    result = {}
    fee, slip = FEE_BP / 10000, SLIP_BP / 10000
    factor = (1 - fee) * (1 - slip) / ((1 + fee) * (1 + slip))
    for key in delays:
        for i, size in enumerate(book.SIZES):
            completed = []
            for w in selected:
                paid = w.fills.get((key, "ask"), [None] * len(book.SIZES))[i]
                sold = w.fills.get((key, "bid"), [None] * len(book.SIZES))[i]
                if paid and sold:
                    completed.append(1e4 * (sold / paid * factor - 1))
            unresolved = len(selected) - len(completed)
            result[f"{key}/{size}"] = {
                "completed": len(completed),
                "unresolved": unresolved,
                "mean_completed_bp": float(np.mean(completed)) if completed else None,
                "adverse_bp_per_decision": (sum(completed) - 1e4 * unresolved)
                / len(test),
            }
    return result


def run(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        split, end, counts, delays, train, test = _replay(stream, digest)
    fitted = [w for w in train if w.actual is not None]
    valid = np.array([w.actual is not None for w in test], dtype=bool)
    matched = [w for w in test if w.actual is not None]
    result = {
        "market": MARKET,
        "sha256": digest.hexdigest(),
        "status": "insufficient_coverage",
        "fee_bp_per_side": FEE_BP,
        "slippage_bp_per_side": SLIP_BP,
        "delays_ms": delays,
        "events": dict(counts),
        "test_start_ms": split,
        "last_receipt_ms": end,
        "train_matched": len(fitted),
        "test_matched": len(matched),
        "no_decision": max(0, (end - split) // book.STRIDE + 1) - len(test),
        "unresolved_labels": len(test) - len(matched),
        "complete_days": 0,
    }
    if len(fitted) < 30 or not matched:
        return result
    x = np.array([w.features for w in fitted])
    y = np.array([w.actual for w in fitted])
    z = np.array([w.features for w in test])
    actual = np.array([w.actual for w in matched])
    loss, stress, ranks = {"mid": np.abs(actual)}, {}, {}
    for name, cols in book.MODELS.items():
        beta, _, rank, _ = np.linalg.lstsq(x[:, cols], y, rcond=None)
        forecast = z[:, cols] @ beta
        loss[name] = abs(forecast[valid] - actual)
        stress[name] = _stress(test, forecast > 0, delays)
        ranks[name] = int(rank)

    def scores(indices):
        return {
            "n": len(indices),
            **{k: float(np.mean(v[indices])) for k, v in loss.items()},
        }

    strata, days = defaultdict(list), defaultdict(list)
    median = np.median([w.depths[2] + w.depths[5] for w in fitted])
    for i, w in enumerate(matched):
        liquidity = "deep" if w.depths[2] + w.depths[5] >= median else "thin"
        strata[f"{w.stratum}/{liquidity}"].append(i)
        days[w.time // book.DAY].append(i)
    gains = loss["static"] - loss["flow"]
    blocks = [
        float(np.mean(gains[idx]))
        for idx in days.values()
        if len(idx) == book.DAY // book.STRIDE
    ]
    result.update(
        design_ranks=ranks,
        mae_bp=scores(list(range(len(matched)))),
        by_session_spread_volatility_depth={
            k: scores(v) for k, v in sorted(strata.items())
        },
        train_median_depth_10bp_zec=float(median),
        mean_depth_zec=dict(
            zip(
                ("bid1", "bid5", "bid10", "ask1", "ask5", "ask10"),
                np.mean([w.depths for w in matched], axis=0).tolist(),
                strict=True,
            )
        ),
        simulated_longs=stress,
        complete_days=len(blocks),
    )
    if ranks["trades"] < 3 or not all(np.any(z[valid, i]) for i in (1, 2)):
        result["status"] = "unidentified_flow"
    elif len(blocks) >= 14 and len({w.time // book.DAY for w in fitted}) == 7:
        result["status"] = "multiweek_pilot"
        # No portfolios are run in this standalone replay. Keep their missing
        # hypotheses in the original four-test correction at p = 1.
        absent = {
            k: {"minimum_trips": 0, "drawdown_increased": False}
            for k in ("regime", "exposure")
        }
        result["paired_diagnostics"] = diagnostics({"book": blocks}, absent)["book"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tape", type=Path)
    report = run(parser.parse_args().tape)
    print(json.dumps(report, indent=2, allow_nan=False, sort_keys=True))
    if report["status"] != "multiweek_pilot":
        raise SystemExit("Insufficient multiweek coverage or unidentified flow")
