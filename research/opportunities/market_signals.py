"""Offline SOL spot experiments 6–8. Times are UTC decisions after data receipt.

Use DatetimeIndex and one immutable venue, quote currency and SOL size per run.
Inputs are point-in-time observations. Do not backfill or round late receipts
down to earlier decisions. Missing readings are NaN. The caller must establish
sequence continuity, pool identities and time of availability before ingestion.

* liquidity_signals(book, start) takes hourly closes and observed book quotes.
* route_signals(reference, routes) checks all routes received in ten seconds.
* premium_signals(panel) evaluates the spot/perpetual path every five minutes.
* replay(signals, quotes, ...) scores the returned arms with subsequent quotes.

For instance, use replay(premium_signals(panel).drop(columns="jump"), quotes,
hours=4, size=1, currency="USDT", fee_bp=10) for a one-SOL illustration.
A signal-only candle study cannot substitute for an execution tape.
"""

from __future__ import annotations

from itertools import combinations
from math import isfinite

import numpy as np
import pandas as pd


def _check(frame, fields, *, step=None, repeats=False):
    t = frame.index
    if (
        not isinstance(t, pd.DatetimeIndex)
        or str(t.tz) != "UTC"
        or t.hasnans
        or not t.is_monotonic_increasing
        or (not repeats and not t.is_unique)
        or not frame.columns.is_unique
        or not set(fields.split()).issubset(frame.columns)
    ):
        raise ValueError(f"ordered UTC observations required with {fields}")
    if step and not t.equals(t.floor(step)):
        raise ValueError(f"unaligned {step} grid")
    for name in fields.split():
        if (
            name not in ("currency", "label", "pools")
            and frame[name].dtype.kind not in "iuf"
        ):
            raise ValueError(f"numeric {name} required")


def premium_signals(panel, *, require_rising_oi=True):
    """spot, perp and oi are simultaneous prices and OI in contracts.

    Use only complete observations known at the cut, with NaN for unavailable
    or stale components. Jump and compression are diagnostic event flags. A
    jump must widen the perp/spot ratio. Require compression on a later cut.
    All arms have the same decision time and cooldown regardless of outcome.
    Disabling the OI direction test still requires usable measurements.
    """
    _check(panel, "spot perp oi", step="5min")
    prices = panel[["spot", "perp", "oi"]].to_numpy(dtype=float, na_value=np.nan)
    valid = np.isfinite(prices).all(axis=1) & (prices > 0).all(axis=1)
    spot, perp, oi = prices.T
    out = np.zeros((len(panel), 5), dtype=bool)
    bars = pd.Timedelta(minutes=5)
    pending = None
    blocked_until = None
    count = 0
    for i, t in enumerate(panel.index):
        if not valid[i] or (i and t - panel.index[i - 1] != bars):
            count = 0
            pending = None
        if not valid[i]:
            continue
        count += 1
        if count < 4 or (blocked_until is not None and t < blocked_until):
            continue
        ratio = perp[i] / spot[i]
        if pending is None:
            base = perp[i - 3] / spot[i - 3]
            rising = oi[i] > oi[i - 3]
            if (
                perp[i] >= 1.02 * perp[i - 3]
                and (rising or not require_rising_oi)
                and ratio > base
            ):
                out[i, 0] = True
                pending = i
            continue
        j = pending
        if ratio <= perp[j - 3] / spot[j - 3]:
            gain = perp[j] - perp[j - 3]
            momentum = spot[i] >= spot[j] * (1 + gain / (2 * perp[j - 3]))
            retains = perp[i] >= perp[j - 3] + 0.75 * gain
            out[i, 1:] = (
                True,
                momentum and retains,
                perp[i] < perp[j] and not momentum,
                momentum,
            )
            blocked_until = t + 49 * bars
            pending = None
        elif i - j == 12:
            pending = None
    return pd.DataFrame(
        out,
        index=panel.index,
        columns=["jump", "compression", "takeover", "retreat", "momentum"],
    )


def _market(frame, size, currency):
    if not np.isfinite(size) or size <= 0:
        raise ValueError("positive fixed SOL quantity required")
    if not isinstance(currency, str) or not currency.strip():
        raise ValueError("quote currency required")
    if not (frame["size"].eq(size) & frame.currency.eq(currency)).fillna(False).all():
        raise ValueError("changed SOL quantity or quote currency")


def _fresh(frame, fields):
    values = frame[fields.split()]
    return (np.isfinite(values) & values.gt(0)).fillna(False).all(
        axis=1
    ) & frame.age_s.between(0, 10).fillna(False)


