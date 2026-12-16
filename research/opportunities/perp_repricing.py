"""Long-only SOL carry sensitivity on the #472 perpetual-price pilot.

Explicit public capture only. The daily open proxies oracle prices when pricing
signed funding payments. It is not an execution, margin or liquidation model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from backtester.core.funding import (
    HYPERLIQUID_URL,
    MAX_PLAUSIBLE_HOURLY_RATE,
    REQUEST_SPACING_SECONDS,
    _post_json,
)

from .indicator_trial import _load
from .portfolio_tests import _sol_controls
from .replay import Costs, replay, validate
from .signals import STRATEGIES, exposure

RESULTS = Path(__file__).resolve().parents[1] / "results"
SOURCE = RESULTS / "perp_repricing_sources.json"
START = int(pd.Timestamp("2023-11-14", tz="UTC").timestamp() * 1000)
END = int(pd.Timestamp("2026-11-27", tz="UTC").timestamp() * 1000)
H = 3600000


def capture():
    # Preserve fractional seconds. The older funding helper assumes timestamps
    # are multiples of 1,000 ms, which no longer holds in the public feed.
    cursor = START
    pages = []
    rows = []
    while cursor < END:
        payload = {
            "type": "fundingHistory",
            "coin": "SOL",
            "startTime": cursor,
            "endTime": END - 1,
        }
        page = _post_json(payload)
        if not isinstance(page, list):
            raise TypeError("bad funding response")
        if not page:
            break
        for row in page:
            if (
                row["coin"] != "SOL"
                or type(row["time"]) is not int
                or not cursor <= row["time"] < END
            ):
                raise ValueError("bad funding order or scope")
            rows.append([row["time"], row["fundingRate"]])
            cursor = row["time"] + 1
        pages.append(
            hashlib.sha256(
                json.dumps(page, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
        )
        time.sleep(REQUEST_SPACING_SECONDS)
    return {
        "url": HYPERLIQUID_URL,
        "asset": "SOL",
        "first_ms": START,
        "end_exclusive_ms": END,
        "canonical_page_sha256": pages,
        "time_ms_and_hourly_fraction": rows,
    }


DIGEST = "6c204ddf0fbd69e0b55e2e708a05c64837481e7e9f37f7ed78039e93b0d0d438"


def hourly(rows, start=START, end=END):
    """Keep payment order and sign. Do not interpolate a missing hour."""
    if not rows or any(type(t) is not int for t, _ in rows):
        raise ValueError("invalid timestamps")
    stamps = np.array([t for t, _ in rows])
    rates = np.array([float(x) for _, x in rows])
    if (
        stamps[0] < start
        or stamps[-1] >= end
        or (np.diff(stamps // H) <= 0).any()
        or not np.isfinite(rates).all()
        or (np.abs(rates) > MAX_PLAUSIBLE_HOURLY_RATE).any()
    ):
        raise ValueError("invalid hourly payment")
    out = np.full((end - start) // H, np.nan)
    out[(stamps - start) // H] = rates
    return out.reshape(-1, 24)


def price(frame, target, rates, bp, *, first_before=False, adverse=False):
    """No intraday rebalance. Funding debits reduce next open's equity."""
    validate(frame)
    if not frame.index.equals(target.index) or rates.shape != (len(frame), 24):
        raise ValueError("misaligned inputs")
    weights = target.shift().fillna(0).to_numpy()
    if (
        not np.isfinite(weights).all()
        or (weights < 0).any()
        or (weights > 1).any()
        or np.isinf(rates).any()
        or not 0 <= bp < 10000
    ):
        raise ValueError("invalid replay")
    active = weights > 0
    if (np.isnan(rates[:, 1:]).any(axis=1) & active).any() or (
        np.isnan(rates[:, 0]) & (np.r_[False, active[:-1]] if first_before else active)
    ).any():
        raise ValueError("missing funding on held position")
    op, cl, lo, hi = frame[["open", "close", "low", "high"]].to_numpy().T
    # The sole gap in the pinned capture occurs when every policy holds zero.
    charges = np.nan_to_num(rates)
    amounts = charges * (
        np.where(charges >= 0, hi[:, None], lo[:, None]) if adverse else op[:, None]
    )
    before = amounts[:, 0].copy() if first_before else np.zeros(len(frame))
    after = amounts.sum(axis=1) - before
    equity = 1.0
    units = paid = 0.0
    cost = bp / 10000
    marks = [equity]
    for i, w in enumerate(weights):
        debit = units * before[i]
        if i:
            equity += units * (op[i] - cl[i - 1])
        equity -= debit
        # Solve exactly for target notional after the rebalance charge.
        gap = w * equity - units * op[i]
        delta = gap / (1 + w * (cost if gap >= 0 else -cost))
        equity -= abs(delta) * cost
        units = w * equity / op[i]
        equity += units * (cl[i] - op[i] - after[i])
        paid += debit + units * after[i]
        if i == len(frame) - 1:
            equity -= units * cl[i] * cost
        if not np.isfinite(equity) or equity <= 0:
            raise ValueError("invalid equity")
        marks.append(equity)
    return {
        "net_pct": round(float(100 * (equity - 1)), 6),
        "max_drawdown_pct": round(
            float(100 * (1 - np.array(marks) / np.maximum.accumulate(marks)).max()), 6
        ),
        "signed_funding_pct_initial": round(float(paid * 100), 6),
        "held_hours": int(active.sum() * 24),
    }


