"""Offline Kraken spot replication and a fixed, paper-only turnover experiment."""

import argparse
import hashlib
import json

import numpy as np
import pandas as pd

from . import kraken_data as data
from . import spot_repricing as base
from . import venue_repricing as prior
from .frontier import ASSETS, forecasts, intervals
from .paired_study import omit_best
from .replay import Costs, replay, validate
from .risk_objective import _stats
from .timing_replication import decisions, matched, paths, rank, rotations

OUTPUT = base.RESULTS / "kraken_replay.json"
RATE = prior.KRAKEN[0][1] + 2
BAND = 0.05
END = "2026-09-30"


def window(frame, first, last, freq="D", missing=0):
    expected = pd.date_range(first, last, freq=freq, tz="UTC")
    sample = frame.loc[expected[0] : expected[-1]]
    if (
        len(sample) != len(expected) - missing
        or not sample.index.equals(expected[expected.isin(sample.index)])
        or sample.index[0] != expected[0]
        or sample.index[-1] != expected[-1]
    ):
        raise ValueError("changed Kraken calendar")
    if not missing:
        validate(sample)
    return sample


def pilot_orders(frame, asset):
    """No synthetic bars. Reset active signals after each missing hour.

    On resumption expire any queued order and sell inventory at the first
    observed open. Passive holding stays invested. Never sell retroactively
    at the last print before a gap.
    """
    step = pd.Timedelta("1h" if asset == "ZEC" else "1D")
    segments = frame.index.to_series().diff().ne(step).cumsum()
    orders = []
    for _, chunk in frame.groupby(segments):
        # No firing possible before width and lagged rank have warmed up.
        if asset == "ZEC" and len(chunk) <= 79:
            w = pd.DataFrame(
                0.0,
                index=chunk.index,
                columns=["original", "third_flat", "compression"],
            )
        else:
            validate(chunk)
            w = pd.DataFrame(base._pilot(chunk, asset))
        orders.append(w.shift().fillna(0))
    result = pd.concat(orders)
    result["passive"] = 1.0
    result.iloc[0] = 0.0
    return result


def reconcile(hourly, daily):
    """A missing intraday print must not change the daily range or volume."""
    if (
        hourly.low.le(0)
        | hourly.volume.le(0)
        | hourly.low.gt(np.minimum(hourly.open, hourly.close))
        | hourly.high.lt(np.maximum(hourly.open, hourly.close))
    ).any():
        raise ValueError("invalid intraday prices")
    aggregated = hourly.resample("D").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    expected = daily.reindex(aggregated.index)
    if not (
        aggregated.iloc[:, :4] == expected.iloc[:, :4]
    ).all().all() or not np.allclose(
        aggregated.volume, expected.volume, rtol=1e-9, atol=1e-7
    ):
        raise ValueError("Kraken daily and hourly sources disagree")


def histories(daily):
    for asset, frame in daily.items():
        targets = base._daily(frame.loc[:"2025"], daily["BTC"].close.loc[:"2025"])
        sample = frame.loc["2021-12-31":"2025"]
        yield asset, sample, pd.DataFrame(targets).shift().fillna(0), "matched"
    hourly = data.load("ZEC", 60)
    btc = data.load("BTC", 60)
    reconcile(hourly.loc["2021":END], daily["ZEC"])
    reconcile(btc.loc["2021":END], daily["BTC"])
    pilots = json.loads(prior.PRIOR.read_bytes())["earlier_pilots"]
    for key, pilot in pilots.items():
        asset, first = key.split("/")
        last = pilot["last_open"]
        status = "matched"
        if asset == "SOL":
            frame = window(daily[asset], first, last)
        else:
            missing = 301 if first.startswith("2022") else 0
            if missing:
                status = "gap_reset"
            if last > END + "T23:00:00+00:00":
                status = "shortened"
                last = END + "T23:00:00+00:00"
            frame = window(hourly, first, last, "h", missing)
            leader = window(btc, first, last, "h")
            frame = frame.assign(btc_close=leader.close)
        if status == "matched" and len(frame) != pilot["bars"]:
            raise ValueError("pilot length changed")
        yield key, frame, pilot_orders(frame, asset), status


