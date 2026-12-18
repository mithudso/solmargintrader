"""Historical regime comparisons. Offline by design. No holdout or account access."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from . import btc_filter, kraken_data, kraken_plus, rejected_shorts, signal_portfolio
from .kraken_replay import rounded, window
from .regime_inversion import (
    POLICIES,
    Costs,
    events,
    hurst_branch,
    regimes,
    replay,
    signals,
    summary,
)
from .signal_suite import DATES

OUTPUT = Path(__file__).resolve().parents[1] / "results" / "regime_inversion.json"
SELECTED = (("ETH", "joint"), ("LINK", "joint"), ("ETH", "hurst"))
SCENARIOS = {
    "base": Costs(),
    "gross": Costs(0, 0),
    "lower": Costs(42, 2),
    "stress": Costs(110, 4),
    "delayed": Costs(delay=2),
}


def contrast(paths):
    """Pair calendar days, preserving joint shocks and all zero-return days."""
    out = {}
    for name in ("cash", "follow", "invert"):
        a, b = paths["regime"], paths[name]
        if a[-1] <= 0 or b[-1] <= 0:
            out[name] = None
            continue
        diff = np.diff(np.log(np.r_[1.0, a]) - np.log(np.r_[1.0, b]))
        out[name] = {
            "cumulative_pp": 100 * (a[-1] - b[-1]),
            "annual_log_bp": diff.mean() * 365.25 * 10000,
            "block_interval_annual_log_bp": signal_portfolio.intervals(diff),
        }
    return out


def _crosscheck(frame, active, paths):
    """Existing independent fixed-direction replays check timing and costs."""
    prices = frame[["open"]]
    long = signal_portfolio.path(prices, active, 82, 1)[0]["net"]
    short = rejected_shorts.short(prices, active)["net"]
    if not np.isclose(1 + long, paths["follow"][-1], rtol=0, atol=1e-11):
        raise ValueError("long accounting mismatch")
    # The new adverse-high guard may stop a path earlier than the open-only model.
    if paths["invert"][-1] and (
        short is None
        or not np.isclose(1 + short, paths["invert"][-1], rtol=0, atol=1e-11)
    ):
        raise ValueError("short accounting mismatch")


def _attribution(frame, spells, history, signal):
    """Both potential directions on the same nonoverlapping entry dates."""
    rows = []
    for event in spells:
        trade = {
            "decision": str(frame.index[event.decision].date()),
            "regime": event.regime,
            "gap": event.gap,
        }
        for policy in ("follow", "invert"):
            _, ledger = replay(frame, [event], policy)
            if not ledger:
                break
            row = ledger[0]
            trade[policy] = row["net"]
            if policy == "follow":
                trade.update({k: row[k] for k in ("entry", "end", "forced_end")})
            elif row["exhausted"]:
                trade["short_exhausted"] = row["end"]
        else:
            if signal == "hurst":
                trade["branch"] = hurst_branch(
                    history.close.loc[: trade["decision"]].to_numpy()
                )
            rows.append(trade)
    return rows


def evaluate(history, active, market, start, end, *, detail=False, signal="joint"):
    """Run from cash on a bounded panel, retaining pre-panel indicator history."""
    frame = window(history, start, end)
    if not active.index.equals(history.index) or not active.isin([0, 1]).all():
        raise ValueError("signal/calendar mismatch")
    active = active.astype(bool)
    sample = active.loc[start:end]
    # Never enter a residual part of a pre-panel trade.
    onsets = active & ~active.shift(1, fill_value=False)
    sample = sample & onsets.loc[start:end].cummax()
    spells = events(sample, market.reindex(frame.index))
    cases = {}
    base = {}
    for case, costs in SCENARIOS.items():
        policies = POLICIES if case == "base" else ("follow", "invert", "regime")
        for policy in policies:
            wealth, ledger = replay(frame, spells, policy, costs)
            if case == "base":
                base[policy] = wealth
                cases[policy] = summary(wealth, ledger)
            else:
                cases[policy][case] = wealth[-1] - 1
                if case == "delayed":
                    cases[policy]["delayed_trades"] = len(ledger)
    _crosscheck(frame, sample, base)
    result = {"policies": cases}
    if detail:
        result["events"] = _attribution(frame, spells, history, signal)
    return result, base


def portfolio(records):
    """Give each asset equal initial cash. No transfers between assets."""
    names = list(records)
    paths = {p: np.mean([records[a][1][p] for a in names], axis=0) for p in POLICIES}
    policies = {}
    for p, curve in paths.items():
        rows = [records[a][0]["policies"][p] for a in names]
        policies[p] = {
            "net": curve[-1] - 1,
            "drawdown": (
                1 - curve / np.maximum.accumulate(np.r_[1.0, curve])[1:]
            ).max(),
            "trades": sum(r["trades"] for r in rows),
            "profitable_assets": sum(int(r["net"] > 0) for r in rows),
            "exhausted_assets": sum(int(r["exhausted"]) for r in rows),
            **{s: np.mean([r[s] for r in rows]) for s in SCENARIOS if s in rows[0]},
        }
    return {"assets": names, "policies": policies, "versus": contrast(paths)}


def _detail(history, targets, market, start, end, signal, *, inference=False):
    result, paths = evaluate(
        history, targets[signal], market, start, end, detail=True, signal=signal
    )
    if inference:
        result["versus"] = contrast(paths)
    if signal == "joint":
        result["controls"] = {
            name: {
                p: rec["net"]
                for p, rec in evaluate(history, targets[name], market, start, end)[0][
                    "policies"
                ].items()
                if p in ("follow", "regime", "invert")
            }
            for name in ("rsi", "band", "close_below")
        }
    return result


def shared_entries(selected):
    """Remove each common entry date across the selected rules simultaneously.

    Diagnostic only. Fixed units per trade imply that omitting an entry
    removes its compound factor without changing the other entry signals.
    """
    returns = {}
    for name, record in selected.items():
        if record["policies"]["regime"]["exhausted"]:
            return None  # Omitting a trade could allow later entries.
        for row in record["events"]:
            if row["regime"]:
                side = "follow" if row["regime"] > 0 else "invert"
                returns.setdefault(row["entry"], {})[name] = row[side]
    return {
        date: {
            key: (1 + selected[key]["policies"]["regime"]["net"]) / (1 + net) - 1
            for key, net in trades.items()
        }
        for date, trades in returns.items()
        if len(trades) > 1
    }


def _panel(frames, targets, market, first, last):
    out = {"last_open": last, "selected": {}, "transfer": {}}
    for asset, signal in SELECTED:
        out["selected"][asset + "_" + signal] = _detail(
            frames[asset], targets[asset], market, first, last, signal, inference=True
        )
    out["net_without_shared_entry"] = shared_entries(out["selected"])
    for signal in ("joint", "hurst"):
        records = {
            asset: evaluate(
                f, targets[asset][signal], market, first, last, signal=signal
            )
            for asset, f in frames.items()
            if asset not in ("ETH", "LINK")
        }
        book = portfolio(records)
        book["by_asset"] = {
            a: {p: v["net"] for p, v in result["policies"].items()}
            for a, (result, _) in records.items()
        }
        out["transfer"][signal] = book
    return out


def run(extension=None, *, check_signals=False):
    frames = {}
    for tag, panel, _, _ in btc_filter.panels():
        if tag in ("main", "main_extra"):
            frames.update(panel)
    market = regimes(kraken_data.load("BTC", 1440).close.loc["2014-12-26":])
    targets = {a: signals(f, check=check_signals) for a, f in frames.items()}
    report = {
        "schema": 1,
        "mode": "retrospective paper study on previously examined data",
        "costs": {k: vars(v) for k, v in SCENARIOS.items()},
        "input_manifest_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (kraken_data.SOURCES, btc_filter.SOURCES)
        },
        "periods": {a: _panel(frames, targets, market, a, b) for a, b in DATES},
        "earlier": {},
    }
    for asset, start, warmup, source in (
        ("ETH", "2019-01-01", "2018-01-13", kraken_data.SOURCES),
        ("LINK", "2020-01-01", "2019-09-25", btc_filter.SOURCES),
    ):
        frame = kraken_data.load(asset, 1440, manifest=source).loc[warmup:"2021-12-31"]
        rules = signals(frame, check=check_signals)
        for key, name in SELECTED:
            if key == asset:
                report["earlier"][asset + "_" + name] = {
                    "start": start,
                    "last_open": "2021-12-31",
                    **_detail(frame, rules, market, start, "2021-12-31", name),
                }
    if extension:
        late = next(
            f for tag, f, _, _ in btc_filter.panels(extension) if tag == "extended"
        )
        frame = late["ETH"]
        rules = signals(frame, check=check_signals)
        market = regimes(late["BTC"].close)
        report["extension"] = {
            "start": "2026-10-01",
            "last_open": kraken_plus.END,
            "input_manifest_sha256": hashlib.sha256(
                kraken_plus.OUTPUT.read_bytes()
            ).hexdigest(),
            **{
                s: _detail(frame, rules, market, "2026-10-01", kraken_plus.END, s)
                for s in ("joint", "hurst")
            },
        }
    return rounded(report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--extension", type=Path, help="pinned public Kraken December input ZIP"
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify saved results, including the extension if supplied",
    )
    parser.add_argument(
        "--check-signals",
        action="store_true",
        help="also replay the three native TriggerTrade configurations bar by bar",
    )
    args = parser.parse_args()
    result = run(args.extension, check_signals=args.check_signals)
    if not args.check:
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return
    saved = json.loads(OUTPUT.read_bytes())
    if not args.extension:
        saved.pop("extension")
    if saved != result:
        raise SystemExit("inversion results differ from committed observations")
    print(
        "Verified daily inversion study. "
        + (
            "December ETH extension included."
            if args.extension
            else "December ETH extension skipped."
        )
    )


if __name__ == "__main__":
    main()
