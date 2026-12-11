"""Binance 1 s candles through the scalp window's call engine, day by day, with causal 1 h and 1 d slopes per second.

The input of extension/tools/scalp-regimes.mjs (research/papers/SHORT-ONLY-REGIMES.md):

    uv run --no-project --python 3.13 --with numpy --with pandas python -m research.scalp_1s_regime_calls \\
      --binance /Volumes/dasdata/CoinTradingData/binance-1s --base ~/.local/state/oracle-leverage/dual-quotes --out calls.jsonl.gz

Each candle becomes ticks (the low and high in the order the price moved, then the close), so second_bars rebuilds the
same OHLC bar. Calls use the base recording's whole prior hit rates, so nothing is learned from the Binance data. The
slope at second t is the OLS slope of log price over the window ending at t (t included): no later price enters it.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import time as clock
from pathlib import Path

import numpy as np
from research.scalp_1s_export_calls import frames_out

from research import blitz_15s_study as B
from research import scalp_1s_experiments as X
from research import scalp_1s_features as F
from research import scalp_1s_study as S

WINDOWS = {"slope1h": 3600, "slope1d": 86400}

def trailing_slope(lp: np.ndarray, w: int) -> np.ndarray:
    """OLS slope (per second) of lp over [t-w+1, t] for each t; NaN until a full window. Rolling sums, O(n)."""
    n = len(lp); out = np.full(n, np.nan)
    if n < w: return out
    # Centred on the first price, not the mean of all of them: a slope at t must not depend, even in its last bit,
    # on any price after t.
    y = lp - lp[0]
    i = np.arange(n, dtype=np.float64)
    cy, ciy = np.r_[0.0, np.cumsum(y)], np.r_[0.0, np.cumsum(i * y)]
    end = np.arange(w - 1, n); start = end - w + 1
    sy = cy[end + 1] - cy[start]; siy = ciy[end + 1] - ciy[start]
    sxy = siy - start * sy                      # sum of (i - start) * y over the window
    sx, sxx = (w - 1) * w / 2.0, (w - 1) * w * (2 * w - 1) / 6.0
    out[end] = (w * sxy - sx * sy) / (w * sxx - sx * sx)
    return out

def trailing_share(ok: np.ndarray, w: int) -> np.ndarray:
    """Share of the seconds in [t-w+1, t] that were observed; NaN until a full window."""
    out = np.full(len(ok), np.nan)
    if len(ok) < w:
        return out
    c = np.r_[0, np.cumsum(ok.astype(np.int64))]
    out[w - 1:] = (c[w:] - c[:-w]) / w
    return out


def coin_slopes(segs, min_cover: float = 0.0):
    """Per-second slopes on one regular grid over all of a coin's stretches; holes keep the last close. With
    `min_cover`, a slope whose window was observed for less than that share of its seconds is dropped (NaN): a long
    hole would otherwise be fitted as a flat line."""
    t0, t1 = int(segs[0]["time"][0]), int(segs[-1]["time"][-1])
    lp = np.full(t1 - t0 + 1, np.nan)
    for s in segs:
        lp[np.asarray(s["time"], dtype=np.int64) - t0] = np.log(s["close"])
    ok = np.isfinite(lp)
    idx = np.where(ok, np.arange(len(lp)), 0)
    np.maximum.accumulate(idx, out=idx)
    lp = lp[idx]
    out = {}
    for k, w in WINDOWS.items():
        slope = trailing_slope(lp, w) * 3600 * 1e4  # bp per hour
        if min_cover > 0:
            slope[~(trailing_share(ok, w) >= min_cover)] = np.nan
        out[k] = slope
    return t0, out


def recorder_seconds(root: str, coin: str):
    """The recorder's oracle ticks for one coin (seconds, price), time-ordered, and its last price in each second."""
    from research.big_move_cycle_study import recorder_ticks

    ms, price = recorder_ticks(root, coin, "oracle", "e", "p", [], asset=coin)
    if not len(ms):
        return None, None
    order = np.argsort(ms, kind="stable")
    t, p = ms[order] / 1000.0, price[order]
    keep = np.r_[np.diff(t) > 0, True]  # one price per timestamp: the last
    t, p = t[keep], p[keep]
    sec = np.floor(t).astype(np.int64)
    last = np.r_[sec[1:] != sec[:-1], True]
    return (t, p), [{"time": sec[last], "close": p[last]}]