def diagnostic(factors, weights):
    wealth = np.cumprod(factors)
    # A transition to zero closes an episode at the open. The last bar
    # always includes a terminal sale if the position remains open.
    exits = (weights.shift(fill_value=0) > 0) & (weights == 0)
    exits.iloc[-1] |= weights.iat[-1] > 0
    path = pd.DataFrame({"equity": wealth, "giveback": exits.where(exits)})
    return {
        "drawdown_pct": float(100 * (1 - wealth / np.maximum.accumulate(wealth)).max()),
        "omit_two_pct": omit_best(path),
        "round_trips": int(exits.sum()),
    }


def score(frame, orders, asset, matched):
    if not orders.index.equals(frame.index) or orders.iloc[0].ne(0).any():
        raise ValueError("misaligned or unfunded opening")
    schedules = {k: row[asset] + 2 for k, row in prior.CHARGES.items()}
    stresses = [RATE - 2 + s for s in prior.SLIPPAGE]
    returns = {}
    for rate in sorted(set(schedules.values()).union(stresses)):
        factors, _ = paths(frame, orders.to_numpy().T, rate)
        returns[rate] = 100 * (factors.prod(axis=1) - 1)
        if rate == RATE:
            primary = factors
    rows, logs = {}, {}
    for i, name in enumerate(orders):
        w = orders[name]
        if matched:
            reference = replay(frame, w.shift(-1), costs=Costs(RATE - 2, 2))
            np.testing.assert_allclose(
                reference.equity, primary[i].cumprod(), rtol=1e-10, atol=0
            )
        rows[name] = {
            "net_pct": {k: returns[r][i] for k, r in schedules.items()},
            "kraken_1_execution_stress_pct": [returns[r][i] for r in stresses],
            **diagnostic(primary[i], w),
        }
        logs[name] = 10000 * np.log(primary[i, 1:])
    return rows, logs


def buffered(frame, target, *, band=BAND, delay=1):
    """Fill a delayed close target only outside the tolerance.

    The threshold uses the decision close's actual portfolio fraction.
    For a hold, drift that fraction through the overnight gap to encode zero
    turnover in paths(). A zero or expired instruction always goes to cash.
    """
    validate(frame)
    if (
        not target.index.equals(frame.index)
        or type(delay) is not int
        or delay < 1
        or not 0 <= band < 1
        or not target.dropna().between(0, 1).all()
    ):
        raise ValueError("invalid band experiment")
    w = target.shift(delay).fillna(0).to_numpy(float, copy=True)
    op, cl = frame[["open", "close"]].to_numpy().T
    for i in range(delay, len(w)):
        j = i - delay
        if w[j] > 0 and w[i] > 0:
            move = cl[j] / op[j]
            held = w[j] * move / (1 + w[j] * (move - 1))
            if abs(held - w[i]) < band:
                last = w[i - 1]
                move = op[i] / op[i - 1]
                w[i] = last * move / (1 + last * (move - 1))
    return w


def turnover_study(histories, first, last):
    measures, gains, errors = {}, {}, {}
    for asset, frame in histories.items():
        variance = forecasts(frame.close).ewma
        target = (0.30 / np.sqrt(365 * variance)).clip(upper=1).fillna(0.0)
        slow = target.rolling(180).mean()
        start = pd.Timestamp(first, tz="UTC") - pd.Timedelta("1D")
        sample = frame.loc[start : pd.Timestamp(last, tz="UTC")]
        daily = target.loc[sample.index]
        names = ["daily", "band", "slow"]
        for delay in (1, 2):
            weights = np.stack(
                [
                    buffered(sample, daily, band=0, delay=delay),
                    buffered(sample, daily, delay=delay),
                    buffered(sample, slow.loc[sample.index], band=0, delay=delay),
                ]
            )[:, 1:]
            f = sample.iloc[1:]
            for rate in (0, 40, RATE, 110):
                factors, traded = paths(f, weights, rate)
                group = {}
                for name, sequence, turn in zip(names, factors, traded, strict=True):
                    metrics, tracking, growth = _stats(sequence, f.index, turn)
                    metrics["annual_vol_pct"] = (
                        sequence.std(ddof=1) * np.sqrt(365) * 100
                    )
                    group[name] = metrics
                    if delay == 1 and rate == RATE:
                        errors[asset, name] = tracking
                        gains[asset, name] = growth
                measures[f"{asset}/{delay}/{rate}"] = group

    def contrasts(values, sign, block):
        return intervals(
            {
                f"{a}/band_minus_{ref}": sign * (values[a, "band"] - values[a, ref])
                for a in histories
                for ref in ("daily", "slow")
            },
            block,
        )

    return {
        "arms_by_asset_delay_all_in_bp": measures,
        "annual_log_growth_gain_bp": contrasts(gains, 1, 60),
        "tracking_error_reduction_pp": contrasts(errors, -1, 3),
    }


