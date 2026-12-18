"""Post hoc fixed-unit short scenarios using only signals known at the decision."""

from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from . import daily_signals, kraken_data, shock_paths, signal_suite
from .btc_rules import _latched
from .kraken_replay import rounded
from .signal_portfolio import path

OUTPUT = signal_suite.OUTPUT.with_name("rejected_shorts.json")


def short(opens, target, *, cost=82, roll=2, delay=1, detail=False, long_curve=None):
    """One unit of equity in short notional at each entry. No daily resizing.

    All proceeds are restricted. A lost-equity mark is a stop to the analysis,
    not a claim about actual liquidation. Carry uses initial borrowed value.
    """
    if (
        not target.index.equals(opens.index)
        or not target.isin([0, 1]).all()
        or not opens.columns.is_unique
        or not opens.shape[1]
        or not len(opens)
        or str(opens.index.tz) != "UTC"
        or len(opens) < 2
        or delay < 1
        or not 0 <= cost < 10000
        or not 0 <= roll < 10000
    ):
        raise ValueError("invalid short replay")
    step = opens.index[1] - opens.index[0]
    if step not in (
        pd.Timedelta(hours=1),
        pd.Timedelta(days=1),
        pd.Timedelta(minutes=5),
    ) or not opens.index.equals(
        pd.date_range(opens.index[0], periods=len(opens), freq=step)
    ):
        raise ValueError("require consecutive timestamps including explicit gaps")
    prices = opens.to_numpy(float)
    observed = np.isfinite(prices).all(axis=1)
    if np.any(prices <= 0) or np.isinf(prices).any() or not observed[-1]:
        raise ValueError("invalid marks or terminal price")
    marks = opens.ffill().to_numpy(float)
    active = target.astype(bool).shift(delay, fill_value=False).to_numpy(copy=True)
    active[-1] = False
    for t in np.flatnonzero(~observed):
        active[t] = active[t - 1] if t else False
    edges = np.flatnonzero(np.diff(np.r_[False, active, False])).reshape(-1, 2)
    balance = peak = 1.0
    dd = 0.0
    short_curve = np.ones(len(active))
    periods = []
    for a, b in edges:
        ratio = (marks[a : b + 1] / prices[a]).mean(axis=1)
        ticks = np.arange(b - a + 1) * step.value // pd.Timedelta(hours=4).value
        # Economic value before cover. Charge sale and all elapsed rolls, then
        # charge the cover fee on the actual repurchase value exactly once.
        equity = 2 - ratio - cost / 10000 - roll * (ticks + 1) / 10000
        equity[-1] -= cost * ratio[-1] / 10000
        if np.any(equity <= 0):
            return {
                "status": "equity_exhausted",
                "net": None,
                "first_nonpositive_mark": opens.index[
                    a + int(np.argmax(equity <= 0))
                ].isoformat(),
            }
        curve = balance * equity
        short_curve[a] = equity[0]
        short_curve[a + 1 : b + 1] = equity[1:] / equity[:-1]
        peaks = np.maximum.accumulate(np.r_[peak, curve])[1:]
        dd = max(dd, float((1 - curve / peaks).max()))
        peak = peaks[-1]
        balance = curve[-1]
        periods.append(
            {
                "entry": opens.index[a].isoformat(),
                "cover": opens.index[b].isoformat(),
                "rolls": int(ticks[-1]),
                "price_return": ratio[-1] - 1,
                "worst_open_against": ratio.max() - 1,
                "net": equity[-1] - 1,
            }
        )
    returns = [r["net"] for r in periods]
    out = {
        "status": "scenario",
        "trades": len(periods),
        "wins": sum(bool(r > 0) for r in returns),
        "net": balance - 1,
        "drawdown": dd,
        "without_best": balance / (1 + max(returns)) - 1 if returns else None,
    }
    if long_curve is not None:
        if not long_curve.index.equals(opens.index):
            raise ValueError("different portfolio calendars")
        combined = short_curve.cumprod() * long_curve.to_numpy()
        out["switch_drawdown"] = 1 - (combined / np.maximum.accumulate(combined)).min()
    if detail:
        out["episodes"] = periods
    return out


