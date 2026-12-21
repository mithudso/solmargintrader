"""Close-confirmed long/cash adaptations of TradingView built-ins for Kraken.

The eight order generators have independent source-port contracts. Their simulated
fills determine direction only. The spot account can't act until the following
bar. Indicator rules are explicit research choices based on daily OHLCV, not
claims of platform defaults or parity with an author's Pine implementation.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from backtester.core import scorecard as sc
from backtester.core.scorecard import ema, prior, rolling_max, rolling_min, rstd, sma
from research.pine_bar_emulator import Bar, simulate
from research.tradingview_pivot_reversal import pivot_intents
from research.tradingview_sar import sar_intents
from research.tv_channel_breakout_intents import channel_breakout_intents
from research.tv_momentum_intents import momentum_intents
from research.tv_price_channel_intents import price_channel_intents
from research.tv_single_ma import SingleMovingAverage
from research.tv_two_ma import TwoMovingAverages
from research.tv_volty_close_intents import volty_close_intents

DAY = 86400
# Original study membership stays fixed when scoring other symbols.
PEER_MARKETS = ("ADA", "BCH", "BTC", "DOT", "ETH", "LINK", "LTC", "SOL", "XRP", "ZEC")
CATALOG = (
    Path(__file__).resolve().parents[1] / "json" / "tradingview-card-coverage.json"
)


def __getattr__(name):
    # Preserve the original public study terms without loading the Kraken
    # maker-study pipeline into callers that supply their own price tick.
    if name == "TERMS":
        from .kraken_grid_plan import TERMS

        return TERMS
    raise AttributeError(name)


@cache
def _links():
    rows = json.loads(CATALOG.read_bytes())["rows"]
    return {r["publication_id"]: r["url"] for r in rows if r["kind"] == "support"}


def _orders(bars, tick, sar):
    """Preserve source ordering, including same-bar reversals in the emulator."""
    single, double = SingleMovingAverage(), TwoMovingAverages()

    def direction(intents):
        fills = simulate(bars, intents, step_seconds=DAY, default_qty=1)["fills"]
        changes = np.zeros(len(bars), dtype=np.int8)
        for event in fills:
            if event["event"] == "open":
                changes[(event["timestamp"] - bars[0].timestamp) // DAY] = event["side"]
        # A short reversal liquidates a spot long. Neither the source price nor
        # the one-unit quantity enters the independently costed spot ledger.
        last = np.maximum.accumulate(np.where(changes != 0, np.arange(len(bars)), 0))
        return changes[last] > 0

    yield (
        "MovingAvg Cross",
        43000599885,
        "v31 market entries on the first close above or below SMA 9",
        direction([single.on_close(x.close) for x in bars]),
    )
    yield (
        "MovingAvg2Line Cross",
        43000599886,
        "v31 market entries when SMA 9 crosses SMA 18",
        direction([double.on_close(x.close) for x in bars]),
    )
    yield (
        "Parabolic SAR Strategy",
        43000645065,
        "v33 reversal stops at next SAR using 0.02 start, 0.02 increment and 0.2 cap",
        direction(sar),
    )
    yield (
        "Pivot Reversal Strategy",
        43000594526,
        "v33 stops one tick beyond strict pivots confirmed by four left and two right bars",
        direction(pivot_intents(bars, step_seconds=DAY, tick_size=tick, ties="strict")),
    )
    momentum, price, channel, volty = [], [], [], []
    close, high, low = [], [], []
    for bar in bars:
        close.append(bar.close)
        high.append(bar.high)
        low.append(bar.low)
        momentum.append(momentum_intents(close, bar.high, bar.low, tick))
        price.append(price_channel_intents(close, high, low))
        channel.append(channel_breakout_intents(close, high, low, tick))
        volty.append(volty_close_intents(close, high, low))
    yield (
        "Momentum Strategy",
        43000599883,
        "v29 stops one tick beyond the bar when 12-day momentum and its change agree",
        direction(momentum),
    )
    yield (
        "Price Channel Strategy",
        43000601862,
        "v29 stops at the trailing 20-day high and low",
        direction(price),
    )
    yield (
        "Channel BreakOut Strategy",
        43000599828,
        "v29 stops one tick beyond the trailing five-day extremes",
        direction(channel),
    )
    yield (
        "Volty Expan Close Strategy",
        43000599890,
        "v30 stops 0.75 times five-day mean true range above and below the close",
        direction(volty),
    )


def _ratio(numerator, denominator):
    with np.errstate(invalid="ignore", divide="ignore"):
        value = numerator / denominator
    return np.where(np.isfinite(value), value, np.nan)


def _weighted(x, weights):
    """Trailing FIR with weights ordered oldest to newest."""
    w = np.asarray(weights, dtype=float)
    out = np.full(len(x), np.nan)
    if len(x) >= len(w):
        out[len(w) - 1 :] = np.convolve(x, w[::-1] / w.sum(), mode="valid")
    return out


def _wma(x, n):
    return _weighted(x, np.arange(1, n + 1))


def _regression(c, n):
    x = np.arange(n) - (n - 1) / 2
    mean = sma(c, n)
    slope = np.full(len(c), np.nan)
    error = np.full(len(c), np.nan)
    if len(c) >= n:
        slope[n - 1 :] = np.convolve(c, x[::-1], mode="valid") / (x @ x)
        # Direct residuals avoid cancellation on straight-line windows.
        windows = np.lib.stride_tricks.sliding_window_view(c, n)
        residual = windows - mean[n - 1 :, None] - slope[n - 1 :, None] * x
        error[n - 1 :] = np.sqrt((residual**2).sum(axis=1) / (n - 2))
    return mean + slope * x[-1], slope, error


def _averages(b):
    c = b.close
    e = ema(c, 9)
    second = ema(e, 9)
    yield "Moving Average", 43000696841, "close exceeds SMA 9", c > sma(c, 9)
    yield "Moving Average Exponential", 43000592270, "close exceeds EMA 9", c > e
    yield (
        "Moving Average Weighted",
        43000594680,
        "close exceeds linearly weighted MA 9",
        c > _wma(c, 9),
    )
    yield (
        "Smoothed Moving Average",
        43000591343,
        "close exceeds Wilder average 7",
        c > sc.wilder(c, 7),
    )
    yield "Double EMA", 43000589132, "close exceeds DEMA 9", c > 2 * e - second
    yield (
        "Triple EMA",
        43000591346,
        "close exceeds TEMA 9",
        c > 3 * e - 3 * second + ema(second, 9),
    )
    yield (
        "Hull Moving Average",
        43000589149,
        "close exceeds WMA 3 of twice WMA 4 less WMA 9",
        c > _wma(2 * _wma(c, 4) - _wma(c, 9), 3),
    )
    gaussian = np.exp(-0.5 * ((np.arange(9) - 0.85 * 8) / 1.5) ** 2)
    yield (
        "Arnaud Legoux Moving Average",
        43000594683,
        "close exceeds ALMA 9 with offset 0.85 and sigma 6",
        c > _weighted(c, gaussian),
    )
    yield (
        "Moving Average Hamming",
        None,
        "close exceeds a ten-day Hamming-weighted average",
        c > _weighted(c, np.hamming(10)),
    )
    yield "EMA Cross", None, "EMA 9 exceeds EMA 26", e > ema(c, 26)
    yield "MA Cross", 43000599879, "SMA 9 exceeds SMA 26", sma(c, 9) > sma(c, 26)
    yield "MA with EMA Cross", None, "EMA 10 exceeds SMA 10", ema(c, 10) > sma(c, 10)
    stack = np.ones(len(c), dtype=bool)
    last = sma(c, 14)
    for period, name in (
        (21, "Double"),
        (35, "Triple"),
        (50, None),
        (100, None),
        (200, "Multiple"),
    ):
        current = sma(c, period)
        stack = stack & (last > current)
        if name:
            periods = {21: "14/21", 35: "14/21/35", 200: "14/21/35/50/100/200"}
            yield (
                "Moving Average " + name,
                None,
                f"SMAs {periods[period]} descend from fastest to slowest",
                stack,
            )
        last = current
    fast = np.minimum.reduce([ema(c, n) for n in (3, 5, 8, 10, 12, 15)])
    slow = np.maximum.reduce([ema(c, n) for n in (30, 35, 40, 45, 50, 60)])
    yield (
        "Guppy Multiple Moving Average",
        None,
        "all EMAs 3/5/8/10/12/15 exceed every EMA 30/35/40/45/50/60",
        fast > slow,
    )
    yield (
        "Moving Average Channel",
        None,
        "close exceeds SMA 20 of daily highs",
        c > sma(b.high, 20),
    )
    yield (
        "VWMA",
        43000592293,
        "close exceeds 20-day volume weighted mean close",
        c > _ratio(sma(c * b.volume, 20), sma(b.volume, 20)),
    )
    for name, x in (
        ("Average Price", (b.open + b.high + b.low + c) / 4),
        ("Median Price", (b.high + b.low) / 2),
        ("Typical Price", (b.high + b.low + c) / 3),
    ):
        yield name, None, f"{name} exceeds its own SMA 20", x > sma(x, 20)
    mid = (b.high + b.low) / 2
    jaw, teeth, lips = (
        prior(sc.wilder(mid, n), k) for n, k in ((21, 8), (13, 5), (8, 3))
    )
    yield (
        "Williams Alligator",
        43000592305,
        "median-price Wilder lines 8/13/21 delayed 3/5/8 days descend from fastest to slowest",
        (lips > teeth) & (teeth > jaw),
    )
    fit, slope, error = _regression(c, 14)
    yield (
        "Linear Regression Slope",
        43000644936,
        "14-day regression slope is positive",
        slope > 0,
    )
    yield (
        "Standard Error",
        None,
        "14-day residual standard error shrinks while slope is positive",
        (slope > 0) & (error < prior(error)),
    )
    fit, _, error = _regression(c, 21)
    yield (
        "Standard Error Bands",
        None,
        "close exceeds 21-day fitted endpoint plus two residual standard errors",
        c > fit + 2 * error,
    )
    yield (
        "Least Squares Moving Average",
        43000599877,
        "close exceeds 25-day fitted endpoint",
        c > _regression(c, 25)[0],
    )
    yield (
        "Linear Regression Curve",
        43000644936,
        "close exceeds nine-day fitted endpoint",
        c > _regression(c, 9)[0],
    )


def _stateful(b):
    """Recurrences start from the first close and retain no cross-pair state."""
    c = b.close
    eff = _ratio(np.abs(c - prior(c, 10)), 10 * sma(np.abs(c - prior(c)), 10))
    adaptive = c.copy()
    dynamic = c.copy()
    for i in range(1, len(c)):
        ratio = eff[i] if np.isfinite(eff[i]) else 0
        prev = adaptive[i - 1]
        adaptive[i] = prev + (ratio * (2 / 3 - 2 / 31) + 2 / 31) ** 2 * (c[i] - prev)
        prev = dynamic[i - 1]
        dynamic[i] = prev + (c[i] - prev) / (14 * (c[i] / prev) ** 4)
    yield (
        "Moving Average Adaptive",
        43000773012,
        "close exceeds Kaufman adaptive MA 10 with 2/30 smoothing limits after ten days",
        (c > adaptive) & np.isfinite(eff),
    )
    yield (
        "McGinley Dynamic",
        43000589175,
        "close exceeds the McGinley line using denominator 14 times the fourth power of the price ratio",
        c > dynamic,
    )
    mid = (b.high + b.low) / 2
    hi, lo = rolling_max(mid, 9), rolling_min(mid, 9)
    scaled = 2 * _ratio(mid - lo, hi - lo) - 1
    fisher = np.full(len(c), np.nan)
    state = previous = 0.0
    for i, x in enumerate(scaled):
        if np.isfinite(x):
            state = np.clip(0.33 * x + 0.67 * state, -0.999, 0.999)
            previous = np.arctanh(state) + 0.5 * previous
            fisher[i] = previous
    yield (
        "Fisher Transform",
        43000589141,
        "nine-day Fisher transform of median price rises from its prior value",
        fisher > prior(fisher),
    )
    spread = 3 * sc.atr(b, 10)
    bull = np.zeros(len(c), dtype=bool)
    upper = mid + spread
    lower = mid - spread
    for i in range(10, len(c)):
        if c[i - 1] <= upper[i - 1]:
            upper[i] = min(upper[i], upper[i - 1])
        if c[i - 1] >= lower[i - 1]:
            lower[i] = max(lower[i], lower[i - 1])
        bull[i] = c[i] >= lower[i] if bull[i - 1] else c[i] > upper[i]
    yield (
        "SuperTrend",
        43000634738,
        "the SuperTrend regime is bullish using ATR 10 and multiplier 3, starting bearish",
        bull,
    )
    # A fractal is knowable two full bars after its center, never on that center.
    bullish = np.zeros(len(c), dtype=bool)
    for i in range(4, len(c)):
        is_low = b.low[i - 2] < min(b.low[i - 4], b.low[i - 3], b.low[i - 1], b.low[i])
        is_high = b.high[i - 2] > max(
            b.high[i - 4], b.high[i - 3], b.high[i - 1], b.high[i]
        )
        bullish[i] = not is_high and (is_low or bullish[i - 1])
    yield (
        "Williams Fractal",
        43000591663,
        "the last confirmed five-bar fractal is a low, waiting two bars and giving a simultaneous high priority",
        bullish,
    )


def _momentum(b):
    c = b.close
    high, low = b.high, b.low
    mid = (high + low) / 2
    hi, lo = rolling_max(high, 14), rolling_min(low, 14)
    d = c - prior(c)
    awesome = sma(mid, 5) - sma(mid, 34)
    yield (
        "Awesome Oscillator",
        43000501826,
        "median-price SMA 5 exceeds SMA 34",
        awesome > 0,
    )
    yield (
        "Accelerator Oscillator",
        None,
        "Awesome Oscillator exceeds its own SMA 5",
        awesome > sma(awesome, 5),
    )
    yield (
        "Momentum",
        43000589187,
        "ten-day change in close is positive",
        c > prior(c, 10),
    )
    yield (
        "Rate Of Change",
        43000502343,
        "nine-day percentage change in close is positive",
        c > prior(c, 9),
    )
    yield (
        "Price Oscillator",
        43000502346,
        "EMA 10 exceeds EMA 21",
        ema(c, 10) > ema(c, 21),
    )
    line = ema(c, 12) - ema(c, 26)
    yield (
        "MACD",
        43000502344,
        "MACD 12/26 exceeds its EMA 9 signal",
        line > ema(line, 9),
    )
    trix = ema(ema(ema(c, 18), 18), 18)
    yield "TRIX", 43000502331, "the triple-smoothed EMA 18 rises", trix > prior(trix)
    rsi = sc.rsi_series(c, 14)
    yield "Relative Strength Index", 43000502338, "RSI 14 exceeds 50", rsi > 50
    lowest = rolling_min(rsi, 14)
    k = sma(_ratio(rsi - lowest, rolling_max(rsi, 14) - lowest), 3)
    yield (
        "Stochastic RSI",
        43000502333,
        "three-day smoothed stochastic RSI 14/14 exceeds its SMA 3",
        k > sma(k, 3),
    )
    k = 100 * _ratio(c - lo, hi - lo)
    yield (
        "Stochastic",
        43000502332,
        "14-day stochastic %K exceeds its SMA 3",
        k > sma(k, 3),
    )
    yield "Williams %R", 43000501985, "14-day Williams %R exceeds -20", k > 80
    yield (
        "Chande Momentum Oscillator",
        43000589109,
        "nine-day CMO exceeds 20",
        _ratio(sma(d, 9), sma(np.abs(d), 9)) > 0.2,
    )
    yield (
        "Majority Rule",
        None,
        "more than half of the last 14 daily candles closed above their opens",
        sma(c > b.open, 14) > 0.5,
    )
    pdi, mdi, adx = sc.dmi(b, 14)
    yield (
        "Directional Movement",
        43000502250,
        "positive DI exceeds negative DI on 14 days",
        pdi > mdi,
    )
    yield (
        "Average Directional Index",
        43000589099,
        "ADX 14 exceeds 25 and positive DI exceeds negative DI",
        (adx > 25) & (pdi > mdi),
    )
    yield (
        "Detrended Price Oscillator",
        43000502246,
        "close exceeds the trailing SMA 21 from 11 bars earlier without centering",
        c > prior(sma(c, 21), 11),
    )

    def roc(n):
        return c / prior(c, n) - 1

    yield (
        "Coppock Curve",
        43000589114,
        "WMA 10 of the sum of 14- and 11-day returns is positive",
        _wma(roc(14) + roc(11), 10) > 0,
    )
    kst = (
        sma(roc(10), 10)
        + 2 * sma(roc(15), 10)
        + 3 * sma(roc(20), 10)
        + 4 * sma(roc(30), 15)
    )
    yield (
        "Know Sure Thing",
        43000502329,
        "KST with returns 10/15/20/30 and smoothing 10/10/10/15 exceeds its SMA 9",
        kst > sma(kst, 9),
    )
    buy = c - np.fmin(low, prior(c))
    tr = sc.true_range(b)
    ultimate = (
        sum(w * _ratio(sma(buy, n), sma(tr, n)) for w, n in ((4, 7), (2, 14), (1, 28)))
        / 7
    )
    yield (
        "Ultimate Oscillator",
        43000502328,
        "Ultimate Oscillator 7/14/28 exceeds 50",
        ultimate > 0.5,
    )
    tsi = _ratio(ema(ema(d, 25), 13), ema(ema(np.abs(d), 25), 13))
    yield (
        "True Strength Indicator",
        43000592290,
        "true strength 25/13 exceeds its EMA 13",
        tsi > ema(tsi, 13),
    )
    ergodic = _ratio(ema(ema(d, 20), 5), ema(ema(np.abs(d), 20), 5))
    yield (
        "SMI Ergodic Indicator/Oscillator",
        43000594669,
        "SMI Ergodic 20/5 exceeds its EMA 5",
        ergodic > ema(ergodic, 5),
    )
    weights = (1, 2, 2, 1)
    vigor = _ratio(
        sma(_weighted(c - b.open, weights), 10), sma(_weighted(high - low, weights), 10)
    )
    yield (
        "Relative Vigor Index",
        43000591593,
        "relative vigor 10 exceeds its symmetric four-day signal",
        vigor > _weighted(vigor, weights),
    )
    slope = _regression(c, 14)[1]
    corr = _ratio(slope * np.std(np.arange(14)), rstd(c, 14))
    yield (
        "Trend Strength Index",
        43000730926,
        "14-day correlation of price and time exceeds 0.5",
        corr > 0.5,
    )
    highs = pd.Series(high).rolling(15).apply(lambda x: np.argmax(x[::-1]), raw=True)
    lows = pd.Series(low).rolling(15).apply(lambda x: np.argmin(x[::-1]), raw=True)
    yield (
        "Aroon",
        43000501801,
        "the most recent 14-period high is newer than the most recent low",
        (highs < lows).to_numpy(),
    )
    plus = np.abs(high - prior(low))
    minus = np.abs(low - prior(high))
    yield (
        "Vortex Indicator",
        43000591352,
        "positive vortex movement exceeds negative over 14 days",
        sma(plus, 14) > sma(minus, 14),
    )
    ranks = pd.concat([pd.Series(c).shift(i) for i in range(11, -1, -1)], axis=1).rank(
        axis=1
    )
    correlation = (ranks.to_numpy() - 6.5) @ (np.arange(12) - 5.5)
    yield (
        "Rank Correlation Index",
        43000765570,
        "12-day price ranks have positive correlation with time",
        correlation > 0,
    )
    streak = np.zeros(len(c))
    for i in range(1, len(c)):
        step = np.sign(d[i])
        streak[i] = streak[i - 1] + step if step == np.sign(streak[i - 1]) else step
    rank = (
        pd.Series(roc(1)).rolling(101).apply(lambda x: np.sum(x[:-1] < x[-1]), raw=True)
    )
    connors = (sc.rsi_series(c, 3) + sc.rsi_series(streak, 2) + rank.to_numpy()) / 3
    yield "Connors RSI", 43000502017, "Connors RSI 3/2/100 is below 20", connors < 20


def _volume(b):
    h, lo, c, v = b.high, b.low, b.close, b.volume
    typical = (h + lo + c) / 3
    med = (h + lo) / 2
    # These displayed study names map to the repository's existing scorecard.
    for key, title, reference, rule in (
        (
            "volume",
            "Volume",
            43000591617,
            "a green candle has volume above the prior 48-day average",
        ),
        (
            "money_flow",
            "Chaikin Money Flow",
            43000501974,
            "20-day Chaikin money flow is positive",
        ),
        (
            "bop",
            "Balance of Power",
            43000589100,
            "14-day mean balance of power is positive",
        ),
        (
            "obv",
            "On Balance Volume",
            43000502593,
            "on-balance volume exceeds its 20-day mean",
        ),
        ("cci", "Commodity Channel Index", 43000502001, "20-day CCI is negative"),
    ):
        component = sc.BY_ID[key]
        yield title, reference, rule, component.fn(b, component.defaults(), {}) > 0
    signed = np.sign(c - prior(c)) * v
    yield (
        "Net Volume",
        43000589192,
        "five-day mean volume signed by close change is positive",
        sma(signed, 5) > 0,
    )
    yield (
        "Volume Oscillator",
        43000591350,
        "volume EMA 5 exceeds EMA 10 and close rises",
        (ema(v, 5) > ema(v, 10)) & (c > prior(c)),
    )
    pvt = np.cumsum(np.r_[0, v[1:] * (c[1:] / c[:-1] - 1)])
    yield (
        "Price Volume Trend",
        43000502345,
        "cumulative volume times daily returns exceeds its SMA 20",
        pvt > sma(pvt, 20),
    )
    yield (
        "Ease of Movement",
        43000502256,
        "mean 14-day median-price change weighted by range over volume is positive",
        sma((med - prior(med)) * _ratio(h - lo, v), 14) > 0,
    )
    yield (
        "Elder's Force Index",
        43000502259,
        "EMA 13 of the price change multiplied by volume is positive",
        ema((c - prior(c)) * v, 13) > 0,
    )
    flow = np.where(h > lo, _ratio(2 * c - h - lo, h - lo), 0) * v
    ad = np.cumsum(flow)
    yield (
        "Accumulation/Distribution",
        43000501770,
        "the accumulation/distribution line exceeds its 20-day mean",
        ad > sma(ad, 20),
    )
    yield (
        "Chaikin Oscillator",
        43000501979,
        "EMA 3 of accumulation/distribution exceeds EMA 10",
        ema(ad, 3) > ema(ad, 10),
    )
    direction = np.sign(typical - prior(typical))
    signed_flow = direction * typical * v
    yield (
        "Money Flow Index",
        43000502348,
        "14-day money flow index exceeds 50",
        sma(signed_flow, 14) > 0,
    )
    force = np.zeros(len(c))
    cumulative = h[0] - lo[0]
    for i in range(1, len(c)):
        spread = h[i] - lo[i]
        cumulative = spread + (
            cumulative if direction[i] == direction[i - 1] else h[i - 1] - lo[i - 1]
        )
        if cumulative > 0:
            force[i] = v[i] * direction[i] * abs(2 * (spread / cumulative - 1))
    klinger = ema(force, 34) - ema(force, 55)
    yield (
        "Klinger Oscillator",
        43000589157,
        "the signed volume-force EMA 34 minus EMA 55 exceeds its EMA 13",
        klinger > ema(klinger, 13),
    )
    avg = _ratio(sma(typical * v, 20), sma(v, 20))
    yield (
        "VWAP",
        43000502018,
        "close exceeds rolling 20-day typical-price VWAP",
        c > avg,
    )
    anchored = _ratio(np.cumsum(typical * v), np.cumsum(v))
    yield (
        "Anchored VWAP",
        43000652199,
        "close exceeds typical-price VWAP anchored to the start of history",
        c > anchored,
    )


def _bands(b):
    h, lo, c = b.high, b.low, b.close
    mean = sma(c, 20)
    std = rstd(c, 20)
    up = c > mean
    yield (
        "52 Week High/Low",
        None,
        "close exceeds the prior 364 daily closes",
        c > prior(rolling_max(c, 364)),
    )
    yield (
        "Donchian Channels",
        43000502253,
        "close exceeds the highest high of the preceding 20 bars",
        c > prior(rolling_max(h, 20)),
    )
    yield (
        "Bollinger Bands",
        43000501840,
        "close exceeds SMA 20 by two standard deviations",
        c > mean + 2 * std,
    )
    yield (
        "Bollinger Bands %B",
        43000501971,
        "20-day Bollinger %B falls below 0.1 with a two-sigma band",
        _ratio(c - mean, 4 * std) + 0.5 < 0.1,
    )
    width = 4 * std / mean
    yield (
        "Bollinger Bands Width",
        43000501972,
        "20-day band width grows and the close exceeds SMA 20",
        up & (width > prior(width)),
    )
    yield (
        "Envelopes",
        43000502260,
        "close exceeds SMA 20 by more than 10%",
        c > 1.1 * mean,
    )
    yield (
        "Average True Range",
        43000501823,
        "ATR 14 rises and close exceeds SMA 20",
        up & (sc.atr(b, 14) > prior(sc.atr(b, 14))),
    )
    yield (
        "Keltner Channels",
        43000502266,
        "close exceeds EMA 20 plus one ATR 20",
        c > ema(c, 20) + sc.atr(b, 20),
    )
    yield (
        "Chande Kroll Stop",
        43000589105,
        "close exceeds the nine-day high of the ten-day high less one ATR 10",
        c > rolling_max(rolling_max(h, 10) - sc.atr(b, 10), 9),
    )
    yield (
        "Pivot Points Standard",
        43000521824,
        "close exceeds the mean of yesterday's high, low and close",
        c > prior((h + lo + c) / 3),
    )
    line = sc.BY_ID["ichimoku"]
    yield (
        "Ichimoku Cloud",
        43000589152,
        "close is above the 9/26/52 cloud projected from 26 days ago with both spans available",
        (line.fn(b, line.defaults(), {}) > 0) & (np.arange(len(c)) >= 77),
    )
    yield (
        "Zig Zag",
        43000591664,
        "the last confirmed 5% close reversal is upward without replotting past pivots",
        sc.zigzag_state(c, 0.05)[0] > 0,
    )
    yield (
        "Standard Deviation",
        None,
        "five-day price standard deviation rises and close exceeds SMA 20",
        up & (rstd(c, 5) > prior(rstd(c, 5))),
    )
    tr = sc.true_range(b)
    extent = rolling_max(h, 14) - rolling_min(lo, 14)
    chop = _ratio(14 * sma(tr, 14), extent)
    yield (
        "Choppiness Index",
        43000501980,
        "14-day choppiness is below 38.2 and close exceeds SMA 20",
        up & (chop < 14**0.382),
    )
    yield (
        "Chop Zone",
        43000589111,
        "EMA 34 slopes upward by more than 0.1 ATR 14 per day",
        ema(c, 34) - prior(ema(c, 34)) > 0.1 * sc.atr(b, 14),
    )
    vol = ema(h - lo, 10)
    yield (
        "Chaikin Volatility",
        None,
        "EMA 10 of the daily range has grown in ten days and close exceeds SMA 20",
        up & (vol > prior(vol, 10)),
    )
    single = ema(h - lo, 9)
    mass = 10 * sma(_ratio(single, ema(single, 9)), 10)
    yield (
        "Mass Index",
        43000589169,
        "ten-day mass index using nine-day EMAs increases and close exceeds SMA 20",
        up & (mass > prior(mass)),
    )
    lr = sc.log_returns(c)
    gk = 0.5 * np.log(h / lo) ** 2 - (2 * np.log(2) - 1) * np.log(c / b.open) ** 2
    for title, reference, measure, variance in (
        (
            "Historical Volatility",
            43000589145,
            "log return variance",
            rstd(lr, 10) ** 2,
        ),
        (
            "Volatility Zero Trend Close-to-Close",
            None,
            "mean squared log return",
            sma(lr**2, 10),
        ),
        ("Volatility O-H-L-C", None, "Garman-Klass variance", sma(gk, 10)),
    ):
        yield (
            title,
            reference,
            f"ten-day {measure} falls and close exceeds SMA 20",
            up & (variance < prior(variance)),
        )
    vol = rstd(c, 10)
    yield (
        "Relative Volatility Index",
        43000594684,
        "EMA 14 of ten-day price deviation on up days exceeds that on down days",
        ema(np.where(c > prior(c), vol, 0), 14)
        > ema(np.where(c < prior(c), vol, 0), 14),
    )
    yield (
        "Volatility Index",
        None,
        "close exceeds the prior ten-day highest close minus three Wilder ATRs of length ten",
        c > prior(rolling_max(c, 10) - 3 * sc.atr(b, 10)),
    )


def _relative(coin, b, peers):
    """Daily panel provided by the caller on the same UTC grid."""
    if set(peers) != set(PEER_MARKETS):
        raise ValueError("expected complete Kraken daily panel")
    for values in peers.values():
        if (
            values.shape != (len(b), 5)
            or not np.all(np.isfinite(values))
            or np.any(values[:, 3] <= 0)
        ):
            raise ValueError("invalid peer series")
    if coin in peers and not np.array_equal(peers[coin][:, 3], b.close):
        raise ValueError("mismatched daily panel")
    c = b.close
    panel = np.column_stack([v[:, 3] for v in peers.values()])
    net = np.sign(np.diff(panel, axis=0)).sum(axis=1)
    yield (
        "Advance/Decline",
        43000589092,
        "advances exceed declines across the ten study coins over the last ten days",
        sma(np.r_[np.nan, net], 10) > 0,
    )
    peer = peers["ETH" if coin == "BTC" else "BTC"][:, 3]
    yield from _benchmark(c, peer)


def _benchmark(c, peer):
    ref = "using BTC as the benchmark and ETH for BTC"
    prices = pd.Series(c)
    comparison = pd.Series(peer)
    correlation = prices.rolling(20).corr(comparison)
    yield (
        "Correlation Coefficient",
        43000502022,
        f"20-day close correlation exceeds 0.5 and the benchmark is above SMA 20, {ref}",
        (correlation.to_numpy() > 0.5) & (peer > sma(peer, 20)),
    )
    logcorr = np.log(prices).diff().rolling(25).corr(np.log(comparison).diff())
    yield (
        "Correlation - Log",
        None,
        f"25-day log-return correlation exceeds 0.5 and the benchmark rose over 25 days, {ref}",
        (logcorr.to_numpy() > 0.5) & (peer > prior(peer, 25)),
    )
    ratio = c / peer
    yield (
        "Ratio",
        None,
        f"the price ratio exceeds its SMA 20, {ref}",
        ratio > sma(ratio, 20),
    )
    spread = c / c[0] - peer / peer[0]
    yield (
        "Spread",
        43000502298,
        f"the difference between rebased closes exceeds its SMA 20, {ref}",
        spread > sma(spread, 20),
    )
    yield (
        "Compare",
        43000543053,
        f"30-day return beats the benchmark, {ref}",
        c / prior(c, 30) > peer / prior(peer, 30),
    )


def _extra_trend(b):
    c = b.close
    # Wilder's swing-index denominator discounts half the smaller excursion
    # outside the previous close, with one quarter of the prior body added.
    # Compare the accumulated series to its own mean, invariant to limit scale.
    body = c - b.open
    up = np.abs(b.high - prior(c))
    down = np.abs(b.low - prior(c))
    largest = np.maximum(up, down)
    intraday = b.high - b.low
    adjusted = np.where(
        largest >= intraday, largest - 0.5 * np.minimum(up, down), intraday
    )
    denominator = adjusted + 0.25 * prior(np.abs(body))
    move = c - prior(c) + 0.5 * body + 0.25 * prior(body)
    swing = 5 * largest * _ratio(move, denominator)
    asi = np.nancumsum(swing)
    yield (
        "Accumulative Swing Index",
        None,
        "Wilder cumulative swing index with limit 10 exceeds its SMA 20, treating zero ranges as no movement",
        asi > sma(asi, 20),
    )
    fit, slope, error = _regression(c, 50)
    yield (
        "Regression Trend",
        43000518108,
        "the 50-day fitted line rises and price is between its endpoint and two residual errors above it",
        (slope > 0) & (c > fit) & (c <= fit + 2 * error),
    )


def _hold(entry, exit_signal):
    """Retain the last decision, start flat and favor cash if both fire."""
    day = np.arange(len(entry))
    buy = np.maximum.accumulate(np.where(entry, day, -1))
    sell = np.maximum.accumulate(np.where(exit_signal, day, -1))
    return buy > sell


def _cross(series, level):
    diff = series - level
    return (diff > 0) & (prior(diff) <= 0)


def _ma_rating(b):
    """Technical Ratings, daily moving-average group only, scored after warm-up."""
    c = b.close
    averages = [fn(c, n) for n in (10, 20, 30, 50, 100, 200) for fn in (sma, ema)]
    averages.extend(
        (
            _wma(2 * _wma(c, 4) - _wma(c, 9), 3),
            _ratio(sma(c * b.volume, 20), sma(b.volume, 20)),
        )
    )
    votes = np.sign(c - np.stack(averages)).sum(axis=0)
    conversion, base, slow = (
        (rolling_max(b.high, n) + rolling_min(b.low, n)) / 2 for n in (9, 26, 52)
    )
    a, bottom = prior((base + conversion) / 2, 26), prior(slow, 26)
    positive = (a > bottom) & (base > a) & (conversion > base) & (c > conversion)
    negative = (a < bottom) & (base < a) & (conversion < base) & (c < conversion)
    rating = (votes + positive - negative) / 15
    # Stop exits are close-confirmed decisions relative to the signal price.
    # Actual account fills and P&L are kept entirely outside this calculation.
    atr = sc.atr(b, 14)
    target = np.zeros(len(c), dtype=bool)
    opened = peak = unit = None
    for i, price in enumerate(c):
        if opened is None:
            if rating[i] > 0.5 and atr[i] > 0:
                opened = peak = price
                unit = atr[i]
        else:
            peak = max(peak, price)
            trailing = peak >= opened + 5 * unit and price <= peak - 2 * unit
            if rating[i] < -0.5 or price <= opened - 3 * unit or trailing:
                opened = None
        target[i] = opened is not None
    return target


def _articles(b):
    """Adapt described directions, without asserting undocumented Pine behavior."""
    o, h, lo, c = b.open, b.high, b.low, b.close
    yield (
        "Technical Ratings Strategy",
        43000628415,
        "buy above +0.5 on the 15 daily MA votes and exit below -0.5 or on a closing stop. Use ATR 14 at the signal close, initially three ATR below it, trailing the best close by two ATR after a five ATR rise",
        _ma_rating(b),
    )
    prev = prior(c)
    outside = (h > prior(h)) & (lo < prior(lo))
    yield (
        "OutSide Bar Strategy",
        43000599887,
        "buy after a green outside bar and exit on a red outside bar",
        _hold(outside & (c > o), outside & (c < o)),
    )
    inside = (h < prior(h)) & (lo > prior(lo))
    setup = prior(inside) == 1
    yield (
        "InSide Bar Strategy",
        43000591665,
        "buy a close above yesterday's inside bar and exit on a close below yesterday's inside bar",
        _hold(setup & (c > prior(h)), setup & (c < prior(lo))),
    )
    yield (
        "Consecutive Up/Down Strategy",
        43000599836,
        "buy after three rising closes and exit after three falling closes",
        _hold(rolling_min(c - prev, 3) > 0, rolling_max(c - prev, 3) < 0),
    )
    yield (
        "BarUpDn Strategy",
        43000599823,
        "buy a green bar opening above yesterday's close and exit a red bar opening below it, omitting the intraday loss cap",
        _hold((c > o) & (o > prev), (c < o) & (o < prev)),
    )
    yield (
        "Greedy Strategy",
        43000599876,
        "buy an opening gap above the prior high and exit on the next red close or gap below the prior low, omitting pyramiding and tick stops",
        _hold(o > prior(h), (c < o) | (o < prior(lo))),
    )
    center_low = prior(lo, 2)
    center_high = prior(h, 2)
    pivot_low = (center_low < prior(rolling_min(lo, 4), 3)) & (
        center_low < rolling_min(lo, 2)
    )
    pivot_high = (center_high > prior(rolling_max(h, 4), 3)) & (
        center_high > rolling_max(h, 2)
    )
    yield (
        "Pivot Extension Strategy",
        43000599888,
        "buy at a strict low pivot and exit at a high pivot after four left and two right bars confirm each",
        _hold(pivot_low, pivot_high),
    )
    mid = sma(c, 20)
    band = 2 * rstd(c, 20)
    yield (
        "Bollinger Bands Strategy",
        43000589104,
        "buy on a return above the 20-day lower two-sigma band and exit at the middle line",
        _hold(_cross(c, mid - band), c >= mid),
    )
    yield (
        "Bollinger Bands Strategy Directed",
        43000599826,
        "buy on a cross below the 20-day lower two-sigma band and exit on a cross above the upper band",
        _hold(_cross(mid - band, c), _cross(c, mid + band)),
    )
    middle = ema(c, 20)
    width = 2 * sc.atr(b, 10)
    yield (
        "Keltner Channels Strategy",
        43000644929,
        "buy on a cross above EMA 20 plus two ATR 10 and exit on a cross below EMA 20 minus two ATR 10",
        _hold(_cross(c, middle + width), _cross(middle - width, c)),
    )
    macd = ema(c, 12) - ema(c, 26)
    signal = ema(macd, 9)
    yield (
        "MACD Strategy",
        43000644943,
        "buy on a MACD 12/26 cross above signal EMA 9 and exit on the reverse cross",
        _hold(_cross(macd, signal), _cross(signal, macd)),
    )
    rsi = sc.rsi_series(c, 14)
    yield (
        "RSI Strategy",
        43000645066,
        "buy on an RSI 14 cross above 30 and exit on a cross down through 70",
        _hold(_cross(rsi, 30), _cross(-rsi, -70)),
    )
    bottom = rolling_min(lo, 14)
    k = sma(_ratio(c - bottom, rolling_max(h, 14) - bottom), 3)
    d = sma(k, 3)
    yield (
        "Stochastic Slow Strategy",
        43000592285,
        "buy when slow stochastic 14/3/3 crosses bullish below 20 and exit when it crosses bearish above 80",
        _hold(_cross(k, d) & (k < 0.2), _cross(d, k) & (k > 0.8)),
    )


def signals(
    coin: str,
    bars: np.ndarray,
    start: int,
    *,
    peers: dict[str, np.ndarray] | None = None,
    tick_usd: float | None = None,
):
    """Yield a complete set of daily close decisions, long=1 and flat=0."""
    if not len(bars) or bars.ndim != 2 or bars.shape[1] != 5 or start % DAY:
        raise ValueError("expected daily OHLCV starting at midnight UTC")
    b = sc.Bars(start + DAY * np.arange(len(bars)), *bars.T)
    if tick_usd is None:
        from .kraken_grid_plan import TERMS

        tick_usd = float(TERMS[coin].tick_usd)
    if not np.isfinite(tick_usd) or tick_usd <= 0:
        raise ValueError("expected positive Kraken price tick")
    candles = [
        Bar(int(t), o, h, lo, c)
        for t, o, h, lo, c in zip(b.ts, b.open, b.high, b.low, b.close, strict=True)
    ]
    sar = sar_intents(candles, step_seconds=DAY)
    for row in _orders(candles, tick_usd, sar):
        yield _record(*row, basis="order_port")
    for row in _articles(b):
        yield _record(*row, basis="article_proxy")
    # The indicator follows the regime, while the strategy follows fills.
    rising = np.array(
        [any(x.side == -1 and x.action == "entry" for x in actions) for actions in sar]
    )
    yield _record(
        "Parabolic SAR",
        43000502597,
        "the SAR 0.02/0.02/0.2 calculation arms a sell stop in an uptrend",
        rising,
    )
    for generator in (_averages, _stateful, _momentum, _volume, _bands, _extra_trend):
        for row in generator(b):
            yield _record(*row)
    if peers is not None:
        for row in _relative(coin, b, peers):
            yield _record(*row)


def _record(title, reference, rule, target, *, basis="indicator_proxy"):
    strategy = basis != "indicator_proxy"
    refs = [] if reference is None else [str(reference)]
    if title == "SuperTrend":
        refs.append("43000645068")  # The help strategy follows the same flips.
    if title == "Technical Ratings Strategy":
        refs.append("43000614331")
    titles = [title]
    if title == "Historical Volatility":
        titles.append("Volatility Close-to-Close")
    if title == "Donchian Channels":
        titles.append("Price Channel")
    if basis == "article_proxy":
        description = f"Help article proxy. From cash, {rule}. Keep the prior state otherwise. Act no earlier than the next bar."
    elif strategy:
        description = f"Built-in order proxy using {rule}. Follow the last emulated entry direction known at the close, long for buy and flat for sell. Trade no earlier than the next bar."
    else:
        description = (
            f"Daily indicator proxy. Go long when {rule}. Stay flat otherwise."
        )
    slug = re.sub("[^a-z0-9]+", "_", title.lower()).strip("_")
    if strategy:
        slug = slug.removesuffix("_strategy")
    return {
        "basis": basis,
        "id": "tv_builtin_" + ("strategy_" if strategy else "") + slug,
        "title": title,
        "kind": "strategy" if strategy else "indicator",
        "target": target.astype(np.int8),
        "rule": description,
        "refs": refs,
        "studies": [] if strategy else titles,
        "url": _links()[refs[0]]
        if refs
        else "https://www.tradingview.com/charting-library-docs/latest/indicators/",
    }
