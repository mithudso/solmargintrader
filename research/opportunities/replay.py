"""Self-financing, long-only paper comparisons. Decisions use completed bars."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

EXITS = (
    "opposite",
    "profit",
    "atr",
    "chandelier",
    "time",
    "momentum",
    "vwap",
    "regime",
    "volatility",
    "partial",
    "equilibrium",
    "expectancy",
    "half_life",
    "drawdown",
)


@dataclass(frozen=True)
class Costs:
    """One-way bps. Additive charges on traded notional, as in the cash replay."""

    fee: float = 25
    slippage: float = 2
    half_spread: float = 0
    impact: float = 0

    def factors(self) -> tuple[float, float]:
        bps = np.asarray([self.fee, self.slippage, self.half_spread, self.impact])
        if not np.isfinite(bps).all() or min(bps) < 0 or sum(bps) >= 10000:
            raise ValueError("invalid one-way costs")
        charge = bps.sum() / 10000
        return 1 + charge, 1 - charge


DEFAULT_COSTS = Costs()


def validate(frame):
    ix = frame.index
    if (
        not isinstance(ix, pd.DatetimeIndex)
        or str(ix.tz) != "UTC"
        or len(ix) < 2
        or not ix.is_monotonic_increasing
        or not ix.is_unique
        or ix.hasnans
        or ix.to_series().diff().dropna().nunique() != 1
        or not frame.columns.is_unique
    ):
        raise ValueError("regular UTC bars required")
    p = frame[["open", "high", "low", "close", "volume"]].to_numpy(float)
    o, h, l, c, v = p.T
    if (
        not np.isfinite(p).all()
        or (l <= 0).any()
        or (v <= 0).any()
        or (l > np.minimum(o, c)).any()
        or (h < np.maximum(o, c)).any()
    ):
        raise ValueError("invalid OHLCV")


def estimate(frame, target, horizon=1, window=250, minimum=20):
    """Mean of matured open-to-open returns conditional on a past long target."""
    if not target.index.equals(frame.index) or horizon < 1:
        raise ValueError("check horizon and alignment")
    return (
        frame.open.pct_change(horizon, fill_method=None)
        .where(target.shift(horizon + 1) > 0)
        .rolling(window, min_periods=minimum)
        .mean()
    )


def exit_inputs(frame, features, states):
    """Entry-independent close-time fields. VWAP uses a bar-price approximation."""
    if not features.index.equals(frame.index) or not states.index.equals(frame.index):
        raise ValueError("exit inputs misaligned")
    return pd.DataFrame(
        {
            "atr": features.atr,
            "regime": states,
            "half": features.log_price_ou_half_life,
            "vwap": features.typical_price_vwap,
            "mean": frame.close.rolling(20).mean(),
            "momentum": frame.close.diff(5),
            "shock": features.atr_percentile,
            "peak": frame.high.rolling(22).max(),
        },
        index=frame.index,
    )


def replay(
    frame,
    target,
    *,
    policy="opposite",
    inputs=None,
    costs=DEFAULT_COSTS,
    delay=1,
    level=1.0,
    min_ratio=None,
    settle=True,
):
    """Signals expire on missing data. Supplemental exits can only reduce risk.

    A close-time exit queues cash at the next eligible open. It cannot re-enter
    until the original signal goes flat. No same-bar stop or target fill.
    Equity marks use closing prices, initial wealth 1. Settle sells at last close.
    """
    validate(frame)
    if (
        not target.index.equals(frame.index)
        or policy not in EXITS
        or not isinstance(delay, int)
        or isinstance(delay, bool)
        or delay < 1
        or not np.isfinite(level)
        or level <= 0
        or (min_ratio is not None and (not np.isfinite(min_ratio) or min_ratio <= 0))
    ):
        raise ValueError("invalid experiment")
    buy, sell = costs.factors()
    friction = buy / sell - 1
    weights = target.to_numpy(dtype=float, na_value=np.nan)
    if np.isinf(weights).any() or np.any((weights < 0) | (weights > 1)):
        raise ValueError("spot targets must be in [0,1]")
    n = len(frame)
    expected = (
        estimate(frame, target).to_numpy()
        if min_ratio or policy == "expectancy"
        else None
    )
    if policy not in ("opposite", "profit", "partial", "time", "drawdown"):
        if inputs is None or not inputs.index.equals(frame.index):
            raise ValueError("aligned exit inputs required")
        x = {k: inputs[k].to_numpy() for k in inputs}
    op, hi, cl = frame[["open", "high", "close"]].to_numpy(float).T
    cash = high_water = 1.0
    units = entry = peak = 0.0
    age = 0
    blocked = partial = False
    equity = np.empty(n)
    position = np.zeros(n)
    trades = np.zeros(n)
    orders = np.zeros(n)
    giveback = np.full(n, np.nan)
    lifetime = np.nan
    for i in range(n):
        w = orders[i - delay] if i >= delay else 0.0
        px = op[i]
        value = units * px
        # Solve for exact post-cost target fraction, including partial rebalances.
        gap = w * (cash + value) - value
        delta = gap / (1 + w * ((buy if gap >= 0 else sell) - 1))
        if w == 0:
            delta = -value
        if delta > 0:
            delta = min(delta, cash / buy)
        cash = max(0.0, cash - delta * (buy if delta >= 0 else sell))
        previous = units
        units = (value + delta) / px if w else 0.0
        trades[i] = abs(delta)
        if units and not previous:
            entry = peak = px
            age = 0
            if policy == "half_life":
                lifetime = x["half"][i - delay]
        if previous and not units:
            giveback[i] = max(0.0, peak - px) / entry
        if units:
            age += 1
            peak = max(peak, hi[i])
        if settle and i == n - 1 and units:
            trades[i] += units * cl[i]
            cash += units * cl[i] * sell
            giveback[i] = (peak - cl[i]) / entry
            units = 0.0
        equity[i] = cash + units * cl[i]
        position[i] = units * cl[i] / equity[i]
        high_water = max(high_water, equity[i])
        if not weights[i] > 0:
            blocked = partial = False
            continue
        if blocked:
            continue
        if min_ratio and not expected[i] > min_ratio * friction:
            continue
        if policy == "half_life" and not units and not x["half"][i] > 0:
            continue
        if units:
            p = cl[i]
            match policy:
                case "profit":
                    blocked = p >= entry * (1 + 0.04 * level)
                case "atr":
                    blocked = not p > peak - 2 * level * x["atr"][i]
                case "chandelier":
                    blocked = not p > x["peak"][i] - 3 * level * x["atr"][i]
                case "time":
                    blocked = age >= 12 * level
                case "momentum":
                    blocked = not x["momentum"][i] > 0
                case "vwap":
                    blocked = not p >= x["vwap"][i]
                case "regime":
                    blocked = x["regime"][i] not in (
                        "Strong uptrend",
                        "Weak uptrend",
                        "Expansion",
                    )
                case "volatility":
                    blocked = not x["shock"][i] < 0.95
                case "partial":
                    partial = partial or p >= entry * (1 + 0.03 * level)
                case "equilibrium":
                    blocked = not p < x["mean"][i]
                case "expectancy":
                    blocked = not expected[i] > friction
                case "half_life":
                    blocked = age >= lifetime * level
                case "drawdown":
                    blocked = equity[i] <= high_water * (1 - 0.10 * level)
        if not blocked:
            orders[i] = weights[i] * (0.5 if partial else 1.0)
    if not np.isfinite(equity).all() or (equity <= 0).any():
        raise ValueError("invalid paper wealth")
    return pd.DataFrame(
        {
            "equity": equity,
            "weight": position,
            "turnover": trades,
            "decision": orders,
            "giveback": giveback,
        },
        index=frame.index,
    )


def portfolio(panel, weights, costs=DEFAULT_COSTS, *, guarded=False, initial=10000):
    """Trade a spot basket using prior-close weights. Sales finance purchases.

    Optional protection uses historical cross-asset correlation, volatility,
    downside tail, volume, shock, drawdown and recent strategy performance.
    """
    if (
        not panel
        or set(panel) != set(weights)
        or not weights.columns.is_unique
        or not np.isfinite(initial)
        or initial <= 0
    ):
        raise ValueError("invalid panel")
    for f in panel.values():
        validate(f)
        if not f.index.equals(weights.index):
            raise ValueError("misaligned panel")
    if (
        np.isinf(weights.to_numpy(float)).any()
        or (weights < 0).any().any()
        or (weights.sum(axis=1) > 1 + 1e-10).any()
    ):
        raise ValueError("invalid basket exposure")
    buy, sell = costs.factors()

    def data(field):
        return np.column_stack([panel[k][field] for k in weights])

    op, cl, vol = data("open"), data("close"), data("volume")
    depth = np.column_stack(
        [
            panel[k]["ask_depth"].fillna(0).to_numpy(float)
            if "ask_depth" in panel[k]
            else np.full(len(weights), np.inf)
            for k in weights
        ]
    )
    if (depth < 0).any():
        raise ValueError("negative depth")
    r = cl[1:] / cl[:-1] - 1
    annual = pd.Timedelta("365D") / (weights.index[1] - weights.index[0])
    cash = peak = initial
    w = weights.fillna(0.0).to_numpy(float)
    units = np.zeros(len(panel))
    target = units.copy()
    equity = np.zeros(len(w))
    exposure = np.zeros(len(w))
    for i in range(len(w)):
        values = units * op[i]
        change = target * (cash + sum(values)) - values
        sales = np.maximum(-change, 0.0)
        cash += sales.sum() * sell
        purchases = np.maximum(change, 0.0)
        if purchases.sum() * buy > cash:
            purchases *= cash / (purchases.sum() * buy)
        cash = max(0.0, cash - purchases.sum() * buy)
        units = (values - sales + purchases) / op[i]
        marked = units @ cl[i]
        nav = cash + marked
        if i == len(w) - 1:
            nav = cash + marked * sell
        peak = max(nav, peak)
        equity[i] = nav / initial
        exposure[i] = marked / nav if i < len(w) - 1 else 0.0
        target = w[i].copy()
        if guarded and target.any():
            if i < 60 or np.max(abs(r[i - 1])) > 0.15:
                target *= 0
                continue
            history = r[i - 60 : i]
            # Risk contribution grows together for highly correlated assets.
            basket = history @ target
            risk = basket.std() * np.sqrt(annual)
            tail = -np.sort(basket)[:3].mean()
            scale = min(1.0, 0.30 / max(1e-10, risk), 0.04 / max(1e-10, tail))
            if nav < 0.9 * peak:
                scale *= 0.5
            if nav < 0.8 * peak or nav < 0.92 * initial * equity[i - 30]:
                scale = 0.0
            target = np.minimum(
                scale * target, np.minimum(0.001 * vol[i] * cl[i], 0.1 * depth[i]) / nav
            )
    return pd.DataFrame({"equity": equity, "weight": exposure}, index=weights.index)
