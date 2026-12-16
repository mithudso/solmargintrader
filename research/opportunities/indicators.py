"""Trailing indicators for closed, contiguous OHLCV bars, without any execution logic.

The index is the UTC observation time. All optional values must have been available
at that close, including as-of snapshots on a slower clock. Never join on publication
dates inferred from a later revision. Missing optional feeds produce NaN. Quantities
are base units and quotes are USD unless indicated. Returns and rates are fractions.
Window sizes count bars. Recompute separately on each uninterrupted series.

These measurements describe historical observations. Book snapshots omit intrabar events. The
volume profile assigns each bar's volume to its typical price, so it approximates
a trade-level profile. Derivatives fields must describe the same underlying and
use consistent tenors. Cointegration and regime estimates require validation.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from backtester.core import scorecard
from backtester.core.cointegration import engle_granger
from backtester.core.indicators import hurst_from_variance_ratio, variance_ratio

from .models import market_state

OPTIONAL_FIELDS = {
    "btc_close": "BTC price for pair and lead-lag diagnostics",
    "buy_volume": "Buyer-initiated base volume included in volume",
    "quote_volume_usd": "Executed quote turnover for exact bar VWAP",
    "bid": "Best bid price at close",
    "ask": "Best ask price at close",
    "bid_size": "Base units at best bid",
    "ask_size": "Base units at best ask",
    "bid_refill": "Observed base units replenished at the bid during bar",
    "ask_refill": "Observed base units replenished at the ask during bar",
    "trade_count": "Trades during bar",
    "anchor": "1 at each anchor event, 0 on other observed bars",
    "liquidation_usd": "Long liquidations during bar in USD",
    "funding_rate": "Current published 8-hour funding rate",
    "other_funding_rate": "Second venue's synchronized 8-hour funding rate",
    "open_interest": "Open interest in USD",
    "market_cap": "Circulating market capitalization in USD",
    "spot_close": "Spot price",
    "perp_close": "Perpetual price",
    "spot_volume_usd": "Spot turnover for bar in USD",
    "perp_volume_usd": "Perpetual turnover for bar in USD",
    "spot_buy_usd": "Buyer-initiated spot turnover in USD",
    "perp_buy_usd": "Buyer-initiated perpetual turnover in USD",
    "near_future": "Front future price at fixed near tenor",
    "far_future": "Deferred future price at fixed farther tenor",
    "implied_vol": "Annualized near-tenor ATM implied volatility",
    "far_iv": "Annualized farther-tenor ATM implied volatility",
    "put_iv": "Annualized near-tenor 25-delta put implied volatility",
    "call_iv": "Annualized near-tenor 25-delta call implied volatility",
}

_LOOKBACK = 64
_SHORT = 20


def _bars(frame: pd.DataFrame) -> scorecard.Bars:
    idx = frame.index
    if not isinstance(idx, pd.DatetimeIndex) or str(idx.tz) != "UTC" or idx.hasnans:
        raise ValueError("Use a UTC DatetimeIndex without missing timestamps")
    required = ("open", "high", "low", "close", "volume")
    if frame.empty or not frame.columns.is_unique or set(required) - set(frame):
        raise ValueError("Require nonempty OHLCV with unique column names")
    if not idx.equals(idx.floor("s")):
        raise ValueError("Use whole-second UTC bar timestamps")
    seconds = idx.as_unit("s").asi8
    if len(idx) > 2 and np.ptp(np.diff(seconds)) != 0:
        raise ValueError("Split gaps or cadence changes before computing indicators")
    return scorecard.Bars(
        seconds, *(frame[key].to_numpy(dtype=float) for key in required)
    )


def _feeds(frame: pd.DataFrame) -> pd.DataFrame:
    aux = frame.reindex(columns=list(OPTIONAL_FIELDS)).astype(float)
    aux = aux.where(np.isfinite(aux))
    signed = {"funding_rate", "other_funding_rate"}
    for key in set(OPTIONAL_FIELDS) - signed:
        aux[key] = aux[key].where(aux[key] >= 0)
    for key in ("btc_close", "spot_close", "perp_close", "near_future", "far_future"):
        aux[key] = aux[key].where(aux[key] > 0)
    for buy, total in (
        ("buy_volume", frame.volume),
        ("spot_buy_usd", aux.spot_volume_usd),
        ("perp_buy_usd", aux.perp_volume_usd),
    ):
        aux[buy] = aux[buy].where(aux[buy] <= total)
    # Executed quote turnover cannot imply a VWAP outside the bar.
    aux["quote_volume_usd"] = aux.quote_volume_usd.where(
        aux.quote_volume_usd.between(
            frame.low * frame.volume, frame.high * frame.volume
        )
    )
    quotes = ["bid", "ask", "bid_size", "ask_size"]
    aux.loc[~((aux.ask >= aux.bid) & (aux.bid > 0)), quotes] = np.nan
    aux["anchor"] = aux.anchor.where(aux.anchor.isin([0, 1]))
    aux["trade_count"] = aux.trade_count.where(aux.trade_count % 1 == 0)
    return aux


def _kalman(log_close: pd.Series) -> np.ndarray:
    """Scalar local-level log-price filter. Process/measurement variance ratio 0.01."""
    state = log_close.iloc[0]
    variance = 1.0
    filtered = np.empty(len(log_close))
    for i, value in enumerate(log_close):
        variance += 0.01
        gain = variance / (variance + 1.0)
        state += gain * (value - state)
        variance *= 1 - gain
        filtered[i] = state
    return np.exp(filtered)


def _trend(frame: pd.DataFrame, bars: scorecard.Bars) -> dict:
    n = _SHORT
    c, high, low = frame.close, frame.high, frame.low
    log_c = np.log(c)
    tr = pd.Series(scorecard.true_range(bars), index=c.index)
    pdi, mdi, adx = scorecard.dmi(bars, 14)
    width = high.rolling(n).max() - low.rolling(n).min()
    vr = c.rolling(_LOOKBACK + 1).apply(variance_ratio, raw=True, args=(_LOOKBACK,))
    # Reverse the window to select the most recent of equal extremes.
    high_age = high.rolling(n + 1).apply(lambda a: np.argmax(a[::-1]), raw=True)
    low_age = low.rolling(n + 1).apply(lambda a: np.argmin(a[::-1]), raw=True)
    t = np.arange(n) - (n - 1) / 2
    slope = log_c.rolling(n).apply(lambda y: t @ (y - y.mean()) / (t @ t), raw=True)
    r2 = slope.pow(2) * t.var() / log_c.rolling(n).var(ddof=0)
    # Petrosian dimension uses the count of sign reversals of the derivative.
    changes = (c.diff() * c.diff().shift()).lt(0).astype(float).rolling(n - 2).sum()
    dimension = np.log(n) / (np.log(n) + np.log(n / (n + 0.4 * changes)))
    return {
        "variance_ratio": vr,
        "hurst": vr.map(hurst_from_variance_ratio),
        "efficiency_ratio": c.diff(n).abs() / c.diff().abs().rolling(n).sum(),
        "choppiness": 100
        * np.log(tr.rolling(n).sum() / width.where(width > 0))
        / np.log(n),
        "plus_di": pdi,
        "minus_di": mdi,
        "adx": adx,
        "aroon_oscillator": 100 * (low_age - high_age) / n,
        "log_trend_slope": slope,
        "trend_r2": r2.clip(0, 1),
        "kalman_price": _kalman(log_c),
        "petrosian_dimension": dimension.where(c.shift(n - 1).notna()),
    }


def _volatility(
    frame: pd.DataFrame,
    bars: scorecard.Bars,
    r: pd.Series,
    aux: pd.DataFrame,
    seconds: pd.Series,
) -> dict:
    """Per-bar sigmas except implied/realized (both annualized). Jump variation is a window sum."""
    n = _SHORT
    c = frame.close
    atr = pd.Series(scorecard.atr(bars, 14), index=c.index)
    center = c.rolling(n).mean()
    half_width = 2 * c.rolling(n).std(ddof=0)
    ema = c.ewm(span=n, min_periods=n, adjust=False).mean()
    squeeze = (center - ema).abs() + half_width < 1.5 * atr
    span2 = np.log(frame.high / frame.low).pow(2)
    hi, lo = np.log(frame.high / frame.open), np.log(frame.low / frame.open)
    oc = np.log(c / frame.open)
    overnight = np.log(frame.open / c.shift())
    gk = span2 / 2 - (2 * np.log(2) - 1) * oc.pow(2)
    rs = (hi * (hi - oc) + lo * (lo - oc)).rolling(n).mean()
    k = 0.34 / (1.34 + (n + 1) / (n - 1))
    yz = overnight.rolling(n).var() + k * oc.rolling(n).var() + (1 - k) * rs
    rv = r.pow(2).rolling(n).sum()
    bv = np.pi / 2 * n / (n - 1) * (r * r.shift()).abs().rolling(n - 1).sum()
    sigma = np.sqrt(rv / n)
    return {
        "atr": atr,
        "atr_percentile": atr.rolling(_LOOKBACK).rank(pct=True),
        "bandwidth_percentile": (2 * half_width / center)
        .rolling(_LOOKBACK)
        .rank(pct=True),
        "keltner_squeeze": squeeze.astype(float).where(
            half_width.notna() & atr.notna()
        ),
        "parkinson_vol": np.sqrt(span2.rolling(n).mean() / (4 * np.log(2))),
        "garman_klass_vol": np.sqrt(gk.rolling(n).mean().clip(lower=0)),
        "rogers_satchell_vol": np.sqrt(rs.clip(lower=0)),
        "yang_zhang_vol": np.sqrt(yz.clip(lower=0)),
        "realized_vol": sigma,
        "vol_of_vol": sigma.rolling(n).std(),
        "downside_semivariance": r.clip(upper=0).pow(2).rolling(n).mean(),
        "jump_variation": (rv - bv).clip(lower=0),
        "implied_realized_ratio": aux.implied_vol
        / (sigma * np.sqrt(365 * 86400 / seconds)),
    }


def _profile(price: pd.Series, volume: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Point of control and its volume share on ten equal-width trailing bins."""
    p, v = price.to_numpy(), volume.to_numpy()
    result = np.full((len(p), 2), np.nan)
    for i in range(_SHORT - 1, len(p)):
        section = slice(i - _SHORT + 1, i + 1)
        values, weights = p[section], v[section]
        total = weights.sum()
        if total <= 0:
            continue
        bottom = values.min()
        step = (values.max() - bottom) / 10
        if step == 0:
            result[i] = bottom, 1
            continue
        bins = np.minimum(9, ((values - bottom) / step).astype(int))
        counts = np.bincount(bins, weights)
        peak = np.argmax(counts)
        result[i] = bottom + (peak + 0.5) * step, counts[peak] / total
    return result[:, 0], result[:, 1]


