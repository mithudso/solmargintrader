"""Paper-only comparison of BTC entry and exit decisions on Kraken USD."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import btc_rules, kraken_data, kraken_plus, kraken_replay
from .frontier import ASSETS, intervals
from .timing_replication import paths, rank

SOURCES = kraken_data.SOURCES.with_name("btc_filter_sources.json")
OUTPUT = SOURCES.with_name("btc_filter.json")
EXTRA = ("ADA", "BCH", "DOT", "LINK", "LTC", "XRP")
WEEK = [f"weekday_{n}" for n in range(7)]
ARMS = (
    "passive",
    "sigma",
    "btc_plain",
    "btc_sigma",
    "trend",
    "both",
    "trailing",
    "own",
    "entry",
    "veto",
    "clearance",
    "breadth",
    "exception",
)
TRIALS = ("entry", "veto", "clearance", "breadth", "exception", "stagger")
FOLLOW_UP = ("ramp", "confirm", "weekly_raw", "weekly_residual")
PRIMARY = 82


def panels(extension=None):
    """Keep original signal warm-up dates. Use separate, flat-start histories."""
    source = json.loads(SOURCES.read_bytes())
    expected = {a + "USD_1440.csv" for a in EXTRA}
    expected.update(a + "USD_60.csv" for a in (*EXTRA, "ETH", "SOL"))
    if set(source) != expected:
        raise ValueError("changed additional markets")
    raw = {a: kraken_data.load(a, 1440) for a in ASSETS}
    early = {
        a: kraken_replay.window(raw[a], "2018-02-01", "2020-12-31")
        for a in ("BTC", "ETH", "ZEC")
    }
    yield "early", early, "2019-01-01", "2020-12-31"
    original = {
        a: kraken_replay.window(f, "2021-06-20" if a == "SOL" else "2021", "2026-09-30")
        for a, f in raw.items()
    }
    additional = {
        a: kraken_replay.window(
            kraken_data.load(a, 1440, manifest=SOURCES), "2021", "2026-09-30"
        )
        for a in EXTRA
    }
    for tag, first, last in [
        ("main", "2022-01-01", "2025-12-31"),
        ("recent", "2026-01-01", "2026-09-30"),
    ]:
        yield tag, original, first, last
        # BTC supplies a reference only. It never receives an extra sleeve.
        yield tag + "_extra", additional, first, last
    if extension:
        pins = json.loads(kraken_plus.OUTPUT.read_bytes())["sources"]
        late = {}
        with ZipFile(extension) as archive:
            for a, f in original.items():
                name = ("XBT" if a == "BTC" else a) + ".json"
                blob = archive.read(name)
                if hashlib.sha256(blob).hexdigest() != pins[name]["sha256"]:
                    raise ValueError("changed daily extension")
                late[a] = pd.concat([f, kraken_plus.bars(blob, a, 1440)])
        yield "extended", late, "2026-01-01", "2026-12-17"


def orders(frame, btc, peers, first, last):
    decisions = btc_rules.decisions(frame.loc[:last], btc.loc[:last], peers.loc[:last])
    if set(decisions) != set(ARMS).union(WEEK, FOLLOW_UP) or not decisions.index.equals(
        frame.loc[:last].index
    ):
        raise ValueError("unexpected decisions")
    sample = kraken_replay.window(frame, first, last)
    # The first execution uses the last pre-period close. Extra delay
    # postpones that first order too. No exposure is carried into a panel.
    w = decisions.shift().loc[sample.index].copy()
    if not np.isfinite(w).all().all() or not ((w >= 0) & (w <= 1)).all().all():
        raise ValueError("unavailable or invalid targets")
    # Hindsight diagnostic only. Preserve the trend's exact trade dates and
    # downscale to match the filtered sum of opening weights.
    w["matched"] = w.trend * (w.both.sum() / w.trend.sum() if w.trend.sum() else 0.0)
    return sample, w


def simulate(frame, w, rate, delay=1):
    if not w.index.equals(frame.index) or delay not in (1, 2):
        raise ValueError("invalid order calendar or delay")
    opening = w.shift(delay - 1, fill_value=0.0)
    returns, turn = paths(frame, opening.to_numpy().T, rate)
    wealth = pd.DataFrame(returns.cumprod(axis=1).T, columns=w.columns, index=w.index)
    turnover = pd.Series(turn, index=w.columns)
    entries = ((opening > 0) & (opening.shift(fill_value=0) == 0)).sum()
    exposure = opening.mean()
    if not set(WEEK).intersection(w):
        return wealth, turnover, entries, exposure
    # Seven separately funded sleeves, never a daily rebalanced average.
    wealth["stagger"] = wealth[WEEK].mean(axis=1)
    wealth = wealth.drop(columns=WEEK)

    def combined(output):
        result = output.drop(index=WEEK).astype(float)
        result["stagger"] = output[WEEK].mean()
        return result

    return wealth, combined(turnover), combined(entries), combined(exposure)


def phase_check(inputs):
    """Common calendar shifts preserve BTC spell lengths. Hindsight only."""
    n = len(inputs[0][0])
    deltas = []
    for start in range(0, n, 64):
        shift = np.arange(start, min(start + 64, n))[:, None]
        gated = scaled = 0.0
        for frame, w in inputs:
            trend = w.trend.to_numpy()
            if trend.sum() <= 0:
                raise ValueError("no active local signal")
            alternative = trend * w.btc_plain.to_numpy()[(np.arange(n) - shift) % n]
            fixed = trend * (alternative.sum(axis=1, keepdims=True) / trend.sum())
            gated += paths(frame, alternative, PRIMARY)[0].prod(axis=1)
            scaled += paths(frame, fixed, PRIMARY)[0].prod(axis=1)
        deltas.extend(np.log(gated / scaled) * 10000 / n)
    return rank(np.asarray(deltas))


def spells(gate):
    """Contiguous invested days, including censored endpoints."""
    flips = np.diff(np.r_[0, gate, 0])
    return list(
        zip(np.flatnonzero(flips == 1), np.flatnonzero(flips == -1), strict=True)
    )


def gate_audit(inputs):
    """Post-hoc stress of the full BTC-only rule. All assets trade together."""
    dates = inputs[0][0].index
    gate = inputs[0][1].btc_plain.to_numpy()
    n = len(gate)
    if not np.isin(gate, [0, 1]).all() or any(
        not dates.equals(frame.index)
        or not dates.equals(w.index)
        or not np.array_equal(gate, w.btc_plain)
        for frame, w in inputs
    ):
        raise ValueError("expected synchronized BTC gate")

    def terminal(orders):
        return np.mean(
            [paths(f, orders, PRIMARY)[0].prod(axis=1) for f, _ in inputs], axis=0
        )

    periods = spells(gate)
    omissions = {}
    for start, stop in periods:
        other = gate.copy()
        other[start:stop] = 0
        # Remove the entire spell, including both transactions. A position
        # through the end of the sample sells at the last close.
        omissions[str(dates[start].date())] = (terminal(other)[0] - 1) * 100

    # Same time invested across rotations. Compare to a constant opening
    # weight at that hindsight mean on every day, charging all rebalances.
    fixed = terminal(np.full(n, gate.mean()))[0]
    deltas = []
    same_count = []
    for start in range(0, n, 64):
        shift = np.arange(start, min(start + 64, n))[:, None]
        moved = gate[(np.arange(n) - shift) % n]
        # A circular shift can split a spell at the calendar boundary.
        # Match the exact count of full round trips as a second diagnostic.
        entries = (np.diff(moved, axis=1, prepend=0) == 1).sum(axis=1)
        change = np.log(terminal(moved) / fixed) * 10000 / n
        deltas.extend(change)
        same_count.extend(change[entries == len(periods)])
    return {
        "omit_spell_by_entry_pct": omissions,
        "fixed_target_pct": (fixed - 1) * 100,
        "equal_trip_rank": rank(np.asarray(same_count))
        if len(same_count) > 1
        else None,
        "timing_rank": rank(np.asarray(deltas)),
    }


def timed_trips(opens, gate, entry_hours, exit_hours):
    """First hourly prints at or after scheduled, fully closed binary trips."""
    if (
        not opens.index.is_unique
        or not opens.index.is_monotonic_increasing
        or not gate.isin([0, 1]).all()
        or gate.iloc[-1]
        or not gate.any()
        or min(entry_hours, exit_hours) < 0
    ):
        raise ValueError("invalid trip calendar")
    trades = np.array(spells(gate)).flatten()
    delay = np.tile([entry_hours, exit_hours], len(trades) // 2)
    dates = gate.index[trades] + pd.to_timedelta(delay, unit="h")
    pos = opens.index.get_indexer(
        dates, method="backfill", tolerance=pd.Timedelta("6h")
    )
    if (pos < 0).any() or (np.diff(pos) <= 0).any():
        raise ValueError("no timely ordered print")
    prices = opens.iloc[pos].to_numpy()
    if not (np.isfinite(prices) & (prices > 0)).all():
        raise ValueError("invalid execution print")
    charge = PRIMARY / 10000
    net = prices[1::2] / prices[::2] * (1 - charge) / (1 + charge)
    waits = (opens.index[pos] - dates) / pd.Timedelta("1h")
    return {
        "net_pct": (net.prod() - 1) * 100,
        "extra_wait_hours": {
            str(date): int(wait)
            for date, wait in zip(dates, waits, strict=True)
            if wait
        },
    }


def hourly_check(inputs, row):
    """Post-hoc execution delays, only for the complete 2022–25 trips."""
    schedules = [(0, 0), (1, 0), (0, 1), (1, 1), (4, 4), (12, 12), (24, 24)]
    details = {}
    for asset, (_, w) in inputs.items():
        manifest = kraken_data.SOURCES if asset in ("BTC", "ZEC") else SOURCES
        opens = kraken_data.load(asset, 60, manifest=manifest).open.loc["2022":"2025"]
        details[asset] = {
            f"{buy}h_buy_{sell}h_sell": timed_trips(opens, w.btc_plain, buy, sell)
            for buy, sell in schedules
        }
        if not np.isclose(
            details[asset]["0h_buy_0h_sell"]["net_pct"],
            row["by_asset_pct"][asset]["btc_plain"],
            atol=1e-7,
            rtol=0,
        ):
            raise ValueError("daily and hourly opens disagree")
    portfolio_pct = {
        key: np.mean([asset[key]["net_pct"] for asset in details.values()])
        for key in next(iter(details.values()))
    }
    if not np.isclose(
        portfolio_pct["24h_buy_24h_sell"],
        row["scenarios"]["82bp_delay2"]["btc_plain"],
        atol=1e-7,
        rtol=0,
    ):
        raise ValueError("daily and hourly delays disagree")
    return {"net_pct": portfolio_pct, "trades_by_asset": details}


def growth(wealth):
    return (
        np.diff(np.log(wealth), axis=0, prepend=np.zeros((1, len(wealth.columns))))
        * 3650000
    )


def portfolio(inputs, first, last):
    result = {"first": first, "last": last, "assets": list(inputs), "scenarios": {}}
    for rate, delay in ((0, 1), (40, 1), (PRIMARY, 1), (110, 1), (PRIMARY, 2)):
        sims = {a: simulate(*args, rate, delay) for a, args in inputs.items()}
        # Equal initial dollars per asset, no transfers. Include cash NAV=1
        # before the first trade when computing drawdown and daily growth.
        wealth, turns, entries, exposure = [
            sum(column) / len(sims) for column in zip(*sims.values(), strict=True)
        ]
        net = (wealth.iloc[-1] - 1) * 100
        result["scenarios"][f"{rate}bp_delay{delay}"] = net.to_dict()
        if rate == 0:
            gross = growth(wealth)
        if (rate, delay) != (PRIMARY, 1):
            continue
        result["by_asset_pct"] = {
            a: ((v[0].iloc[-1] - 1) * 100).to_dict() for a, v in sims.items()
        }
        result["drawdown_pct"] = (
            (1 - wealth / wealth.cummax().clip(lower=1)).max() * 100
        ).to_dict()
        result["mean_asset_turnover_per_year"] = turns.to_dict()
        result["mean_entries_per_sleeve"] = entries.to_dict()
        result["mean_target_pct"] = (100 * exposure).to_dict()
        g = pd.DataFrame(growth(wealth), index=wealth.index, columns=wealth.columns)
        result["annual_log_bp"] = g.mean().to_dict()
        result["annual_cost_drag_bp"] = (gross.mean(axis=0) - g.mean()).to_dict()
        result["leave_one_asset_out_pct"] = {
            a: (
                ((wealth.iloc[-1] * len(sims) - v[0].iloc[-1]) / (len(sims) - 1) - 1)
                * 100
            ).to_dict()
            for a, v in sims.items()
        }
        # Remove a year's log increments from a continuous path, no
        # re-fitting, no resets or uncharged year-end transactions.
        years = g.index.year.unique()
        result["omit_year_pct"] = {
            str(y): (np.expm1(g[g.index.year != y].sum() / 3650000) * 100).to_dict()
            for y in years
            if len(years) > 1
        }
    return result, g


def follow_up(inputs, first, last):
    """Exploratory only. Exclude BTC on both sides of every comparison."""
    altcoins = {}
    for asset, (frame, w) in inputs.items():
        if asset == "BTC":
            continue
        targets = w[["btc_plain", *FOLLOW_UP]].copy()
        # Hindsight-only smaller BTC allocation with the same average
        # target as the confirmation rule. Flat outside the BTC window.
        on = targets.btc_plain.sum()
        targets["scaled_gate"] = targets.btc_plain * (
            targets.confirm.sum() / on if on else 0
        )
        altcoins[asset] = frame, targets

    result, g = portfolio(altcoins, first, last)
    # A missed BTC holding period is shared by all names. Drop every
    # order in it, including staged buys. Never retain stale inventory.
    base = next(iter(altcoins.values()))[1]
    gate = base.btc_plain
    omissions = {}
    for start, stop in spells(gate):
        returns = []
        for frame, targets in altcoins.values():
            positions = targets.to_numpy().T.copy()
            positions[:, start:stop] = 0
            returns.append(paths(frame, positions, PRIMARY)[0].prod(axis=1))
        gains = 100 * (np.mean(returns, axis=0) - 1)
        omissions[str(gate.index[start].date())] = dict(
            zip(base.columns, gains, strict=True)
        )
    result["omit_spell_by_entry_pct"] = omissions
    contrasts = {}
    for name, refs in [
        ("confirm", ("ramp", "scaled_gate", "btc_plain")),
        ("weekly_residual", ("weekly_raw", "btc_plain")),
    ]:
        contrasts[f"{name}_minus_cash"] = g[name].to_numpy()
        for ref in refs:
            contrasts[f"{name}_minus_{ref}"] = (g[name] - g[ref]).to_numpy()
    return result, contrasts


def comparison(panel, first, last, leader, *, phases=False):
    peer_closes = pd.DataFrame({a: f.close for a, f in panel.items() if a != "BTC"})
    inputs = {}
    for a, f in panel.items():
        peers = peer_closes.drop(columns=a, errors="ignore")
        inputs[a] = orders(f, leader, peers, first, last)
    primary = {
        asset: (frame, w.drop(columns=list(FOLLOW_UP)))
        for asset, (frame, w) in inputs.items()
    }
    result, g = portfolio(primary, first, last)
    result["exploratory_btc_plain"] = gate_audit(list(inputs.values()))
    if phases:
        result["timing_rank"] = phase_check(list(inputs.values()))
        result["exploratory_hourly"] = hourly_check(inputs, result)
    contrasts = {
        f"both_minus_{name}": (g.both - g[name]).to_numpy()
        for name in ("trend", "trailing", "matched", "btc_sigma", "own", "passive")
    }
    for name in (*ARMS, "stagger"):
        contrasts[f"{name}_minus_cash"] = g[name].to_numpy()
    for name in TRIALS:
        contrasts[f"{name}_minus_both"] = (g[name] - g.both).to_numpy()
    extra, extra_contrasts = follow_up(inputs, first, last)
    result["exploratory_altcoins"] = extra
    return result, contrasts, extra_contrasts


def qualify(row):
    """Historical screen only. A pass cannot establish future profitability."""
    refs = ("trend", "trailing")
    base = row["scenarios"]["82bp_delay1"]

    def wins(net):
        return net["both"] > max(0.0, *(net[r] for r in refs))

    return {
        "positive_and_beats_controls": wins(base),
        "simultaneous_lower_above_200bp": all(
            row["annual_gain_bands_bp"][f"both_minus_{r}"][1] > 200 for r in refs
        ),
        "drawdown_no_worse": all(
            row["drawdown_pct"]["both"] <= row["drawdown_pct"][r] for r in refs
        ),
        "delay": wins(row["scenarios"]["82bp_delay2"]),
        "cost": wins(row["scenarios"]["110bp_delay1"]),
        "every_year_omission": all(map(wins, row["omit_year_pct"].values()))
        if row["omit_year_pct"]
        else None,
    }


def run(extension=None):
    results = {}
    tests = {}
    exploratory = {}
    leader = kraken_data.load("BTC", 1440).loc["2021":].close
    for tag, frames, first, last in panels(extension):
        ref = frames["BTC"].close if "BTC" in frames else leader
        results[tag], tests[tag], exploratory[tag] = comparison(
            frames, first, last, ref, phases=tag in ("main", "main_extra")
        )
    # Adjust across both asset sets on each shared calendar.
    groups = [["early"], ["main", "main_extra"], ["recent", "recent_extra"]]
    if extension:
        groups.append(["extended"])
    for group in groups:
        extra_bands = intervals(
            {(tag, name): v for tag in group for name, v in exploratory[tag].items()},
            60,
        )
        bands = intervals(
            {(tag, name): v for tag in group for name, v in tests[tag].items()}, 60
        )
        for tag in group:
            row = results[tag]
            row["annual_gain_bands_bp"] = {k: bands[tag, k] for k in tests[tag]}
            row["screen"] = qualify(row)
            row["exploratory_altcoins"]["annual_gain_bands_bp"] = {
                k: extra_bands[tag, k] for k in exploratory[tag]
            }
    for tag, prior, field in [
        ("main", "2022_2025", "tier_one_net_pct"),
        ("extended", "2026_through_dec17", "tier_one_net_pct"),
    ]:
        if tag not in results:
            continue
        previous = json.loads(kraken_plus.OUTPUT.read_bytes())[prior][field]
        for a, values in results[tag]["by_asset_pct"].items():
            for arm, key in [
                ("both", "btc"),
                ("trend", "original"),
                ("trailing", "btc_control"),
                ("passive", "passive"),
            ]:
                if not np.isclose(values[arm], previous[a][key], atol=1e-7, rtol=0):
                    raise ValueError(f"prior path mismatch {tag}/{a}/{arm}")
    return kraken_replay.rounded(
        {
            "input_sha256": {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (SOURCES, kraken_data.SOURCES, kraken_plus.OUTPUT)
            },
            "scope": (
                "Kraken USD paper only. Equal starting sleeves. Static one-way all-in costs. "
                "Calendar shifts and matched target are hindsight diagnostics. "
                "BTC-only stress, hourly delays and altcoin follow-ups are post hoc. No sealed or prospective outcomes."
            ),
            "panels": results,
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument(
        "--extension",
        type=Path,
        help="Pinned Kraken+ ZIP for the overlapping Oct-Dec extension",
    )
    args = parser.parse_args()
    if args.fetch:
        kraken_data.fetch()
        kraken_data.fetch(SOURCES)
    else:
        report = run(args.extension)
        if args.check:
            expected = json.loads(OUTPUT.read_bytes())
            if not args.extension:
                expected["panels"].pop("extended")
            if expected != report:
                parser.error("BTC filter comparison changed")
            print("Reproduced BTC filter panels:", ", ".join(report["panels"]))
        else:
            print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))
