"""Paired daily monitor study. Read only frozen public prices and fee scenarios."""

import argparse
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from eth_perps import bars, gum, market, paths, ranking, study, suite

VERSION = "1.0.0"
MANIFEST = Path(__file__).parents[1] / "results" / "daily_wait_inputs.json"
DAY = bars.DAY
RESERVE = max(d for _, _, d in study.BRACKETS) + 1
HOURS = (0, 6, 12, 18)
POLICIES = ("now", "wait", "skip", "wide", "chase")
HISTORICAL_BAND = 0.01


def in_band(price, close):
    return close * (1 - HISTORICAL_BAND) <= price <= close * (1 + HISTORICAL_BAND)


class HistoricalReplay(paths.Replay):
    """Freeze the old training filter so both arms retain the same original plans."""

    def allowed(self, sign, start):
        return super().allowed(sign, start) and in_band(
            self.rows[start].open, self.rows[start - 1].close
        )


def checked(path, digest):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"changed input {path.name}")
    return io.BytesIO(raw)


class Tape(NamedTuple):
    time: np.ndarray
    price: np.ndarray
    high: np.ndarray
    low: np.ndarray
    seconds: int


def load_tape(root, pins, symbol, daily, mode):
    """Preserve real gaps. Check each price series against its own source."""
    seconds = 60 if mode == "minute" else 300
    if mode in ("mark", "later"):
        source = "binance" if mode == "mark" else "later"
        start = 1772323200 if mode == "mark" else bars.CUT
        parts = [
            pd.read_csv(checked(root / name, digest), compression="zip").iloc[:, :5]
            for name, digest in pins[source].items()
        ]
        frame = pd.concat(parts).sort_values("open_time", ignore_index=True)
        frame.columns = range(5)
        frame[0] = frame[0] // 1000
        if symbol != "BNB" or not np.array_equal(
            frame[0], np.arange(start, daily[-1].time + DAY, seconds)
        ):
            raise ValueError("incomplete BNB mark series")
    else:
        name = bars.MARKETS[symbol][1].replace("1440", str(seconds // 60))
        source = checked(root / name, pins["kraken"][name]["sha256"])
        frame = pd.read_csv(source, header=None)
        frame = frame[frame[0] >= daily[0].time]
        grouped = frame.groupby(frame[0] // DAY * DAY).agg(
            {1: "first", 2: "max", 3: "min", 4: "last", 5: "sum"}
        )
        if (
            not np.array_equal(grouped.index, [r.time for r in daily])
            or not np.array_equal(grouped[[1, 2, 3, 4]], [r[1:5] for r in daily])
            or not np.allclose(grouped[5], [r.volume for r in daily], rtol=1e-10)
        ):
            raise ValueError("intraday rollup disagrees with daily signal bars")
    if (
        frame[0].dtype.kind not in "iu"
        or (frame[0] % seconds).any()
        or (np.diff(frame[0]) <= 0).any()
        or not np.isfinite(frame.to_numpy()).all()
        or (frame[3] <= 0).any()
        or (frame[3] > np.minimum(frame[1], frame[4])).any()
        or (frame[2] < np.maximum(frame[1], frame[4])).any()
    ):
        raise ValueError("invalid intraday bars")
    return Tape(*(frame[i].to_numpy() for i in range(4)), seconds)


class Signal(NamedTuple):
    day: int
    strategy: str
    sign: int
    close: float
    level: float | None
    stop: float
    take: float
    days: int
    cancel: int | None


def events(rows, cut, approved, train, full):
    """Select by training rank, then recover the unfiltered closed-bar events."""
    features = {}
    for sign, side in study.SIDES.items():
        info = [
            ranking._strength(rows[i - 31 : i + 1], side) for i in range(31, len(rows))
        ]
        features[sign] = (
            [0] * 31 + [v["confirmations"] for v in info],
            [False] * 31 + [v["breakout_atr"] > 0 for v in info],
            [None] * 31 + [v["breakout_level"] for v in info],
        )
    for key, plan in approved.items():
        target = full[key]["target"]
        if len(target) != len(rows) or tuple(train[key]["target"]) != tuple(
            target[:cut]
        ):
            raise ValueError(f"strategy changed its training signals: {key}")
        sign = 1 if plan["side"] == "long" else -1
        votes, breaks, levels = features[sign]
        k = study.ENTRIES.index(plan["entry"])
        for i in study.triggers(target, sign, votes, breaks)[k]:
            if not cut <= i < len(rows) - RESERVE:
                continue
            # A lost direction can only be known AFTER the relevant close.
            cancel = None
            if plan["on_flat"]:
                cancel = next(
                    (
                        rows[j + 1].time
                        for j in range(i, i + plan["days"])
                        if target[j] != sign
                    ),
                    None,
                )
            yield Signal(
                rows[i].time,
                key,
                sign,
                rows[i - 1].close,
                levels[i - 1] if k == 4 or key == "rotation.breakout" else None,
                plan["stop"],
                plan["target"],
                plan["days"],
                cancel,
            )


def train_plans(symbol, history, terms, *, cut=None):
    rows = history[symbol]
    if cut is None:
        cut = len(rows) * 3 // 5
    prefix = {
        s: [r for r in series if r.time < rows[cut].time]
        for s, series in history.items()
    }
    train = suite.collect(symbol, prefix[symbol], prefix)
    result = study.evaluate(
        symbol, prefix[symbol], terms, train, replay_type=HistoricalReplay
    )
    plans = {r["id"]: r["best"] for r in result["strategies"]}
    approved = {key: plans[key] for key in result["approved"]}
    full = suite.collect(symbol, rows, history)
    signals = list(events(rows, cut, approved, train, full))
    return rows[cut].time, len(approved), signals


def entries(tape, day, hour, sign, close, level, lag):
    """Observe opens only. Keep the breakout test even for immediate entry."""
    first, end = tape.time.searchsorted([day + hour * 3600, day + DAY])
    prices = tape.price[first:end]
    valid = np.ones(len(prices), dtype=bool)
    if level is not None:
        valid &= sign * (prices - level) > 0
    indices = np.flatnonzero(valid)
    if not len(indices):
        return None
    j = int(indices[0])
    quote = float(prices[j])
    inside = in_band(quote, close)

    def fill(i):
        return int(first + i + lag) if first + i + lag < end else None

    def match(mask):
        hits = np.flatnonzero(valid & mask)
        return fill(hits[0]) if len(hits) else None

    now = fill(j)
    if now is None:
        return None
    limits = [now] * len(POLICIES)
    if not inside:
        band = HISTORICAL_BAND
        lower, upper = close * (1 - band), close * (1 + band)
        limits = [
            now,
            match((prices >= lower) & (prices <= upper)),
            None,
            match((prices >= close * 0.98) & (prices <= close * 1.02)),
            match(prices <= upper if sign == 1 else prices >= lower),
        ]
    return sign * (quote / close - 1), not inside, tuple(limits)


def bracket(tape, start, end, sign, loss, gain):
    """First stop/target through the final opening. No range after timeout."""
    last = int(tape.time.searchsorted(end))
    if last >= len(tape.time):
        raise ValueError("unresolved exit")
    span = slice(start, last)
    if sign == 1:
        hits = np.flatnonzero((tape.low[span] <= loss) | (tape.high[span] >= gain))
    else:
        hits = np.flatnonzero((tape.high[span] >= loss) | (tape.low[span] <= gain))
    index = start + int(hits[0]) if len(hits) else last
    at = int(tape.time[index])
    price = float(tape.price[index])
    if index == last or sign * (price - loss) <= 0 or sign * (price - gain) >= 0:
        return index, at, price
    adverse = tape.low[index] if sign == 1 else tape.high[index]
    return index, at + tape.seconds, loss if sign * (adverse - loss) <= 0 else gain


def trade(tape, terms, start, sign, stop, target, days, cancel):
    """Use the paper venue's lot, impact, adverse carry and liquidation math."""
    venue = gum if terms["symbol"] in gum.SYMBOLS else market
    opened = int(tape.time[start])
    snap = dict(terms, at=opened, price=float(tape.price[start]), samples=[])
    p = venue.open_position(study.SIDES[sign], snap)
    loss = p["entry"] * (1 - sign * stop)
    gain = p["entry"] * (1 + sign * target)
    expiry = opened + days * DAY
    end = min(expiry, cancel) if cancel is not None else expiry
    idx, at, price = bracket(tape, start, end, sign, loss, gain)
    bps = max(0, sign * p["funding_bps"]) if venue is gum else p["borrow_bps"]
    rate = p["size_usd"] * market.BP * bps / 3600

    def value(t, mark, stress):
        snap.update(at=t, price=mark)
        elapsed = t - opened
        if venue is gum:
            return gum._value(p, snap, stress, elapsed * rate * (2 if stress else 1))
        return market._value(p, snap, stress, [(elapsed, mark)], rate)

    def net(stress):
        prefix = "stress_" if stress else ""
        result = value(at, price, stress)
        exited = at
        # Under constant adverse carry the liquidation level moves linearly
        # towards entry. If it could cut inside the stop, check earlier bars.
        level = result[prefix + "liquidation"]
        if sign * (level - loss) >= 0 and at > opened:
            span = slice(start, idx + int(at > tape.time[idx]))
            times = tape.time[span] + tape.seconds
            initial = p[prefix + "liquidation"]
            levels = initial + (level - initial) * (times - opened) / (at - opened)
            worst = (tape.low if sign == 1 else tape.high)[span]
            hits = np.flatnonzero(sign * (worst - levels) <= 0)
            if len(hits):
                i = hits[0]
                exited = int(times[i])
                result = value(exited, float(worst[i]), stress)
        return result[prefix + "net_usd"], result[prefix + "liquidated"], exited

    base, liquidated, exited = net(False)
    return base, net(True)[0], liquidated, exited


def replay(tape, terms, signals, hours=HOURS, lag=0):
    """An independent one-entry choice per plan and start. Never sum as a book."""
    quote = lru_cache(maxsize=4096)(lambda *a: entries(tape, *a))
    settle = lru_cache(maxsize=32768)(lambda *a: trade(tape, terms, *a))
    records = []
    top = {}
    for s in signals:
        top.setdefault(s.day, s.strategy)
        for hour in hours:
            pair = quote(s.day, hour, s.sign, s.close, s.level, lag)
            if pair is None:
                continue
            drift, outside, starts = pair
            now, wait = starts[:2]
            delay = (tape.time[wait] if wait is not None else s.day + DAY) - tape.time[
                now
            ]
            record = {
                "day": s.day,
                "hour": hour,
                "side": s.sign,
                "strategy": s.strategy,
                "top": s.strategy == top[s.day],
                "outside": outside,
                "adverse": drift > 0,
                "expired": wait is None,
                "minutes": float(delay / 60),
            }
            for name, i in zip(POLICIES, starts, strict=True):
                result = (
                    (0.0, 0.0, False, 0)
                    if i is None
                    else settle(i, s.sign, s.stop, s.take, s.days, s.cancel)
                )
                for suffix, value in zip(
                    ("", "_stress", "_liq", "_exit"), result, strict=True
                ):
                    record[name + suffix] = value
            records.append(record)
    return pd.DataFrame(records)


def interval(grouped, block=28):
    """Paired circular calendar-block sensitivity, keeping correlated starts together."""
    full = grouped.reindex(
        np.arange(grouped.index.min(), grouped.index.max() + DAY, DAY)
    )
    n = len(full)
    rng = np.random.default_rng(20261229)
    start = rng.integers(0, n, size=(4000, (n + block - 1) // block))
    indices = ((start[:, :, None] + np.arange(block)) % n).reshape(len(start), -1)
    samples = full.to_numpy()[indices[:, :n]]
    samples = samples[np.isfinite(samples).any(axis=1)]
    return np.quantile(np.nanmean(samples, axis=1), [0.025, 0.975]).tolist()


def metrics(frame):
    if frame.empty:
        return None
    daily = frame.groupby("day")[list(POLICIES)].mean()
    diff = daily.wait - daily.now
    return {
        "starts": len(frame),
        "days": len(daily),
        "mean": daily.mean().to_dict(),
        "delta": diff.mean(),
        "expired": int(frame.expired.sum()),
        "delayed": int((frame.outside & ~frame.expired).sum()),
        "better_days": int((diff > 0).sum()),
        "worse_days": int((diff < 0).sum()),
    }


def sequential(group, policy):
    """Allow at most one position at a time for this selection and clock."""
    flat_after = 0
    outcomes = []
    ordered = group.sort_values("day")
    for day, exit_time, amount in zip(
        ordered.day, ordered[policy + "_exit"], ordered[policy], strict=True
    ):
        if day > flat_after and exit_time:
            outcomes.append(amount)
            # As in the strategy study, skip other entries on the exit date.
            flat_after = exit_time // DAY * DAY
    equity = np.cumsum([0.0, *outcomes])
    return {
        "trades": len(outcomes),
        "net": equity[-1],
        "drawdown": (np.maximum.accumulate(equity) - equity).max(),
    }


def fixed_plans(frame):
    """Keep one strategy and one clock throughout, independent of the leaderboard."""
    deltas = []
    for _, group in frame.groupby(["strategy", "hour"]):
        if not group.outside.any():
            continue
        deltas.append(
            sequential(group, "wait")["net"] - sequential(group, "now")["net"]
        )
    return {
        "wins": sum(bool(d > 0) for d in deltas),
        "ties": sum(bool(d == 0) for d in deltas),
        "losses": sum(bool(d < 0) for d in deltas),
        "median": float(np.median(deltas)) if deltas else None,
    }


def summarize(frame, start, count, slots, stop):
    blocked = frame[frame.outside]
    delayed = blocked[~blocked.expired]
    missed = blocked[blocked.expired]
    daily = frame.groupby("day").mean(numeric_only=True)
    diff = daily.wait - daily.now
    halfway = (start + stop - RESERVE * DAY) // 2
    contribution = (
        (frame.wait - frame.now).where(frame.expired, 0).groupby(frame.day).mean()
    )

    def stamp(t):
        return datetime.fromtimestamp(t, UTC).date().isoformat()

    return {
        "training_plans": count,
        "first_date": stamp(start),
        "last_date": stamp(stop - (RESERVE + 1) * DAY),
        "unmatched": slots - len(frame),
        "shorts": int((frame.side < 0).sum()),
        "overall": metrics(frame),
        "blocked": metrics(blocked),
        "filled_late": metrics(delayed),
        "expired": metrics(missed),
        "expired_contribution": contribution.mean(),
        "delayed_contribution": (diff - contribution).mean(),
        "late_median_min": delayed.minutes.median(),
        "blocked_median_min": blocked.minutes.median(),
        "missed_winners": int((missed.now > 0).sum()),
        "missed_losers": int((missed.now < 0).sum()),
        "by_direction": {
            "adverse": metrics(blocked[blocked.adverse]),
            "favorable": metrics(blocked[~blocked.adverse]),
        },
        "by_hour": {str(h): metrics(g) for h, g in frame.groupby("hour")},
        "early": metrics(frame[frame.day < halfway]),
        "late": metrics(frame[frame.day >= halfway]),
        "top": metrics(frame[frame.top]),
        "fixed_plans": fixed_plans(frame),
        "sequential": {
            str(h): {k: sequential(g, k) for k in POLICIES}
            for h, g in frame[frame.top].groupby("hour")
        },
        "intervals": {str(b): interval(diff, b) for b in (14, 28, 42)},
        "blocked_interval": interval(
            (blocked.wait - blocked.now).groupby(blocked.day).mean()
        ),
        "risk": {
            key: {
                "stress": daily[key + "_stress"].mean(),
                "liquidations": int(frame[key + "_liq"].sum()),
                "loss_rate": (frame[key] < 0).groupby(frame.day).mean().mean(),
                "worst_5pct": frame[key].nsmallest(max(1, len(frame) // 20)).mean(),
            }
            for key in POLICIES
        },
    }


def run(root, symbols, later=None):
    if market.SIZE != 100 or market.LEVERAGE != 10:
        raise ValueError("study assumptions changed")
    pins = json.loads(MANIFEST.read_bytes())
    history = {
        s: bars._archive(f, digest, bars.start_for(s))
        for s, (_, f, digest) in bars.MARKETS.items()
    }
    results = {}
    for symbol in symbols:
        terms = pins["quotes"][symbol]
        start, count, signals = train_plans(symbol, history, terms)
        modes = (
            ["five", "minute", "mark", "lag", "hourly"] if symbol == "BNB" else ["five"]
        )
        for mode in modes:
            tape = load_tape(root, pins, symbol, history[symbol], mode)
            hours = tuple(range(24)) if mode == "hourly" else HOURS
            frame = replay(tape, terms, signals, hours, int(mode == "lag"))
            key = symbol if mode == "five" else f"{symbol}_{mode}"
            result = summarize(frame, start, count, len(signals) * len(hours), bars.CUT)
            view = tape.time[tape.time >= start]
            result["observations"] = len(view)
            result["max_gap_minutes"] = int(np.diff(view).max() // 60)
            results[key] = result
            print(key, result["overall"], result["intervals"]["28"], flush=True)
    if later and "BNB" in symbols:
        raw = json.load(checked(later, pins["daily_snapshot_sha256"]))["history"]
        extended = {s: [bars.Bar(*r) for r in raw[s]] for s in history}
        if any(extended[s][: len(rows)] != rows for s, rows in history.items()):
            raise ValueError("daily update changed pre-October history")
        terms = pins["quotes"]["BNB"]
        start, count, signals = train_plans(
            "BNB", extended, terms, cut=len(history["BNB"])
        )
        tape = load_tape(root, pins, "BNB", extended["BNB"], "later")
        frame = replay(tape, terms, signals)
        stop = extended["BNB"][-1].time + DAY
        result = summarize(frame, start, count, len(signals) * len(HOURS), stop)
        result["observations"] = len(tape.time)
        result["max_gap_minutes"] = int(np.diff(tape.time).max() // 60)
        results["BNB_later"] = result
        print("BNB_later", result["overall"], flush=True)
    return {"version": VERSION, "markets": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="intraday archive directory or ZIP")
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--later", type=Path, help="verified December 21 daily study inputs"
    )
    parser.add_argument(
        "--symbols",
        nargs="+",
        choices=ranking.SYMBOLS,
        default=["BNB", *(s for s in ranking.SYMBOLS if s != "BNB")],
    )
    args = parser.parse_args()
    if args.root.is_dir():
        report = run(args.root, args.symbols, args.later)
    else:
        with zipfile.ZipFile(args.root) as archive:
            report = run(zipfile.Path(archive), args.symbols, args.later)
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
