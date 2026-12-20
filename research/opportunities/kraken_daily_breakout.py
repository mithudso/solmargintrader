"""Paper-only April 2025 ETH/USD breakout study on closed Kraken candles.

Replays the default settings of a single Pine v6 strategy in integer cents.
Never interprets untrusted Pine or assumes that a maker order would fill.
The 320-case screen uses only the three years preceding the signal cutoff.
"""

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
from itertools import product
from math import floor
from pathlib import Path
from typing import NamedTuple

SOURCE_SHA = "e2f0acbd3911516f8304b017187f9e13cf5db30aa221c19bb459e92331d3215c"
DATA_SHA = "7e267e6fc57213c535220208b1d4bf89c49683a8482a80a04144522edb00317e"

SLOT = 14400
DAY = 86400
FIRST = date(2022, 1, 1)
START = date(2025, 4, 29)
LAST = date(2026, 12, 19)


def stamp(day):
    return int(datetime.combine(day, datetime.min.time(), UTC).timestamp())


def day_of(ts):
    return datetime.fromtimestamp(ts, UTC).date()


class Bar(NamedTuple):
    ts: int
    o: int
    h: int
    low: int
    c: int


def cents(s):
    units = Decimal(str(s)) * 100
    if units != int(units) or units <= 0:
        raise ValueError("Expected a positive cent price")
    return int(units)


def bar(row):
    b = Bar(int(row[0]), *map(cents, row[1:5]))
    if not b.low <= min(b.o, b.c) <= max(b.o, b.c) <= b.h:
        raise ValueError(f"Bad price range at {b.ts}")
    return b


def join(first, last):
    return Bar(
        first.ts, first.o, max(first.h, last.h), min(first.low, last.low), last.c
    )


def api(path, period):
    payload = json.loads(Path(path).read_text())
    if payload["error"]:
        raise ValueError(payload["error"])
    rows = payload["result"]["XETHZUSD"]
    return [bar(r) for r in rows[:-1] if r[0] + period <= stamp(LAST) + DAY]


def compress(rows, seconds):
    previous = -1
    out = {}
    for b in rows:
        if b.ts <= previous:
            raise ValueError("Expected increasing timestamps")
        previous = b.ts
        ts = b.ts - b.ts % seconds
        out[ts] = join(out[ts], b) if ts in out else b._replace(ts=ts)
    return out


def merge(old, new):
    overlap = old.keys() & new.keys()
    if not overlap:
        raise ValueError("No shared timestamps")
    for ts in sorted(overlap):
        if old[ts] != new[ts]:
            raise ValueError(f"OHLC mismatch {old[ts]} vs {new[ts]}")
    return old | new


def prepare(daily, minutes, folder):
    historical = {r[0]: bar(r) for r in json.loads(daily.read_text())["ETH"]}
    current = api(folder / "kraken-ethusd.json", DAY)
    days = merge(historical, {b.ts: b for b in current})
    with minutes.open() as f:
        old = compress(
            (
                bar(row)
                for row in csv.reader(f)
                if stamp(FIRST) <= int(row[0]) < stamp(LAST) + DAY
            ),
            SLOT,
        )
    new = api(folder / "kraken-ethusd-4h.json", SLOT)
    blocks = merge(old, {b.ts: b for b in new})
    check = compress(blocks.values(), DAY)
    if check != days:
        failures = [
            t for t in sorted(set(check) | set(days)) if check.get(t) != days.get(t)
        ]
        raise ValueError(
            f"Bad days {len(failures)} first {check.get(failures[0])} vs {days.get(failures[0])}"
        )
    # Lack of an intraday print cannot change the verified daily OHLC.
    # Keep any missing blocks absent and explicitly audit their trade impact.
    if list(days) != list(range(stamp(FIRST), stamp(LAST) + DAY, DAY)):
        raise ValueError("Incomplete daily history")
    with (folder / "ethusd-4h.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            ["utc_seconds", "open_cents", "high_cents", "low_cents", "close_cents"]
        )
        w.writerows(blocks.values())
    print(
        len(days),
        len(blocks),
        len(old) + len(new) - len(blocks),
        "shared four-hour bars",
    )


