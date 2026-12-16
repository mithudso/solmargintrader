"""Offline replay of normalized, sequential Coinbase ZEC-USD depth and prints.

All JSONL rows carry market="Coinbase ZEC-USD", seq, venue_ms, receipt_ms
and kind. Sequence numbers cover the combined stream, including heartbeats.
A snapshot supplies full bids and asks as [price, size] pairs. Each update
supplies side (bid/ask), price, new absolute size (zero deletes) and observed
cause (add/cancel/fill). Do not infer cancellations from snapshots. A trade
supplies aggressor side (buy/sell) and size. A heartbeat confirms the current
book. A gap, lost sequence or more than two seconds without
depth confirmation requires another snapshot. An optional latency_ms
requires latency_source="order" and must be measured by receipt time.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MARKET = "Coinbase ZEC-USD"
DAY = 86_400_000
STRIDE = 40_000
WAIT = 2_000
SIZES = (0.01, 0.1, 1.0)
MODELS = {"static": [0], "flow": [0, 1], "trades": [0, 1, 2], "refill": [0, 1, 3]}


def _number(x, *, zero=False):
    if (
        type(x) not in (int, float)
        or not math.isfinite(x)
        or x < 0
        or (not zero and not x)
    ):
        raise ValueError("invalid book quantity, price or latency")
    return x


def _levels(pairs):
    levels = {_number(p): _number(q) for p, q in pairs}
    if not levels or len(levels) != len(pairs):
        raise ValueError("missing or duplicate depth")
    return levels


def _walk(levels, buying):
    """Taker VWAP. Never credit a touch when displayed quantity is insufficient."""
    prices = sorted(levels, reverse=not buying)
    fills = []
    for size in SIZES:
        cost = 0.0
        left = size
        for p in prices:
            cost += min(left, levels[p]) * p
            left -= levels[p]
            if left <= 0:
                break
        fills.append(cost / size if left <= 0 else None)
    return fills


@dataclass
class Window:
    time: int
    mid: float
    features: list
    depths: list
    stratum: str
    actual: float | None = None
    fills: dict = field(default_factory=dict)

    def observe(self, t, mid, bids, asks, delays):
        elapsed = t - self.time
        if self.actual is None and 30_000 <= elapsed <= 30_000 + WAIT:
            self.actual = 1e4 * (mid / self.mid - 1)
        for key, delay in delays.items():
            for side, target in (("ask", delay), ("bid", delay + 30_000)):
                if target <= elapsed <= target + WAIT and (key, side) not in self.fills:
                    buying = side == "ask"
                    self.fills[key, side] = _walk(asks if buying else bids, buying)


def _decision(t, bids, asks, events):
    bid, ask = max(bids), min(asks)
    mid = (bid + ask) / 2
    prices = []
    flow = trades = refill = 0.0
    sold = False
    for price, change, signed, added in events:
        prices.append(price)
        flow += change
        trades += signed
        if sold:
            refill += added
        if signed <= -1:
            sold = True
    depth = [
        sum(q for p, q in levels.items() if abs(p - touch) <= touch * width / 1e4)
        for levels, touch in ((bids, bid), (asks, ask))
        for width in (1, 5, 10)
    ]
    imbalance = (bids[bid] - asks[ask]) / (bids[bid] + asks[ask])
    spread = "tight" if 1e4 * (ask - bid) / mid < 2 else "wide"
    vol = "calm" if 1e4 * (max(prices) - min(prices)) / mid < 5 else "moving"
    return Window(
        t,
        mid,
        [imbalance, flow, trades, refill],
        depth,
        f"{(t % DAY) // 28_800_000}/{spread}/{vol}",
    )


def _replay(stream, digest):
    history, pending = deque(), deque()
    train, test, latencies = [], [], []
    delays = {"fixed": 1000}
    counts = Counter()
    previous = seq = split = start = quote = None
    last_slot = -1
    for raw in stream:
        digest.update(raw)
        e = json.loads(raw)
        t, v, n, kind = e["receipt_ms"], e["venue_ms"], e["seq"], e["kind"]
        if (
            e["market"] != MARKET
            or any(type(x) is not int or x < 0 for x in (t, v, n))
            or not 0 <= t - v <= WAIT
            or (previous is not None and t < previous)
        ):
            raise ValueError("invalid market, sequence or receipt clock")
        if split is None:
            if kind != "snapshot":
                raise ValueError("expected first snapshot")
            split = (t // DAY + 7) * DAY
        if "latency_ms" in e:
            if e.get("latency_source") != "order":
                raise ValueError("expected measured order latency")
            latency = _number(e["latency_ms"])
            if t < split:
                latencies.append(latency)
                counts["train_order_delays"] += 1
        if previous is not None and previous < split <= t and latencies:
            p90, p99 = np.percentile(latencies, [90, 99])
            delays.update(p90=math.ceil(p90), p99=math.ceil(p99))
        # A fresh trade print does not keep a disconnected quote feed alive.
        if (
            kind == "gap"
            or (seq is not None and n != seq + 1)
            or (start is not None and t - quote > WAIT)
        ):
            counts["breaks"] += 1
            start = None
        previous, seq = t, n
        change = signed = added = 0.0
        if kind == "snapshot":
            bids, asks = _levels(e["bids"]), _levels(e["asks"])
            counts["snapshots"] += 1
            history.clear()
            pending.clear()
            start = t
        elif start is None:
            counts["ignored_until_snapshot"] += 1
            continue
        elif kind == "update":
            side, cause = e["side"], e["cause"]
            if side not in ("bid", "ask") or cause not in ("add", "cancel", "fill"):
                raise ValueError("unknown depth side or cause")
            p, size = _number(e["price"]), _number(e["size"], zero=True)
            levels = bids if side == "bid" else asks
            delta = size - levels.get(p, 0)
            if not delta or (delta > 0) != (cause == "add"):
                raise ValueError("depth cause inconsistent with absolute size")
            if size:
                levels[p] = size
            else:
                del levels[p]
            if not levels:
                raise ValueError("empty depth")
            # Include newly improved touches and cancellations at the old touch.
            best = max if side == "bid" else min
            touch = best(p, best(levels))
            if cause != "fill" and abs(p - touch) <= touch / 1000:
                change = delta if side == "bid" else -delta
                if side == "bid" and delta > 0:
                    added = delta
        elif kind == "trade":
            if e["side"] not in ("buy", "sell"):
                raise ValueError("aggressor tag required")
            signed = _number(e["size"]) * (1 if e["side"] == "buy" else -1)
            counts["test_trades" if t >= split else "train_trades"] += 1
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
            continue  # An aggressor print alone does not confirm executable depth.
        quote = t
        while pending and t > pending[0].time + 30_000 + max(delays.values()) + WAIT:
            pending.popleft()
        for w in pending:
            w.observe(t, mid, bids, asks, delays if w.time >= split else {})
        slot, offset = divmod(t, STRIDE)
        if slot != last_slot and 5000 <= offset <= 5000 + WAIT and t - start >= 5000:
            w = _decision(t, bids, asks, (r for _, r in history))
            last_slot = slot
            pending.append(w)
            (train if t < split else test).append(w)
    if split is None:
        raise ValueError("empty book tape")
    return split, previous, counts, delays, train, test


def _stress(test, selections, delays):
    output = {}
    for name, mask in selections.items():
        accepted = [w for w, take in zip(test, mask, strict=True) if take]
        for key in delays:
            for i, amount in enumerate(SIZES):
                completed = []
                for w in accepted:
                    paid = w.fills.get((key, "ask"), [None] * 3)[i]
                    sold = w.fills.get((key, "bid"), [None] * 3)[i]
                    if paid and sold:
                        completed.append(
                            1e4
                            * (sold * 0.9975 * 0.9998 / (paid * 1.0025 * 1.0002) - 1)
                        )
                unresolved = len(accepted) - len(completed)
                output[f"{name}/{key}/{amount}"] = {
                    "completed": len(completed),
                    "unresolved": unresolved,
                    "mean_completed_bp": float(np.mean(completed))
                    if completed
                    else None,
                    "adverse_bp_per_decision": (sum(completed) - 1e4 * unresolved)
                    / len(test),
                }
    return output


def run(path, samples=None):
    """Use the first seven UTC dates for fitting. Retain only complete days for power."""
    if samples is not None:
        samples["book"] = []
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        split, end, counts, delays, train, test = _replay(stream, digest)
    fitted = [w for w in train if w.actual is not None]
    matched = [w for w in test if w.actual is not None]
    slots = max(0, (end - split) // STRIDE + 1)
    result = {
        "status": "insufficient_coverage",
        "sha256": digest.hexdigest(),
        "test_start_ms": split,
        "last_receipt_ms": end,
        "events": dict(counts),
        "train_matched": len(fitted),
        "test_slots": slots,
        "no_decision": slots - len(test),
        "unresolved_labels": len(test) - len(matched),
        "test_matched": len(matched),
        "delays_ms": delays,
        "complete_days": 0,
    }
    if len(fitted) < 30 or not matched:
        return result
    x = np.array([w.features for w in fitted])
    y = np.array([w.actual for w in fitted])
    z = np.array([w.features for w in test])
    valid = np.array([w.actual is not None for w in test])
    actual = np.array([w.actual for w in matched])
    loss = {"mid": np.abs(actual)}
    selections = {}
    ranks = {}
    for name, cols in MODELS.items():
        beta, _, rank, _ = np.linalg.lstsq(x[:, cols], y, rcond=None)
        forecasts = z[:, cols] @ beta
        loss[name] = abs(forecasts[valid] - actual)
        selections[name] = forecasts > 0
        ranks[name] = int(rank)

    def scores(indices):
        return {
            "n": len(indices),
            **{k: float(np.mean(v[indices])) for k, v in loss.items()},
        }

    strata, daily = defaultdict(list), defaultdict(list)
    median_depth = float(np.median([w.depths[2] + w.depths[5] for w in fitted]))
    for i, w in enumerate(matched):
        liquidity = "deep" if w.depths[2] + w.depths[5] >= median_depth else "thin"
        strata[f"{w.stratum}/{liquidity}"].append(i)
        daily[w.time // DAY].append(i)
    diffs = loss["static"] - loss["flow"]
    blocks = [
        float(np.mean(diffs[idx]))
        for idx in daily.values()
        if len(idx) == DAY // STRIDE
    ]
    result.update(
        complete_days=len(blocks),
        design_ranks=ranks,
        train_median_depth_10bp_zec=median_depth,
        mae_bp=scores(list(range(len(matched)))),
        by_session_spread_volatility={k: scores(v) for k, v in sorted(strata.items())},
        mean_depth_zec=dict(
            zip(
                ("bid1", "bid5", "bid10", "ask1", "ask5", "ask10"),
                np.mean([w.depths for w in matched], axis=0).tolist(),
                strict=True,
            )
        ),
        simulated_longs=_stress(test, selections, delays),
    )
    if ranks["flow"] < 2 or not any(z[:, 1]):
        result["status"] = "unidentified_flow"
    elif len(blocks) >= 14 and counts["train_trades"] and counts["test_trades"]:
        result["status"] = "multiweek_pilot"
        if samples is not None:
            samples["book"] = blocks
    return result