def _cvd(delta: pd.Series) -> pd.Series:
    """A missing flow breaks the cumulative series and starts a fresh segment."""
    return delta.groupby(delta.isna().cumsum()).cumsum()


def _anchored(turnover: pd.Series, volume: pd.Series, anchor: pd.Series) -> pd.Series:
    # An unknown event flag or missing turnover invalidates the cumulative
    # numerator until a fresh observed anchor starts another window.
    group = (anchor.ne(0) | turnover.isna()).cumsum()
    valid = anchor.eq(1) & turnover.notna()
    observed = valid.groupby(group).cummax()
    return (turnover.groupby(group).cumsum() / volume.groupby(group).cumsum()).where(
        observed
    )


def _microstructure(frame: pd.DataFrame, aux: pd.DataFrame, seconds: pd.Series) -> dict:
    """Order-flow imbalance uses consecutive top-of-book observations."""
    v, c = frame.volume, frame.close
    typical = (frame.high + frame.low + c) / 3
    p, share = _profile(typical, v)
    bid, ask, b, a = aux.bid, aux.ask, aux.bid_size, aux.ask_size
    mid = (ask + bid) / 2
    spread = (ask - bid) / mid
    net = 2 * aux.buy_volume - v
    imbalance = (
        (bid >= bid.shift()) * b
        - (bid <= bid.shift()) * b.shift()
        - (ask <= ask.shift()) * a
        + (ask >= ask.shift()) * a.shift()
    )
    pair = bid.notna() & ask.notna()
    exact = aux.quote_volume_usd
    estimated = typical * v
    signed_var = net.rolling(_SHORT).var()
    return {
        "cvd": _cvd(net),
        "order_flow_imbalance": imbalance.where(pair & pair.shift(fill_value=False)),
        "microprice": (ask * b + bid * a) / (a + b),
        "book_imbalance": (b - a) / (b + a),
        "bid_replenishment_per_second": aux.bid_refill / seconds,
        "ask_replenishment_per_second": aux.ask_refill / seconds,
        "spread_percentile": spread.rolling(_LOOKBACK).rank(pct=True),
        "kyle_lambda": c.diff().rolling(_SHORT).cov(net)
        / signed_var.where(signed_var > 0),
        "amihud_illiquidity": (c.pct_change().abs() / exact.where(exact > 0))
        .rolling(_SHORT)
        .mean(),
        "trade_arrival_per_second": aux.trade_count / seconds,
        "volume_profile_price": p,
        "volume_profile_share": share,
        "vwap": exact.rolling(_SHORT).sum() / v.rolling(_SHORT).sum(),
        "typical_price_vwap": estimated.rolling(_SHORT).sum() / v.rolling(_SHORT).sum(),
        "anchored_vwap": _anchored(exact, v, aux.anchor),
        "anchored_typical_price_vwap": _anchored(estimated, v, aux.anchor),
        "aggressor_buy_ratio": aux.buy_volume / v,
        "liquidation_usd_per_second": aux.liquidation_usd / seconds,
    }


