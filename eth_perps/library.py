"""Offline daily strategy directions. A close at i may only trade at i+1.

The paper book applies its own common stake, fees and exit overlays. Here a
positive fractional allocation supplies long direction, never an instruction
to increase collateral. Zero means cash, including the TV long/cash ports.
"""

import numpy as np

from backtester.core.strategies import REGISTRY
from backtester.core.types import BarWindow, validate_bar_arrays
from research.opportunities import kraken_tv_builtins as tv

from .bars import DAY
from .signals import _TICKS

# Describe the registered defaults, whose on_bar implementations remain the
# only source of decisions. "While" means exit on loss of the condition.
_RULES = {
    "buy_and_hold": (
        "Buy and hold",
        "Buy at the first eligible open and hold indefinitely.",
    ),
    "ma_crossover": ("SMA crossover", "Long while SMA 20 exceeds SMA 50."),
    "rsi": ("RSI reversion", "Buy below Wilder RSI 14 of 30. Exit above 50."),
    "breakout": (
        "Donchian breakout",
        "Buy above the preceding 20 highs. Exit below the preceding 10 lows.",
    ),
    "macd": ("MACD crossover", "Long while MACD 12/26 exceeds its 9-day signal."),
    "bb_reversion": (
        "Bollinger reversion",
        "Buy below the lower 20-day, 2-deviation band. Exit above the mean.",
    ),
    "bb_breakout": (
        "Bollinger breakout",
        "Buy above the upper 20-day, 2-deviation band. Exit below the mean.",
    ),
    "keltner": (
        "Keltner breakout",
        "Buy above EMA 20 plus twice ATR 14. Exit below EMA 20.",
    ),
    "ts_momentum": (
        "Time-series momentum",
        "Long while the 60-day price return is positive.",
    ),
    "stochastic": (
        "Stochastic recovery",
        "Buy when 14-day %K is below 20 and above 3-day %D. Exit above 80 on %K.",
    ),
    "vwap_reversion": (
        "VWAP reversion",
        "Buy more than 2% below 20-day VWAP. Exit at or above VWAP.",
    ),
    "obv_trend": (
        "OBV trend",
        "Long while on-balance volume exceeds its 20-day average.",
    ),
    "zscore": (
        "Z-score reversion",
        "Buy at a 20-day z-score of −2 or lower. Exit at zero or higher.",
    ),
    "sma_regime": ("SMA regime", "Long while the close exceeds SMA 200."),
    "voltarget": ("Volatility-targeted trend", "Long while the close exceeds SMA 100."),
    "grid": ("Grid exposure", "Long while the close is below SMA 50."),
    "dual_momentum": (
        "Dual momentum",
        "Long while yesterday's close exceeds the close 12 days ago.",
    ),
    "adx_trend": ("ADX trend", "Long while ADX 14 exceeds 25 and +DI exceeds −DI."),
    "ma_ribbon": (
        "SMA ribbon",
        "Long while any faster SMA exceeds its next slower neighbor in the 10/20/30/40/50 ribbon.",
    ),
    "ichimoku": (
        "Ichimoku cloud",
        "Long while the close is above both 9/26/52 cloud spans projected 26 days ago.",
    ),
    "ou_reversion": (
        "OU reversion",
        "Buy at a 20-day z-score ≤ −2 with a 250-day estimated half-life ≤ 30 days. Exit at z ≥ 0, after 2.5 half-lives or on a failed fit.",
    ),
    "hurst_switch": (
        "Hurst regime",
        "Long while Hurst 250/5 exceeds 0.55 above SMA 50 or falls below 0.45 with 20-day z ≤ −2.",
    ),
    "vol_regime": (
        "Volatility regime",
        "Long while above SMA 100 with 20-day volatility at or below its median in the 250-day window.",
    ),
    "atr_sized": ("ATR-sized trend", "Long while above SMA 100 with positive ATR 14."),
    "garch_voltarget": (
        "GARCH trend",
        "Long while above SMA 100 with valid EWMA volatility.",
    ),
    "dca": (
        "Periodic accumulation",
        "Buy on the first installment and hold indefinitely.",
    ),
    "ema_crossover": ("EMA crossover", "Long while EMA 50 exceeds EMA 200."),
    "ppo": ("PPO crossover", "Long while PPO 12/26 exceeds its 9-day signal."),
    "fib_retracement": (
        "Fibonacci retracement",
        "Buy a rising close in the 38.2–78.6% retracement of a 60-day upswing. Exit at the prior peak or below 78.6%.",
    ),
    "swing_confluence": (
        "Swing breakout",
        "Buy above the prior 20 highs with at least two confirmations from SMA 50, MACD, RSI and OBV. Exit below the prior 10 lows.",
    ),
    "trigger_trade": (
        "RSI and band trigger",
        "Buy when RSI 14 is below 30 and the low touches or crosses the lower 20-day, 2-deviation band. Exit after three bars.",
    ),
}
_VARIABLE = {"voltarget", "grid", "ma_ribbon", "atr_sized", "garch_voltarget", "dca"}
_COLUMNS = ("ts", "open", "high", "low", "close", "volume")


