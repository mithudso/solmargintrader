"""Build the auto-invest design's offline examples from checksum-pinned daily opens.

Run as a module from the repository root. No data retrieval or account access.
The dated aggregate series are embedded so a reader can open the design offline.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from research.opportunities import (
    btc_filter,
    btc_rules,
    daily_signals,
    kraken_data,
    rejected_shorts,
    signal_suite,
    signal_transfer,
)

PREVIEW = Path(__file__).with_name("index.html")
TAG = '<script type="application/json" id="scenarios">'
WINDOWS = (("2022-01-01", "2026-09-30"), *signal_suite.DATES)
RESERVES = (0, 50, 80)
COSTS = (82, 110)
START = 2500


class Account(NamedTuple):
    before: np.ndarray  # opening mark before that day's external cash flow
    after: np.ndarray  # after the contribution, all fills and charges
    cost: float


def histories() -> tuple[pd.Series, pd.DataFrame]:
    btc = kraken_data.load("BTC", 1440).loc["2014-12-26":]
    panel = {"BTC": btc.open}
    for asset in daily_signals.PEERS:
        manifest = (
            btc_filter.SOURCES if asset in btc_filter.EXTRA else kraken_data.SOURCES
        )
        panel[asset] = kraken_data.load(asset, 1440, manifest=manifest).open
    first, last = WINDOWS[0]
    clock = pd.date_range(first, last, freq="D", tz="UTC")
    return btc.close, pd.DataFrame(panel, index=clock)


def signals(btc: pd.Series, days: pd.DatetimeIndex) -> dict[str, np.ndarray]:
    """An initial above-mean state cannot stand in for a new crossing."""
    btc_rules._daily(days)
    first, last = days[0], days[-1]
    series = btc.loc[:last]
    if not series.loc[first:].index.equals(days):
        raise ValueError("missing BTC signal clock")
    events = signal_transfer.decisions(series, first, last)
    flags = rejected_shorts.crossovers(series, first, last)
    allow = {r["date"] for r in events if not r["buffer_veto"]}
    entry = pd.Series(days.strftime("%Y-%m-%d").isin(allow), index=days)
    return {
        "cross": flags["all"].to_numpy(bool),
        "gap": btc_rules._latched(flags["all"], entry).to_numpy(bool),
        "seven": flags["long"].to_numpy(bool),
    }


def account(
    opens: np.ndarray,
    target: np.ndarray | None,
    flows: np.ndarray,
    bp: int,
    delay: int,
    *,
    rebalance: bool = False,
) -> Account:
    """Only spend released cash. Trade at opens after the decision and sell at the last open."""
    n = len(flows)
    if (
        n < 2
        or opens.ndim != 2
        or not opens.shape[1]
        or opens.shape[0] != n
        or not np.isfinite(opens).all()
        or (opens <= 0).any()
        or (target is not None and (target.shape != (n,) or target.dtype != bool))
        or flows.shape != (n,)
        or not np.isfinite(flows).all()
        or flows[0] <= 0
        or (flows < 0).any()
        or bp not in COSTS
        or delay not in (1, 2)
    ):
        raise ValueError("invalid paper inputs")
    before, after = np.empty(n), np.empty(n)
    held = np.zeros(opens.shape[1])
    cash = cost = 0.0
    rate = bp / 10000
    for t, price in enumerate(opens):
        marks = held * price
        before[t] = cash + marks.sum()
        cash += flows[t]
        # First-day funding is known at the open. Delay stress also defers
        # availability of new deposits one day, even for the passive accounts.
        released = cash - (flows[t] if delay == 2 else 0)
        active = t < n - 1 and (target is None or (t >= delay and target[t - delay]))
        if not active:
            charge = marks.sum() * rate
            cash += marks.sum() - charge
            held.fill(0)
        elif rebalance:
            # Solve for identical post-cost dollar weights. Fees also apply
            # to both sides of drift trades, including the final liquidation.
            available = released + marks.sum()
            charge = 0.0
            for _ in range(12):
                weight = (available - charge) / len(held)
                charge = np.abs(weight - marks).sum() * rate
            if not np.isclose(
                available, weight * len(held) + charge, atol=1e-8, rtol=0
            ):
                raise ValueError("rebalance did not balance")
            held = weight / price
            cash -= released
        else:
            buy = released / (1 + rate)
            charge = buy * rate
            held += buy / len(held) / price
            cash -= released
        cost += charge
        after[t] = cash + held @ price
        if cash < 0 or abs(after[t] + charge - before[t] - flows[t]) > 1e-7:
            raise ValueError("cash or inventory discrepancy")
    return Account(before, after, float(cost))


def split(left: Account, right: Account) -> Account:
    """Disjoint BTC and altcoin sleeves get half of each deposit, with no transfers."""
    return Account(*(0.5 * (a + b) for a, b in zip(left, right, strict=True)))


def drawdown(book: Account, flows: np.ndarray, reserve_pct: int) -> float:
    """Chain opening price moves and fill costs separately, excluding cash inflows."""
    reserve = reserve_pct / 100
    saved = flows.cumsum()
    before = book.before * (1 - reserve) + (saved - flows) * reserve
    after = book.after * (1 - reserve) + saved * reserve
    moves = np.r_[1.0, before[1:] / after[:-1]]
    fills = after / (before + flows)
    nav = np.r_[1.0, np.cumprod(np.column_stack((moves, fills)).ravel())]
    return float((1 - nav / np.maximum.accumulate(nav)).max())


def compare(
    panel: pd.DataFrame,
    gates: dict[str, np.ndarray],
    flows: np.ndarray,
    bp: int,
    delay: int,
) -> dict[str, Account]:
    btc = panel[["BTC"]].to_numpy()
    basket = panel.drop(columns="BTC").to_numpy()
    books = {
        key: account(basket, gate, flows, bp, delay) for key, gate in gates.items()
    }
    books["daily"] = account(basket, gates["seven"], flows, bp, delay, rebalance=True)
    books["hold"] = account(basket, None, flows, bp, delay)
    books["btc"] = account(btc, None, flows, bp, delay)
    books["mix"] = split(books["btc"], books["seven"])
    books["passive"] = split(books["btc"], books["hold"])
    return books


def stress_summary(cases: dict[str, dict[str, Account]], flows: np.ndarray) -> dict:
    """Loss of a constituent and delayed execution can hurt different policies."""
    stats = {}
    for name in next(iter(cases.values())):
        minimum, scenario = min(
            (books[name].after[-1], key) for key, books in cases.items()
        )
        peaks = {}
        for pct in RESERVES:
            worst, case = max(
                (drawdown(books[name], flows, pct), key) for key, books in cases.items()
            )
            peaks[pct] = [round(100 * worst, 6), case]
        stats[name] = {
            "minimum": round(float(minimum), 2),
            "case": scenario,
            "worst": peaks,
        }
    return stats


def examples() -> dict:
    btc, opens = histories()
    result = {}
    for window, (first, last) in enumerate(WINDOWS):
        panel = opens.loc[first:last]
        days = panel.index
        gates = signals(btc, days)
        for monthly in (0, 250):
            flows = np.where(days.is_month_start, monthly, 0.0)
            flows[0] = START
            cases = {}
            for omit in ("full", *daily_signals.PEERS):
                # Reallocate the excluded share equally to the remaining coins.
                # BTC is the signal and separate benchmark in every comparison.
                prices = panel if omit == "full" else panel.drop(columns=omit)
                for bp in COSTS:
                    for delay in (1, 2):
                        case = f"{bp}-{delay}-{omit}"
                        books = compare(prices, gates, flows, bp, delay)
                        cases[case] = books
                        if omit in ("full", "ZEC"):
                            result[f"{window}-{monthly}-{case}"] = {
                                name: {
                                    "value": np.round(
                                        book.after[days.is_month_end], 2
                                    ).tolist(),
                                    "cost": round(book.cost, 2),
                                    "dd": {
                                        pct: round(100 * drawdown(book, flows, pct), 6)
                                        for pct in RESERVES
                                    },
                                }
                                for name, book in books.items()
                            }
            result[f"{window}-{monthly}-stress"] = stress_summary(cases, flows)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    original = PREVIEW.read_text(encoding="utf-8")
    prefix, data = original.split(TAG)
    _, suffix = data.split("</script>", 1)
    records = examples()
    lines = [
        f'"{key}":{json.dumps(value, allow_nan=False, separators=(",", ":"))}'
        for key, value in records.items()
    ]
    updated = prefix + TAG + "\n{\n" + ",\n".join(lines) + "\n}\n</script>" + suffix
    if args.write:
        PREVIEW.write_text(updated, encoding="utf-8")
    elif updated != original:
        raise SystemExit("The displayed scenarios differ from the pinned replay")
    print(
        "Verified 6 deposit histories × 40 stress cases × 8 policies and 3 reserve levels"
    )


if __name__ == "__main__":
    main()
