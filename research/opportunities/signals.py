"""Causal, uncalibrated research hypotheses for closed UTC bars.

Use one regular DatetimeIndex, bar timestamps in UTC, positive OHLC (quote per
base), volume in base units. Every joined feature must have been known by the
decision close. Never backfill releases, event labels or universe membership.
1 is long and 0 cash *for the next open*. NaN means no evaluation (warm-up,
unsupported cadence or missing input). 18 and 24 instead select hedged packages
and must never be scored against directional returns. All thresholds are
preselected examples, not calibrated probabilities or investment guidance.

Optional numeric columns
- btc_close, peer_close, venue_close, spot_close, perp_close: aligned prices.
- open_interest, liquidation_usd (forced long sales), ask_depth (within 10 bp),
  stablecoin_flow (net exchange inflow this bar): USD. spread_bps: basis points.
- buy_volume: aggressor buys within volume. bid_refill: replenished base units.
- funding_rate: currently published next eight-hour rate, positive paid by longs.
  implied_vol: fractional annual IV. anchor: 1 resets VWAP, otherwise 0.
- event_score: verified news sentiment in [-1,1], 0 for confirmed no event.
  unlock_fraction: scheduled next seven days as a fraction of circulating supply.
- breadth: point-in-time fraction participating, e.g. participation(panel).
  strength_rank, sector_rank: point-in-time ordinal ranks, best is 1.
- expected_edge: external walk-forward expected gross return. roundtrip_cost:
  all-leg fees, spread, impact and slippage as fraction of gross capital.
  borrow_cost: per-bar financing fraction. See hedged_returns for leg data.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

STRATEGIES = (
    "Market regime switching",
    "Volatility compression breakout",
    "Liquidation exhaustion reversal",
    "BTC-to-altcoin lead-lag",
    "Relative strength rotation",
    "Funding rate exhaustion",
    "Failed breakout reversal",
    "Statistical mean reversion",
    "Volume absorption",
    "Momentum pullback",
    "Spot-perpetual divergence",
    "Cross-exchange price discovery",
    "Liquidity vacuum breakout",
    "Correlation breakdown",
    "Volatility-adjusted trend following",
    "Market breadth divergence",
    "Anchored VWAP recovery",
    "Funding and basis capture",
    "Weekend liquidity reversal",
    "Event-driven momentum",
    "Token unlock pressure",
    "Stablecoin flow momentum",
    "Sector rotation",
    "Options volatility divergence",
    "Adaptive grid trading",
)
HEDGED = (STRATEGIES[17], STRATEGIES[23])
# Durations of one source bar, inclusive. Sub-minute requires at least 1 second.
_WINDOWS = (
    ("1h", "1D"),
    ("15min", "4h"),
    ("1min", "1h"),
    ("1min", "1h"),
    ("4h", "1D"),
    ("1h", "8h"),
    ("5min", "4h"),
    ("1h", "1D"),
    ("1min", "15min"),
    ("5min", "4h"),
    ("1min", "1h"),
    ("1s", "5min"),
    ("1s", "15min"),
    ("15min", "4h"),
    ("4h", "1D"),
    ("1h", "1D"),
    ("5min", "1D"),
    ("8h", "30D"),
    ("15min", "4h"),
    ("1min", "1D"),
    ("1D", "30D"),
    ("4h", "1D"),
    ("4h", "1D"),
    ("1D", "30D"),
    ("5min", "4h"),
)
TIMEFRAMES = dict(zip(STRATEGIES, _WINDOWS, strict=True))


def _interval(frame: pd.DataFrame) -> pd.Timedelta | None:
    ix = frame.index
    if not isinstance(ix, pd.DatetimeIndex) or str(ix.tz) != "UTC":
        raise ValueError("expected a UTC DatetimeIndex")
    if ix.hasnans or not frame.columns.is_unique:
        raise ValueError("invalid time or duplicate column")
    if len(ix) < 2:
        return None
    step = ix[1] - ix[0]
    if step <= pd.Timedelta(0) or not ((ix[1:] - ix[:-1]) == step).all():
        raise ValueError("bars must be ascending, regular and unique")
    return step


def _num(frame: pd.DataFrame, name: str) -> pd.Series:
    if name not in frame:
        return pd.Series(np.nan, index=frame.index)
    s = pd.to_numeric(frame[name], errors="coerce").astype(float)
    return s.where(np.isfinite(s))


def _positive(s: pd.Series) -> pd.Series:
    return s.where(s > 0)


def _pct(s: pd.Series, n: int = 1) -> pd.Series:
    return s.pct_change(n, fill_method=None)


def _rank(s: pd.Series, n: int = 60) -> pd.Series:
    return s.rolling(n).rank(pct=True)


def _score(*factors: pd.Series) -> pd.Series:
    return pd.concat(factors, axis=1).clip(0, 1).mean(axis=1, skipna=False)


def _z(s: pd.Series, n: int) -> pd.Series:
    history = s.shift().rolling(n)
    return (s - history.mean()) / _positive(history.std())


def _recent(flag: pd.Series, n: int) -> pd.Series:
    return flag.astype(float).rolling(n).max().eq(1)


def _target(flag: pd.Series, *inputs: pd.Series) -> pd.Series:
    return flag.astype(float).where(np.isfinite(pd.concat(inputs, axis=1)).all(axis=1))


class _Bars:
    """Shared price features, computed from the closed prefix only."""

    def __init__(self, frame: pd.DataFrame) -> None:
        self.step = _interval(frame)
        self.frame = frame
        cols = ["open", "high", "low", "close", "volume"]
        if not set(cols).issubset(frame):
            raise ValueError("missing OHLCV columns")
        self.o, self.h, self.l, self.c, self.v = (_num(frame, k) for k in cols)
        o, h, l, c, v = self.o, self.h, self.l, self.c, self.v
        if not ((l > 0) & (l <= o) & (l <= c) & (h >= o) & (h >= c) & (v >= 0)).all():
            raise ValueError("invalid OHLCV bar")
        self.r = _pct(c)
        self.sd = self.r.rolling(20).std()
        self.avg = c.rolling(20).mean()
        self.slope = _pct(self.avg, 5)
        self.eff = c.diff(20).abs() / _positive(c.diff().abs().rolling(20).sum())
        self.width = _rank(c.rolling(20).std() / self.avg)
        self.relvol = v / _positive(v.shift().rolling(20).median())
        self.vwap = (c * v).rolling(12).sum() / _positive(v.rolling(12).sum())
        self.atr = (
            (np.maximum(h, c.shift()) - np.minimum(l, c.shift())).rolling(14).mean()
        )
        self.atr_rank = _rank(self.atr / c)
        up, down = h.diff(), -l.diff()
        plus = (
            up.where((up > 0) & (up > down), 0).ewm(alpha=1 / 14, adjust=False).mean()
        )
        minus = (
            down.where((down > 0) & (down > up), 0)
            .ewm(alpha=1 / 14, adjust=False)
            .mean()
        )
        dx = 100 * (plus - minus).abs() / _positive(plus + minus)
        self.adx = dx.ewm(alpha=1 / 14, min_periods=28, adjust=False).mean()
        self.breadth = self.extra("breadth").where(lambda s: s.between(0, 1))
        self.btc = _positive(self.extra("btc_close"))
        self.oi = _positive(self.extra("open_interest"))
        self.liq = self.extra("liquidation_usd").where(lambda s: s >= 0)
        self.funding = self.extra("funding_rate")
        self.spot = _positive(self.extra("spot_close"))
        self.perp = _positive(self.extra("perp_close"))
        self.premium = self.perp / self.spot - 1
        buy = self.extra("buy_volume")
        self.delta = 2 * buy.where(buy.between(0, v)) - v
        self.refill = self.extra("bid_refill").where(lambda s: s >= 0)
        self.impact = self.r.abs() / _positive(c * v)
        self.depth = self.extra("ask_depth").where(lambda s: s >= 0)
        self.cost = _positive(self.extra("roundtrip_cost"))

    def extra(self, name: str) -> pd.Series:
        return _num(self.frame, name)

    def regime(self) -> pd.Series:
        # Breadth and liquidation confirmation, when provided, are never backfilled.
        # Price-only panic requires a three-sigma loss on exceptional volume.
        rising = self.slope > 0
        shock = self.r < -3 * self.sd.shift()
        panic = shock & (self.relvol > 2)
        if "liquidation_usd" in self.frame:
            panic &= self.liq > self.liq.shift().rolling(60).quantile(0.95)
        strong = rising & (self.adx > 25) & (self.adx.diff() > 0) & (self.c > self.avg)
        down = ~rising & (self.adx > 25) & (self.c < self.avg)
        if "breadth" in self.frame:
            strong &= self.breadth > 0.6
            down &= self.breadth < 0.4
        raw = pd.Series(
            np.select(
                [
                    panic,
                    down,
                    rising & (self.breadth.diff(5) < -0.1) & (self.relvol < 1),
                    (self.width < 0.15) & (self.atr_rank < 0.25),
                    strong,
                    (self.sd > 1.3 * self.sd.shift(5)) & (self.relvol > 1.5),
                    (self.adx < 20) & (self.eff < 0.3) & (self.atr_rank < 0.7),
                    rising & (self.sd.diff(5) < 0),
                ],
                [
                    "Panic",
                    "Strong downtrend",
                    "Distribution",
                    "Compression",
                    "Strong uptrend",
                    "Expansion",
                    "Sideways",
                    "Weak uptrend",
                ],
                default="Uncertain",
            ),
            index=self.c.index,
        )
        # Confirm risk-on states twice. Immediate risk-off overrides any prior label.
        confirm = raw.eq(raw.shift()) | raw.isin(
            ["Uncertain", "Panic", "Strong downtrend", "Distribution"]
        )
        ready = self.width.notna() & self.atr_rank.notna()
        if "breadth" in self.frame:
            ready &= self.breadth.notna()
        if "liquidation_usd" in self.frame:
            ready &= self.liq.rolling(61).count().eq(61)
        return raw.where(confirm, "Uncertain").where(ready)


def regimes(frame: pd.DataFrame) -> pd.Series:
    """Market state, with unavailable warm-up observations left missing."""
    return _Bars(frame).regime()


def composites(frame: pd.DataFrame) -> pd.DataFrame:
    """Scores in [0, 1] except dimensionless opportunity/cost. No imputation.

    Disagreement is one minus the absolute average vote of independent families.
    Signal decay is a retrospective outcome, kept separate via signal_decay.
    """
    b = _Bars(frame)
    c, v = b.c, b.v
    time = pd.Series(np.arange(len(c)), index=c.index, dtype=float)
    trend = _score(
        b.eff,
        c.rolling(20).corr(time) ** 2,
        b.relvol / 2,
        b.breadth,
        1 - (c.rolling(20).max() - c) / (4 * _positive(b.atr)),
        1 - b.sd.rolling(20).std() / _positive(b.sd.rolling(20).mean()),
    )
    wick = (np.minimum(c, b.o) - b.l) / _positive(b.h - b.l)
    exhaustion = _score(
        _rank(-b.delta),
        1 - _rank(b.impact),
        _rank(-_pct(b.oi)),
        _rank(b.liq / b.oi),
        wick,
        _rank(b.refill),
        _rank(b.r),
    )
    breakout = _score(
        b.width.lt(0.25).where(b.width.notna()).shift().rolling(12).mean(),
        1 - b.width.shift(),
        (c - b.h.shift().rolling(12).max()) / _positive(b.atr),
        b.relvol / 2,
        (c - b.l) / _positive(b.h - b.l),
        1 - _rank(b.depth),
        _rank(_pct(b.btc)),
    )
    crowding = _score(
        _rank(b.funding),
        _rank(_pct(b.oi)),
        _rank(b.premium),
        _rank(b.r.diff()),
        _rank(b.liq / b.oi),
    )
    votes = pd.concat(
        [
            b.slope,
            _pct(c, 3),
            b.breadth - 0.5,
            b.delta / _positive(v),
            -b.funding,
            _pct(c, 10) - _pct(b.btc, 10),
        ],
        axis=1,
    )
    return pd.DataFrame(
        {
            "trend_quality": trend,
            "selling_exhaustion": exhaustion,
            "breakout_quality": breakout,
            "crowding": crowding,
            "participation": b.breadth,
            "opportunity_to_cost": b.extra("expected_edge") / b.cost,
            "disagreement": 1 - np.sign(votes).mean(axis=1, skipna=False).abs(),
        }
    )


def signal_decay(frame: pd.DataFrame, entries: pd.Series) -> pd.DataFrame:
    """Retrospective net outcomes indexed by *realization* close, never features.

    Require a cost estimate at the entry decision. Exact horizons only.
    """
    b = _Bars(frame)
    if not entries.index.equals(frame.index):
        raise ValueError("misaligned entries")
    returns = {}
    for horizon in ("1min", "5min", "15min", "30min", "1h", "4h", "1D"):
        horizon_td = pd.Timedelta(horizon)
        if b.step is None or horizon_td % b.step:
            continue
        bars = horizon_td // b.step
        if bars >= len(frame):
            returns[horizon] = np.nan
            continue
        result = b.c / b.o.shift(bars - 1) - 1 - b.cost.shift(bars)
        returns[horizon] = result.where(entries.shift(bars).eq(1))
    return pd.DataFrame(returns, index=frame.index)


def _ou(log_price: pd.Series, efficiency: pd.Series) -> pd.Series:
    """Trailing AR(1) fit with an intercept; no parameters fitted to today's bar.

    Screen for positive sub-unit persistence and a negative slope t statistic
    in the lagged-level regression. This is an exploratory filter, not a
    declaration of stationarity. Expire at twice the entry half-life.
    """
    y = log_price.shift()
    x = y.shift()
    window = 90
    hist = x.rolling(window)
    phi = hist.cov(y) / _positive(hist.var())
    mean = (y.rolling(window).mean() - phi * hist.mean()) / (1 - phi).where(phi < 1)
    residual_var = y.rolling(window).var() - phi**2 * hist.var()
    se = np.sqrt(_positive(residual_var) / (window - 2) / _positive(hist.var()))
    stable = phi.between(0, 1, inclusive="neither") & ((phi - 1) / se < -2.9)
    half = -np.log(2) / np.log(phi.where(stable))
    z = (log_price - mean) / np.sqrt(
        _positive(residual_var) / (1 - phi**2).where(stable)
    )
    trigger = (z < -1.5) & (z.shift() >= -1.5) & (efficiency < 0.5)
    end = (z >= 0) | ~stable | (efficiency > 0.6)
    i = pd.Series(np.arange(len(y)), index=y.index)
    expires = (i + np.ceil(2 * half)).where(trigger).mask(end, -1).ffill()
    return _target((i < expires) & ~end, phi, efficiency, se)


def residual_reversion(frame: pd.DataFrame) -> pd.Series:
    """OU on the BTC-adjusted spread using rolling, lagged log-price beta."""
    b = _Bars(frame)
    btc, price = np.log(b.btc), np.log(b.c)
    fit = btc.shift().rolling(60)
    beta = fit.cov(price.shift()) / _positive(fit.var())
    # Center both legs on the fit sample. Omitting the intercept would make
    # a change of quote units add a time-varying term whenever beta changes.
    spread = (price - price.shift().rolling(60).mean()) - beta * (btc - fit.mean())
    return _ou(spread, b.eff)


def _pullback(b: _Bars) -> pd.Series:
    """Multi-horizon pullback. Always exclude the current UTC calendar day."""
    if b.step is None or b.step > pd.Timedelta("4h"):
        return pd.Series(np.nan, index=b.c.index)
    day = b.c.index.normalize()
    daily = b.c.groupby(day).last()
    ema_slope = daily.ewm(span=50, min_periods=50, adjust=False).mean().diff().shift()
    rising = pd.Series(ema_slope.reindex(day).to_numpy(), index=b.c.index)
    # On coarser feeds use the finest observable bar for shorter horizons.
    four, hour, quarter = (
        max(1, pd.Timedelta(h) // b.step) for h in ("4h", "1h", "15min")
    )
    up = b.h.rolling(four).max().diff(four)
    down = -b.l.rolling(four).min().diff(four)
    retreat = (_pct(b.c, hour) < 0) & (b.v.rolling(hour).mean().diff(hour) < 0)
    stable = b.l.rolling(quarter).min().diff(quarter) >= 0
    reclaim = (b.c > b.vwap) & (b.c.shift() <= b.vwap.shift()) & (b.relvol > 1)
    return _target(
        (rising > 0)
        & (up > down)
        & (up > 0)
        & _recent(retreat.shift(fill_value=False), hour * 2)
        & stable
        & reclaim,
        rising,
        up,
        down,
        b.vwap,
        b.relvol,
    )


def _anchor(b: _Bars) -> pd.Series:
    # With no user anchors, the first observed bar and each new 20-bar low
    # start a fresh volume-weighted cost basis. Missing event flags invalidate
    # the current anchor until the next explicit reset.
    if "anchor" in b.frame:
        flag = b.extra("anchor")
        reset = flag.eq(1)
        known = flag.isin([0, 1]).groupby(reset.cumsum()).cummin() & reset.cummax()
    else:
        reset = b.l <= b.l.shift().rolling(20).min()
        known = pd.Series(True, index=b.c.index)
    groups = reset.cumsum()
    cost = (b.c * b.v).groupby(groups).cumsum() / _positive(
        b.v.groupby(groups).cumsum()
    )
    return cost.where(known)


def _regime_target(b: _Bars) -> pd.Series:
    regime = b.regime()
    # A breakout can itself end compression, so lag the compression label.
    breakout = regime.shift().eq("Compression") & (b.c > b.h.shift().rolling(12).max())
    momentum = (
        regime.isin(["Strong uptrend", "Expansion"]) & (b.c > b.avg) & (b.slope > 0)
    )
    dip = regime.eq("Weak uptrend") & (b.c < b.avg) & (b.r > 0)
    revert = regime.eq("Sideways") & (_z(b.c, 20) < -1)
    risk_off = regime.isin(["Strong downtrend", "Distribution", "Panic"])
    return (
        (momentum | dip | revert | (breakout & ~risk_off))
        .astype(float)
        .where(regime.notna())
    )


def _failed_breakout(b: _Bars) -> pd.Series:
    if b.step is None:
        return pd.Series(np.nan, index=b.c.index)
    bars = max(2, pd.Timedelta("1D") // b.step)
    support = b.l.shift().rolling(bars).min()
    resistance = b.h.shift().rolling(bars).max()
    spring = (b.l < support) & (b.c > support) & (b.relvol > 1.5)
    retest = (b.l >= support.shift()) & (b.l <= support.shift() + b.atr / 2)
    trap = (b.h > resistance) & (b.c < resistance)
    return _target(
        spring.shift(fill_value=False) & retest & (b.r > 0) & ~trap,
        support.shift(),
        b.relvol.shift(),
        b.atr,
    )


def failed_breakout_sides(frame: pd.DataFrame) -> pd.DataFrame:
    """Long reclaim and symmetric short trap, scored separately in research.

    A failed high is an exit in the spot policy, never a funded short. The
    research-only short side must account for financing and collateral.
    """
    b = _Bars(frame)
    out = pd.DataFrame(np.nan, index=frame.index, columns=["long", "short"])
    if b.step is None or not pd.Timedelta("5min") <= b.step <= pd.Timedelta("4h"):
        return out
    bars = max(2, pd.Timedelta("1D") // b.step)
    resistance = b.h.shift().rolling(bars).max()
    support = b.l.shift().rolling(bars).min()
    trap = (b.h > resistance) & (b.c < resistance) & (b.relvol > 1.5)
    retest = (b.h <= resistance.shift()) & (b.h >= resistance.shift() - b.atr / 2)
    spring = (b.l < support) & (b.c > support)
    out["long"] = _failed_breakout(b)
    out["short"] = _target(
        trap.shift(fill_value=False) & retest & (b.r < 0) & ~spring,
        resistance.shift(),
        b.relvol.shift(),
        b.atr,
    )
    return out


def _compression(b: _Bars) -> pd.Series:
    high = b.h.shift().rolling(12).max()
    low = b.l.shift().rolling(12).min()
    narrow = (high - low) <= 5 * b.atr.shift()
    btc = _pct(b.btc, 20)
    fire = (
        (b.width.shift() < 0.15)
        & (b.atr_rank.shift() < 0.25)
        & narrow
        & (b.c > high)
        & (b.relvol > 2)
        & (btc > 0)
    )
    # Stop on failed breakout, trailing volatility stop, lost momentum or timeout.
    level = high.where(fire).ffill(limit=11)
    stop = (b.c < level) | (b.c < b.c.rolling(5).max() - 2 * b.atr) | (_pct(b.c, 3) < 0)
    state = pd.Series(1.0, index=b.c.index).where(fire).mask(stop, 0.0).ffill(limit=11)
    return _target(state.eq(1), b.width.shift(), b.atr_rank.shift(), b.relvol, btc)


def lead_lag(frame: pd.DataFrame, leader: str = "btc_close") -> pd.Series:
    """Standardized beta residual for any aligned leader price series."""
    b = _Bars(frame)
    return _lag(b, _positive(b.extra(leader)))


def lead_lag_network(panel: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """All ordered leader/follower hypotheses on a common observation clock.

    For screening only. Apply delays, costs and family-wide selection controls
    before drawing conclusions about any pair.
    """
    if len(panel) < 2:
        raise ValueError("need multiple markets")
    bars = {name: _Bars(frame) for name, frame in panel.items()}
    index = next(iter(panel.values())).index
    if not all(index.equals(frame.index) for frame in panel.values()):
        raise ValueError("misaligned market histories")
    pairs = {
        (leader, follower): _lag(target, source.c)
        for follower, target in bars.items()
        for leader, source in bars.items()
        if leader != follower
    }
    result = pd.DataFrame(pairs)
    result.columns.names = ["leader", "follower"]
    return result


def lag_features(follower: pd.Series, leader: pd.Series) -> pd.DataFrame:
    """Causal residual, shock and eligibility on a regular clock. Keep gaps as NaN."""
    if not follower.index.equals(leader.index):
        raise ValueError("misaligned lag histories")
    change = _pct(leader)
    returns = _pct(follower)
    fit = change.shift().rolling(60)
    beta = fit.cov(returns.shift()) / _positive(fit.var())
    residual = returns - beta * change
    z = _z(residual, 30)
    shock = _z(change, 30)
    eligible = _target((shock > 1.5) & (change > 0) & (beta > 0), z, shock, beta)
    return pd.DataFrame(
        {
            "shock": shock,
            "residual_z": z,
            "eligible": eligible,
            "signal": eligible * (z < -1.5),
        }
    )


def _lag(b: _Bars, leader: pd.Series) -> pd.Series:
    result = lag_features(b.c, leader)["signal"].rename(None)
    if "event_score" in b.frame:
        event = b.extra("event_score")
        result = result.mask(event < 0, 0).where(event.between(-1, 1) & result.notna())
    return result


def _absorption(b: _Bars) -> pd.Series:
    heavy = b.delta.shift().rolling(40).quantile(0.1)
    refill = b.refill.shift().rolling(20).median()
    impact = b.impact.shift().rolling(40).quantile(0.25)
    absorbed = (
        (b.r <= 0)
        & (b.delta < 0)
        & (b.delta < heavy)
        & (b.impact < impact)
        & (b.refill > refill)
    )
    return _target(
        absorbed.shift(fill_value=False) & (b.r > 0),
        heavy,
        refill,
        impact,
        b.delta,
        b.refill,
    )


def _liquidation(b: _Bars) -> pd.Series:
    tail = b.liq.shift().rolling(60).quantile(0.95)
    flush = (
        (b.r < -2 * b.sd.shift())
        & (b.liq > tail)
        & (_pct(b.oi) < -0.03)
        & (b.delta < 0)
    )
    absorbing = (b.r <= 0) & (b.delta < 0) & (b.impact < b.impact.shift())
    recovery = (b.c > b.vwap) & (b.r > 0) & (b.delta > 0)
    # Keep the order of events: a sell-off, subsequent absorption, recovery.
    after_flush = absorbing & _recent(flush.shift(fill_value=False), 3)
    return _target(
        _recent(after_flush, 4) & recovery,
        tail,
        b.liq,
        b.delta.rolling(6).mean(),
        b.oi.rolling(7).mean(),
        b.vwap,
    )


def _funding(b: _Bars) -> pd.Series:
    tail = b.funding.shift().rolling(60).quantile(0.1)
    short_build = (
        (b.funding < 0) & (b.funding <= tail) & (_pct(b.oi, 3) > 0) & (_pct(b.c, 3) < 0)
    )
    covering = (b.funding.diff() > 0) & (b.r > 0) & (b.oi.diff() < 0)
    return _target(
        _recent(short_build, 5) & covering, tail, b.funding, b.oi.rolling(8).mean()
    )


def _pair_signals(b: _Bars) -> tuple[pd.Series, pd.Series]:
    # Only count the known next funding payment, never extrapolate it over a
    # longer holding interval. Test whether one payment covers all costs.
    financing = b.extra("borrow_cost").where(lambda s: s >= 0)
    carry = _target(
        (b.premium > 0) & (b.funding * b.perp / (b.spot + b.perp) > b.cost + financing),
        b.funding,
        b.premium,
        b.cost,
        financing,
    )
    annual = pd.Timedelta("365D") / b.step if b.step is not None else np.nan
    realized = np.log(b.c).diff().rolling(20).std() * np.sqrt(annual)
    iv = _positive(b.extra("implied_vol"))
    options = _target(realized > 1.2 * iv, iv, realized)
    return carry, options


def signals(frame: pd.DataFrame) -> pd.DataFrame:
    """Binary decisions at close for the next bar. See TIMEFRAMES and HEDGED."""
    b = _Bars(frame)
    result = pd.DataFrame(np.nan, index=frame.index, columns=STRATEGIES)
    if b.step is None:
        return result
    c = b.c
    rank, sector = b.extra("strength_rank"), b.extra("sector_rank")
    peer = _positive(b.extra("peer_close"))
    corr = b.r.shift().rolling(40).corr(_pct(peer).shift())
    dislocation = _z(np.log(c / peer), 40)
    spot_gap = _z(b.premium, 40)
    faster = _positive(b.extra("venue_close"))
    venue_gap = _z(np.log(faster / c), 40)
    spread = b.extra("spread_bps").where(lambda s: s >= 0)
    spread_normal = spread.shift().rolling(20).median()
    thin = b.depth.shift().rolling(40).quantile(0.2)
    anchor = _anchor(b)
    event = b.extra("event_score").where(lambda s: s.between(-1, 1))
    unlock = b.extra("unlock_fraction").where(lambda s: s >= 0)
    flow = _z(b.extra("stablecoin_flow"), 30)
    carry, options = _pair_signals(b)
    weekend = c.index.day_of_week >= 5
    # Minute and hourly bars are hypotheses in bar time except explicit
    # calendar and resampled filters. Keep the entry policy independent of
    # position sizing (see exposure and rotation_weights).
    choices = (
        _regime_target(b),
        _compression(b),
        _liquidation(b),
        _lag(b, b.btc),
        _target(
            (rank <= 3) & (b.breadth > 0.5),
            rank.where((rank >= 1) & (rank % 1 == 0)),
            b.breadth,
        ),
        _funding(b),
        _failed_breakout(b),
        _ou(np.log(c), b.eff),
        _absorption(b),
        _pullback(b),
        _target(
            (spot_gap < -1.5) & (_pct(b.spot) > 0) & (_pct(b.perp) < _pct(b.spot)),
            spot_gap,
            _pct(b.spot),
        ),
        _target((venue_gap > 2) & (_pct(faster) > 0), venue_gap),
        _target(
            (c > b.h.shift().rolling(20).max())
            & (b.depth < thin)
            & (spread <= spread_normal),
            thin,
            b.depth,
            spread,
            spread_normal,
        ),
        _target(
            (corr > 0.6) & (dislocation < -2) & (_pct(peer) > 0), corr, dislocation
        ),
        _target(
            (c > b.avg)
            & (b.slope > 0)
            & (b.sd < b.sd.shift().rolling(60).quantile(0.9)),
            b.slope,
            b.sd.shift().rolling(60).mean(),
        ),
        _target(
            (_pct(b.btc, 5) < 0) & (b.breadth.diff(5) > 0.1) & (b.breadth > 0.5),
            _pct(b.btc, 5),
            b.breadth.diff(5),
        ),
        _target((c > anchor) & (c.shift() <= anchor.shift()), anchor, anchor.shift()),
        carry,
        _target(
            weekend & (_z(c, 20).shift() < -2) & (b.relvol.shift() < 0.8) & (b.r > 0),
            _z(c, 20).shift(),
            b.relvol.shift(),
        ),
        _target((event > 0.5) & (b.r > 0) & (b.relvol > 1.5), event, b.relvol),
        _target((unlock < 0.01) & (b.slope > 0), unlock, b.slope),
        _target((flow > 1) & (b.r > 0), flow),
        _target(
            (sector <= 2) & (b.breadth > 0.5),
            sector.where((sector >= 1) & (sector % 1 == 0)),
            b.breadth,
        ),
        options,
        _target(
            (b.eff < 0.3) & (c <= b.avg - b.atr) & (b.adx < 20), b.eff, b.atr, b.adx
        ),
    )
    for (name, (lo, hi)), target in zip(TIMEFRAMES.items(), choices, strict=True):
        if pd.Timedelta(lo) <= b.step <= pd.Timedelta(hi):
            result[name] = target
    return result


def exposure(frame: pd.DataFrame) -> pd.DataFrame:
    """Fractional next-open targets for annual 30% vol and three-step grid.

    The grid is a closing-price inventory staircase, never assumed maker fills.
    """
    b = _Bars(frame)
    out = signals(frame)
    trend, grid = STRATEGIES[14], STRATEGIES[24]
    if b.step is not None:
        annual = pd.Timedelta("365D") / b.step
        out[trend] *= (0.30 / (_positive(b.sd) * np.sqrt(annual))).clip(upper=1)
        steps = np.floor((b.avg - b.c) / _positive(b.atr)).clip(0, 3)
        out[grid] *= steps / 3
    return out


def hedged_positions(frame: pd.DataFrame) -> pd.DataFrame:
    """Intended package at each bar's open, from the preceding close only."""
    return signals(frame)[list(HEDGED)].shift()


