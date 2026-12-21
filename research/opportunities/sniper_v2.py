"""Causal spot filter for Sniper. No orders, credentials or fitted thresholds."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import signals
from .btc_rules import _daily
from .daily_signals import _stress_gap
from .regime_inversion import regimes
from .replay import validate
from .sniper_market import PANEL

DAY = 86400
STEPS = (300, 3600, DAY)
RISK_OFF = ("Panic", "Strong downtrend", "Distribution")


def _check(bars: pd.DataFrame, step: int, end: int | None = None) -> None:
    validate(bars)
    if (bars.index[1] - bars.index[0]).total_seconds() != step:
        raise ValueError("wrong interval")
    if end is not None and bars.index[-1] != pd.Timestamp(
        end - step, unit="s", tz="UTC"
    ):
        raise ValueError("missing latest completed bar")


def daily_features(asset: str, daily: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """All rolling and cross-sectional inputs end at the same UTC close."""
    if not set(PANEL).union({asset}) <= daily.keys():
        raise ValueError("incomplete daily panel")
    bars = daily[asset]
    _daily(bars.index)
    for symbol in set(PANEL).union({asset}):
        _check(daily[symbol], DAY)
        if not daily[symbol].index.equals(bars.index):
            raise ValueError("daily calendars differ")

    closes = pd.DataFrame({s: daily[s].close for s in PANEL})
    breadth = (closes > closes.rolling(50).mean()).sum(axis=1)
    btc = closes.BTC
    mean = btc.rolling(200).mean()
    state = regimes(btc).regime
    c = bars.close
    local = bars.assign(btc_close=btc, breadth=breadth / len(PANEL))
    rules = signals.exposure(local)
    regime = signals.regimes(local)
    trend = rules[signals.STRATEGIES[14]]
    switch = rules[signals.STRATEGIES[0]]
    volatility = c.pct_change(fill_method=None).rolling(20).std() * math.sqrt(365)
    ceiling = (0.30 / volatility.where(volatility > 0)).clip(upper=1)
    # The switch and trend share inputs. Treat them as alternatives, never
    # count agreement as two independent statistical votes.
    support = trend.gt(0) | switch.gt(0)
    risk = (state == 1) & (breadth >= 3) & ~regime.isin(RISK_OFF)
    ready = (
        state.notna()
        & trend.notna()
        & switch.notna()
        & regime.notna()
        & ceiling.notna()
        # The traded asset need not be in PANEL (e.g. ZEC). A move at the
        # leading edge of the return window can leave volatility positive even
        # with all 20 current closes identical.
        & (c.rolling(20).max() > c.rolling(20).min())
        & (closes.rolling(20).max() > closes.rolling(20).min()).all(axis=1)
    )
    return pd.DataFrame(
        {
            "btc": state,
            "gap": (btc / mean - 1) * 100,
            "stress": _stress_gap(btc, mean) * 100,
            "breadth": breadth,
            "regime": regime,
            "trend": trend,
            "switch": switch,
            "volatility": volatility * 100,
            "cap": ceiling,
            "risk": risk,
            "support": support,
            "target": ceiling.where(risk & support, 0.0).where(ready),
        }
    )


def _leaders(daily: dict[str, pd.DataFrame]) -> list[dict]:
    """Leadership is descriptive relative strength, never a causal forecast."""
    rows = []
    for symbol in PANEL:
        c = daily[symbol].close
        rows.append(
            {
                "asset": symbol,
                "above": bool(c.iloc[-1] > c.tail(50).mean()),
                **{
                    k: float((c.iloc[-1] / c.iloc[-n - 1] - 1) * 100)
                    for k, n in (("day", 1), ("week", 7), ("month", 30))
                },
            }
        )
    return sorted(rows, key=lambda x: (-x["week"], x["asset"]))


def snapshot(
    asset: str,
    step: int,
    market: dict[str, pd.DataFrame],
    daily: dict[str, pd.DataFrame],
    as_of: int,
) -> dict:
    """Closed interval and most recent completed day. Missing inputs cannot vote."""
    if (
        step not in STEPS
        or type(as_of) is not int
        or as_of <= 0
        or as_of % step
        or asset not in market
        or "BTC" not in market
        or asset not in daily
    ):
        raise ValueError("missing market or invalid close")
    day = as_of // DAY * DAY
    _check(daily[asset], DAY, day)
    if len(daily[asset]) < 220:
        raise ValueError("need 220 daily bars")
    bars = market[asset]
    for symbol in {asset, "BTC"}:
        _check(market[symbol], step, as_of)
        if len(market[symbol]) < 100:
            raise ValueError("insufficient pulse history")
        if market[symbol].close.tail(20).nunique() < 2:
            raise ValueError("flat signal interval")
    if step == DAY and any(not daily[s].equals(market[s]) for s in (asset, "BTC")):
        raise ValueError("inconsistent daily inputs")
    d = daily_features(asset, daily).iloc[-1]
    if not np.isfinite(d.target):
        raise ValueError("unavailable daily state")
    c = bars.close
    delta = c.diff()
    gains = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    movement = delta.abs().ewm(alpha=1 / 14, adjust=False).mean()
    if movement.iloc[-1] <= 0:
        raise ValueError("flat signal interval")
    rsi = float(100 * gains.iloc[-1] / movement.iloc[-1])
    tr = np.maximum(bars.high, c.shift()) - np.minimum(bars.low, c.shift())
    atr = float(100 * tr.tail(14).mean() / c.iloc[-1])
    volume = float(bars.volume.iloc[-1] / bars.volume.iloc[-21:-1].median())
    breakout = False
    if step == 3600:
        joined = bars.assign(btc_close=market["BTC"].close)
        compression = signals.exposure(joined)[signals.STRATEGIES[1]].iloc[-1]
        if pd.isna(compression):
            raise ValueError("hourly compression unavailable")
        breakout = bool(compression > 0)
    # Faster horizons can veto daily exposure. A live compression breakout
    # can substitute for local trend but cannot override broad risk controls.
    pulse = step == DAY or bool(c.iloc[-1] > c.tail(20).mean())
    checks = [
        (d.btc == 1, "BTC trend unconfirmed"),
        (d.breadth >= 3, "Fewer than three markets above their 50-day mean"),
        (d.regime not in RISK_OFF, "Local risk-off regime"),
        (d.support or breakout, "No trend, regime or breakout entry"),
        (pulse, "Below the interval mean"),
    ]
    reasons = [label for passed, label in checks if not passed]
    metrics = {
        "rsi": rsi,
        "atr": atr,
        "volume": volume,
        "volatility": float(d.volatility),
        "gap": float(d.gap),
        "stress": float(d.stress),
        "price": float(c.iloc[-1]),
    }
    if not all(math.isfinite(x) for x in metrics.values()):
        raise ValueError("undefined indicators")
    return {
        "version": 2,
        "asset": asset,
        "step": step,
        "as_of": as_of,
        "day": day,
        "status": "cash" if reasons else "long",
        "reason": " · ".join(reasons)
        if reasons
        else "Broad trend and local entry confirmed",
        "weight": 0.0 if reasons else float(d.cap),
        "btc": int(d.btc),
        "breadth": int(d.breadth),
        "regime": str(d.regime),
        "trend": bool(d.trend > 0),
        "switch": bool(d.switch > 0),
        "breakout": breakout,
        "pulse": pulse,
        "metrics": metrics,
        "leaders": _leaders(daily),
    }