def _positioning(aux: pd.DataFrame) -> dict:
    """Term spreads are far versus near. CVD divergence is spot minus perp USD."""
    oi, funding = aux.open_interest, aux.funding_rate
    spot_delta = 2 * aux.spot_buy_usd - aux.spot_volume_usd
    perp_delta = 2 * aux.perp_buy_usd - aux.perp_volume_usd
    return {
        "funding_percentile": funding.rolling(_LOOKBACK).rank(pct=True),
        "funding_acceleration": funding.diff().diff(),
        "open_interest_change": oi.pct_change(fill_method=None),
        "oi_to_market_cap": oi / aux.market_cap,
        "oi_to_spot_volume": oi / aux.spot_volume_usd,
        "perpetual_premium": aux.perp_close / aux.spot_close - 1,
        "futures_term_spread": aux.far_future / aux.near_future - 1,
        "funding_dispersion": (funding - aux.other_funding_rate).abs(),
        "spot_perp_volume_ratio": aux.spot_volume_usd / aux.perp_volume_usd,
        "put_call_skew": aux.put_iv - aux.call_iv,
        "iv_term_spread": aux.far_iv - aux.implied_vol,
        "liquidation_to_oi": aux.liquidation_usd / oi,
        "spot_perp_cvd_divergence": _cvd(spot_delta - perp_delta),
    }