def hedged_returns(frame: pd.DataFrame) -> pd.DataFrame:
    """One-bar, open-to-close research packages, returned by realization time.

    Carry buys one spot unit and sells one linear perp unit at spot_open and
    perp_open. realized_funding is a fraction of opening perp notional actually
    received by that short during this interval (signed, zero if none).
    Options buys a straddle at straddle_ask_open and sells the SAME contract at
    straddle_bid_close. Trade -straddle_delta_open spot units for an initial
    delta hedge. Option prices must be quoted per base unit, delta in [-1,1].
    Normalize by gross opening notional, then subtract observed roundtrip_cost
    (excluding already quoted option spread) and borrow_cost each active bar.
    Both legs are closed each bar. No intrabar margin or liquidation simulation.
    Missing execution observations on a selected bar produce NaN, never cash.
    """
    b = _Bars(frame)
    active = hedged_positions(frame)
    spot = _positive(b.extra("spot_open"))
    perp = _positive(b.extra("perp_open"))
    funding = b.extra("realized_funding")
    carry = ((b.spot - spot) - (b.perp - perp) + perp * funding) / (spot + perp)
    ask = _positive(b.extra("straddle_ask_open"))
    bid = b.extra("straddle_bid_close").where(lambda s: s >= 0)
    delta = b.extra("straddle_delta_open").where(lambda s: s.between(-1, 1))
    option = (bid - ask - delta * (b.spot - spot)) / (ask + delta.abs() * spot)
    cost = b.cost + b.extra("borrow_cost").where(lambda s: s >= 0)
    gross = pd.DataFrame({HEDGED[0]: carry, HEDGED[1]: option})
    net = gross.sub(cost, axis=0)
    return net.where(np.isfinite(net)).mask(active.eq(0), 0.0).where(active.notna())