@dataclass(frozen=True)
class Rule:
    length: int = 20
    hold: int = 24
    stop: float = 3
    multiple: float = 4
    direction: str = "both"

    @property
    def target(self):
        return self.multiple * (1 + self.hold * 6 * 0.025)


@dataclass(frozen=True)
class Trade:
    signal: int
    entry: int
    exit: int
    direction: int
    price: int
    final: int
    reason: str
    both_hit: bool
    missing_slots: int

    @property
    def rolls(self):
        return (self.exit - self.entry) // SLOT


def read_blocks(path):
    with path.open() as f:
        rows = csv.reader(f)
        if next(rows) != [
            "utc_seconds",
            "open_cents",
            "high_cents",
            "low_cents",
            "close_cents",
        ]:
            raise ValueError("Unexpected OHLC schema")
        blocks = [Bar(*map(int, r)) for r in rows]
    if not blocks or any(
        b.ts % SLOT or not 0 < b.low <= min(b.c, b.o) <= max(b.c, b.o) <= b.h
        for b in blocks
    ):
        raise ValueError("Invalid four-hour block")
    days = compress(blocks, DAY)
    if list(days) != list(range(stamp(FIRST), stamp(LAST) + DAY, DAY)):
        raise ValueError("Missing daily price")
    buckets = defaultdict(list)
    for b in blocks:
        buckets[b.ts - b.ts % DAY].append(b)
    return list(days.values()), buckets


def oscillator(days):
    # Scale the two SMAs by their exact denominators, avoiding a
    # floating-point tie on a flat bar or the 1% boundary.
    closes = [b.c for b in days]
    inner = [sum(closes[i - 49 : i + 1]) if i >= 49 else 0 for i in range(len(days))]
    signs = [0] * len(days)
    for i in range(99, len(days)):
        base = sum(inner[i - 50 : i + 1])
        last = closes[i] * 2550
        ref = base if 100 * abs(last - base) > base else last
        diff = sum(closes[i - 6 : i + 1]) * 2550 - 7 * ref
        signs[i] = int(diff > 0) - int(diff < 0)
    return signs


def breakouts(days, signs, length):
    out = []
    for i in range(max(length, 99), len(days) - 1):
        side = signs[i]
        if side > 0 and days[i].c > max(b.h for b in days[i - length : i]):
            out.append((i, side))
        if side < 0 and days[i].c < min(b.low for b in days[i - length : i]):
            out.append((i, side))
    return out


def ticks(cents, pct):
    return max(
        1, int(Decimal(cents) * Decimal(str(round(pct, 10))) / 100 + Decimal("0.5"))
    )


def bracket(bar, side, stop, target):
    # TradingView's inferred daily OHLC path visits the nearer extreme first.
    good, bad = (bar.h, bar.low) if side > 0 else (bar.low, bar.h)
    wins = side * (good - target) >= 0
    loses = side * (bad - stop) <= 0
    if side * (bar.o - stop) <= 0:
        return "stop_gap", bar.o
    if side * (bar.o - target) >= 0:
        return "target_gap", bar.o
    if wins and (not loses or abs(good - bar.o) < abs(bad - bar.o)):
        return "target", target
    if loses:
        return "stop", stop
    return None


