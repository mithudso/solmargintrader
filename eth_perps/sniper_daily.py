"""Closed daily Sniper directions from Kraken USD bars for the paper study.

Replay the canonical filters, not the extension's intraday trade calls.
Positive spot weights become long permission for the next open. The portfolio
owns sizing and exits. Cash, warm-up and undefined closes never permit entry.
"""

import pandas as pd

from research.opportunities import signals, sniper, sniper_v2
from research.opportunities.btc_rules import _daily
from research.opportunities.replay import validate

from .bars import DAY, Bar

_RULES = {
    1: (
        "Enter on strong or expanding momentum above a rising 20-day mean, a weak "
        "uptrend dip that turns up, a sideways z-score below -1, or a 12-day high "
        "after compression outside risk-off regimes."
    ),
    5: "Hold a top-three strength rank while panel participation exceeds 50%.",
    8: (
        "Buy a downward cross of -1.5 z on a stable 90-day log-price fit with "
        "efficiency below 0.5. Exit at the mean, lost stability, efficiency above "
        "0.6 or twice the entry half-life."
    ),
    15: (
        "Hold above a rising 20-day mean when 20-day volatility is positive and "
        "below its prior 60-day 90th percentile."
    ),
    16: (
        "Hold when BTC declines over five days and panel participation rises "
        "more than 10 percentage points to above 50%."
    ),
    17: "Buy a cross above volume-weighted closes anchored at the start or latest 20-day low.",
    23: "Hold a top-two sector rank while panel participation exceeds 50%.",
    "v2": (
        "Require seven BTC closes above a rising 200-day mean, at least three "
        "of five peers above their 50-day means, no local risk-off regime and "
        "a positive local trend or regime target."
    ),
    "btc200": "With valid Sniper v2 inputs, hold while BTC closes above its 200-day mean.",
}


def _frame(rows):
    frame = pd.DataFrame.from_records(rows, columns=Bar._fields)
    frame.index = pd.to_datetime(frame.pop("time"), unit="s", utc=True)
    _daily(frame.index)
    validate(frame)
    return frame


def _panel(symbol, rows, peers):
    """Clip the fixed peer panel to the listed asset's exact calendar."""
    market = {symbol: _frame(rows)}
    missing = []
    for name in sniper.PANEL:
        if name == symbol:
            continue
        aligned = [
            b for b in peers.get(name, ()) if rows[0].time <= b.time <= rows[-1].time
        ]
        if len(aligned) != len(rows) or any(
            b.time != row.time for b, row in zip(aligned, rows, strict=True)
        ):
            missing.append(name)
            continue
        market[name] = _frame(aligned)
    return market, missing


def _record(number, name, weights, reason):
    row = {"title": name, "rule": _RULES.get(number, name)}
    if reason:
        row["reason"] = reason
    elif weights is None or not weights.notna().any():
        row["reason"] = "Insufficient daily history or undefined signal."
    else:
        if not weights.dropna().between(0, 1).all():
            raise ValueError("invalid Sniper spot weight")
        row["target"] = weights.gt(0).astype(int).tolist()
    return row


def collect(
    symbol: str, rows: list[Bar], peers: dict[str, list[Bar]]
) -> dict[str, dict]:
    """Inventory all 25 rules plus the v2 and BTC 200 daily controls."""
    market, missing = _panel(symbol, rows, peers)
    gap = "Missing aligned daily peers " + ", ".join(missing) if missing else None
    _, targets = sniper._targets(symbol, DAY, market)
    result = {}
    for number, name in enumerate(signals.STRATEGIES, 1):
        reason = None
        if number not in _RULES:
            reason = sniper._unavailable(number, name, DAY)
        elif number in (5, 23) and symbol not in sniper.PANEL:
            reason = "Rotation covers only the BTC, ETH, SOL, LTC and LINK panel."
        elif number in (1, 5, 16, 23):
            # Avoid silently substituting the price-only regime on peer loss.
            reason = gap
        result[f"sniper.{number}"] = _record(number, name, targets[name], reason)

    v2 = control = None
    if not missing:
        feature = sniper_v2.daily_features(symbol, market)
        v2 = feature.target
        control = feature.gap.gt(0).astype(float).where(v2.notna())
    result["sniper.v2"] = _record("v2", "Sniper v2", v2, gap)
    result["sniper.btc200"] = _record("btc200", "BTC 200 control", control, gap)
    return result