def run():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("revised funding source")
    rates = hourly(json.loads(raw)["time_ms_and_hourly_fraction"])
    frame = _load("SOL")
    if (
        frame.index[0].value // 1000000 != START
        or frame.index[-1].value // 1000000 != END - 24 * H
        or len(frame) != len(rates)
    ):
        raise ValueError("changed SOL sample")
    frame["btc_close"] = _load("BTC").close
    signal = exposure(frame)[STRATEGIES[14]]
    arms = {}
    for name, target in {"original": signal, **_sol_controls(signal)}.items():
        baseline = price(frame, target, np.zeros_like(rates), 27)
        if (
            abs(
                (replay(frame, target, costs=Costs(25, 2)).equity.iat[-1] - 1) * 100
                - baseline["net_pct"]
            )
            > 1e-6
        ):
            raise ValueError("pilot parity failed")
        arms[name] = {
            "legacy_27_no_funding": baseline,
            "27_funded": price(frame, target, rates, 27),
            "6.5_no_funding": price(frame, target, np.zeros_like(rates), 6.5),
            "6.5_funded": price(frame, target, rates, 6.5),
            "6.5_midnight_before_rebalance": price(
                frame, target, rates, 6.5, first_before=True
            ),
            "6.5_adverse_price": price(frame, target, rates, 6.5, adverse=True),
            "14.5_funded": price(frame, target, rates, 14.5),
        }
    return {
        "source_sha256": DIGEST,
        "bars": len(frame),
        "fee_schedule": "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees.md",
        "funding_terms": "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding.md",
        "scope": "Current 4.5 bp tier-zero taker plus 2 or 10 bp assumed execution each way vs legacy 25+2. Actual hourly rates, daily open as oracle proxy. Midnight rebalance precedes funding except where reversed. Adverse proxy charges at daily high and credits at low. No historical account tier, fills, liquidation or oracle verification.",
        "observed_hours": int(np.isfinite(rates).sum()),
        "negative_hours": int((rates < 0).sum()),
        "missing_utc": [
            str(pd.Timestamp(START + i * H, unit="ms", tz="UTC"))
            for i in np.flatnonzero(np.isnan(rates))
        ],
        "arms": arms,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        print(json.dumps(capture(), separators=(",", ":"), allow_nan=False))
    else:
        print(json.dumps(run(), indent=2, allow_nan=False))
