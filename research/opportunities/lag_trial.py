"""Five-minute paired event study on observed Coinbase bars, with no imputation.

For each follower lag, select the last same-pair leader jump in the same half-
sigma band within seven days without the lag. Require the comparison outcomes
to have matured by the signal close. Report both execution delays on exactly
the same set of events. Controls may be reused. Event returns are dependent,
not a portfolio or an independent sample. Missing and zero-volume slots break
the history. A one-bar delay means next open, a two-bar delay skips one bar.
"""

from __future__ import annotations

import hashlib
import json
import sys
from itertools import permutations

import numpy as np
import pandas as pd

from research.scripts.target_1pct_day import HISTORY

from .replay import DEFAULT_COSTS
from .signals import lag_features


def _read(symbol: str) -> pd.DataFrame:
    path = HISTORY / f"{symbol}-USD_5m.csv.gz"
    manifest = json.loads((HISTORY / "manifest.json").read_text())["files"][path.name]
    if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["sha256"]:
        raise ValueError(f"unexpected source hash for {symbol}")
    bars = pd.read_csv(path).set_index("unix")
    if (
        not bars.index.is_unique
        or not bars.index.is_monotonic_increasing
        or (bars.index % 300).any()
    ):
        raise ValueError(f"invalid time axis for {symbol}")
    prices = bars[["open", "close"]]
    if (
        not np.isfinite(prices).all().all()
        or (prices <= 0).any().any()
        or not np.isfinite(bars.volume).all()
        or (bars.volume < 0).any()
    ):
        raise ValueError(f"invalid market observations for {symbol}")
    return prices.where(bars.volume > 0)


def _matches(features: pd.DataFrame, valid: pd.Series) -> pd.Series:
    """Control row number, selected without looking at the event's future."""
    band = np.floor(2 * features.shock)
    positions = pd.Series(np.arange(len(band)), index=band.index)
    controls = valid & features.eligible.eq(1) & features.signal.eq(0)
    # A control at c ends at c+3 open. Only then is it eligible for use.
    prior = positions.where(controls)
    matches = pd.Series(np.nan, index=features.index)
    for k in band[features.signal.eq(1)].unique():
        in_band = band.eq(k)
        latest = prior.where(in_band).shift(3).ffill()
        keep = in_band & features.signal.eq(1) & (positions - latest <= 7 * 288)
        matches.loc[keep] = latest[keep]
    return matches


def _events(source: pd.DataFrame, target: pd.DataFrame) -> list[dict]:
    times = pd.RangeIndex(
        max(source.index[0], target.index[0]),
        min(source.index[-1], target.index[-1]) + 300,
        300,
    )
    follower, leader = target.reindex(times), source.reindex(times)
    features = lag_features(follower.close, leader.close)
    event = features.signal.eq(1)
    price = follower.open
    valid = price.shift(-1).notna() & price.shift(-2).notna() & price.shift(-3).notna()
    controls = _matches(features, valid)
    matched = controls.notna() & valid
    ids = controls[matched].to_numpy(dtype=int)
    buy, sell = DEFAULT_COSTS.factors()
    rows = []
    for delay in (1, 2):
        gross = price.shift(-delay - 1) / price.shift(-delay)
        net = (gross * sell / buy - 1) * 10000
        pairs = net[matched].to_numpy()
        ref = net.iloc[ids].to_numpy()
        rows.append(
            {
                "first_utc": pd.Timestamp(times[0], unit="s", tz="UTC").isoformat(),
                "last_utc": pd.Timestamp(times[-1], unit="s", tz="UTC").isoformat(),
                "bars": len(times),
                "leader_unusable": int(leader.close.isna().sum()),
                "follower_unusable": int(follower.close.isna().sum()),
                "ready": int(features.signal.notna().sum()),
                "delay": delay,
                "signals": int(event.sum()),
                "missing_outcome": int((event & ~valid).sum()),
                "matched": len(ids),
                "unique_controls": len(set(ids)),
                "all_gross_bp": (gross[event & valid].mean() - 1) * 10000,
                "all_net_bp": net[event & valid].mean(),
                "matched_net_bp": pairs.mean() if len(ids) else np.nan,
                "control_net_bp": ref.mean() if len(ids) else np.nan,
                "paired_delta_bp": (pairs - ref).mean() if len(ids) else np.nan,
            }
        )
    return rows


def evaluate() -> pd.DataFrame:
    markets = {symbol: _read(symbol) for symbol in ("BTC", "ZEC", "HYPE")}
    return pd.DataFrame(
        [
            {"leader": l, "follower": f, **row}
            for l, f in permutations(markets, 2)
            for row in _events(markets[l], markets[f])
        ]
    )


if __name__ == "__main__":
    evaluate().to_csv(sys.stdout, index=False, float_format="%.8f")