def _arrays(rows):
    data = validate_bar_arrays(
        dict(zip(_COLUMNS, zip(*rows, strict=True), strict=True)), "1d"
    )
    if data["ts"][0] % DAY:
        raise ValueError("bars must begin at UTC midnight")
    return [data[k] for k in _COLUMNS]


def _registered(arrays):
    count = len(arrays[0])
    result, active = {}, []
    for key, build in REGISTRY.items():
        strategy = build()
        if key.startswith("lev_"):
            title = f"MACD · {key[4:]} leverage tier"
            rule = _RULES["macd"][1] + " MACD alias normalized to 10×."
        else:
            title, rule = _RULES[key]
        if key in _VARIABLE:
            rule += " Positive allocations use the common 10× position size."
        record = {"title": title, "rule": rule}
        result["core." + key] = record
        start = strategy.warmup_bars()
        if start >= count:
            record["reason"] = f"Requires {start + 1} daily candles."
        else:
            record["target"] = [0] * count
            active.append((strategy, start, record["target"]))

    for i in range(count):
        window = BarWindow(*arrays, i)
        for strategy, start, target in active:
            if i >= start:
                weight = strategy.on_bar(window)
                if not np.isfinite(weight):
                    raise ValueError("nonfinite strategy weight")
                target[i] = int(np.sign(weight))
    return result


def _aligned(symbol, arrays, peers):
    ts = arrays[0]
    aligned = {}
    for name in tv.PEER_MARKETS:
        if name == symbol:
            aligned[name] = np.column_stack(arrays[1:])
        elif name in peers:
            rows = [r for r in peers[name] if ts[0] <= r.time <= ts[-1]]
            if len(rows) == len(ts):
                other = _arrays(rows)
                if np.array_equal(other[0], ts):
                    aligned[name] = np.column_stack(other[1:])
    return aligned


def collect(symbol, rows, *, peers=None):
    """Return the registry and daily TradingView catalog on one UTC calendar."""
    if symbol not in _TICKS:
        raise ValueError("unknown Kraken tick")
    arrays = _arrays(rows)
    result = _registered(arrays)
    bars = np.column_stack(arrays[1:])
    aligned = _aligned(symbol, arrays, peers or {})
    complete = len(aligned) == len(tv.PEER_MARKETS)
    studies = list(
        tv.signals(
            symbol,
            bars,
            int(arrays[0][0]),
            tick_usd=1 / _TICKS[symbol],
            peers=aligned if complete else None,
        )
    )
    if not complete:
        result["tv.advance_decline"] = {
            "title": "Advance/Decline",
            "rule": "Long when ten-day advances exceed declines.",
            "reason": "Requires all ten original Kraken breadth markets.",
        }
        benchmark = "ETH" if symbol == "BTC" else "BTC"
        if benchmark in aligned:
            studies.extend(
                tv._record(*row)
                for row in tv._benchmark(arrays[4], aligned[benchmark][:, 3])
            )
        else:
            for key, title in (
                ("correlation_coefficient", "Correlation Coefficient"),
                ("correlation_log", "Correlation - Log"),
                ("ratio", "Ratio"),
                ("spread", "Spread"),
                ("compare", "Compare"),
            ):
                result["tv." + key] = {
                    "title": title,
                    "rule": "Compare the coin to its benchmark.",
                    "reason": f"Requires aligned daily {benchmark} prices.",
                }

    for study in studies:
        key = "tv." + study["id"].removeprefix("tv_builtin_")
        target = study["target"]
        if (
            key in result
            or target.shape != (len(rows),)
            or not np.isin(target, [0, 1]).all()
        ):
            raise ValueError("duplicate study or invalid direction")
        result[key] = {
            "title": study["title"],
            "rule": study["rule"],
            "target": target.tolist(),
        }
    return result
