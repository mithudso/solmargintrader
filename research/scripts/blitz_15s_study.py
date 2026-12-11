"""Blitz at 15 seconds: what comes before a big 15 s move, and which signals call its direction.

The owner, 2026-11-29: "Blitz lets you set a timer of 15 seconds. Can you focus your next set of analysis on
identifying correlations that precipitate a larger price variation? And also if there is a strategy that more
reliably has a known price variation 15s later?"

A Blitz position opens at the price when it fills and closes at the price 15 seconds later, win or lose; it is
liquidated if the price reaches its bust price on the way (docs.jup.ag/user-docs/trade/1000x/trading#blitz-mode).
1000x offers 500x to 1,000x. So two questions are measured, each found on one half of the data and checked on the
other and on Jupiter's own oracle recordings:

1. Size. Which readings, known at the moment of entry, come before a larger move over the next 15 seconds? For each,
   the rank correlation with the size of the move, and how much larger the move is in its top tenth.
2. Direction. Which signals call the sign of the move 15 seconds later, how often, by how much, and what a Blitz
   position on each would pay after the 1000x payout rules, at 500x and 1,000x, with liquidation on the path.

Data: Binance 1 second candles (weeks; the discovery and the first check) and the Pyth oracle price that 1000x trades
against (the window's recordings, exported by scalp_1s_export_calls). Every reading uses only the seconds up to the
signal; entry is that second's close, or a few seconds later (the time a press takes to fill). Nothing is fitted on the
half it is scored on. Nothing trades or reads the network.

    python -m research.blitz_15s_study --binance /Volumes/dasdata/CoinTradingData/binance-1s \\
        --calls calls-all.jsonl.gz --out research/json/blitz-15s-20261129
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

HORIZON_S = 15
DELAYS_S = (0, 2, 5)
LEVERAGES = (500, 1000)
COINS = ("SOL", "BTC", "ETH", "ZEC", "HYPE")
STRIDE = HORIZON_S  # one sample per 15 s for statistics, so neighbouring samples do not share their move
GAP_S = 600  # a hole longer than this ends a stretch

# The 1000x payout (docs.jup.ag/user-docs/trade/1000x/profit-and-fees; exact on Jupiter's settlements, see
# extension/tools/verify-1000x-payout.mjs). As fractions of the price and of the collateral.
DEADBAND = 1 / 50_000  # 0.2 bp
CLOSE_FEE = 20e-6  # 0.2 bp of the position size
CURVE_C = 1_983_979 / 7_259_685_000
WIN_FEE = 0.03  # the first bracket; $5,000 of adjusted profit is far above these collateral sizes
CAP = 25.0


def blitz_net_pct(favour: np.ndarray, adverse: np.ndarray, leverage: int) -> np.ndarray:
    """Net result of a Blitz position, % of collateral.

    `favour` is the move from entry to the close in the trade's direction (a fraction, signed); `adverse` is the
    largest move against the trade at any second of the hold, including the close (a fraction, at least 0).
    """
    favour = np.asarray(favour, dtype=float)
    adverse = np.asarray(adverse, dtype=float)
    fee = leverage * CLOSE_FEE
    bust = 1 / leverage - CLOSE_FEE
    d = np.maximum(favour - DEADBAND, 0.0)
    adjusted = np.minimum(0.9 * leverage * d * d / (d + CURVE_C), CAP)
    win = np.where(favour > DEADBAND, adjusted * (1 - WIN_FEE), 0.0)
    loss = np.where(favour < 0, leverage * -favour, 0.0)
    net = np.maximum(win - loss - fee, -1.0)
    return np.where(adverse >= bust, -1.0, net) * 100


# ----------------------------------------------------------------------------------------------- loading --


def load_binance(folder: str, coin: str) -> list[dict]:
    """Stretches of 1 s candles: time, close, high, low, quote volume, taker-buy quote volume, trades."""
    frames = []
    for path in sorted(glob.glob(f"{folder}/{coin}USDT-1s-*.zip")):
        a = pd.read_csv(path, header=None, usecols=[0, 2, 3, 4, 7, 8, 10]).to_numpy(
            float
        )
        if len(a):
            # Files from 2025 on carry microseconds, older ones milliseconds.
            a[:, 0] = a[:, 0] / (1e6 if a[0, 0] > 1e14 else 1e3)
            frames.append(a)
    if not frames:
        return []
    a = np.vstack(frames)
    a = a[np.argsort(a[:, 0], kind="stable")]
    a = a[np.r_[True, np.diff(a[:, 0]) > 0]]
    t = a[:, 0].astype(np.int64)
    out = []
    for seg in np.split(np.arange(len(t)), np.where(np.diff(t) > GAP_S)[0] + 1):
        if len(seg) < 3600:
            continue
        ts = t[seg]
        grid = np.arange(ts[0], ts[-1] + 1)
        idx = np.searchsorted(ts, grid, side="right") - 1
        have = ts[idx] == grid
        close = a[seg][idx, 3]
        # A second with no trade has no candle: its price is the last close, with no range and no volume.
        out.append(
            {
                "time": grid,
                "close": close,
                "high": np.where(have, a[seg][idx, 1], close),
                "low": np.where(have, a[seg][idx, 2], close),
                "qv": np.where(have, a[seg][idx, 4], 0.0),
                "trades": np.where(have, a[seg][idx, 5], 0.0),
                "taker": np.where(have, a[seg][idx, 6], 0.0),
            }
        )
    return out


def load_calls(path: str) -> dict[str, list[dict]]:
    """The exported oracle stretches (scalp_1s_export_calls), by set; each also names its coin group."""
    sets: dict[str, list[dict]] = {}
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            st = {
                k: np.asarray(row[k], dtype=float)
                for k in ("high", "low", "close", "score")
            }
            st["time"] = np.asarray(row["time"], dtype=np.int64)
            st["ready"] = np.asarray(row["ready"], dtype=bool)
            st["group"] = row["group"]
            st["coin"] = row.get("coin") or str(row["group"])
            sets.setdefault(row["set"], []).append(st)
    return sets


# ---------------------------------------------------------------------------------------------- readings --


def rolling(x: np.ndarray, w: int, how: str) -> np.ndarray:
    s = pd.Series(x)
    r = getattr(s.rolling(w, min_periods=w), how)()
    return r.to_numpy()


def features(st: dict) -> dict:
    """Readings known at the close of each second, from that second and earlier only (bp unless named)."""
    c = st["close"]
    lp = np.log(c)
    r1 = np.r_[np.nan, np.diff(lp)] * 1e4
    f = {}
    for w in (5, 15, 60, 300):
        f[f"rv{w}"] = np.sqrt(rolling(r1 * r1, w, "mean"))
    for k in (1, 5, 15, 30, 60):
        m = np.full(len(c), np.nan)
        m[k:] = (lp[k:] - lp[:-k]) * 1e4
        f[f"mom{k}"] = m
    hi30, lo30 = rolling(st["high"], 30, "max"), rolling(st["low"], 30, "min")
    hi300, lo300 = rolling(st["high"], 300, "max"), rolling(st["low"], 300, "min")
    f["range30"] = (hi30 - lo30) / c * 1e4
    f["range300"] = (hi300 - lo300) / c * 1e4
    f["compression"] = f["range30"] / np.where(f["range300"] > 0, f["range300"], np.nan)
    # Where the price sits in its 5 minute range: 0 at the low, 1 at the high.
    f["position300"] = (c - lo300) / np.where(hi300 > lo300, hi300 - lo300, np.nan)
    # Seconds since the price last changed: a quiet, stale feed.
    changed = np.r_[True, np.diff(c) != 0]
    last = np.maximum.accumulate(np.where(changed, np.arange(len(c)), 0))
    f["still"] = (np.arange(len(c)) - last).astype(float)
    f["rv5_over_rv300"] = f["rv5"] / np.where(f["rv300"] > 0, f["rv300"], np.nan)
    tod = (st["time"] % 86400) / 3600
    f["hour"] = tod
    f["second_of_minute"] = (st["time"] % 60).astype(float)
    if "qv" in st:
        qv15 = rolling(st["qv"], 15, "sum")
        qv300 = rolling(st["qv"], 300, "sum")
        f["volume_surge"] = qv15 / np.where(qv300 > 0, qv300 / 20, np.nan)
        tr15, tr300 = (
            rolling(st["trades"], 15, "sum"),
            rolling(st["trades"], 300, "sum"),
        )
        f["trade_surge"] = tr15 / np.where(tr300 > 0, tr300 / 20, np.nan)
        tk15 = rolling(st["taker"], 15, "sum")
        f["taker_imbalance"] = np.where(
            qv15 > 0, (2 * tk15 - qv15) / np.where(qv15 > 0, qv15, 1), 0.0
        )
    if "score" in st:
        f["abs_score"] = np.where(st["ready"], np.abs(st["score"]), np.nan)
    return f


def targets(st: dict, delay: int) -> dict:
    """For a signal at each second: the 15 s move from entry (`delay` seconds later) and the path extremes."""
    c, h, lo = st["close"], st["high"], st["low"]
    n = len(c)
    entry = np.full(n, np.nan)
    close = np.full(n, np.nan)
    up = np.full(n, np.nan)
    down = np.full(n, np.nan)
    last = n - delay - HORIZON_S
    if last > 0:
        e = np.arange(last) + delay
        entry[:last] = c[e]
        close[:last] = c[e + HORIZON_S]
        # The highest high and lowest low in the 15 seconds after the fill, the close's own second included.
        fh = (
            pd.Series(h[::-1])
            .rolling(HORIZON_S, min_periods=HORIZON_S)
            .max()
            .to_numpy()[::-1]
        )
        fl = (
            pd.Series(lo[::-1])
            .rolling(HORIZON_S, min_periods=HORIZON_S)
            .min()
            .to_numpy()[::-1]
        )
        up[:last] = fh[e + 1]
        down[:last] = fl[e + 1]
    move = np.log(close / entry) * 1e4
    return {"move": move, "up": up / entry - 1, "down": 1 - down / entry}


# ---------------------------------------------------------------------------------------------- statistics --


def spearman(x: np.ndarray, y: np.ndarray) -> float | None:
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 100:
        return None
    rx = pd.Series(x[ok]).rank().to_numpy()
    ry = pd.Series(y[ok]).rank().to_numpy()
    return float(np.corrcoef(rx, ry)[0, 1])


def size_table(
    feature: np.ndarray, size: np.ndarray, cuts: np.ndarray | None = None
) -> dict:
    """Mean 15 s move size by tenth of a reading; tenths cut on the discovery half when given."""
    ok = np.isfinite(feature) & np.isfinite(size)
    x, y = feature[ok], size[ok]
    if len(x) < 1000:
        return {}
    if cuts is None:
        cuts = np.unique(np.quantile(x, np.linspace(0.1, 0.9, 9)))
    tenth = np.searchsorted(cuts, x, side="right")
    means = [
        float(y[tenth == k].mean()) if (tenth == k).any() else None
        for k in range(len(cuts) + 1)
    ]
    top = y[tenth == len(cuts)]
    return {
        "n": len(x),
        "rho": spearman(x, y),
        "mean_size_bp": float(y.mean()),
        "by_tenth_bp": means,
        "top_tenth_lift": float(top.mean() / y.mean())
        if len(top) and y.mean() > 0
        else None,
        "share_over_10bp": float((y >= 10).mean()),
        "top_tenth_share_over_10bp": float((top >= 10).mean()) if len(top) else None,
        "cuts": [float(v) for v in cuts],
    }


def take_trades(signal: np.ndarray, gap: int) -> np.ndarray:
    """Trades: the second a signal turns on (or flips), when it is at least `gap` seconds after the previous such
    second. A signal that stays on is one trade, as a person would press once; trades then rarely overlap."""
    sig = np.nan_to_num(np.asarray(signal, dtype=float))
    prev = np.r_[0.0, sig[:-1]]
    onset = np.flatnonzero((sig != 0) & (sig != prev))
    if len(onset) == 0:
        return onset.astype(np.int64)
    keep = np.r_[True, np.diff(onset) >= gap]
    return onset[keep].astype(np.int64)


def trade_stats(
    side: np.ndarray, move: np.ndarray, up: np.ndarray, down: np.ndarray
) -> dict:
    ok = np.isfinite(move) & np.isfinite(up) & np.isfinite(down)
    side, move, up, down = side[ok], move[ok], up[ok], down[ok]
    n = len(side)
    if n == 0:
        return {"trades": 0}
    signed = side * move
    moved = signed != 0
    favour = signed / 1e4
    adverse = np.maximum(np.where(side > 0, down, up), np.maximum(-favour, 0))
    out = {
        "trades": int(n),
        "hit_rate": float((signed[moved] > 0).mean()) if moved.any() else None,
        "mean_signed_bp": float(signed.mean()),
        "se_signed_bp": float(signed.std(ddof=1) / math.sqrt(n)) if n > 1 else None,
        "mean_size_bp": float(np.abs(move).mean()),
        "share_2bp_right": float((signed >= 2).mean()),
        "quantiles_bp": [
            float(v) for v in np.quantile(signed, [0.1, 0.25, 0.5, 0.75, 0.9])
        ],
    }
    for lev in LEVERAGES:
        net = blitz_net_pct(favour, adverse, lev)
        out[f"blitz_{lev}x_net_pct"] = float(net.mean())
        out[f"blitz_{lev}x_se_pct"] = (
            float(net.std(ddof=1) / math.sqrt(n)) if n > 1 else None
        )
        out[f"blitz_{lev}x_liquidated"] = float((adverse >= 1 / lev - CLOSE_FEE).mean())
    return out


def straddle_stats(move: np.ndarray, up: np.ndarray, down: np.ndarray) -> dict:
    """A long and a short Blitz opened together: no call on the direction, only on the size of the move.

    The loser loses at most its collateral (at its bust price); the winner's payout grows faster than the move, up to 25
    times its collateral. Net is per pair, as % of the pair's collateral (both positions), with liquidation on the path.
    """
    ok = np.isfinite(move) & np.isfinite(up) & np.isfinite(down)
    move, up, down = move[ok], up[ok], down[ok]
    n = len(move)
    if n == 0:
        return {"pairs": 0}
    favour = move / 1e4
    out = {"pairs": int(n), "mean_size_bp": float(np.abs(move).mean())}
    for lev in LEVERAGES:
        long = blitz_net_pct(favour, np.maximum(down, np.maximum(-favour, 0)), lev)
        short = blitz_net_pct(-favour, np.maximum(up, np.maximum(favour, 0)), lev)
        pair = (long + short) / 2
        out[f"straddle_{lev}x_net_pct"] = float(pair.mean())
        out[f"straddle_{lev}x_se_pct"] = (
            float(pair.std(ddof=1) / math.sqrt(n)) if n > 1 else None
        )
        out[f"straddle_{lev}x_ahead"] = float((pair > 0).mean())
    return out


def straddle_conditions(f: dict, cut: dict) -> dict:
    """When to open a straddle: always, or only when a big move is expected (cuts from the discovery half)."""
    big5 = np.abs(f["mom5"]) >= 3 * f["rv60"] * math.sqrt(5)
    return {
        "every 15 s": np.ones(len(f["rv60"]), dtype=bool),
        "busiest tenth of minutes (rv60)": f["rv60"] >= cut["rv60_top_tenth"],
        "busiest hundredth of minutes (rv60)": f["rv60"] >= cut["rv60_top_hundredth"],
        "a 5 s jump ≥ 3σ": big5,
        "a 5 s jump ≥ 3σ in the busiest tenth": big5
        & (f["rv60"] >= cut["rv60_top_tenth"]),
    }


# ---------------------------------------------------------------------------------------------- the rules --


def rules(f: dict, cut: dict, btc: dict | None) -> dict:
    """Direction signals at each second, +1 long, -1 short, 0 none. Thresholds come from the discovery half."""
    out = {}
    for k in (1, 5, 15, 30, 60):
        scale = f["rv60"] * math.sqrt(k)
        for z in (1, 2, 3):
            big = np.abs(f[f"mom{k}"]) >= z * scale
            follow = np.where(big & np.isfinite(scale), np.sign(f[f"mom{k}"]), 0)
            out[f"follow {k} s move ≥ {z}σ"] = follow
            out[f"fade {k} s move ≥ {z}σ"] = -follow
    hot = f["rv60"] >= cut["rv60_top_fifth"]
    for k, z in ((5, 2), (15, 2), (30, 2)):
        base = out[f"follow {k} s move ≥ {z}σ"]
        out[f"follow {k} s move ≥ {z}σ, busy minute"] = np.where(hot, base, 0)
        out[f"fade {k} s move ≥ {z}σ, busy minute"] = np.where(hot, -base, 0)
    if "taker_imbalance" in f:
        for th in (0.5, 0.8):
            imb = f["taker_imbalance"]
            out[f"follow taker imbalance ≥ {th}"] = np.where(
                np.abs(imb) >= th, np.sign(imb), 0
            )
            out[f"fade taker imbalance ≥ {th}"] = np.where(
                np.abs(imb) >= th, -np.sign(imb), 0
            )
        surge = f["volume_surge"] >= 3
        base = out["follow 5 s move ≥ 2σ"]
        out["follow 5 s move ≥ 2σ, volume ×3"] = np.where(surge, base, 0)
        out["fade 5 s move ≥ 2σ, volume ×3"] = np.where(surge, -base, 0)
    if "abs_score" in f:
        pass  # the window's own calls are scored by extension/tools/scalp-blitz.mjs, with the window's code
    if btc is not None:
        moved = np.abs(btc["mom5"]) >= 2 * btc["rv60"] * math.sqrt(5)
        still = np.abs(f["mom5"]) < 0.5 * f["rv60"] * math.sqrt(5)
        out["follow BTC's 5 s move ≥ 2σ, this coin still"] = np.where(
            moved & still, np.sign(btc["mom5"]), 0
        )
    return out


def align(st: dict, other: dict, name: str) -> np.ndarray:
    """Another coin's reading at each of this stretch's seconds (NaN where it has none)."""
    out = np.full(len(st["time"]), np.nan)
    idx = np.searchsorted(other["time"], st["time"])
    ok = (idx < len(other["time"])) & (
        other["time"][np.minimum(idx, len(other["time"]) - 1)] == st["time"]
    )
    out[ok] = other[name][idx[ok]]
    return out


def study(stretches_by_coin: dict, split: float, has_btc: bool) -> dict:
    """Both questions on one data source. `split` is the share of its time that is the discovery half."""
    t0 = min(int(s["time"][0]) for ss in stretches_by_coin.values() for s in ss)
    t1 = max(int(s["time"][-1]) for ss in stretches_by_coin.values() for s in ss)
    cut_t = t0 + split * (t1 - t0)
    readings, results = {}, {}
    btc_all = None
    if has_btc and "BTC" in stretches_by_coin:
        # BTC's readings over all of its stretches, one sorted timeline, so any other coin's second can find its own.
        parts = [
            {"time": st["time"], **features(st)} for st in stretches_by_coin["BTC"]
        ]
        btc_all = {
            k: np.concatenate([part[k] for part in parts])
            for k in ("time", "mom5", "rv60")
        }
    for coin, stretches in stretches_by_coin.items():
        feats = [features(s) for s in stretches]
        tg = {e: [targets(s, e) for s in stretches] for e in DELAYS_S}
        disc = [s["time"] < cut_t for s in stretches]
        # Discovery cuts: tenths of each reading, and the busiest fifth of minutes.

        def cat(key, part, feats=feats, disc=disc):
            return np.concatenate(
                [f[key][(m if part else ~m)][::STRIDE] for f, m in zip(feats, disc)]
            )

        def size0(part, tg=tg, disc=disc):
            return np.concatenate(
                [
                    np.abs(t["move"])[(m if part else ~m)][::STRIDE]
                    for t, m in zip(tg[0], disc)
                ]
            )

        coin_read = {}
        for key in feats[0]:
            x_d, x_v = cat(key, True), cat(key, False)
            cuts = None
            ok = np.isfinite(x_d)
            if ok.sum() >= 1000:
                cuts = np.unique(np.quantile(x_d[ok], np.linspace(0.1, 0.9, 9)))
            coin_read[key] = {
                "discovery": size_table(x_d, size0(True), cuts),
                "check": size_table(x_v, size0(False), cuts),
            }
        readings[coin] = coin_read
        rv_d = cat("rv60", True)
        cut = {
            "rv60_top_fifth": float(np.nanquantile(rv_d, 0.8)),
            "rv60_top_tenth": float(np.nanquantile(rv_d, 0.9)),
            "rv60_top_hundredth": float(np.nanquantile(rv_d, 0.99)),
        }
        coin_straddles = {}
        coin_rules = {}
        for idx, (st, f) in enumerate(zip(stretches, feats)):
            btc = None
            if btc_all is not None and coin != "BTC":
                btc = {
                    "mom5": align(st, btc_all, "mom5"),
                    "rv60": align(st, btc_all, "rv60"),
                }
            for name, cond in straddle_conditions(f, cut).items():
                for e in DELAYS_S:
                    # "every 15 s" samples on the stride; the others open when the condition turns on.
                    picks = (
                        np.arange(0, len(cond), STRIDE)
                        if name == "every 15 s"
                        else take_trades(cond.astype(float), e + HORIZON_S)
                    )
                    t = tg[e][idx]
                    part = np.where(disc[idx][picks], "discovery", "check")
                    for half in ("discovery", "check"):
                        sel = picks[part == half]
                        acc = (
                            coin_straddles.setdefault(name, {})
                            .setdefault(f"{e}s", {})
                            .setdefault(half, {"move": [], "up": [], "down": []})
                        )
                        for k in ("move", "up", "down"):
                            acc[k].append(t[k][sel])
            for name, sig in rules(f, cut, btc).items():
                for e in DELAYS_S:
                    picks = take_trades(sig, e + HORIZON_S)
                    t = tg[e][idx]
                    part = np.where(disc[idx][picks], "discovery", "check")
                    for half in ("discovery", "check"):
                        sel = picks[part == half]
                        acc = (
                            coin_rules.setdefault(name, {})
                            .setdefault(f"{e}s", {})
                            .setdefault(
                                half, {"side": [], "move": [], "up": [], "down": []}
                            )
                        )
                        acc["side"].append(sig[sel])
                        acc["move"].append(t["move"][sel])
                        acc["up"].append(t["up"][sel])
                        acc["down"].append(t["down"][sel])
        straddles = {
            name: {
                d: {
                    h: straddle_stats(
                        *(np.concatenate(v[k]) for k in ("move", "up", "down"))
                    )
                    for h, v in halves.items()
                }
                for d, halves in by_delay.items()
            }
            for name, by_delay in coin_straddles.items()
        }
        results.setdefault("_straddles", {})[coin] = straddles
        results[coin] = {
            name: {
                d: {
                    h: trade_stats(
                        *(np.concatenate(v[k]) for k in ("side", "move", "up", "down"))
                    )
                    for h, v in halves.items()
                }
                for d, halves in by_delay.items()
            }
            for name, by_delay in coin_rules.items()
        }
    return {
        "split_at": int(cut_t),
        "from": t0,
        "to": t1,
        "readings": readings,
        "rules": results,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--binance", help="folder of <COIN>USDT-1s-YYYY-MM-DD.zip daily candles"
    )
    parser.add_argument(
        "--calls", help="the oracle stretches exported by scalp_1s_export_calls"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--binance-path",
        choices=("candle", "close"),
        default="candle",
        help="liquidation path on Binance: each second's high and low (trade wicks the oracle may not show), or its close only",
    )
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    summary = {
        "horizon_s": HORIZON_S,
        "delays_s": list(DELAYS_S),
        "leverages": list(LEVERAGES),
    }
    if args.binance:
        data = {coin: load_binance(args.binance, coin) for coin in COINS}
        data = {k: v for k, v in data.items() if v}
        if args.binance_path == "close":
            # The oracle that 1000x liquidates on blends many venues: one venue's wick inside a second need not reach it.
            for stretches in data.values():
                for st in stretches:
                    st["high"] = st["close"].copy()
                    st["low"] = st["close"].copy()
        summary["binance_path"] = args.binance_path
        summary["binance"] = study(data, 0.5, has_btc=True)
        print(
            "binance done",
            {k: sum(len(s["time"]) for s in v) for k, v in data.items()},
            flush=True,
        )
    if args.calls:
        sets = load_calls(args.calls)
        for name, stretches in sets.items():
            by_coin: dict[str, list] = {}
            for st in stretches:
                by_coin.setdefault(st["coin"], []).append(st)
            summary.setdefault("oracle", {})[name] = study(by_coin, 0.5, has_btc=True)
            print("oracle done", name, flush=True)
    (args.out / "summary.json").write_text(
        json.dumps(summary, allow_nan=False, default=lambda v: None) + "\n"
    )
    print(json.dumps({"written": str(args.out / "summary.json")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