def liquidity_gate(book):
    """Nullable hourly pass flag. age_s is the oldest component age in seconds.

    bid/ask are the top of book, buy/sell are book VWAPs for size SOL and
    sell_small the VWAP for one tenth the size. No fill extrapolation. Reject
    invalid quotes, incomplete weeks, and gaps even at the lookback boundary.
    """
    _check(book, "bid ask buy sell sell_small size age_s", step="h")
    if book.empty or book["size"].nunique(dropna=False) != 1:
        raise ValueError("one fixed size required")
    valid = (
        _fresh(book, "bid ask buy sell sell_small size")
        & (book.buy >= book.ask)
        & (book.ask > book.bid)
        & (book.bid >= book.sell_small)
        & (book.sell_small >= book.sell)
    )
    gap = ((book.sell_small - book.sell) / ((book.ask + book.bid) / 2)).where(valid)
    # A missing hourly row cannot be replaced with the 169th most recent sample.
    threshold = gap.rolling("7D", closed="left", min_periods=168).quantile(0.9)
    return gap.le(threshold).astype("boolean").where(gap.notna() & threshold.notna())


def liquidity_signals(book, start):
    """Add high, close and currency to the book. start is the first scoring cut.

    Fit a fixed spread threshold on prior, eligible breakouts to match the
    curvature filter's count as closely as ties allow. No outcome is used.
    """
    _check(book, "high close currency", step="h")
    gate = liquidity_gate(book)
    _market(book, book["size"].iat[0], book.currency.iat[0])
    high = book.high.where(np.isfinite(book.high) & book.high.gt(0))
    maximum = high.rolling("24h", closed="left", min_periods=24).max()
    breakout = (book.close.gt(maximum) & book.close.le(high)).fillna(False)
    candidate = breakout & gate.notna()
    spread = (book.ask - book.bid) / ((book.ask + book.bid) / 2)
    train = candidate & (book.index < start)
    if not train.any():
        raise ValueError("no earlier eligible breakout for calibration")
    ordered = spread[train].sort_values()
    n = int(gate[train].sum())
    threshold = float(ordered.iloc[n - 1]) if n else 0.0
    # Prefer the stricter threshold when a tie would overshoot by more.
    under = int((ordered < threshold).sum())
    if int((ordered <= threshold).sum()) - n > n - under:
        threshold = float(ordered.iloc[under - 1]) if under else 0.0
    eligible = candidate & (book.index >= start)
    out = pd.DataFrame(
        {
            "breakout": eligible,
            "curvature": eligible & gate.fillna(False),
            "spread": eligible & spread.le(threshold),
        }
    )
    out.attrs["market"] = (float(book["size"].iat[0]), book.currency.iat[0], 24)
    out.attrs["unavailable_breakouts"] = int(
        (breakout & gate.isna() & (book.index >= start)).sum()
    )
    out.attrs["calibration"] = {
        "events": int(train.sum()),
        "curvature_pass": n,
        "spread_pass": int(ordered.le(threshold).sum()),
        "threshold": threshold,
    }
    return out


def _pools(value):
    if not isinstance(value, (tuple, list, set, frozenset)) or not value:
        return None
    if not all(
        isinstance(x, str)
        and x
        and x.strip() == x
        and x.casefold() not in {"unknown", "n/a", "none", "null", "nan", "?"}
        for x in value
    ):
        return None
    return frozenset(value)


def route_signals(reference, routes):
    """Hourly reference contains high, sell, size, currency, age_s.

    high is the completed hour's maximum bid at the same size as its terminal
    bid (sell). routes contains label, pools (all canonical IDs for the path),
    size, currency, age_s and sell at its actual receipt time. At +10s use
    the latest message per label in [0,10]s. Unknown identity never counts
    as independent. A missing route after a high remains in the baseline.
    """
    _check(reference, "high sell size currency age_s", step="h")
    _check(routes, "label pools size currency sell age_s", repeats=True)
    if reference.empty:
        raise ValueError("missing reference")
    size, currency = reference["size"].iat[0], reference.currency.iat[0]
    _market(reference, size, currency)
    if not routes.label.map(lambda x: isinstance(x, str) and bool(x.strip())).all():
        raise ValueError("route label required")
    if pd.MultiIndex.from_arrays([routes.index, routes.label]).has_duplicates:
        raise ValueError("ambiguous simultaneous route update")
    valid = _fresh(reference, "high sell") & reference.high.ge(reference.sell)
    highs = reference.high.where(valid)
    maximum = highs.rolling("24h", closed="left", min_periods=24).max()
    breakout = valid & reference.sell.gt(maximum)
    wait = pd.Timedelta(seconds=10)
    out = pd.DataFrame(
        False, index=reference.index + wait, columns=["breakout", "labels", "disjoint"]
    )
    out.attrs["market"] = (float(size), currency, 4)
    for t in reference.index[breakout]:
        end = t + wait
        rows = routes.loc[t:end].drop_duplicates("label", keep="last")
        age = rows.age_s + (end - rows.index).total_seconds()
        matches = rows.loc[
            _fresh(rows, "sell")
            & age.le(10)
            & rows["size"].eq(size)
            & rows.currency.eq(currency)
            & rows.sell.gt(maximum.at[t])
        ]
        pools = [p for p in map(_pools, matches.pools) if p is not None]
        independent = any(x.isdisjoint(y) for x, y in combinations(pools, 2))
        out.loc[end] = [True, len(matches) >= 2, independent]
    return out