def sensitivities(opens, target, detail=False, long_curve=None):
    return {
        key: short(
            opens,
            target,
            cost=cost,
            roll=rate,
            delay=lag,
            detail=detail and lag == 1,
            long_curve=long_curve if key == "base" else None,
        )
        for key, cost, rate, lag in (
            ("gross", 0, 0, 1),
            ("no_financing", 82, 0, 1),
            ("base", 82, 2, 1),
            ("higher_carry", 82, 4, 1),
            ("late", 82, 2, 2),
            ("higher_fees", 110, 2, 1),
        )
    }


def crossovers(btc, first, last):
    """Full warmup from the BTC archive even for the shorter early basket."""
    avg = btc.rolling(200).mean()
    live = btc.gt(avg)
    above = live.loc[first:last]
    buy = (live & btc.le(avg).shift(fill_value=False)).loc[first:last]
    fragile = daily_signals._stress_gap(btc, avg).loc[first:last].le(1e-12)
    off = (btc.le(avg) & live.shift(fill_value=False)).loc[first:last]
    return pd.DataFrame(
        {
            "veto": _latched(above, buy & fragile),
            "all": _latched(above, buy),
            "long": _latched(above, buy & ~fragile),
            "below": _latched(~above, off),
        }
    )


def daily(btc, opens, first, last):
    flags = crossovers(btc, first, last)
    book = opens.loc[first:last]
    if book.isna().any().any() or not book.index.equals(flags.index):
        raise ValueError("incomplete daily basket")
    accepted, log_steps, _ = path(book, flags.long, 82, 1)
    long_only = accepted["net"]
    outcomes = sensitivities(
        book, flags.veto, detail=True, long_curve=np.exp(log_steps.cumsum())
    )
    # The two portfolios never hold simultaneously, so their growth factors
    # multiply. Both start in cash and end flat on the same calendar.
    if (flags.veto & flags.long).any():
        raise ValueError("overlapping long and short")
    switches = {
        k: (1 + long_only) * (1 + row["net"]) - 1 if row["net"] is not None else None
        for k, row in outcomes.items()
        if k in ("base", "higher_carry", "no_financing")
    }
    return {
        "first": first,
        "last": last,
        "assets": list(book),
        "short_veto": outcomes,
        "short_all_crossovers": short(book, flags["all"]),
        "short_below_average": short(book, flags.below),
        "long_accepted": long_only,
        "long_drawdown": accepted["drawdown"],
        "long_plus_short": switches,
    }


def run():
    closes, opens, hours = signal_suite.histories()
    btc = kraken_data.load("BTC", 1440).close
    scenarios = {}
    for first, last in signal_suite.DATES:
        row = daily(btc, opens, first, last)
        targets, _ = shock_paths.build(hours.loc[:last], first=first)
        day, _ = daily_signals.build(closes.loc[:last], first=first)
        if (
            not day.btc.loc[first:]
            .sub(day.durable.loc[first:])
            .eq(crossovers(btc, first, last).veto)
            .all()
        ):
            raise ValueError("mismatched vetoes")
        row["other_signal_shorts"] = {
            name: sensitivities(
                hours.loc[first:last, ["sol_open"]], targets.loc[first:, name]
            )
            for name in ("round_trip", "second", "trend", "defense")
        }
        row["other_signal_shorts"]["persist"] = sensitivities(
            opens.loc[first:last], day.persist.loc[first:]
        )
        scenarios[first] = row
    early = pd.DataFrame({s: kraken_data.load(s, 1440).open for s in ("ETH", "ZEC")})
    scenarios["early_pair"] = daily(btc, early, "2018-01-13", "2021-06-16")
    scenarios["calibration"] = daily(btc, opens, "2021-06-17", "2021-12-31")
    return rounded(scenarios)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    result = run()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            raise SystemExit("short scenario mismatch")
        print("Verified four Kraken short panels")
    else:
        print(json.dumps(result, allow_nan=False, indent=2, sort_keys=True))
