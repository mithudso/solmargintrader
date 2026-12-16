"""Fixed volatility-targeting paper comparison. No accounts or sealed trial inputs.

The default is a historical development replay. Future evaluation requires
the entire specified window, a pinned source inventory and unchanged code.
Only --future-sources downloads public archives after the terminal close.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from .frontier import forecasts, intervals
from .market_archive import ASSETS, CACHE, MANIFEST, acquire, read
from .replay import validate
from .risk_replication import SOURCE, _bars, measure
from .timing_replication import MAX_TURNOVER, paths

REPORT = MANIFEST.with_name("risk_objective.json")
HISTORICAL, FUTURE = 2022, 2029
YEARS = 4
RATES = (12, 27, 92)
TARGET = 0.30
TRACKING_PP = 0.25
GROWTH_BP = -200
MIN_COVERAGE = 0.95


def contract() -> dict:
    module = Path(__file__).resolve().parent
    files = [
        module / f"{name}.py"
        for name in (
            "risk_objective",
            "frontier",
            "market_archive",
            "risk_replication",
            "timing_replication",
            "replay",
            "paired_study",
        )
    ] + [module.parents[1] / "backtester/core/resample.py"]
    return {
        "id": "binance-usdt-ewma-risk-2029-v1",
        "first_utc": f"{FUTURE}-01-01",
        "end_exclusive_utc": f"{FUTURE + YEARS}-01-01",
        "warmup_utc": f"{FUTURE - 1}-01-01",
        "dates": "Start initialization after the sealed 2027 study. One full warm-up year and 48 complete evaluation months, identical in length to development. Never extend or substitute another market.",
        "markets": [a + "USDT" for a in ASSETS],
        "cost_bp_per_side": list(RATES),
        "cost_scope": "Combined scenarios. 10, 25 or 90 bp fee plus 2 bp assumed friction. No measured execution or account tier.",
        "target_pct": 100 * TARGET,
        "minimum_tracking_gain_pp": TRACKING_PP,
        "minimum_annual_log_growth_change_bp": GROWTH_BP,
        "maximum_drawdown_increase_pp": 0,
        "maximum_annual_one_way_turnover": MAX_TURNOVER,
        "minimum_complete_week_fraction": MIN_COVERAGE,
        "rules": "EWMA of squared daily log returns at alpha .06 versus 30-day mean and prior 7 consecutive daily realized variances from 5-minute bars. Week falls back to month after incomplete coverage. Next open, no leverage, terminal sale. Require both controls at all costs per asset.",
        "metrics": "Net daily simple returns, sample standard deviation within each UTC month annualized by sqrt(365). Mean monthly absolute deviation from target in percentage points. Growth is 365 times mean daily net log return. Gains equal control minus EWMA error, and EWMA minus control growth. Drawdown starts at initial cash.",
        "decision": "The lower bounds of both gains must clear their floors along with all point constraints for every comparison for that asset. A point pass alone is descriptive.",
        "uncertainty": "95% simultaneous bands per endpoint across all 24 comparisons. 3-month tracking and 60-day growth blocks. Drawdown and turnover are point constraints. No execution qualification.",
        "code_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files
        },
    }


def inventory(year: int) -> list[str]:
    months = pd.period_range(f"{year - 1}-01", f"{year + YEARS - 1}-12", freq="M")
    return [
        f"spot/monthly/klines/{asset}USDT/{step}/{asset}USDT-{step}-{month}.zip"
        for asset in ASSETS
        for step in ("1d", "5m")
        for month in months
    ]


def _validate_inputs(index: dict, year: int) -> None:
    if (
        not isinstance(index, dict)
        or set(index) != set(inventory(year))
        or not all(
            isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v)
            for v in index.values()
        )
        or len(set(index.values())) != len(index)
    ):
        raise ValueError("invalid or incomplete source inventory")


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("duplicate source key")
    return values


def _inputs(asset: str, index: dict, year: int):
    days = pd.date_range(str(year - 1), str(year + YEARS), inclusive="left", tz="UTC")

    def load(step):
        keys = [k for k in inventory(year) if f"/{asset}USDT/{step}/" in k]
        pieces = []
        for k in keys:
            if year == FUTURE:
                sidecar = (CACHE / k).with_suffix(".zip.CHECKSUM")
                if sidecar.read_text().split()[:1] != [index[k]]:
                    raise ValueError("provider checksum mismatch")
            part = _bars(read(k, index[k]))
            month = k[-11:-4]
            if (
                part.empty
                or part.index[0].strftime("%Y-%m") != month
                or part.index[-1].strftime("%Y-%m") != month
            ):
                raise ValueError("wrong source month")
            pieces.append(part)
        return pd.concat(pieces)

    daily = load("1d")
    validate(daily)
    if not daily.index.equals(days):
        raise ValueError("incomplete daily calendar")
    tape = load("5m")
    rv = measure(tape, days).rv5
    first = tape.open.reindex(days)
    last = tape.close.reindex(days + pd.Timedelta("23h55min")).set_axis(days)
    if (rv.notna() & (~first.eq(daily.open) | ~last.eq(daily.close))).any():
        raise ValueError("disagreeing daily boundaries")
    return daily, rv


def weights(close: pd.Series, rv: pd.Series):
    """Each weight uses data through the preceding close, including the RV control."""
    if not close.index.equals(rv.index):
        raise ValueError("misaligned realized variance")
    if (rv.dropna() < 0).any() or not np.isfinite(rv.dropna()).all():
        raise ValueError("invalid realized variance")
    pred = forecasts(close)[["ewma", "month"]]
    weekly = rv.rolling(7).mean()
    pred["week"] = weekly.fillna(pred.month)
    return (TARGET / np.sqrt(365 * pred.clip(lower=1e-12))).clip(
        upper=1
    ).shift(), weekly.shift().notna()


def _stats(factors, dates, turnover):
    returns = pd.Series(factors - 1, index=dates)
    monthly = returns.groupby(dates.strftime("%Y-%m")).std() * np.sqrt(365)
    errors = 100 * (monthly - TARGET).abs().to_numpy()
    wealth = np.r_[1.0, np.cumprod(factors)]
    growth = 365 * 10000 * np.log(factors)
    return (
        {
            "net_pct": 100 * float(wealth[-1] - 1),
            "annual_log_bp": float(growth.mean()),
            "mean_abs_tracking_error_pp": float(errors.mean()),
            "drawdown_pct": 100
            * float((1 - wealth / np.maximum.accumulate(wealth)).max()),
            "annual_turnover": float(turnover),
        },
        errors,
        growth,
    )


def assess(tracking_gain, growth_change, drawdown_change, turnover, coverage):
    """Positive gains favor the candidate. A missing measure is never a pass."""
    measures = (tracking_gain, growth_change, drawdown_change, turnover, coverage)
    if not np.isfinite(measures).all() or turnover < 0 or not 0 <= coverage <= 1:
        raise ValueError("invalid objective measurement")
    return {
        "tracking": bool(tracking_gain >= TRACKING_PP),
        "growth": bool(growth_change >= GROWTH_BP),
        "drawdown": bool(drawdown_change <= 0),
        "turnover": bool(turnover <= MAX_TURNOVER),
        "coverage": bool(coverage >= MIN_COVERAGE),
    }


def _check_window(year: int) -> None:
    if year == HISTORICAL:
        return
    if year != FUTURE:
        raise ValueError("unknown evaluation window")
    if time.time() < pd.Timestamp(str(FUTURE + YEARS), tz="UTC").timestamp():
        raise ValueError("future calendar still open")
    if (
        contract()
        != json.loads(REPORT.read_bytes(), object_pairs_hook=_unique)["contract"]
    ):
        raise ValueError("study contract or code changed")


def _evaluate(index: dict, year: int) -> dict:
    _check_window(year)
    _validate_inputs(index, year)
    arms, tracking, growth, details = {}, {}, {}, {}
    for asset in ASSETS:
        daily, rv = _inputs(asset, index, year)
        target, complete = weights(daily.close, rv)
        test = daily.loc[str(year) :]
        held = target.loc[test.index].to_numpy().T
        available = int(complete.loc[test.index].sum())
        for rate in RATES:
            factors, turns = paths(test, held, rate)
            key = f"{asset}/{rate}"
            for i, name in enumerate(target.columns):
                stats, error, returns = _stats(factors[i], test.index, turns[i])
                cell = f"{key}/{name}"
                arms[cell] = stats
                if name == "ewma":
                    candidate, c_error, c_growth = stats, error, returns
                    continue
                tracking[cell] = error - c_error
                growth[cell] = c_growth - returns
                details[cell] = {
                    "week_fallback_days": len(test) - available
                    if name == "week"
                    else 0,
                    "drawdown_change_pp": candidate["drawdown_pct"]
                    - stats["drawdown_pct"],
                    "turnover": candidate["annual_turnover"],
                    "coverage": available / len(test) if name == "week" else 1,
                }
    estimates = intervals(tracking, 3)
    changes = intervals(growth, 60)
    for key, row in details.items():
        row["tracking_gain_pp"] = estimates[key]
        row["growth_change_bp"] = changes[key]
        for label, col in (("point", 0), ("lower_bound", 1)):
            flags = assess(
                estimates[key][col],
                changes[key][col],
                row["drawdown_change_pp"],
                row["turnover"],
                row["coverage"],
            )
            row[label] = {
                "meets": all(flags.values()),
                "failed": [k for k, v in flags.items() if not v],
            }
    return {
        "scope": "historical development"
        if year == HISTORICAL
        else "fixed-window paper replay",
        "evaluation_years": [year, year + YEARS - 1],
        "source_set_sha256": hashlib.sha256(
            json.dumps(index, sort_keys=True).encode()
        ).hexdigest(),
        "contract": contract(),
        "arms": arms,
        "comparisons": details,
        "all_controls_and_rates": {
            asset: {
                label: all(
                    row[label]["meets"]
                    for key, row in details.items()
                    if key.startswith(asset + "/")
                )
                for label in ("point", "lower_bound")
            }
            for asset in ASSETS
        },
    }


def historical():
    source = json.loads(MANIFEST.read_bytes(), object_pairs_hook=_unique) | json.loads(
        SOURCE.read_bytes(), object_pairs_hook=_unique
    )
    return _evaluate({k: source[k] for k in inventory(HISTORICAL)}, HISTORICAL)


def future(source: Path | None) -> dict:
    """No partial readout, no input access before the fixed end, no setting overrides."""
    _check_window(FUTURE)
    if source is None:
        keys = inventory(FUTURE)
        with ThreadPoolExecutor(max_workers=4) as pool:
            index = dict(zip(keys, pool.map(acquire, keys), strict=True))
        _validate_inputs(index, FUTURE)
        return index
    return _evaluate(json.loads(source.read_bytes(), object_pairs_hook=_unique), FUTURE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument(
        "--future-sources",
        action="store_true",
        help="verify public data after the window closes",
    )
    opts.add_argument(
        "--future",
        type=Path,
        help="score the full frozen calendar from an exact SHA-256 inventory",
    )
    args = parser.parse_args()
    try:
        result = (
            future(args.future) if args.future_sources or args.future else historical()
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))
