"""Daily spot filter experiments. All weights are decided at the bar close."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .replay import validate
from .signals import STRATEGIES, exposure


def _daily(index):
    if (
        not isinstance(index, pd.DatetimeIndex)
        or str(index.tz) != "UTC"
        or index.empty
        or index.hasnans
        or not index.equals(
            pd.date_range(index[0].normalize(), periods=len(index), freq="D")
        )
    ):
        raise ValueError("expected consecutive daily UTC boundaries")


def _latched(live, enter):
    """Permit entry once per uninterrupted run and reset on the first flat close."""
    return (live & enter).groupby((~live).cumsum()).cummax()


def _staged(gate, peers):
    """Add one third per qualifying close, always counting the opening close."""
    returns = peers.pct_change(fill_method=None)
    positive = (
        returns.median(axis=1, skipna=False)
        .gt(0)
        .fillna(False)
        .reindex(gate.index, fill_value=False)
    )
    first = gate & ~gate.shift(fill_value=False)
    runs = (~gate).cumsum()
    ramp = gate.groupby(runs).cumsum().clip(upper=3) / 3
    confirm = (first | (gate & positive)).groupby(runs).cumsum().clip(upper=3) / 3
    return ramp, confirm


def _weekly(close, btc, gate):
    """Select positive 20-day momentum each Sunday. BTC can force a daily exit."""
    asset_log = np.log(close)
    market_log = np.log(btc.reindex(close.index))
    asset = asset_log.diff()
    market = market_log.diff()
    # Fit the hedge through yesterday. Today's return enters momentum only.
    variance = market.rolling(90).var().shift()
    covariance = asset.rolling(90).cov(market).shift()
    beta = covariance / variance.where(variance.gt(0))
    raw = asset_log.diff(20)
    residual = raw - beta * market_log.diff(20)
    # A BTC sleeve has no independent momentum. Test only the available window.
    distinct = asset.ne(market).rolling(91).max().eq(1)
    update = (~gate) | (close.index.day_of_week == 6)

    def scheduled(signal):
        return (gate & signal).astype(float).where(update).ffill().fillna(0)

    return scheduled(raw.gt(0)), scheduled(distinct & residual.gt(1e-12))


def decisions(frame: pd.DataFrame, btc: pd.Series, peers: pd.DataFrame) -> pd.DataFrame:
    """Return unshifted next-open targets. Supply peers excluding BTC and the asset.

    Use all available pre-listing benchmark history. Wait for the entire fixed
    peer universe to warm up before calculating a majority. Missing prices
    after listing are invalid. Unavailable indicators imply zero exposure.
    """
    validate(frame)
    ix = frame.index
    for dates in (ix, btc.index, peers.index):
        _daily(dates)
    if (
        not ix.isin(btc.index).all()
        or btc.isna().any()
        or not (np.isfinite(btc) & btc.gt(0)).all()
    ):
        raise ValueError("invalid BTC benchmark")
    if (
        peers.empty
        or not peers.columns.is_unique
        or {"BTC", "XBT"}.intersection(peers.columns)
        or peers.index[-1] < ix[-1]
        or (peers.isna() & peers.notna().cummax()).any().any()
        or ((~np.isfinite(peers) | peers.le(0)) & peers.notna()).any().any()
    ):
        raise ValueError("invalid peer panel")

    close = frame.close
    sd = close.pct_change(fill_method=None).rolling(20).std()
    sigma = (0.30 / (sd.where(sd > 0) * np.sqrt(365))).clip(upper=1).fillna(0)
    trend = exposure(frame)[STRATEGIES[14]].fillna(0)
    mean = btc.rolling(200).mean()
    gate = btc.gt(mean).reindex(ix)
    both = trend * gate
    retained = (
        (both.rolling(180).sum() / trend.rolling(180).sum().replace(0, np.nan))
        .fillna(0)
        .clip(0, 1)
    )
    own = close.gt(close.rolling(200).mean())
    peer_means = peers.rolling(200).mean()
    majority = peer_means.notna().all(axis=1) & (
        2 * peers.gt(peer_means).sum(axis=1) > len(peers.columns)
    )
    live = trend.gt(0)
    onset = live & ~live.shift(fill_value=False)
    joint = live & gate
    # Fixed 82 bp per side, charged on each leg of an additive round trip.
    clear = btc.gt(mean * (1.0082 / 0.9918)).reindex(ix)
    weights = {
        "passive": 1.0,
        "sigma": sigma,
        "trend": trend,
        "btc_plain": gate.astype(float),
        "btc_sigma": sigma * gate,
        "both": both,
        "trailing": trend * retained,
        "own": trend * own,
        "entry": trend * _latched(live, onset & gate),
        "veto": trend * _latched(joint, onset),
        "clearance": trend * _latched(joint, clear),
        "breadth": trend * majority.reindex(ix, fill_value=False),
        "exception": trend * (gate | (own & close.gt(close.shift(90)))),
    }
    for day in range(7):
        weights[f"weekday_{day}"] = trend * _latched(joint, ix.day_of_week == day)
    weights["ramp"], weights["confirm"] = _staged(gate, peers)
    weights["weekly_raw"], weights["weekly_residual"] = _weekly(close, btc, gate)
    return pd.DataFrame(weights, index=ix)
