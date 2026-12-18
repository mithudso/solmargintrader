"""Compare passive policies on the frozen turnover archive. Paper research only."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import kraken_passive as sim
from . import kraken_turnover as k

OUTPUT = k.OUTPUT.with_name("kraken_maker_study.json")
RULES = tuple(dict.fromkeys(s for n in sim.PRIMARIES for s in (n, *sim.CONTROLS[n])))
CASES = {
    "strict": sim.Assumptions(),
    "shallow": sim.Assumptions(penetration=0),
    "partial": sim.Assumptions(penetration=20, fraction=0.5),
    "late": sim.Assumptions(late=True),
    "ioc": sim.Assumptions(ioc_fraction=0.5, slip=20),
    "events": sim.Assumptions(halt="events"),
    "monthly": sim.Assumptions(halt="monthly"),
    "unwind": sim.Assumptions(halt="unwind", slip=20),
    "no_queue": sim.Assumptions(fraction=0),
}
INCIDENTS = {
    "2026-10-30 00:00": "https://status.kraken.com/api/v2/incidents/zkqc9db292h5.json",
    "2026-12-17 08:00": "https://status.kraken.com/api/v2/scheduled-maintenances/nx04ngqpkq8t.json",
}


def features(close: pd.DataFrame) -> np.ndarray:
    """At open t even the newest input is from t-1. Windows use UTC bar counts."""
    prev = close.ffill().shift(1)
    mean = prev.rolling(20).mean()
    std = prev.rolling(20).std(ddof=0)
    z = (prev - mean) / std.replace(0, np.nan)
    return np.stack(
        [
            prev,
            prev / prev.shift(6) - 1,
            prev.pct_change(fill_method=None).rolling(20).std(ddof=0),
            mean,
            std,
            z.shift(1).fillna(0),
            mean.diff(6),
        ],
        axis=2,
    )


@dataclass(frozen=True)
class Tape:
    dates: pd.DatetimeIndex
    prints: list[
        np.ndarray
    ]  # each decision has 3 assets x 4 hours (or 1 coarse bar) x OHLC
    signals: np.ndarray
    blocked: np.ndarray

    def window(self, name: str) -> Tape:
        start, end = k.WINDOWS[name]
        i, j = (self.dates.get_loc(pd.Timestamp(x, tz="UTC")) for x in (start, end))
        return Tape(
            self.dates[i : j + 1],
            self.prints[i : j + 1],
            self.signals[i : j + 1],
            self.blocked[i : j + 1],
        )


def load(path: Path) -> tuple[dict[str, Tape], dict]:
    prices, hourly, receipt = k.history(path)
    with ZipFile(path) as z:
        terms = json.loads(z.read("terms.json"))["result"]
    for coin, scale in zip(k.COINS, sim.TICKS, strict=True):
        pair = terms[k.kraken_plus.SYMBOLS[coin]]
        if float(pair["tick_size"]) * scale != 1:
            raise ValueError("tick changed")
    cols = ["open", "high", "low", "close"]
    closes = pd.DataFrame({c: prices[c].close for c in k.COINS})
    dates = closes.index
    cut = dates.get_loc(pd.Timestamp("2026-10-01", tz="UTC"))
    idx = pd.date_range(dates[0], periods=cut * 4, freq="h")
    fine = np.stack(
        [hourly[c].reindex(idx)[cols].to_numpy().reshape(-1, 4, 4) for c in k.COINS],
        axis=1,
    )
    coarse = np.stack([prices[c][cols].iloc[cut:].to_numpy() for c in k.COINS], axis=1)
    prints = list(fine) + list(coarse[:, :, None, :])
    tapes = {}
    for mode, blocked in {
        "none": np.zeros(len(dates), dtype=bool),
        "events": dates.isin(pd.to_datetime(list(INCIDENTS), utc=True)),
        "monthly": (dates.day == 15) & (dates.hour < 8),
    }.items():
        # No trading signal is allowed to learn the hidden prices during a halt.
        seen = closes.copy()
        seen.loc[blocked] = np.nan
        tapes[mode] = Tape(dates, prints, features(seen), blocked)
    tapes["unwind"] = tapes["monthly"]
    return tapes, receipt


def liquidate(acct: sim.Account, hour: int, bars: np.ndarray, slip: float) -> None:
    """Pool lots within an asset. Any subminimum dust stays out of cash."""
    pos = {a: acct.holdings(a) for a in range(len(k.COINS))}
    acct.positions = {(a, 0): sim.Position(lots) for a, lots in pos.items() if lots}
    sells = [sim.Order(a, 0, False, qty, None) for a, qty in pos.items() if qty]
    acct.execute(sells, hour, bars, sim.Assumptions(slip=slip))


def breakdown(tape: Tape, path: np.ndarray, exposure: list, acct: sim.Account) -> dict:
    """Attribute marked USD changes by decision time and prior volatility.

    Each partition includes every interval and charges liquidation to the last.
    Lots are comparable within a coin only. A rejected post-only request still
    represents quantity that the strategy tried to trade.
    """
    times = tape.dates[:-1]
    vol = np.median(tape.signals[:-1, :, 2], axis=1)
    change = np.diff(np.rint(path * k.SCALE).astype(np.int64))
    if not np.isfinite(vol).all() or len(change) != len(times):
        raise ValueError("incomplete attribution history")
    groups = {
        "hour_utc": times.hour.to_numpy(),
        "weekday_monday_zero": times.day_of_week.to_numpy(),
        "volatility": np.select(
            [vol < 0.01, vol < 0.02], ["below_1pct", "1_to_2pct"], "2pct_or_more"
        ),
    }
    return {
        "exposed_bar_pct": 100 * float(np.mean(np.asarray(exposure) > 0)),
        "maker_quantity": {
            coin: {
                "offered_lots": acct.offered_lots[a],
                "filled_lots": acct.matched_lots[a],
            }
            for a, coin in enumerate(k.COINS)
        },
        "net_by_bar": {
            key: {
                str(group): {
                    "bars": int((values == group).sum()),
                    "usd": int(change[values == group].sum()) / k.SCALE,
                }
                for group in np.unique(values)
            }
            for key, values in groups.items()
        },
    }


def replay(
    tape: Tape,
    rule: str,
    case: sim.Assumptions,
    ledger: Callable[[dict], None] | None = None,
    *,
    detailed: bool = False,
    volatile_entries: bool = False,
    flatten_day: int | None = None,
) -> tuple[dict, np.ndarray]:
    if flatten_day is not None and not 1 <= flatten_day <= 28:
        raise ValueError("monthly sale must be possible in every month")
    policy = sim.Policy(rule)
    acct = sim.Account(ledger=ledger)
    nav = [float(k.START)]
    markouts, exposure, tiers = [], [], []
    bid_moves = {True: [], False: []}

    def observe(next_open: np.ndarray) -> None:
        for asset, sign, execution in pending:
            markouts.append(sign * (next_open[asset] / execution - 1) * k.SCALE)
        for asset, original, filled in acct.attempted_bids:
            bid_moves[filled].append((next_open[asset] / original - 1) * k.SCALE)

    pending = []
    stale = False
    delayed = None
    highest_exposed = 0.0
    for i, bars in enumerate(tape.prints[:-1]):
        hour = i * 4
        opens = bars[:, 0, 0]
        unavailable = tape.blocked[i] or not np.isfinite(opens).all()
        if unavailable:
            acct.counts["blocked"] += 1
            acct.counts["blocked_with_inventory"] += int(bool(acct.positions))
            if not stale:
                highest_exposed = max(highest_exposed, nav[-1] - acct.cash / k.SCALE)
            # Retain unresolved base. There is no assumed fill, refund or new order.
            stale, delayed = True, None
            acct.attempted_bids.clear()
            pending = []
            nav.append(nav[-1])
            exposure.append(nav[-1] - acct.cash / k.SCALE)
            if i % 6 == 5:
                tiers.append(k.level(acct.volume.prior(hour + 3), nav[-1]))
            continue
        observe(opens)
        pending = []
        scheduled = (
            flatten_day is not None
            and tape.dates[i].hour == 8
            and tape.dates[i].day == flatten_day
        )
        if stale or scheduled:
            # Allow one fresh interval for reconciliation. Simulated emergency
            # liquidation assumes confirmed balances at the first available open.
            if scheduled or case.halt == "unwind":
                liquidate(acct, hour, bars, case.slip)
            delayed = None
            stale = False
            orders = []
        else:
            signals = tape.signals[i]
            if not np.isfinite(signals).all():
                raise ValueError("insufficient signal history")
            decision = delayed if case.late else signals
            if case.late:
                delayed = signals
            orders = (
                []
                if decision is None
                else policy.orders(acct, hour - 4 if case.late else hour, decision)
            )
            # Follow-up only. Do not change exits, rerank at execution, or
            # discard earlier inventory when volatility subsides.
            if volatile_entries and orders and np.median(decision[:, 2]) < 0.02:
                orders = [order for order in orders if not order.buy]
        for order, price, _ in acct.execute(orders, hour, bars, case):
            if order.limit is not None:
                pending.append((order.asset, 1 if order.buy else -1, price))
        last = np.where(np.isfinite(bars[:, -1, 3]), bars[:, -1, 3], opens)
        nav.append(acct.equity(last))
        exposure.append(nav[-1] - acct.cash / k.SCALE)
        if i % 6 == 5:
            tiers.append(k.level(acct.volume.prior(hour + 3), nav[-1]))

    hour = (len(tape.dates) - 1) * 4
    final = tape.prints[-1]
    prices = final[:, 0, 0]
    if tape.blocked[-1] or not np.isfinite(prices).all():
        raise ValueError("terminal liquidation unavailable")
    observe(prices)
    pre_sale = acct.equity(prices) - acct.cash / k.SCALE
    liquidate(acct, hour, final, case.slip)
    cash = acct.cash / k.SCALE
    if acct.cash != k.START * k.SCALE + acct.net_sales - acct.fees:
        raise ArithmeticError("ledger mismatch")
    nav[-1] = cash
    path = np.asarray(nav)
    daily = path[::6]
    if daily[-1] != cash:
        raise ValueError("expected full UTC days")
    prior = acct.volume.prior(hour)
    counts = acct.counts
    attempts = counts["posted_attempts"]
    tier = k.level(prior, cash)
    return {
        **(breakdown(tape, path, exposure, acct) if detailed else {}),
        "cash": cash,
        "net": cash - k.START,
        "drawdown_pct": 100 * float((1 - path / np.maximum.accumulate(path)).max()),
        "fees": acct.fees / k.SCALE,
        "before_fees": acct.net_sales / k.SCALE,
        "same_fills_maker_cash": (acct.cash + acct.fees - acct.repriced) / k.SCALE,
        "next_tier": tier,
        "next_bp": [k.MAKER[tier - 1], k.KRAKEN[tier - 1][1]],
        "paid_tiers": dict(sorted(acct.tier_counts.items())),
        "first_tier_hour": acct.first_tier_hour,
        "daily_tiers": dict(Counter(tiers)),
        "peak_volume": acct.peak_volume / k.SCALE,
        "last_volume": prior,
        "maker": counts["maker"],
        "taker": counts["taker"],
        "attempted": attempts,
        "maker_fill_pct": 100 * counts["maker"] / attempts if attempts else None,
        "maker_value_fill_pct": 100 * acct.matched / acct.offered
        if acct.offered
        else None,
        "filled_bid_move_bp": float(np.mean(bid_moves[True]))
        if bid_moves[True]
        else None,
        "missed_bid_move_bp": float(np.mean(bid_moves[False]))
        if bid_moves[False]
        else None,
        "missed_bids": counts["missed_bids"],
        "cross_rejections": counts["crossed"],
        "expired": counts["expired"],
        "partial": counts["partial"],
        "pooled": counts["pooled"],
        "rejected": counts["unfunded_or_small"],
        "markout_bp": float(np.mean(markouts)) if markouts else None,
        "peak_inventory": float(max(exposure)),
        "terminal_inventory": pre_sale,
        "dust": acct.equity(prices) - cash,
        "grid_resets": policy.resets,
        "blocked": counts["blocked"],
        "blocked_with_inventory": counts["blocked_with_inventory"],
        "exposed_on_halt": highest_exposed,
    }, daily


def paired_uncertainty(paths: dict[str, np.ndarray]) -> dict:
    """Simultaneous exploratory intervals for the realized daily USD differences."""
    controls = {
        "urgent": "immediate",
        "fade": "tag",
        "inventory": "neutral",
        "momentum": "inventory",
        "grid": "reset_grid",
    }
    daily = {key: np.diff(values) for key, values in paths.items()}
    tests = dict(daily)
    for rule, control in controls.items():
        tests[f"{rule} minus {control}"] = daily[rule] - daily[control]
    pnl = np.array(list(tests.values())).T
    n = len(pnl)
    rng = np.random.default_rng(12182026)
    length = 14
    starts = rng.integers(0, n, size=(2000, math.ceil(n / length)))
    indices = ((starts[:, :, None] + np.arange(length)) % n).reshape(2000, -1)[:, :n]
    totals = np.vstack(
        [pnl[block].sum(axis=1) for block in np.array_split(indices, 40)]
    )
    sd = totals.std(axis=0)
    net = pnl.sum(axis=0)
    centered = np.divide(totals - net, sd, out=np.zeros_like(totals), where=sd > 0)
    width = np.quantile(abs(centered).max(axis=1), 0.95) * sd
    return {
        key: [float(v - w), float(v), float(v + w)]
        for key, v, w in zip(tests, net, width, strict=True)
    }


def tidy(value):
    if isinstance(value, dict):
        return {str(key): tidy(v) for key, v in value.items()}
    if isinstance(value, list):
        return [tidy(x) for x in value]
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("nonfinite result")
        return round(float(value), 4)
    return value


def calendar_check(tape: Tape, partial: bool = False) -> list[dict]:
    """Shift the monthly sale across every common calendar day, with no artificial outage."""
    case = sim.Assumptions(
        slip=20, penetration=20 if partial else 5, fraction=0.5 if partial else 1
    )
    rows = []
    for day in range(1, 29):
        stats, _ = replay(tape, "grid", case, volatile_entries=True, flatten_day=day)
        rows.append(
            {
                "day": day,
                **{
                    key: stats[key]
                    for key in ("cash", "drawdown_pct", "fees", "maker", "taker")
                },
            }
        )
    return rows


def experiment(path: Path, writer: Callable[[dict], None] | None = None) -> dict:
    tapes, receipt = load(path)
    windows = {}
    paths = {}
    for name in ("discovery", "evaluation"):
        tape = tapes["none"].window(name)
        windows[name] = {}
        for rule in (*RULES, "hold"):

            def emit(event: dict, key: str = rule) -> None:
                if writer is not None:
                    writer({"rule": key, **event})

            result, daily = replay(
                tape,
                rule,
                CASES["strict"],
                emit if writer and name == "evaluation" else None,
                detailed=name == "evaluation" and rule in sim.PRIMARIES,
            )
            windows[name][rule] = result
            if name == "evaluation":
                paths[rule] = daily
                jan = (pd.Timestamp("2026-01-01", tz="UTC") - tape.dates[0]).days
                result["pnl_2025"] = daily[jan] - k.START
                result["pnl_2026"] = daily[-1] - daily[jan]
                # Quantize endpoints once so adjacent months cancel exactly at
                # USD ledger precision when their changes are added together.
                changes = pd.Series(
                    np.diff(np.rint(daily * k.SCALE).astype(np.int64)),
                    index=tape.dates[::6][:-1],
                )
                result["monthly_usd"] = [
                    float(x) / k.SCALE
                    for x in changes.groupby(changes.index.strftime("%Y-%m")).sum()
                ]
    stresses = {}
    for case, config in CASES.items():
        if case == "strict":
            continue
        tape = tapes[config.halt].window("evaluation")
        stresses[case] = {r: replay(tape, r, config)[0] for r in sim.PRIMARIES}
    # This question came from inspecting later-period attribution. Keep it
    # separate from the original rules, uncertainty estimates and fill ledger.
    exploratory = {}
    for case, config in [("discovery", CASES["strict"]), *CASES.items()]:
        tape = tapes[config.halt].window(
            "discovery" if case == "discovery" else "evaluation"
        )
        exploratory[case] = {
            r: replay(tape, r, config, volatile_entries=True)[0]
            for r in ("fade", "grid")
        }
    return tidy(
        {
            "schema": 1,
            "archive_sha256": k.ARCHIVE_SHA,
            "receipts": receipt["files"],
            "windows": {key: list(k.WINDOWS[key]) for key in windows},
            "assumptions": {key: asdict(c) for key, c in CASES.items()},
            "incidents": INCIDENTS,
            "controls": {key: list(c) for key, c in sim.CONTROLS.items()},
            "strict": windows,
            "stresses": stresses,
            "post_hoc_volatile_entries": exploratory,
            "post_hoc_calendar": {
                "discovery": calendar_check(tapes["none"].window("discovery")),
                "evaluation": calendar_check(tapes["none"].window("evaluation")),
                "partial": calendar_check(
                    tapes["none"].window("evaluation"), partial=True
                ),
            },
            "uncertainty": paired_uncertainty(paths),
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--ledger", type=Path, help="New CSV for every later baseline fill"
    )
    args = parser.parse_args()
    if args.ledger:
        with args.ledger.open("x", newline="", encoding="utf-8") as stream:
            fields = [
                "rule",
                "hour",
                "coin",
                "slot",
                "buy",
                "maker",
                "price",
                "lots",
                "requested",
                "tier",
                "volume",
                "cost",
                "fee",
                "cash",
            ]
            writer = csv.DictWriter(stream, fields)
            writer.writeheader()
            result = experiment(args.archive, writer.writerow)
    else:
        result = experiment(args.archive)
    body = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.check:
        if body != OUTPUT.read_text(encoding="utf-8"):
            raise SystemExit("saved passive replay differs")
    else:
        OUTPUT.write_text(body, encoding="utf-8")
    for key, row in result["strict"]["evaluation"].items():
        print(
            f"{key:16} cash {row['cash']:8.2f} fees {row['fees']:8.2f} "
            f"drawdown {row['drawdown_pct']:5.1f}% tier {row['next_tier']}"
        )


if __name__ == "__main__":
    main()