def simulate(days, buckets, signals, rule, start=START, end=LAST):
    start_ts, end_ts = stamp(start), stamp(end)
    trades = []
    last = -1
    for i, side in signals:
        if i <= last or days[i].ts < start_ts or days[i + 1].ts > end_ts:
            continue
        if rule.direction != "both" and rule.direction != (
            "long" if side > 0 else "short"
        ):
            continue
        entry = days[i + 1]
        stop = entry.o - side * ticks(days[i].c, rule.stop)
        target = entry.o + side * ticks(days[i].c, rule.target)
        missing = 0
        for j in range(i + 1, len(days)):
            b = days[j]
            both = False
            intraday = buckets[b.ts]
            if j - i > rule.hold:
                reason, px, ts = "time", b.o, b.ts
            elif hit := bracket(b, side, stop, target):
                reason, px = hit
                both = b.low <= min(stop, target) and b.h >= max(stop, target)
                # Retain the daily fill and locate its first observed 4h interval.
                if reason.endswith("gap"):
                    ts = b.ts
                else:
                    ts = next(
                        q.ts
                        for q in intraday
                        if q.low <= px <= q.h
                        or (side if reason == "target" else -side) * (q.o - px) > 0
                    )
                missing += (ts - b.ts) // SLOT + 1 - sum(q.ts <= ts for q in intraday)
            elif b.ts == end_ts:
                reason, px, ts = "open", b.c, b.ts + DAY - 1
                missing += 6 - len(intraday)
            else:
                missing += 6 - len(intraday)
                continue
            trades.append(
                Trade(
                    days[i].ts, entry.ts, ts, side, entry.o, px, reason, both, missing
                )
            )
            last = j
            break
    return trades


# Funding is quoted per 4h in basis points of the full margin extension.
# Price drag is a separate execution shortfall sensitivity in basis points.
@dataclass(frozen=True)
class Costs:
    fee: str
    slip: float = 0
    usd: float = 0
    eth: float = 0


MODELS = {
    "gross": Costs("none"),
    "pine": Costs("pine"),
    "pine_plus_funding": Costs("pine", 0, 2.5, 2),
    "taker_only": Costs("taker"),
    "revised_chart": Costs("taker", 5),
    "flat_40bp_sensitivity": Costs("flat40", 5, 2.5, 2),
    "maker_hypothesis": Costs("maker", 5, 2.5, 2),
    "resting_target": Costs("mixed", 5, 2.5, 2),
    "kraken": Costs("taker", 5, 2.5, 2),
    "stress": Costs("taker", 10, 5, 4),
    "cash_longs_margin_shorts": Costs("taker", 5, 0, 2),
}


def account(trades, model, order=200, initial=1000):
    from .kraken_turnover import KRAKEN, MAKER, SCALE, Volume, level

    vol = Volume()
    ledger = []
    equity = peak = initial
    dd = 0
    for t in trades:
        qty = floor(order * 100 * 10**8 / t.price) / 10**8
        if qty < 0.002 or qty * t.price / 100 < 0.5:
            raise ValueError("Below ETH/USD minimum")
        entry = qty * t.price / 100
        final = qty * t.final / 100
        gross = (final - entry) * t.direction
        fees = slip = 0
        tiers = []
        for leg, (ts, amount) in enumerate([(t.entry, entry), (t.exit, final)]):
            if leg and t.reason == "open":
                break
            h = ts // 3600
            tier = level(vol.prior(h), 0)
            maker = model.fee == "maker" or (
                model.fee == "mixed" and leg and t.reason.startswith("target")
            )
            rate = {"none": 0, "pine": 48.717, "flat40": 40}.get(
                model.fee, MAKER[tier - 1] if maker else KRAKEN[tier - 1][1]
            )
            fees += amount * rate / 10000
            # For comparability, preserve signal and bracket levels in all scenarios.
            slip += amount * model.slip / 10000
            vol.record(h, round(amount * SCALE))
            tiers.append(tier)
        funding = (
            entry
            * (model.usd if t.direction == 1 else model.eth)
            * (1 + t.rolls)
            / 10000
        )
        net = gross - fees - slip - funding
        equity += net
        peak = max(peak, equity)
        dd = max(dd, 100 * (1 - equity / peak))
        ledger.append(
            {
                "signal": str(day_of(t.signal)),
                "entry": str(day_of(t.entry)),
                "exit_bucket": datetime.fromtimestamp(t.exit, UTC).isoformat(),
                "direction": t.direction,
                "entry_usd": t.price / 100,
                "exit_usd": t.final / 100,
                "reason": t.reason,
                "qty": qty,
                "gross": gross,
                "fees": fees,
                "slip": slip,
                "funding": funding,
                "rolls": t.rolls,
                "entry_tier": tiers[0],
                "exit_tier": tiers[1] if len(tiers) > 1 else None,
                "net": net,
                "equity": equity,
                "dual": t.both_hit,
                "missing": t.missing_slots,
            }
        )
    totals = {
        key: sum(row[key] for row in ledger)
        for key in ("gross", "fees", "slip", "funding", "net")
    }
    totals.update(
        closed=sum(t.reason != "open" for t in trades),
        wins=sum(x["net"] > 0 and x["reason"] != "open" for x in ledger),
        end=equity,
        return_pct=100 * (equity / initial - 1),
        exit_drawdown_pct=dd,
        peak_tier=max(
            (max(x["entry_tier"], x["exit_tier"] or 0) for x in ledger), default=1
        ),
    )
    return totals, ledger