def _cross_section(panel: Mapping[str, pd.DataFrame]) -> tuple[pd.DataFrame, ...]:
    """Require explicit membership even before listing and after delisting."""
    if not panel:
        raise ValueError("empty universe")
    first = next(iter(panel.values()))
    step = _interval(first)
    if (
        step is None
        or not pd.Timedelta("4h") <= step <= pd.Timedelta("1D")
        or pd.Timedelta("1D") % step
    ):
        raise ValueError("use aligned whole-day divisors between 4h and 1D")
    day = pd.Timedelta("1D") // step
    for f in panel.values():
        if not first.index.equals(f.index) or not f.columns.is_unique:
            raise ValueError("misaligned universe")

    def column(name: str) -> pd.DataFrame:
        return pd.DataFrame({k: _num(panel[k], name) for k in sorted(panel)})

    membership = column("eligible")
    if not membership.isin([0, 1]).all().all():
        raise ValueError("explicit point-in-time eligible (0/1) required")
    active = membership.eq(1)
    c, v, btc = column("close"), column("volume"), column("btc_close")
    c = c.where(c > 0)
    btc = btc.where(btc > 0)
    v = v.where(v >= 0)
    if (active & (c.isna() | v.isna() | btc.isna())).any().any():
        raise ValueError("missing active market observation")
    if (btc.where(active).nunique(axis=1) > 1).any():
        raise ValueError("inconsistent BTC reference prices")
    one = c.pct_change(day, fill_method=None)
    week = c.pct_change(7 * day, fill_method=None)
    month = c.pct_change(30 * day, fill_method=None)
    excess = week - btc.pct_change(7 * day, fill_method=None)
    risk = c.pct_change(fill_method=None).rolling(30 * day).std()
    turnover = (c * v).rolling(7 * day).mean()
    growth = turnover / turnover.shift(7 * day).replace(0, np.nan) - 1
    draw = c / c.rolling(30 * day).max() - 1
    eligible = (
        active
        & (v > 0)
        & (risk > 0)
        & (c.rolling(30 * day + 1).count() == 30 * day + 1)
    )
    # Every rank uses the same investible cross-section. Never include a
    # delisted symbol in ranks merely because its price history still exists.
    factors = (
        one,
        week,
        month,
        excess,
        month / risk.where(risk > 0),
        growth,
        turnover,
        draw,
    )
    for factor in factors:
        eligible &= np.isfinite(factor)
    score = sum(f.where(eligible).rank(axis=1, pct=True) for f in factors) / len(
        factors
    )
    measures = (
        c - c.rolling(20 * day).mean(),
        c - c.rolling(50 * day).mean(),
        c - c.shift().rolling(7 * day).max(),
        excess,
        growth,
        one,
    )
    votes = sum((m > 0).astype(float).where(m.notna()) for m in measures) / len(
        measures
    )
    return score, risk, votes.where(eligible), active


