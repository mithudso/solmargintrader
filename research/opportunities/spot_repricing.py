"""Reprice the pinned Coinbase pilots at a dated taker fee and execution stresses.

Online only to retrieve public historical candles. The authenticated fee
observation is a fixed input. No account or prospective trial access.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import spot_check
from .__main__ import spot
from .breakout_study import timing
from .frontier import ASSETS, forecasts, intervals, targets
from .paired_study import omit_best
from .portfolio_tests import _compression, _sol_controls
from .replay import Costs, replay, validate
from .signals import STRATEGIES, exposure, regimes
from .timing_replication import break_even
from .validation import metrics

RESULTS = Path(__file__).resolve().parents[1] / "results"
TAKER_BP = 90
# Keys are combined one-way charges. Preserve the additive convention of the
# original studies and independently check fees assessed on slipped notional.
ASSUMPTIONS = {
    0: Costs(0, 0),
    27: Costs(25, 2),
    90: Costs(TAKER_BP, 0),
    92: Costs(TAKER_BP, 2),
    95: Costs(TAKER_BP, 5),
    100: Costs(TAKER_BP, 10),
    120: Costs(TAKER_BP, 30),
    122: Costs(120, 2),
}


class _FeeOnFill:
    def factors(self):
        f, s = TAKER_BP / 10000, 2 / 10000
        return (1 + s) * (1 + f), (1 - s) * (1 - f)


def _digest(frame, expected):
    validate(frame)
    digest = hashlib.sha256(frame.to_csv().encode()).hexdigest()
    if digest != expected:
        raise ValueError("changed normalized Coinbase candles")
    return digest


def _reference(prior):
    dates = pd.date_range("2021", "2026", inclusive="left", tz="UTC")
    receipts = {}
    frames = {}
    for asset in ASSETS:
        frame = spot_check.fetch(
            asset,
            dates[dates >= "2021-06-20"] if asset == "SOL" else dates,
            receipts=receipts,
        )
        _digest(frame, prior["sha256"][asset])
        frames[asset] = frame
    if receipts != prior["pages"]:
        raise ValueError("changed Coinbase page receipts")
    return frames


def _daily(frame, btc):
    positions = targets(frame, btc)
    original = positions["original"]
    for name, x in list(positions.items()):
        if name in ("original", "scaled", "passive"):
            continue
        retained = (
            (x.rolling(180).sum() / original.rolling(180).sum().replace(0, np.nan))
            .fillna(0)
            .clip(0, 1)
        )
        positions[name + "_control"] = (
            x.rolling(180).mean() if name == "vol_only" else original * retained
        )
    variance = forecasts(frame.close)
    for target in (20, 30, 40):
        for method in ("month", "ewma"):
            # The existing vol_only policy is exactly the 30% EWMA arm.
            if target != 30 or method != "ewma":
                positions[f"{target}/{method}"] = (
                    target / 100 / np.sqrt(365 * variance[method])
                ).clip(upper=1)
    return {k: v.loc["2021-12-31":] for k, v in positions.items()}


def _pilot(frame, asset):
    zec = asset == "ZEC"
    signal = exposure(frame)[STRATEGIES[1 if zec else 14]]
    positions = {"original": signal, "passive": pd.Series(1.0, index=frame.index)}
    if zec:
        positions.update(
            compression=_compression(signal, regimes(frame)),
            third_flat=timing(frame, signal, 0, 2),
        )
    else:
        positions.update(_sol_controls(signal))
    return positions


def _score(frame, positions, expected):
    """Hold targets fixed across costs, charge both legs and a closing sale."""
    if set(positions) != set(expected):
        raise ValueError("candidate census changed")
    rows = {}
    returns = {}
    for name, target in positions.items():
        nets = {}
        for rate, cost in ASSUMPTIONS.items():
            path = replay(frame, target, costs=cost)
            nets[str(rate)] = float((path.equity.iat[-1] - 1) * 100)
            if rate == 27 and not np.isclose(
                nets["27"], expected[name], rtol=0, atol=1e-7
            ):
                raise ValueError(f"original 27 bp replay mismatch for {name}")
            if rate == 92:
                m = metrics(path)
                returns[name] = np.diff(np.log(path.equity.to_numpy())) * 1e4
                detail = {
                    "drawdown_pct": float(m["max_drawdown_pct"]),
                    "round_trips": int(m["episodes"]),
                    "traded_initial_capital": float(path.turnover.sum()),
                    "omit_two_pct": float(omit_best(path)),
                }
        sequential = replay(frame, target, costs=_FeeOnFill())
        rows[name] = {
            "net_pct": nets,
            "break_even_all_in_bp": break_even(
                frame.iloc[1:], target.fillna(0).to_numpy()[:-1]
            ),
            "at_92bp": detail,
            "net_pct_fee_on_slipped_fill": float((sequential.equity.iat[-1] - 1) * 100),
            "positive_to_nonpositive": nets["27"] > 0 >= nets["92"],
        }
    return rows, returns


def _controls(asset, prior):
    expected = {
        k.removesuffix("/27"): v["net_pct"]
        for k, v in prior["spot"][asset].items()
        if k.endswith("/27")
    }
    for key, row in prior["allocation"]["paths"].items():
        coin, target, rate, method = key.split("/")
        if coin == asset and rate == "27":
            name = (
                "vol_only"
                if (target, method) == ("30", "ewma")
                else f"{target}/{method}"
            )
            if name in expected and not np.isclose(row["net_pct"], expected[name]):
                raise ValueError("30% EWMA benchmark mismatch")
            expected[name] = row["net_pct"]
    return expected


def _earlier():
    checks = json.loads((RESULTS / "recommended_crosscheck.json").read_text())[
        "portfolios"
    ]
    current = json.loads((RESULTS / "recommended_pilots.json").read_text())[
        "portfolios"
    ]["ZEC"]
    for asset, frame in spot_check.samples():
        record = checks[asset][0]
        yield asset, frame, record, _digest(frame, record["sha256"])
    # spot() verifies each bundled gzip before filtering zero-volume bars.
    # Split at the original outage so the later run starts flat and cold.
    zec = spot("ZEC", "1h")
    zec["btc_close"] = spot("BTC", "1h").close
    zec["peer_close"] = spot("HYPE", "1h").close
    by_start = {r["first_open"]: r for r in current}
    gaps = zec.index.to_series().diff().ne(pd.Timedelta("1h"))
    for _, frame in zec.groupby(gaps.cumsum()):
        record = by_start.pop(frame.index[0].isoformat(), None)
        if (
            record is None
            or frame.index[-1].isoformat() != record["last_open"]
            or len(frame) != record["bars"]
        ):
            raise ValueError("changed hourly boundaries")
        yield "ZEC", frame, record, hashlib.sha256(frame.to_csv().encode()).hexdigest()
    if by_start:
        raise ValueError("missing hourly history")


def run():
    prior = json.loads((RESULTS / "frontier_reference.json").read_text())
    frames = _reference(prior)
    rows = {}
    diffs = {}
    for asset, frame in frames.items():
        positions = _daily(frame, frames["BTC"].close)
        rows[asset], log_bp = _score(
            frame.loc["2021-12-31":], positions, _controls(asset, prior)
        )
        for ref in ("original", "btc_control", "passive"):
            diffs[f"{asset}/btc_minus_{ref}"] = log_bp["btc"] - log_bp[ref]
        diffs[f"{asset}/btc_minus_cash"] = log_bp["btc"]
    earlier = {}
    for asset, frame, record, digest in _earlier():
        key = f"{asset}/{frame.index[0].isoformat()}"
        if key in earlier:
            raise ValueError("duplicate Coinbase sample")
        positions = _pilot(frame, asset)
        expected = {
            k: v["net_pct"]
            for k, v in record["costs_bp_per_side"]["27"].items()
            if k not in ("fixed_two", "cash")
        }
        earlier[key] = {
            "sha256": digest,
            "bars": len(frame),
            "last_open": frame.index[-1].isoformat(),
            "paths": _score(frame, positions, expected)[0],
        }
    if len(earlier) != 4:
        raise ValueError("incomplete Coinbase samples")
    return {
        "scope": "Coinbase spot USD, inspected candles. Costs applied retroactively. No historical account tier, trade size or execution inferred.",
        "fee_observation": {"utc": "2026-12-16T21:03:55Z", "taker_bp": TAKER_BP},
        "fee_plus_slippage_per_side_bp": {
            str(k): [cost.fee, cost.slippage] for k, cost in ASSUMPTIONS.items()
        },
        "notes": "All-in cash break-even by repricing the entire fixed target schedule. Null means nonpositive gross. vol_only is 30% EWMA. The earlier fixed-two-hour extension coincides with third_flat. Cash returns zero.",
        "daily_sha256": prior["sha256"],
        "daily_2022_2025": rows,
        "earlier_pilots": earlier,
        "gate_92bp_paired_log_bp_day_60d_simultaneous": intervals(diffs, 60),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = json.dumps(run(), sort_keys=True, indent=2, allow_nan=False)
    if args.check:
        if json.loads(payload) != json.loads(
            (RESULTS / "spot_repricing.json").read_text()
        ):
            parser.error("spot repricing changed")
        print("Coinbase spot repricing reproduced")
    else:
        print(payload)
