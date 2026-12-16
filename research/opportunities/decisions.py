"""Explain point-in-time paper decisions. No orders, network, or broker state."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .indicators import indicators
from .models import predictions
from .replay import DEFAULT_COSTS, validate
from .signals import HEDGED, exposure, regimes


def explain(frame, strategy, *, costs=DEFAULT_COSTS, min_ratio=1.5, capital=10000):
    """Evaluate a one-bar trade with both costs and an optional observed depth cap.

    The next open begins a hypothetical one-bar position, re-evaluated every
    close. Live sizing and execution are deliberately outside this experiment.
    """
    validate(frame)
    if (
        strategy in HEDGED
        or not np.isfinite([min_ratio, capital]).all()
        or min_ratio < 1
        or capital <= 0
    ):
        raise ValueError(
            "require directional strategy, positive capital and cost multiple >=1"
        )
    target = exposure(frame)[strategy]
    candidates = target.gt(0)
    state = regimes(frame)
    features = indicators(frame)[
        ["efficiency_ratio", "atr_percentile", "price_zscore", "realized_vol"]
    ]
    buy, sell = costs.factors()
    payoff = frame.open.shift(-2) / frame.open.shift(-1) * sell / buy - 1
    fit = predictions(features, payoff.where(candidates), candidates=candidates)
    # Only a matured, non-overlapping trade can inform this pair of payoffs.
    history = payoff.where(candidates).shift(2)
    win = history.where(history > 0).expanding(5).mean()
    loss = history.where(history <= 0).expanding(5).mean()
    hurdle = buy / sell - 1
    gross = (1 + fit.expected_net) * buy / sell - 1
    allowed = state.isin(
        ["Strong uptrend", "Weak uptrend", "Expansion", "Sideways", "Compression"]
    )
    valid = (
        fit.probability.notna() & win.notna() & loss.notna() & fit.expected_net.notna()
    )
    capacity = 0.001 * frame.volume * frame.close / capital
    if "ask_depth" in frame:
        depth = frame.ask_depth.where(
            np.isfinite(frame.ask_depth) & (frame.ask_depth > 0), 0.0
        )
        capacity = np.minimum(capacity, 0.1 * depth / capital)
    shock = frame.close.pct_change().abs().gt(0.15)
    why = np.select(
        [
            target.isna(),
            ~candidates,
            ~allowed | shock,
            ~valid,
            capacity.le(0),
            ~gross.gt(hurdle * min_ratio),
        ],
        [
            "unavailable",
            "no signal",
            "regime or shock",
            "insufficient history",
            "no capacity",
            "below cost threshold",
        ],
        default="qualified for simulation",
    )
    weight = np.minimum(target, capacity).where(why == "qualified for simulation", 0.0)
    previous = weight.shift(fill_value=0.0)
    action = np.select(
        [
            (weight == 0) & (previous > 0),
            weight == 0,
            previous == 0,
            weight < previous,
            weight > previous,
        ],
        ["exit", "cash", "enter", "reduce", "increase"],
        default="hold",
    )
    return pd.DataFrame(
        {
            "strategy": strategy,
            "regime": state,
            "signal": target,
            "probability": fit.probability,
            "calibration_count": fit.n_calibration,
            "prior_mean_win": win,
            "prior_mean_loss": loss,
            "gross_estimate": gross,
            "breakeven_move": hurdle,
            "net_estimate": fit.expected_net,
            "horizon_bars": 1,
            "action": action,
            "reason": why,
            "weight": weight,
        },
        index=frame.index,
    )