def replay(signals, quotes, *, hours, size, currency, fee_bp, delay_s=1):
    """Score synchronized, nonoverlapping spot opportunities in fixed units.

    quotes has the receipt timestamp as index and columns currency, size, age_s,
    bid, ask, buy, sell. The latter two are executable VWAPs at the stated size,
    before explicit fees. Mark a side missing if full size is unavailable.
    Select at exactly delay_s after decision and hours after entry, with no
    stale substitution or retries. Price impact is already included in VWAP.
    fee_bp is per side. A missed entry stays cash. An unresolved exit is
    reported separately and bounded at a total loss in the conservative mean.
    Every candidate reserves the same window across all arms, including skips.
    """
    _check(signals, "")
    _check(quotes, "currency size age_s bid ask buy sell")
    _market(quotes, size, currency)
    if "market" in signals.attrs and signals.attrs["market"] != (size, currency, hours):
        raise ValueError("replay must match signal size, currency and holding period")
    if not (
        signals.shape[1] > 0
        and all(t.kind == "b" for t in signals.dtypes)
        and not signals.isna().any().any()
        and isfinite(fee_bp)
        and 0 <= fee_bp < 10_000
        and isfinite(hours)
        and hours > 0
        and isfinite(delay_s)
        and delay_s > 0
    ):
        raise ValueError("require complete flags, valid costs and positive timing")
    fee = fee_bp / 10_000
    delay = pd.Timedelta(seconds=delay_s)
    hold = pd.Timedelta(hours=hours)
    if not delay or not hold:
        raise ValueError("unrepresentable timing")
    touch = _fresh(quotes, "bid ask") & quotes.ask.gt(quotes.bid)
    buys = quotes.buy.where(
        touch
        & _fresh(quotes, "buy")
        & quotes.buy.ge(quotes.ask)
        & quotes.age_s.lt(delay_s)
    )
    sells = quotes.sell.where(
        touch
        & _fresh(quotes, "sell")
        & quotes.sell.le(quotes.bid)
        & quotes.age_s.lt(hold.total_seconds())
    )
    events = []
    busy = None
    candidates = signals.loc[signals.any(axis=1)]
    for t, row in candidates.iterrows():
        if busy is not None and t < busy:
            continue
        entry = t + delay
        busy = entry + hold
        buy, sell = buys.get(entry), sells.get(busy)
        observed_buy = bool(pd.notna(buy))
        value = cost = None
        if observed_buy and pd.notna(sell):
            value = float(10_000 * (sell * (1 - fee) / (buy * (1 + fee)) - 1))
            mid = (quotes.bid.at[busy] + quotes.ask.at[busy]) / 2
            cost = float(10_000 * (1 - sell * (1 - fee) / mid))
        events.append(
            {
                "at": t.isoformat(),
                "arms": list(row.index[row]),
                "entry_available": observed_buy,
                "net_bp": value,
                "exit_cost_bp": cost,
            }
        )

    arms = {}
    for arm in signals.columns:
        selected = [e for e in events if arm in e["arms"]]
        completed = [e for e in selected if e["net_bp"] is not None]
        missed = sum(not e["entry_available"] for e in selected)
        missing = len(selected) - len(completed) - missed
        skipped = [
            e["net_bp"]
            for e in events
            if arm not in e["arms"] and e["net_bp"] is not None and e["net_bp"] > 0
        ]
        total = sum(e["net_bp"] for e in completed)
        arms[arm] = {
            "selected": len(selected),
            "missed_entry": missed,
            "unresolved_exit": missing,
            "completed": len(completed),
            "skipped_winners": len(skipped),
            "largest_skipped_win_bp": max(skipped, default=None),
            "mean_exit_cost_bp": (
                sum(e["exit_cost_bp"] for e in completed) / len(completed)
                if completed
                else None
            ),
            "mean_per_fill_bp": total / len(completed) if completed else None,
            "lower_per_opportunity_bp": (
                (total - 10_000 * missing) / len(events) if events else None
            ),
        }
    return {
        "candidates": len(candidates),
        "overlaps": len(candidates) - len(events),
        "arms": arms,
        "events": events,
    }