def timing_check(frames, first, last):
    """Frozen BTC gate against all calendar shifts and risk-matched controls."""
    rows = {}
    for asset, frame in frames.items():
        signal = decisions(frame, frames["BTC"].close)
        sample = window(frame, first, last)
        aligned = signal.shift().loc[sample.index]
        # Match the original 2022 study's cold-start convention exactly.
        # Its trailing share counts unavailable trend observations as zero.
        if first == "2022-01-01":
            baseline = base._daily(frame.loc[:"2025"], frames["BTC"].close.loc[:"2025"])
            aligned["trailing"] = baseline["btc_control"].shift().loc[sample.index]
        if not np.isfinite(aligned).all().all():
            raise ValueError("timing warmup missing")
        w = aligned[["original", "filtered", "trailing"]].to_numpy().T
        gate = aligned.gate.to_numpy()
        gross, _ = paths(sample, w, RATE)
        delayed, _ = paths(sample, np.column_stack([np.zeros(3), w[:, :-1]]), RATE)
        rows[asset] = {
            "arms": ["original", "btc", "btc_control"],
            "net_pct": (100 * (gross.prod(axis=1) - 1)).tolist(),
            "extra_day_pct": (100 * (delayed.prod(axis=1) - 1)).tolist(),
            "hindsight_risk_match": matched(sample, w, RATE),
            "placebo": rank(rotations(sample, w[0], gate, RATE)),
        }
    return rows


def rounded(value):
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(x) for x in value]
    if isinstance(value, (float, np.floating)):
        return round(float(value), 8)
    return value


def run():
    raw = {a: data.load(a, 1440) for a in ASSETS}
    daily = {
        a: window(f, "2021-06-20" if a == "SOL" else "2021", END)
        for a, f in raw.items()
    }
    previous = json.loads(prior.OUTPUT.read_bytes())["paths"]
    cases, diffs = {}, {}
    for key, frame, orders, status in histories(daily):
        if key in cases or set(previous[key]) != set(orders):
            raise ValueError("changed policy census")
        rows, logs = score(frame, orders, key.split("/")[0], status != "gap_reset")
        cases[key] = {
            "first": frame.index[0].isoformat(),
            "last": frame.index[-1].isoformat(),
            "bars": len(frame),
            "status": status,
            "paths": rows,
        }
        if key in ASSETS:
            for ref in ("original", "passive", "btc_control", "cash"):
                diffs[f"{key}/btc_minus_{ref}"] = logs["btc"] - logs.get(ref, 0)
    if (
        set(cases) != set(previous)
        or sum(len(x["paths"]) for x in cases.values()) != 89
    ):
        raise ValueError("incomplete census")
    earlier = {
        a: window(raw[a], "2018-02-01", "2020-12-31") for a in ("BTC", "ETH", "ZEC")
    }
    return rounded(
        {
            "sources_sha256": hashlib.sha256(data.SOURCES.read_bytes()).hexdigest(),
            "comparison_sha256": hashlib.sha256(prior.OUTPUT.read_bytes()).hexdigest(),
            "fees_bp": prior.CHARGES,
            "execution_bp": 2,
            "stress_bp": prior.SLIPPAGE,
            "cases": cases,
            "btc_paired_log_bp_day": intervals(diffs, 60),
            "timing": {
                "2019_q2_through_2020": timing_check(
                    earlier, "2019-04-01", "2020-12-31"
                ),
                "2022_2025": timing_check(daily, "2022-01-01", "2025-12-31"),
                "2026_q1_q3": timing_check(daily, "2026-01-01", END),
            },
            "tolerance": BAND,
            "turnover": {
                "2019_2020": turnover_study(earlier, "2019-01-01", "2020-12-31"),
                "2022_2025": turnover_study(daily, "2022-01-01", "2025-12-31"),
                "2026_q1_q3": turnover_study(daily, "2026-01-01", END),
            },
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = json.dumps(run(), indent=2, sort_keys=True, allow_nan=False)
    if args.check:
        if json.loads(payload) != json.loads(OUTPUT.read_bytes()):
            parser.error("Kraken replay changed")
        print("Kraken price replay reproduced")
    else:
        print(payload)
