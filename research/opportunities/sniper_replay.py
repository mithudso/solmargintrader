"""Reproduce the daily Sniper v2 audit on the existing hash-checked Kraken spot archive."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from urllib.request import urlopen

import numpy as np
import pandas as pd

from .btc_filter import panels
from .btc_rules import _daily
from .kraken_data import SOURCES
from .sniper_v2 import daily_features

OUTPUT = SOURCES.with_name("sniper_v2.json")
WINDOWS = (("2022-02-01", "2025-12-31"), ("2026-01-01", "2026-09-30"))
CASES = ((82, 1), (42, 1), (110, 1), (82, 2))
TAIL = (("2026-10-01", "2026-12-17"), ("2026-01-01", "2026-12-17"))
PAIRS = {
    "BTC": "XXBTZUSD",
    "ETH": "XETHZUSD",
    "LTC": "XLTCZUSD",
    "XRP": "XXRPZUSD",
    "ZEC": "XZECZUSD",
    **{s: s + "USD" for s in ("SOL", "ADA", "BCH", "DOT", "LINK")},
}


def extension(asset):
    """Pin the exact 78 complete public rows. Never include the evolving candle."""
    pair = PAIRS[asset]
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval=1440&since=1790812800"
    with urlopen(url, timeout=15) as response:
        payload = json.loads(response.read(512 * 1024))
    if payload["error"] or set(payload["result"]) != {pair, "last"}:
        raise ValueError("unexpected Kraken market")
    tape = payload["result"][pair]
    start, stop = 1790812800, 1797552000
    rows = [r for r in tape if start <= r[0] < stop]
    if (
        not tape
        or tape[-1][0] < stop
        or [r[0] for r in rows] != list(range(start, stop, 86400))
        or any(len(r) != 8 or r[7] <= 0 for r in rows)
    ):
        raise ValueError("incomplete closed Kraken extension")
    digest = hashlib.sha256(
        json.dumps(rows, separators=(",", ":")).encode()
    ).hexdigest()
    frame = pd.DataFrame(
        rows,
        columns=["time", "open", "high", "low", "close", "vwap", "volume", "trades"],
    )
    frame.index = pd.to_datetime(frame.pop("time"), unit="s", utc=True)
    return frame.drop(columns=["vwap", "trades"]).astype(float), {
        "url": url,
        "rows": len(rows),
        "sha256": digest,
    }


def simulate(bars, target, first, last, bps, lag):
    """Flat start, close decision, next open or later. One entry allocation until flat."""
    if (
        type(lag) is not int
        or lag < 1
        or not 0 <= bps < 10000
        or not isinstance(bars.index, pd.DatetimeIndex)
        or not target.index.equals(bars.index)
    ):
        raise ValueError("invalid lag, fee or alignment")
    # A shift is a calendar-day lag only on a gap-free tape, including the
    # decision just before the requested window. Naive daily fixtures use UTC.
    _daily(bars.index if bars.index.tz else bars.index.tz_localize("UTC"))
    path = bars.loc[first:last]
    expected = pd.date_range(first, last, freq="D", tz=bars.index.tz)
    prices = path[["open", "close"]].to_numpy(float)
    if (
        path.empty
        or not path.index.equals(expected)
        or not np.isfinite(prices).all()
        or (prices <= 0).any()
    ):
        raise ValueError("missing window or invalid prices")
    weights = target.shift(lag).loc[first:last]
    if weights.isna().any() or not weights.between(0, 1).all():
        raise ValueError("missing or invalid exposure")
    cash = peak = 1.0
    units = drawdown = 0.0
    trades = days = 0
    rate = bps / 10000
    for o, c, weight in zip(path.open, path.close, weights, strict=True):
        if not units and weight:
            spend = cash * weight
            units = spend / (o * (1 + rate))
            cash -= spend
            trades += 1
        elif units and not weight:
            cash += units * o * (1 - rate)
            units = 0
        days += int(units > 0)
        equity = cash + units * c * (1 - rate)
        peak = max(peak, equity)
        drawdown = min(drawdown, equity / peak - 1)
    return {
        "net_pct": round(100 * (equity - 1), 4),
        "drawdown_pct": round(100 * drawdown, 4),
        "trades": trades,
        "days": days,
    }


def replay(extend=False):
    daily = {}
    for tag, frames, _, _ in panels():
        if tag in ("main", "main_extra"):
            daily.update({s: f.loc["2021-06-20":] for s, f in frames.items()})
    receipts = {}
    if extend:
        for symbol in sorted(daily):
            tail, receipts[symbol] = extension(symbol)
            daily[symbol] = pd.concat([daily[symbol], tail])
            time.sleep(1)
    rows = []
    for asset, bars in sorted(daily.items()):
        d = daily_features(asset, daily)
        policies = {
            "cash": pd.Series(0.0, index=d.index),
            "passive": pd.Series(1.0, index=d.index),
            "btc200": d.gap.gt(0).astype(float),
            "trend": d.trend,
            "switch": d.switch,
            "v2": d.target,
        }
        for first, last in WINDOWS + TAIL if extend else WINDOWS:
            for bps, lag in CASES:
                for name, target in policies.items():
                    rows.append(
                        dict(
                            asset=asset,
                            first=first,
                            last=last,
                            policy=name,
                            bps=bps,
                            lag=lag,
                            **simulate(bars, target, first, last, bps, lag),
                        )
                    )
    return {
        "version": 1,
        "source": "Kraken USD 1440, 2026 Q3 archive",
        "extension": receipts,
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--write", action="store_true")
    parser.add_argument(
        "--extend",
        action="store_true",
        help="Read ten public Kraken pairs through December 17, 2026",
    )
    args = parser.parse_args()
    data = replay(args.extend)
    if args.check:
        saved = json.loads(OUTPUT.read_text())
        if not args.extend:
            saved["extension"] = {}
            saved["rows"] = [
                r for r in saved["rows"] if (r["first"], r["last"]) in WINDOWS
            ]
        if data != saved:
            raise SystemExit("Replay differs from saved results")
    if args.write:
        if not args.extend:
            parser.error("--write requires --extend to preserve the late comparison")
        OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    results = pd.DataFrame(data["rows"])
    table = results[(results.bps == 82) & (results.lag == 1)]
    print(
        table.pivot(
            index=["first", "last", "asset"], columns="policy", values="net_pct"
        ).round(2)
    )
    print(
        results.query("policy=='v2'")
        .groupby(["first", "last", "bps", "lag"])
        .net_pct.agg(
            mean="mean", median="median", profitable=lambda s: int((s > 0).sum())
        )
        .round(3)
    )


if __name__ == "__main__":
    main()
