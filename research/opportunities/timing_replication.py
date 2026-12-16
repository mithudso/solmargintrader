"""Paper-only checks of rule 15 with BTC above its 200-day trailing mean."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from .frontier import candles, forecasts, intervals
from .market_archive import ASSETS, MANIFEST, acquire, read
from .replay import Costs, replay, validate
from .signals import STRATEGIES, exposure

SOURCE = MANIFEST.with_name("timing_replication_sources.json")


def inventory():
    for asset in ASSETS:
        for m in pd.period_range("2017-08", "2020-12", freq="M"):
            yield f"spot/monthly/klines/{asset}USDT/1d/{asset}USDT-1d-{m}.zip"


def _fetch(key):
    try:
        return acquire(key)
    except OSError as exc:
        if getattr(exc, "code", None) == 404:
            return None
        raise


def fetch():
    keys = list(inventory())
    with ThreadPoolExecutor(max_workers=4) as pool:
        data = dict(zip(keys, pool.map(_fetch, keys), strict=True))
    if SOURCE.exists() and json.loads(SOURCE.read_text()) != data:
        raise ValueError("changed source inventory")
    return data


# These are modeled combined per-side charges, not personal fee tiers.
RATES = (12, 27, 54, 81, 92)
MAX_TURNOVER = 12.0  # annualized one-way traded notional / pre-trade NAV
FIRST = {
    "BTC": "2017-08-17",
    "ETH": "2017-08-17",
    "SOL": "2020-08-11",
    "ZEC": "2019-03-21",
}


def history(index, asset):
    start = FIRST[asset]
    parts = []
    for k in inventory():
        if f"/{asset}USDT/" not in k:
            continue
        missing = k[-11:-4] < FIRST[asset][:7]
        if missing != (index[k] is None):
            raise ValueError("unexpected listing coverage")
        if not missing:
            parts.append(read(k, index[k]))
    frame = pd.concat(parts)
    frame.index = pd.to_datetime(frame.pop("ts"), unit="ms", utc=True)
    if not frame.index.equals(pd.date_range(start, "2020-12-31", tz="UTC")):
        raise ValueError("missing daily history")
    validate(frame)
    return frame


def decisions(frame, btc):
    """Close targets. A 180-day control has to include 180 valid filter dates."""
    validate(frame)
    if not frame.index.equals(
        pd.date_range(frame.index[0].normalize(), periods=len(frame), freq="D")
    ):
        raise ValueError("expected daily UTC boundaries")
    leader = btc.reindex(frame.index)
    if not (np.isfinite(leader) & (leader > 0)).all():
        raise ValueError("invalid BTC benchmark")
    # Use BTC's full prior history even before the other listing.
    if (
        not btc.index.equals(pd.date_range(btc.index[0], periods=len(btc), freq="D"))
        or not (np.isfinite(btc) & (btc > 0)).all()
    ):
        raise ValueError("invalid BTC history")
    ma = btc.rolling(200).mean()
    gate = btc.gt(ma).where(ma.notna()).reindex(frame.index).astype(float)
    original = exposure(frame)[STRATEGIES[14]]
    filtered = original * gate
    total = original.rolling(180).sum()
    kept = filtered.rolling(180).sum()
    fraction = (kept / total.where(total.gt(0))).where(total.ne(0) | kept.isna(), 1.0)
    risk = np.sqrt(365 * forecasts(frame.close).ewma)
    return pd.DataFrame(
        {
            "original": original,
            "fixed74": original * 0.74,
            "vol_cap": np.minimum(original, 0.2 / risk),
            "gate": gate,
            "filtered": filtered,
            "trailing": original * fraction.clip(0, 1),
        }
    )


def paths(frame, w, rate):
    """Batch replay for shifts and risk matching, with parity tests vs replay().

    Each row of w is post-trade weights at successive execution opens. The
    preceding close sets the target. Drift from the last open determines the
    actual rebalance and its charge. Terminal inventory sells at the last close.
    """
    w = np.atleast_2d(np.asarray(w, float))
    if (
        w.shape[1] != len(frame)
        or not np.isfinite(w).all()
        or np.any((w < 0) | (w > 1))
    ):
        raise ValueError("invalid positions")
    charge = rate / 10000
    if not 0 <= charge < 1:
        raise ValueError("invalid charge")
    op = frame.open.to_numpy()
    ratio = frame.close.to_numpy() / op
    prior = np.zeros_like(w)
    prior[:, 1:] = w[:, :-1]
    move = np.r_[1.0, op[1:] / op[:-1]]
    pre = 1 + prior * (move - 1)
    gap = w - prior * move / pre
    traded = np.abs(gap) / (1 + np.sign(gap) * charge * w)
    close = 1 + w * (ratio - 1)
    sell = w[:, -1] * ratio[-1] / close[:, -1]
    gross = pre * (1 - traded * charge) * close
    gross[:, 1:] /= close[:, :-1]
    gross[:, -1] *= 1 - sell * charge
    turnover = (traded.sum(axis=1) + sell) * 365 / len(frame)
    if not np.isfinite(gross).all() or np.any(gross <= 0):
        raise ValueError("invalid return")
    return gross, turnover


def matched(frame, w, rate):
    """Hindsight-only. Downscale to the lower feasible annualized daily risk."""

    def assess(scale):
        factors, turnover = paths(frame, w * scale[:, None], rate)
        return factors.std(axis=1, ddof=1) * np.sqrt(365), turnover

    def fit(risk_limit):
        lo = np.zeros(len(w))
        hi = np.ones(len(w))
        for _ in range(28):
            s = (lo + hi) / 2
            risk, turnover = assess(s)
            ok = (turnover <= MAX_TURNOVER) & (risk <= risk_limit)
            lo = np.where(ok, s, lo)
            hi = np.where(ok, hi, s)
        return lo

    ceiling = assess(fit(np.inf))[0].min()
    if ceiling < 1e-9:
        return None
    scale = fit(ceiling)
    risk, turnover = assess(scale)
    if np.ptp(risk) > 1e-7 or max(turnover) > MAX_TURNOVER:
        raise ValueError("no realized risk match")
    gross, _ = paths(frame, w * scale[:, None], rate)
    return {
        "scales": scale.tolist(),
        "annual_vol_pct": (100 * risk).tolist(),
        "annual_turnover": turnover.tolist(),
        "net_pct": (100 * (gross.prod(axis=1) - 1)).tolist(),
    }


def break_even(frame, positions):
    """Highest uniform modeled charge per side that still beats cash.

    A fixed target schedule trades the same pre-fee fractions regardless of
    portfolio wealth. Increasing the charge can only reduce ending wealth.
    """

    def profitable(rate):
        return paths(frame, positions, rate)[0].prod() > 1

    if not profitable(0):
        return None
    lo, hi = 0.0, 10000.0
    for _ in range(30):
        mid = (lo + hi) / 2
        if profitable(mid):
            lo = mid
        else:
            hi = mid
    return round(lo, 4)


def rotations(frame, original, gate, rate):
    """All cyclic offsets, compared with their own target-exposure controls.

    These controls use hindsight. An offset rotates the binary schedule only,
    retaining the same dates, original weights and return series.
    """
    n = len(frame)
    if original.sum() <= 0:
        raise ValueError("inactive original")
    out = []
    for i in range(0, n, 64):
        shifts = np.arange(i, min(n, i + 64))
        masks = gate[(np.arange(n) - shifts[:, None]) % n]
        positions = original * masks
        constant = original * (positions.sum(axis=1, keepdims=True) / original.sum())
        on, _ = paths(frame, positions, rate)
        ref, _ = paths(frame, constant, rate)
        out.extend(np.log(on / ref).mean(axis=1) * 10000)
    return np.array(out)


def rank(values):
    """A phase rank, not an independent-trial probability."""
    return {
        "rotations": len(values) - 1,
        "actual_log_bp_day": values[0],
        "shifted_p05_p50_p95": np.quantile(values[1:], [0.05, 0.5, 0.95]).tolist(),
        "shifts_matching_or_beating": int((values[1:] >= values[0] - 1e-10).sum()),
    }


def study(frames, start, end):
    """Fixed-window historical scorecard for synchronized native daily bars."""
    first = pd.Timestamp(start) - pd.Timedelta("1D")
    ix = pd.date_range(first, end, tz="UTC")
    deltas = {}
    rows = {}
    thresholds = {}
    shifted = {}
    for asset, frame in frames.items():
        target = decisions(frame, frames["BTC"].close).reindex(ix[:-1])
        if not np.isfinite(target).all().all() or ix[-1] not in frame.index:
            raise ValueError("incomplete warmup or assessment")
        sample = frame.loc[ix[1:]]
        w = target[["original", "filtered", "trailing"]].to_numpy().T
        base = w[0]
        alternatives = target[["original", "fixed74", "vol_cap"]].to_numpy().T
        thresholds[asset] = {
            name: break_even(sample, target[name].to_numpy())
            for name in ("original", "filtered", "trailing", "fixed74", "vol_cap")
        }
        for rate in RATES:
            gross, turnover = paths(sample, w, rate)
            # Check the custom kernel against the established self-financing path.
            costs = Costs(rate - 2, 2)
            for name, curve in zip(
                ("original", "filtered", "trailing"), gross, strict=True
            ):
                ref = replay(frame.loc[ix], target[name].reindex(ix), costs=costs)
                np.testing.assert_allclose(
                    curve.cumprod(), ref.equity.to_numpy()[1:], rtol=1e-10
                )
            wealth = np.c_[np.ones(3), gross.cumprod(axis=1)]
            drawdown = 1 - wealth / np.maximum.accumulate(wealth, axis=1)
            key = f"{asset}/{rate}"
            for k, idx in (("original", 0), ("trailing", 2)):
                deltas[f"{key}/{k}"] = 10000 * np.log(gross[1] / gross[idx])
            rows[key] = {
                "net_pct": (100 * (wealth[:, -1] - 1)).tolist(),
                "year_pct": {
                    str(y): (
                        100 * (gross[:, sample.index.year == y].prod(axis=1) - 1)
                    ).tolist()
                    for y in sample.index.year.unique()
                },
                "max_dd_pct": (100 * drawdown.max(axis=1)).tolist(),
                "mean_target_pct": (100 * w.mean(axis=1)).tolist(),
                "entries": ((w > 0) & (np.c_[np.zeros(len(w)), w[:, :-1]] == 0))
                .sum(axis=1)
                .tolist(),
                "annual_turnover": turnover.tolist(),
                "hindsight_equal_risk": matched(sample, w, rate),
                "hindsight_sizing": matched(sample, alternatives, rate),
            }
            if rate == 12:
                shifted[asset] = rotations(sample, base, target.gate.to_numpy(), rate)
    return {
        "first": start,
        "last": end,
        "n": len(ix) - 1,
        "results": rows,
        "cash_break_even_bp_per_side": thresholds,
        "paired_log_bp_day": intervals(deltas, 60),
        "phase_rank_12bp": {
            **{a: rank(values) for a, values in shifted.items()},
            "synchronous_equal_mean": rank(np.mean(list(shifted.values()), axis=0)),
        },
    }


def run():
    old = json.loads(SOURCE.read_text())
    if list(old) != list(inventory()):
        raise ValueError("source inventory mismatch")
    current = json.loads(MANIFEST.read_text())
    frames = {a: pd.concat([history(old, a), candles(current, a)]) for a in ASSETS}
    return {
        "design": "Binance spot USDT daily. Rule 15, BTC > SMA200, trailing 180-day retained-weight control. Array order follows arms. No leverage. Hypothetical costs including 2 bp adverse execution each way. No protected trials or live data.",
        "arms": ["original", "filtered", "trailing"],
        "hindsight_sizing_arms": ["original", "fixed74", "vol_cap"],
        "rates_bp_per_side": RATES,
        "annual_turnover_limit_in_risk_match": MAX_TURNOVER,
        "earlier": study(
            {a: frames[a] for a in ("BTC", "ETH")}, "2018-10-01", "2020-12-31"
        ),
        "later_listing": study(
            {a: frames[a] for a in ("BTC", "ETH", "ZEC")}, "2020-01-01", "2020-12-31"
        ),
        "sol_recovery": study(frames, "2021-05-01", "2021-12-31"),
        "recheck": study(frames, "2022-01-01", "2025-12-31"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    print(
        json.dumps(
            fetch() if parser.parse_args().fetch else run(), indent=2, allow_nan=False
        )
    )