def ticks(t, close, high, low):
    prev = np.r_[close[0], close[:-1]]; up = close >= prev
    first, second = np.where(up, low, high), np.where(up, high, low)
    times = np.column_stack([t + 0.2, t + 0.5, t + 0.8]).ravel()
    prices = np.column_stack([first, second, close]).ravel()
    return times, prices

def main():
    ap = argparse.ArgumentParser()
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--binance", help="folder of Binance 1 s candle zips")
    source.add_argument("--recorder", help="market recorder archive root (<COIN>/oracle/<day>/*.jsonl[.gz])")
    ap.add_argument("--min-cover", type=float, default=0.0, help="drop a slope whose window was observed for less than this share")
    ap.add_argument("--base", required=True, type=Path)
    ap.add_argument("--coins", default="SOL,BTC,ETH,ZEC,HYPE"); ap.add_argument("--days", type=int, default=0)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    slot_ids = [F.TILE_VARIANTS[key] for key, _, _ in S.TILES]
    started = clock.time()
    base = {k: S.frames(v) for k, v in S.read_base(a.base).items()}
    flat = [fr for frs in base.values() for fr in frs]; X.variant_votes(flat)
    table = X.experiment_table(flat)
    prior = {key: (rows[S.HORIZON][0] if rows[S.HORIZON][0] is not None else 0.5) for key, rows in table.items()}
    print(f"prior from the base recording in {clock.time() - started:.0f} s", file=sys.stderr)
    count = 0
    with gzip.open(a.out, "wt", encoding="utf-8") as out:
        for coin in a.coins.split(","):
            if a.recorder:
                raw, segs = recorder_seconds(a.recorder, coin)
            else:
                raw, segs = None, B.load_binance(a.binance, coin)
            if not segs:
                print(f"{coin}: no data", file=sys.stderr)
                continue
            t0, slopes = coin_slopes(segs, a.min_cover)
            days = 0
            if raw is not None:
                # Real ticks, a UTC day at a time; second_bars splits wherever the recorder was silent.
                rt, rp = raw
                for day in np.unique(np.floor(rt // 86400).astype(np.int64)):
                    m = np.floor(rt // 86400).astype(np.int64) == day
                    if m.sum() < 3600:
                        continue
                    frs = S.frames((rt[m], rp[m]))
                    if not frs:
                        continue
                    X.variant_votes(frs)
                    series = X.call_series([frs], slot_ids, prior, S.HORIZON)
                    for line in frames_out(f"recorder-{coin}", series, frs, coins=[coin]):
                        i = np.asarray(line["time"], dtype=np.int64) - t0
                        for k, v in slopes.items():
                            line[k] = [None if not math.isfinite(x) else round(float(x), 3) for x in v[i]]
                        out.write(json.dumps(line) + "\n")
                        count += 1
                    days += 1
                    print(f"{coin} day {days} ({clock.time() - started:.0f} s)", file=sys.stderr)
                continue
            for s in segs:
                t = np.asarray(s["time"], dtype=np.int64)
                for day in np.unique(t // 86400):
                    if a.days and days >= a.days: break
                    m = (t // 86400) == day
                    if m.sum() < 3600: continue
                    tt, pp = ticks(t[m].astype(float), s["close"][m], s["high"][m], s["low"][m])
                    frs = S.frames((tt, pp))
                    if not frs: continue
                    X.variant_votes(frs)
                    series = X.call_series([frs], slot_ids, prior, S.HORIZON)
                    for line in frames_out(f"binance-{coin}", series, frs, coins=[coin]):
                        i = np.asarray(line["time"], dtype=np.int64) - t0
                        for k, v in slopes.items():
                            line[k] = [None if not math.isfinite(x) else round(float(x), 3) for x in v[i]]
                        out.write(json.dumps(line) + "\n"); count += 1
                    days += 1
                    print(f"{coin} day {days} ({clock.time() - started:.0f} s)", file=sys.stderr)
    print(json.dumps({"written": str(a.out), "stretches": count}))

if __name__ == "__main__":
    main()