def participation(panel: Mapping[str, pd.DataFrame]) -> pd.Series:
    """Mean of six equal-weight breadth fractions over seasoned eligible assets."""
    return _cross_section(panel)[2].mean(axis=1)


def rotation_weights(
    panel: Mapping[str, pd.DataFrame],
    top: int = 3,
    inverse_vol: bool = False,
    by_sector: bool = False,
    *,
    use_breadth: bool = True,
) -> pd.DataFrame:
    """Close decisions for next opens. Default to cash if participation <= 50%.

    Supply synchronized 4h–daily bars with eligible (0/1), close, volume and
    btc_close for each historical asset. Missing inactive quotes are permitted.
    Rank only seasoned liquid assets. Optionally rank sectors by mean asset
    score and split each selected sector's equal share across its members,
    using sector labels known on each bar. Equal ranks break alphabetically.
    Rebalance costs and delisting losses must be modeled by the caller.
    """
    if type(top) is not int or top < 1:
        raise ValueError("top must be a positive integer")
    score, risk, votes, active = _cross_section(panel)
    ready = score.notna()
    breadth = votes.mean(axis=1).where((~ready | votes.notna()).all(axis=1))
    if not use_breadth:
        breadth = breadth.where(breadth.isna(), 1.0)
    raw = (
        1 / risk.where(risk > 0)
        if inverse_vol
        else pd.DataFrame(1.0, index=score.index, columns=score.columns)
    )
    if by_sector:
        if any("sector" not in f for f in panel.values()):
            raise ValueError("sector labels required")
        sectors = pd.DataFrame({name: panel[name]["sector"] for name in score})
        if (active & (sectors.isna() | sectors.eq(""))).any().any():
            raise ValueError("missing active sector")
        # Rank sectors independently on each date. No grouping by an asset's
        # last-known or present-day classification.
        weights = pd.DataFrame(0.0, index=score.index, columns=score.columns)
        for t in score.index[breadth > 0.5]:
            sector = sectors.loc[t].where(ready.loc[t])
            strongest = score.loc[t].groupby(sector).mean().nlargest(top)
            bases = raw.loc[t].where(sector.isin(strongest.index))
            split = bases / bases.groupby(sector).transform("sum")
            weights.loc[t] = split.fillna(0.0) / len(strongest)
    else:
        selected = score.rank(axis=1, ascending=False, method="first") <= top
        weights = raw.where(selected, 0.0)
        weights = weights.div(weights.sum(axis=1).replace(0, np.nan), axis=0)
    weights.loc[breadth <= 0.5] = 0.0
    weights.loc[breadth.isna()] = np.nan
    weights.loc[~active.any(axis=1)] = 0.0
    return weights