def _entropy(code: pd.Series, cardinality: int) -> pd.Series:
    """Empirical discrete entropy in bits with the same sample count for each term."""
    bits = pd.Series(0.0, index=code.index)
    for label in range(cardinality):
        p = (code == label).astype(float).rolling(_LOOKBACK).mean()
        bits -= p * np.log2(p.where(p > 0, 1.0))
    return bits.where(code.rolling(_LOOKBACK).count() == _LOOKBACK)


def _information(r: pd.Series) -> dict:
    # Use return signs at t, t-1 and t-2. All marginals use the same
    # complete triples for I(X;Y) and I(X;Y|Z). These are plugin estimates.
    x = (r > 0).astype(float).where(r.shift(2).notna())
    y = (r.shift() > 0).astype(float).where(x.notna())
    z = (r.shift(2) > 0).astype(float).where(x.notna())
    hx, hy, hz = (_entropy(code, 2) for code in (x, y, z))
    hxy = _entropy(2 * x + y, 4)
    hxz, hyz = _entropy(2 * x + z, 4), _entropy(2 * y + z, 4)
    hxyz = _entropy(4 * x + 2 * y + z, 8)
    # Lehmer codes for ordinal patterns of length three, ties ordered by time.
    a, b = r.shift(2), r.shift()
    ranks = 2 * ((a > b).astype(int) + (a > r).astype(int)) + (b > r).astype(int)
    return {
        "shannon_entropy": hx,
        "permutation_entropy": _entropy(ranks.where(a.notna()), 6),
        "mutual_information": hx + hy - hxy,
        "conditional_mutual_information": hxz + hyz - hz - hxyz,
        "sample_entropy": r.rolling(_LOOKBACK).apply(_sample_entropy, raw=True),
    }


def _sample_entropy(values: np.ndarray) -> float:
    """SampEn m=2, tolerance 0.2 standard deviations, no self matches."""
    d = np.abs(values[:, None] - values[None, :]) <= 0.2 * values.std()
    pairs = d[:-2, :-2] & d[1:-1, 1:-1]
    self_count = len(values) - 2
    a = np.count_nonzero(pairs & d[2:, 2:]) - self_count
    b = np.count_nonzero(pairs) - self_count
    return np.log(b / a) if a and b else np.nan


def _half_life(x: np.ndarray) -> float:
    """Exact OU half-life for positive, stationary AR(1) persistence only."""
    lag = x[:-1] - x[:-1].mean()
    ss = lag @ lag
    if ss <= 1e-15:
        return np.nan
    phi = (lag @ (x[1:] - x[1:].mean())) / ss
    return np.log(0.5) / np.log(phi) if 0 < phi < 1 - 1e-12 else np.nan


