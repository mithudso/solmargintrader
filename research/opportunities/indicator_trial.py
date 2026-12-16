"""Descriptive daily indicator study. Run python -m research.opportunities.indicator_trial.

At each completed bar compare the indicator to its trailing 64-day history.
Compare subsequent price moves following upper and lower quartile readings.
The price response starts at the NEXT open and ends 1, 5 or 20 opens later.
These are overlapping gross price changes, not executable P&L. No selection,
position simulation, validation, holdout consumption or trading is performed.

Simultaneous 95% bands use a common 60-day circular block bootstrap of
linearized high-minus-low mean contrasts. Each resample draws the same dates
for all assets, horizons and indicators to preserve joint shocks and overlap.
The max absolute standardized deviation across supported comparisons sets a
shared critical value. Invalid or too-sparse estimates have no bands. These
bands assume approximate stationarity and weak dependence. The short,
previously examined histories and nonstationary prices limit their relevance.
They cover this diagnostic family alone, not previous searches or future trades.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from backtester.core.resample import circular_block_indices

from .indicators import indicators

SOURCE = Path(__file__).resolve().parents[1] / "json/hype-structure-20261127"
ASSETS = ("BTC", "ETH", "SOL", "HYPE")
HORIZONS = (1, 5, 20)
BLOCK_DAYS = 60
DRAWS = 1999
SEED = 20261215


def _load(asset: str) -> pd.DataFrame:
    meta = json.loads((SOURCE / "source.json").read_text())["series"][f"{asset}_1d"]
    data = (SOURCE / f"{asset}_1d.csv").read_bytes()
    if hashlib.sha256(data).hexdigest() != meta["csv_sha256"]:
        raise ValueError(f"{asset} does not match the original daily source manifest")
    frame = pd.read_csv(io.BytesIO(data))
    frame.index = pd.to_datetime(frame.pop("timestamp"), unit="s", utc=True)
    if (
        len(frame) != meta["bars"]
        or not frame.index.to_series().diff().iloc[1:].eq(pd.Timedelta(days=1)).all()
    ):
        raise ValueError(f"{asset} needs contiguous daily history")
    return frame


def trailing_ranks(values: pd.DataFrame) -> pd.DataFrame:
    """Midpoint percentile, including today and at least 16 valid previous days."""
    history = values.rolling(64, min_periods=17)
    return (history.rank(method="average") - 0.5) / history.count()


def forward_moves(opens: pd.Series, days: int) -> pd.Series:
    """Percentage change from the next open. Future labels never enter features."""
    if days not in HORIZONS:
        raise ValueError("unsupported holding period")
    return 100 * (opens.shift(-1 - days) / opens.shift(-1) - 1)


def _contrast(
    rank: pd.Series, move: pd.Series, measured: int
) -> tuple[dict, pd.Series | None]:
    valid = rank.notna() & move.notna()
    high = valid & rank.ge(0.75)
    low = valid & rank.le(0.25)
    nh, nl = int(high.sum()), int(low.sum())
    row = {
        "matured": int(move.count()),
        "observed": measured,
        "ranked": int(valid.sum()),
        "upper_n": nh,
        "lower_n": nl,
    }
    if not measured:
        return {**row, "status": "unavailable"}, None
    if not nh or not nl:
        return {**row, "status": "missing_tail"}, None
    upper = move.loc[high].mean()
    lower = move.loc[low].mean()
    row.update(
        upper_move_pct=upper,
        lower_move_pct=lower,
        upper_up_fraction=move.loc[high].gt(0).mean(),
        lower_up_fraction=move.loc[low].gt(0).mean(),
        spread_pp=upper - lower,
        direction="positive"
        if upper > lower
        else "negative"
        if upper < lower
        else "flat",
    )
    # A large count concentrated in just one episode is still poor coverage.
    for tail in (high, low):
        if tail.sum() < 30 or len(np.unique(np.flatnonzero(tail) // BLOCK_DAYS)) < 6:
            return {**row, "status": "sparse"}, None
    # First-order perturbation of the two conditional means. Keep the
    # original calendar rather than concatenating isolated tail events.
    effect = (move - upper).where(high, 0) / nh - (move - lower).where(low, 0) / nl
    return {**row, "status": "descriptive"}, effect


def _bands(effects: pd.DataFrame) -> pd.Series:
    """Simultaneous half widths in percentage points. Missing days have zero weight."""
    rng = np.random.default_rng(SEED)
    calendar = effects.sort_index().fillna(0).to_numpy()
    n = len(calendar)
    # Resampling counts keep the bootstrap matrix bounded for this daily panel.
    weights = np.empty((DRAWS, n))
    for i in range(DRAWS):
        indexes = circular_block_indices(n, BLOCK_DAYS, rng)
        weights[i] = np.bincount(indexes, minlength=n)
    draws = weights @ calendar
    se = draws.std(axis=0, ddof=1)
    eligible = se > 1e-12
    if not eligible.any():
        return pd.Series(np.nan, index=effects.columns)
    extremes = np.abs(draws[:, eligible] / se[eligible]).max(axis=1)
    critical = np.quantile(extremes, 0.95, method="higher")
    return pd.Series(np.where(eligible, se * critical, np.nan), index=effects.columns)


def trial() -> pd.DataFrame:
    """Return every requested combination, including unavailable diagnostics."""
    frames = {asset: _load(asset) for asset in ASSETS}
    rows, effects = [], {}
    for asset, frame in frames.items():
        if asset != "BTC":
            frame["btc_close"] = frames["BTC"].close.reindex(frame.index)
        features = indicators(frame)
        ranks = trailing_ranks(features)
        for horizon in HORIZONS:
            move = forward_moves(frame.open, horizon)
            observed = features.loc[move.notna()].count()
            for indicator in ranks:
                row, effect = _contrast(
                    ranks[indicator], move, int(observed[indicator])
                )
                if effect is not None:
                    effects[len(rows)] = effect
                rows.append(
                    {"asset": asset, "indicator": indicator, "days": horizon, **row}
                )
    result = pd.DataFrame(rows)
    if effects:
        widths = _bands(pd.DataFrame(effects))
        result.loc[widths[widths.isna()].index, "status"] = "degenerate"
        result["simultaneous_low_pp"] = result.spread_pp - widths
        result["simultaneous_high_pp"] = result.spread_pp + widths
    return result


if __name__ == "__main__":
    trial().to_csv(sys.stdout, index=False, float_format="%.8f")
