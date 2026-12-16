"""Offline comparison on frozen Coinbase candles. Print the complete CSV to stdout."""

import csv
import gzip
import random
import sys
from itertools import pairwise
from pathlib import Path
from statistics import median

from research.pine_bar_emulator import Bar, Intent, simulate
from research.tradingview_pivot_reversal import pivot_intents
from research.tv_price_channel_intents import price_channel_intents

RULES = ("fixed", "double", "1.5x", "adaptive", "reverse")
HISTORY = Path(__file__).resolve().parents[1] / "hype-suite" / "history"


def load(coin):
    with gzip.open(HISTORY / f"{coin}-USD_5m.csv.gz", "rt") as f:
        data = {}
        for row in csv.DictReader(f):
            t = int(row["unix"])
            if t in data or t % 300:
                raise ValueError("duplicate or misaligned bar")
            data[t] = Bar(t, *(float(row[k]) for k in ("open", "high", "low", "close")))
    bars = []
    for t in range(min(data), max(data) + 1, 300):
        if t in data:
            bars.append(data[t])
        else:
            bars.append(Bar(t, *([bars[-1].close] * 4)))
    return bars


def aggregate(raw, step):
    width = step // 300
    start = (-raw[0].timestamp % step) // 300
    for i in range(start, len(raw) - width + 1, width):
        part = raw[i : i + width]
        yield Bar(
            part[0].timestamp,
            part[0].open,
            max(b.high for b in part),
            min(b.low for b in part),
            part[-1].close,
        )


def signals(bars, name, step):
    if name == "pivot":
        return pivot_intents(bars, step_seconds=step, tick_size=0.01)
    if name == "channel":
        return [
            price_channel_intents(
                *[
                    [getattr(b, k) for b in bars[max(0, i - 20) : i + 1]]
                    for k in ("close", "high", "low")
                ]
            )
            for i in range(len(bars))
        ]
    if name not in ("adx", "rsi"):
        raise ValueError(name)
    orders = [[]]
    held = False
    gain = loss = plus = minus = strength = 0.0
    for i, (a, b) in enumerate(pairwise(bars), 1):
        change = b.close - a.close
        gain = (13 * gain + max(change, 0)) / 14
        loss = (13 * loss + max(-change, 0)) / 14
        rsi = 100 * gain / (gain + loss) if loss else 100
        up, down = b.high - a.high, a.low - b.low
        # True range cancels in DX and in the directional comparison.
        plus = (13 * plus + (up if up > max(0, down) else 0)) / 14
        minus = (13 * minus + (down if down > max(0, up) else 0)) / 14
        dx = 100 * abs(plus - minus) / (plus + minus) if plus + minus else 0.0
        strength = (13 * strength + dx) / 14
        on = (
            i >= 42 and strength > 25 and plus > minus
            if name == "adx"
            else i >= 14 and (rsi <= 55 if held else rsi < 30)
        )
        orders.append(
            [Intent(name, "entry", 1)]
            if on and not held
            else [Intent(name, "close", -1)]
            if held and not on
            else []
        )
        held = on
    return orders