def materialize(days, buckets, signals, rule, start, end):
    """Independent windows are flat at inception. Reserve an exit fee at cutoff."""
    ts = simulate(days, buckets, signals, rule, start, end)
    return [replace(t, reason="mark") if t.reason == "open" else t for t in ts]


def screen(days, buckets, signals):
    """Only earlier full years inform this ranking. No direction selection."""
    output = []
    for length, hold, stop, multiple in product(
        (10, 15, 20, 25, 30), (12, 18, 24, 30), (2, 3, 4, 5), (2, 3, 4, 5)
    ):
        rule = Rule(length, hold, stop, multiple)
        row = asdict(rule)
        tests = []
        for year in (2022, 2023, 2024):
            t = materialize(
                days,
                buckets,
                signals[length],
                rule,
                date(year, 4, 29),
                date(year + 1, 4, 28),
            )
            stress, lines = account(t, MODELS["stress"])
            tests.append(stress["net"])
            row[f"net_{year}"] = account(t, MODELS["kraken"])[0]["net"]
            row[f"stress_{year}"] = stress["net"]
            row[f"closed_{year}"] = sum(v.reason != "mark" for v in t)
            row[f"missing_{year}"] = sum(v.missing_slots for v in t)
            row[f"both_{year}"] = sum(v.both_hit for v in t)
            row[f"omit_best_{year}"] = stress["net"] - max(
                [0] + [x["net"] for x in lines]
            )
        row["worst"] = min(tests)
        row["combined"] = sum(tests)
        row["enough"] = min(row[f"closed_{y}"] for y in range(2022, 2025)) >= 5
        row["eligible"] = row["enough"] and all(
            row[f"omit_best_{y}"] > 0
            and row[f"missing_{y}"] == 0
            and row[f"both_{y}"] == 0
            for y in range(2022, 2025)
        )
        output.append(row)
    return sorted(
        output,
        key=lambda x: (x["eligible"], x["enough"], x["worst"], x["combined"]),
        reverse=True,
    )