def _pair(close: pd.Series, btc: pd.Series) -> dict:
    """Trailing Engle-Granger on log prices, asset dependent on BTC."""
    a, b = np.log(close).to_numpy(), np.log(btc).to_numpy()
    stats = np.full((len(a), 3), np.nan)
    for i in range(_LOOKBACK - 1, len(a)):
        section = slice(i - _LOOKBACK + 1, i + 1)
        x, y = a[section], b[section]
        if not np.isfinite(y).all() or np.ptp(y) == 0 or np.ptp(x) == 0:
            continue
        try:
            fit = engle_granger(x, y, lags=1)
        except (ValueError, np.linalg.LinAlgError):
            # Degenerate windows may have singular ADF designs.
            continue
        stats[i] = fit.spread[-1], fit.adf.statistic, _half_life(fit.spread)
    return {
        "cointegration_residual": stats[:, 0],
        "residual_adf_statistic": stats[:, 1],
        "residual_ou_half_life": stats[:, 2],
    }


def _expected_shortfall(values: np.ndarray) -> float:
    """Expected log loss in the worst 5%, fractionally weighting the boundary."""
    tail = 0.05 * len(values)
    whole = int(tail)
    losses = np.partition(values, whole)
    return -(losses[:whole].sum() + (tail - whole) * losses[whole]) / tail


def _correlation(x: pd.Series, y: pd.Series, n: int = _LOOKBACK) -> pd.Series:
    """Suppress round-off correlations on effectively constant log returns."""
    valid = (x.rolling(n).var() > 1e-18) & (y.rolling(n).var() > 1e-18)
    return x.rolling(n).corr(y).where(valid).clip(-1, 1)


def _statistics(frame: pd.DataFrame, aux: pd.DataFrame, r: pd.Series) -> dict:
    n = _LOOKBACK
    c = frame.close
    prices = c.rolling(n)
    rolling = r.rolling(n)
    btc = np.log(aux.btc_close).diff()
    varies = rolling.var() > 1e-18
    btc_var = btc.rolling(n).var()
    # Correlation of the two regression residuals after removing lag one.
    # The first two observations must be dropped for all three terms.
    x, y, z = (r.shift(i).where(r.shift(2).notna()) for i in (0, 1, 2))
    xy = _correlation(x, y)
    yz = _correlation(y, z)
    xz = _correlation(x, z)
    denominator = np.sqrt((1 - xy**2) * (1 - yz**2))
    # Excursions of a hypothetical long entered at the first open of the
    # trailing 20 bars. Values are timestamped at the end, never at entry.
    entry = frame.open.shift(_SHORT - 1)
    return {
        "price_zscore": (c - prices.mean()) / prices.std(),
        "price_mad": prices.apply(
            lambda x: np.median(np.abs(x - np.median(x))), raw=True
        ),
        "log_price_ou_half_life": np.log(c).rolling(n).apply(_half_life, raw=True),
        "autocorrelation": _correlation(r, r.shift()),
        "partial_autocorrelation_lag2": (
            (xz - xy * yz) / denominator.where(denominator > 1e-12)
        ).clip(-1, 1),
        "rolling_beta": rolling.cov(btc) / btc_var.where(btc_var > 1e-18),
        "dynamic_correlation": _correlation(r, btc, _SHORT),
        **{
            f"btc_lead_{k}_correlation": _correlation(r, btc.shift(k))
            for k in [1, 2, 4, 8]
        },
        "return_skew": rolling.skew().where(varies),
        "excess_kurtosis": rolling.kurt().where(varies),
        "expected_shortfall_95": rolling.apply(_expected_shortfall, raw=True),
        "maximum_adverse_excursion": frame.low.rolling(_SHORT).min() / entry - 1,
        "maximum_favorable_excursion": frame.high.rolling(_SHORT).max() / entry - 1,
    }


def indicators(frame: pd.DataFrame) -> pd.DataFrame:
    """Return indicators indexed by close, for use no earlier than the next bar.

    Prices must be positive and bounded by low/high, and volume nonnegative.
    Use UTC whole-second, gap-free bars. Absent optional feeds and undefined
    estimates remain NaN. Do not replace those with a neutral observation.
    """
    bars = _bars(frame)
    frame = frame.astype({k: float for k in ("open", "high", "low", "close", "volume")})
    aux = _feeds(frame)
    r = np.log(frame.close).diff()
    # The first row alone cannot determine bar duration, even in a long batch.
    seconds = frame.index.to_series().diff().dt.total_seconds()
    columns = {
        **_trend(frame, bars),
        **_volatility(frame, bars, r, aux, seconds),
        **_microstructure(frame, aux, seconds),
        **_positioning(aux),
        **_statistics(frame, aux, r),
        **_pair(frame.close, aux.btc_close),
        **_information(r),
    }
    output = pd.DataFrame(columns, index=frame.index).join(market_state(r))
    return output.replace([np.inf, -np.inf], np.nan)
