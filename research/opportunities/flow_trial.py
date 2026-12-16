"""Offline 2024 SOLUSDT hourly flow and positioning diagnostics.

Use --cache with the pinned derivative archives. No downloads. A bar labelled
00:00 UTC begins the daily VWAP at midnight. Features become available at
the end of each bar. The same Binance spot open-to-open move follows every
reading, including perpetual flow. USDT turnover proxies USD amounts. The
last settled eight-hour rate as of :45 proxies funding, so repeated hourly
rates and their differences reflect the settlement clock. Open interest
requires the exact :45 observation. Actual feed latency is unknown.

Adapt the daily diagnostic to bars of one hour. Rank each reading within
64 hours including itself, requiring at least 17 observations. Compare upper
and lower quartile mean spot moves from the next open to 1, 5 and 20 opens
later. Each tail needs 30 readings in at least six distinct 60-hour blocks.
One joint 95% band family covers supported hourly contrasts only. Use 1,999
synchronized 60-hour circular block draws and a maximum absolute standardized
deviation of linearized contrasts. Longer dependence and changing regimes
can impair coverage. This reuses historical observations and overlaps across
horizons. Gross price responses omit fees, spread, slippage and financing.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import derivative_trial, indicator_trial
from .indicators import indicators


def _readings(bars: pd.DataFrame) -> pd.DataFrame:
    """Restart cumulative flow and warm-up after each missing market hour."""
    bars = bars.assign(anchor=(bars.index.hour == 0).astype(int))
    missing = bars.close.isna()
    parts = [
        indicators(segment)
        for _, segment in bars.loc[~missing].groupby(missing.cumsum())
    ]
    return pd.concat(parts).reindex(bars.index)


def features(inputs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Columns identify the input market. Timestamps are decision closes."""
    spot = derivative_trial._frames(inputs)[6]
    perp = inputs["perp"]
    if not spot.index.equals(perp.index):
        raise ValueError("misaligned spot and perpetual markets")
    joint = spot.assign(
        spot_close=spot.close,
        perp_close=perp.close,
        spot_volume_usd=spot.quote_volume_usd,
        perp_volume_usd=perp.quote_volume_usd,
        spot_buy_usd=spot.buy_quote,
        perp_buy_usd=perp.buy_quote,
    )
    data = _readings(joint)
    # Select the full microstructure and positioning families, retaining
    # missing order books, liquidation feeds, options and dated futures.
    flow = data.loc[:, "cvd":"liquidation_usd_per_second"]
    positioning = data.loc[:, "funding_percentile":"spot_perp_cvd_divergence"]
    result = pd.concat(
        {
            "spot": flow,
            "perp": _readings(perp)[flow.columns],
            "positioning": positioning.assign(
                implied_realized_ratio=data.implied_realized_ratio
            ),
        },
        axis=1,
    )
    result.index = result.index + pd.Timedelta("1h")
    return result


def _ranks(data: pd.DataFrame) -> pd.DataFrame:
    """Cumulative series on opposite sides of a reset have different origins."""
    ranks = indicator_trial.trailing_ranks(data)
    keys = [("perp", "cvd"), ("positioning", "spot_perp_cvd_divergence")]
    missing = data[keys].isna().any(axis=1)
    for _, segment in data[keys].groupby(missing.cumsum()):
        ranks.loc[segment.index, keys] = indicator_trial.trailing_ranks(segment)
    return ranks


def evaluate(inputs: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Report even unavailable comparisons. Limit uncertainty to this family."""
    data = features(inputs)
    opens = inputs["spot"].open.copy()
    opens.index = data.index  # Same candle, indexed by its decision close.
    ranks = _ranks(data)
    rows, effects = [], {}
    for hours in indicator_trial.HORIZONS:
        move = indicator_trial.forward_moves(opens, hours)
        observed = data.loc[move.notna()].count()
        for market, name in data.columns:
            key = market, name
            row, effect = indicator_trial._contrast(
                ranks[key], move, int(observed[key])
            )
            if effect is not None:
                effects[len(rows)] = effect
            rows.append(
                {
                    "spot_outcome": derivative_trial.TICKER,
                    "input": market,
                    "indicator": name,
                    "hours": hours,
                    "block_hours": indicator_trial.BLOCK_DAYS,
                    **row,
                }
            )
    result = pd.DataFrame(rows)
    widths = (
        indicator_trial._bands(pd.DataFrame(effects))
        if effects
        else pd.Series(dtype=float)
    )
    result.loc[widths[widths.isna()].index, "status"] = "degenerate"
    spread = result.get("spread_pp", np.nan)
    result["simultaneous_low_pp"] = spread - widths
    result["simultaneous_high_pp"] = spread + widths
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    evaluate(derivative_trial.load(args.cache, flow=True)).to_csv(
        sys.stdout, index=False, float_format="%.8f"
    )