def write_table(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def report(folder):
    src = folder / "ethusd-4h.csv"
    if sha256(src.read_bytes()).hexdigest() != DATA_SHA:
        raise ValueError(
            "Unexpected study input. Validate the four-hour source before reuse."
        )
    days, buckets = read_blocks(src)
    signs = oscillator(days)
    sigs = {length: breakouts(days, signs, length) for length in (10, 15, 20, 25, 30)}
    grid = screen(days, buckets, sigs)
    write_table(folder / "screen.csv", grid)
    winner = Rule(**{key: grid[0][key] for key in asdict(Rule())})
    variants = {"supplied_daily": Rule(), "prior_pick": winner}
    result = {
        "source_sha256": SOURCE_SHA,
        "sha256": sha256(src.read_bytes()).hexdigest(),
        "dates": [str(START), str(LAST)],
        "bars": len(days),
        "four_hour_missing": [
            datetime.fromtimestamp(ts, UTC).isoformat()
            for ts in range(stamp(FIRST), stamp(LAST) + DAY, SLOT)
            if ts not in {v.ts for v in buckets[ts - ts % DAY]}
        ],
        "mode": "offline simulation",
        "trials": len(grid),
        "passed": sum(x["eligible"] for x in grid),
        "positive_all_stress": sum(x["worst"] > 0 for x in grid),
        "first": grid[0],
        "rules": {},
    }
    comparisons = []
    all_rows = []
    for name, rule in variants.items():
        signals = sigs[rule.length]
        earlier = materialize(
            days, buckets, signals, rule, date(2022, 4, 29), date(2025, 4, 28)
        )
        trades = simulate(days, buckets, signals, rule)
        details = {
            "params": asdict(rule),
            "target": rule.target,
            "earlier": account(earlier, MODELS["kraken"])[0],
            "open": sum(t.reason == "open" for t in trades),
        }
        for label, model in MODELS.items():
            stats, rows = account(trades, model)
            comparisons.append(dict(rule=name, scenario=label, **stats))
            all_rows.extend(dict(rule=name, scenario=label, **r) for r in rows)
            if label == "kraken":
                profits = sorted([r["net"] for r in rows], reverse=True)
                losses = sum(-p for p in profits if p < 0)
                turnover = sum(
                    (r["entry_usd"] + (0 if r["reason"] == "open" else r["exit_usd"]))
                    * r["qty"]
                    for r in rows
                )
                details.update(
                    net=stats["net"],
                    omit_top_two=sum(profits[2:]),
                    max_flat_fee_pct=100 * (stats["net"] + stats["fees"]) / turnover
                    if turnover
                    else None,
                    factor=sum(p for p in profits if p > 0) / losses
                    if losses
                    else None,
                    dual=sum(t.both_hit for t in trades),
                    missing=sum(t.missing_slots for t in trades),
                    long_net=sum(x["net"] for x in rows if x["direction"] == 1),
                    short_net=sum(x["net"] for x in rows if x["direction"] == -1),
                    calendar={
                        y: sum(x["net"] for x in rows if x["exit_bucket"].startswith(y))
                        for y in ("2025", "2026")
                    },
                    personal={
                        size: account(trades, model, size, 2500)[0]
                        for size in (200, 500)
                    },
                )
        result["rules"][name] = details
    b = next(b for b in days if b.ts == stamp(START) + DAY)
    hold = Trade(
        stamp(START),
        b.ts,
        days[-1].ts + DAY - 1,
        1,
        b.o,
        days[-1].c,
        "liquidate",
        False,
        0,
    )
    result["cash_hold_200"] = account([hold], Costs("taker", 5))[0]["net"]
    write_table(folder / "fees.csv", comparisons)
    write_table(folder / "trades.csv", all_rows)
    (folder / "results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument(
        "--source",
        type=Path,
        help="Check supplied daily Pine source identity without executing it",
    )
    cli.add_argument("--daily", type=Path)
    cli.add_argument("--minutes", type=Path)
    args = cli.parse_args()
    if args.source and sha256(args.source.read_bytes()).hexdigest() != SOURCE_SHA:
        cli.error("The input does not match the strategy translated for this study")
    if (args.daily is None) != (args.minutes is None):
        cli.error("--daily and --minutes must be used together")
    if args.daily:
        prepare(args.daily, args.minutes, args.directory)
    outcome = report(args.directory)
    print(outcome["mode"], outcome["trials"], "trials,", outcome["passed"], "eligible")
    for name, details in outcome["rules"].items():
        print(name, details["params"], f"net USD {details['net']:.2f}")


if __name__ == "__main__":
    main()