def trades(raw, name, step, leverage, stress):
    bars = list(aggregate(raw, step))
    fee, fund, mmr = (4.5, 0.125, 0.03) if name == "rsi" else (3.5, 0.1, 0.01)
    slip = 2 * stress / 10000
    fills = simulate(
        bars,
        signals(bars, name, step),
        default_qty=1,
        step_seconds=step,
        fee_bps=fee * stress,
        slippage_bps=slip * 10000,
    )["fills"]
    for j in range(0, len(fills), 2):
        entry = fills[j]
        side, price, t = entry["side"], entry["price"], entry["timestamp"]
        if j + 1 < len(fills):
            exit_fill = fills[j + 1]
            end, px = exit_fill["timestamp"], exit_fill["price"]
        else:
            end, px = bars[-1].timestamp + step, bars[-1].close * (1 - side * slip)
        # Approximate open-to-open carry, including at least one 5m interval.
        carry = fund * stress / 10000 * max(300, end - t) / 3600
        cost = fee * stress / 10000 * (1 + px / price) + carry
        net = leverage * (side * (px / price - 1) - cost)
        # Conservative liquidation screen includes both stop bars in full.
        stop = end + (step if name in ("pivot", "channel") else 0)
        window = raw[(t - raw[0].timestamp) // 300 : (stop - raw[0].timestamp) // 300]
        worst = min(b.low if side == 1 else -b.high for b in window)
        adverse = min(side * px, worst) / price
        liquidated = 1 + leverage * (adverse - side - cost) <= mmr * leverage * abs(
            adverse
        )
        yield (-1.0 if liquidated else net), liquidated


def replay(returns, rule, win, *, cap=True, bank=100.0):
    need = largest = total = pnl = peak = dd = debt = 0.0
    size = 10.0
    count = resets = high = longest = recovered = attempts = cleared = 0
    streak = 0.0
    for r in returns:
        need = max(need, size - pnl)
        if size > bank + pnl + 1e-9:
            break
        largest = max(largest, size)
        count += 1
        total += size
        change = size * r
        pnl += change
        if pnl >= peak - 1e-10:
            if count - high > 1:
                recovered = max(recovered, count - high)
            peak, high = max(peak, pnl), count
        else:
            longest = max(longest, count - high)
        dd = max(dd, peak - pnl)
        if r > 0:
            if streak:
                attempts += 1
                cleared += change >= streak - 1e-10
            streak = 0.0
        else:
            streak -= change
        debt = max(0.0, debt - change)
        if rule == "adaptive":
            size = 10 + debt / win
        elif rule == "reverse":
            size = size * 2 if r > 0 else 10.0
        elif rule in ("double", "1.5x"):
            size = size * (2 if rule == "double" else 1.5) if r < 0 else 10.0
        elif rule != "fixed":
            raise ValueError(rule)
        if cap and size > 80 + 1e-9:
            size, debt = 10.0, 0.0
            resets += 1
    return {
        "n": count,
        "net": pnl,
        "drawdown": dd,
        "peak_deposit": largest,
        "required": need,
        "resets": resets,
        "underwater_trades": longest,
        "longest_recovery": recovered,
        "still_underwater": count - high,
        "net_per_100": 100 * pnl / total if total else 0.0,
        "wins_after_loss": attempts,
        "cleared_streak": cleared,
    }


def paths(rs):
    rng = random.Random(161226)
    for _ in range(1000):
        sample = []
        for _ in range(20):
            start = rng.randrange(len(rs))
            sample.extend(rs[(start + j) % len(rs)] for j in range(5))
        yield sample


def study():
    for coin in ("HYPE", "ZEC"):
        raw = load(coin)
        cases = (
            [("rsi", 3600)]
            if coin == "HYPE"
            else [
                ("adx", 86400),
                *((s, t) for s in ("pivot", "channel") for t in (600, 900)),
            ]
        )
        for name, step in cases:
            for lev, stress in ((1, 1), (3, 1), (3, 2)):
                tape = list(trades(raw, name, step, lev, stress))
                cut = len(tape) // 2
                train = [r for r, _ in tape[:cut] if r > 0]
                win = median(train) if train else 0.02 * lev
                rs = [r for r, _ in tape[cut:]]
                samples = list(paths(rs)) if len(rs) >= 20 else []
                for rule in (*RULES, "uncapped"):
                    mode = "double" if rule == "uncapped" else rule
                    opts = {"rule": mode, "win": win, "cap": rule != "uncapped"}
                    actual = replay(rs, **opts)
                    full = replay(rs, **opts, bank=float("inf"))
                    sims = [replay(p, **opts) for p in samples]
                    yield dict(
                        strategy=f"{coin}-{name}-{step // 60}m",
                        leverage=lev,
                        costs=stress,
                        rule=rule,
                        training=cut,
                        expected_win=win,
                        signals=len(rs),
                        liquidations=sum(q for _, q in tape[cut:]),
                        **actual,
                        capital_full=full["required"],
                        net_full=full["net"],
                        dd_full=full["drawdown"],
                        failure_pct=sum(s["n"] < 100 for s in sims) / 10
                        if sims
                        else "",
                        loss_pct=sum(s["net"] < 0 for s in sims) / 10 if sims else "",
                    )


if __name__ == "__main__":
    writer = None
    for row in study():
        if writer is None:
            writer = csv.DictWriter(
                sys.stdout, fieldnames=list(row), lineterminator="\n"
            )
            writer.writeheader()
        writer.writerow(
            {k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()}
        )
