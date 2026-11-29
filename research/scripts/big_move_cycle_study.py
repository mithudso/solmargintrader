"""Big move, overcompensation, reversal: is there a cycle after a big move, and does the slope now follow the trend
of 30 seconds ago?

The owner's hypothesis (2026-11-29): "big movements will trigger a same direction movement 20-30s later. And the
slope of the current ticks are a result of what traders perceived as the trend 30s ago. So periods of big movement,
overcompensation, and reversal."

Fixed before any result was seen:

* A big move is the onset second t at which the move over the last W seconds, ln P(t) - ln P(t-W), reaches k times
  the usual noise for W seconds: the standard deviation of the 1 s log returns over the 1,800 s before the move
  began (ending at t-W, so the move does not inflate its own yardstick), times sqrt(W). W is 5, 10 or 30 s; k is
  3, 4 or 6. The next event comes no sooner than 180 s later, so the paths after events never overlap. The primary
  test is W = 30, k = 4 (the window's big-move timer and the lag study's event); the other eight are descriptive.
* The path after an event is signed by the move: + means further the move's way. The windows tested are
  E = [t, t+20], the overshoot O = [t+20, t+30] (the hypothesis: O > 0) and the reversal R = [t+30, t+90]
  (the cycle: O > 0, then R < 0), plus R2 = [t+30, t+180].
* Uncertainty: whole days resampled, all coins together, because the coins move together. With fewer than 20 blocks
  that hold events no interval is given.

Added after code review, before the final run:

* Two baselines per coin, each refitted inside every resample so its own error is in the interval. Ordinary times:
  every 60th second, signed by its own W second move, whatever its size (takes out the average drift and momentum;
  the main comparison). It does not take out a slow drift that a bigger move is more likely to agree with: on
  synthetic hourly drift shared across coins, the E window missed zero in about 13% of runs instead of 5%.
  Linear momentum, a sensitivity check: the ordinary seconds with a 1 to 3 sigma move, fitted as a line through zero
  in units of the yardstick and extended to each event's size (takes out momentum that grows with the move). It is an
  extrapolation and depends on how momentum works: on synthetic momentum of 3 s and of 30 s it over-corrected by
  about 1.7 standard errors (fitting it on fresh 1 sigma crossings instead was worse, 3 to 5). A coin with events but no
  baseline in a row is left out of that row, and counted.
* An event needs a yardstick with at least 300 non-zero 1 s returns, a move of at least 3 bp, and a print in at least
  half the seconds of its own move (Binance fills a second with no trade from the last close). Ordinary times need
  the same yardstick and print share.
* The cycle: the share of events with O > 0 and then R < 0, less the same share at the coin's own ordinary times,
  pooled by events. A tie (no move in a window) counts half each way.
* The same hours on two sources: the Pyth oracle and Coinbase trades from the recorder, over the seconds both cover,
  and the oracle's hours in halves. Recorder blocks are 6 hours, so a day and a half gives no interval there: those
  rows are descriptive.
* Busy and calm: the noise over the last 30 minutes against the last 6 hours at the start of the move, busy at 1.5
  or more, judged from the past only. Events too early in a stretch to have 6 hours are counted as unclassified.

The slope test: the OLS slope of log price over the last 5, 10 or 30 s against the slope over an earlier window that
ended L seconds before, both in random-walk standard deviations of a slope that long, with a print in at least half
of each window's seconds. Pre-registered pairs: (now 10 s, then 30 s, L = 30), (10, 10, 30), (30, 30, 30),
(5, 30, 30); a correlogram over L is descriptive.

Trades, on the 1000x payout (deadband, curve, win fee, close fee, bust) at 500x and 1,000x, filled 2 s after the
press: ride the move from the event (fill t+2), ride into the overshoot (fill t+20), and fade the reversal (fill t+32,
against the move), each held 15 s (1000x's minimum) or 30 s. A bust is judged on each second's high and low.

Data: Binance 1 s candles (data.binance.vision), and the market recorder's Pyth oracle ticks (the price Jupiter
settles on) and Coinbase trades. Nothing here touches an exchange. Every reading at t uses prices up to t only; the
path after t is what is being measured.

    python -m research.big_move_cycle_study --binance <dir of daily zips> --archive <recorder archive> --out <dir>
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import math
import sys
import zlib
from pathlib import Path

import numpy as np

from research import blitz_15s_study as B
from research import lag_study as L

COINS = ("SOL", "BTC", "ETH", "ZEC", "HYPE")
SIGMA_S = 1800
WINDOWS_S = (5, 10, 30)
KS = (3.0, 4.0, 6.0)
PRIMARY = (30, 4.0)
DETAIL = ((30, 4.0), (30, 6.0), (10, 4.0))
SKIP_S = 180
PRE_S = 60
HMAX_S = 180
CONTROL_STRIDE_S = 60
PHASES = {"E": (0, 20), "O": (20, 30), "R": (30, 90), "R2": (30, 180)}
PATH_SHOWN = (-30, -10, 0, 5, 10, 15, 20, 25, 30, 40, 50, 60, 90, 120, 150, 180)
OFFSETS = tuple(sorted(set(PATH_SHOWN) | {h for ab in PHASES.values() for h in ab}))
SLOPE_PAIRS = ((10, 30, 30), (10, 10, 30), (30, 30, 30), (5, 30, 30))
SLOPE_STRIDE_S = 5
CORRELOGRAM = tuple((10, 10, g) for g in range(10, 181, 5)) + tuple((30, 30, g) for g in range(30, 181, 10))
TRADES = {"ride from the event": (+1, 2), "ride into the overshoot": (+1, 20), "fade the reversal": (-1, 32)}
HOLDS_S = (15, 30)
LEVERAGES = (500, 1000)
TICK_GAP_S = 30  # recorder ticks: a stretch ends after this long with none
MIN_NONZERO = 300  # of the 1,800 returns in the yardstick
MIN_MOVE_BP = 3.0
MAX_FILLED = 0.5  # at most this share of a move's (or a slope window's) seconds without a print
MATCH_Z = (1.0, 3.0)  # ordinary moves the linear-momentum baseline is fitted on
LONG_S, BUSY_RATIO = 21600, 1.5
BINANCE_BLOCK_S, RECORDER_BLOCK_S = 86400, 21600
MIN_BLOCKS = 20
BOOT = 2000
BIG_TREND_Z = 2.5  # an earlier slope this many random-walk standard deviations from flat counts as a big trend


# ----------------------------------------------------------------------------------------------- loading --


def _stretch(time: np.ndarray, close: np.ndarray, high: np.ndarray, low: np.ndarray, printed: np.ndarray) -> dict:
    return {"time": time, "lp": np.log(close), "hi": np.log(high), "lo": np.log(low), "printed": printed}


def binance_stretches(folder: str, coin: str) -> list[dict]:
    """Stretches of 1 s candles with each second's high and low, and whether anything traded in it. A second with no
    trade keeps the last close (the price did not change); B.load_binance ends a stretch at a 10 minute hole."""
    return [_stretch(s["time"], s["close"], s["high"], s["low"], s["trades"] > 0) for s in B.load_binance(folder, coin)]


def recorder_ticks(root: str, coin: str, stream: str, time_key: str, price_key: str, skipped: list[str],
                   asset: str | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Times (ms) and prices of one recorder stream, converted to arrays file by file so a month of ticks never sits in
    Python lists. A file that cannot be read to the end (the hour still being written) keeps the rows read before the
    fault and is counted in `skipped`; a line that is not an object, another coin's row, or a missing, null or non-positive
    price is left out."""
    times, prices = [], []
    for path in sorted(glob.glob(f"{root}/{coin}/{stream}/*/*")):
        ms, ps = [], []
        try:
            for row in L.read_jsonl(path):
                if not isinstance(row, dict) or (asset is not None and row.get("a") != asset):
                    continue
                got = L.numbers(row, time_key, price_key)
                if got and got[1] > 0:
                    ms.append(got[0])
                    ps.append(got[1])
        except (EOFError, OSError, zlib.error, gzip.BadGzipFile, UnicodeDecodeError):
            skipped.append(path)
        if ms:
            times.append(np.asarray(ms, dtype=float))
            prices.append(np.asarray(ps, dtype=float))
    if not times:
        return np.array([]), np.array([])
    return np.concatenate(times), np.concatenate(prices)


def tick_stretches(ms, prices) -> list[dict]:
    """Per second: the last price (by millisecond), the high and low of the ticks in it, and whether there was one.
    A stretch ends at a gap of more than TICK_GAP_S."""
    ms_a, p = np.asarray(ms, dtype=float), np.asarray(prices, dtype=float)
    if not len(ms_a):
        return []
    order = np.argsort(ms_a, kind="stable")
    t, p = (ms_a[order] // 1000).astype(np.int64), p[order]
    out = []
    for seg in np.split(np.arange(len(t)), np.flatnonzero(np.diff(t) > TICK_GAP_S) + 1):
        ts, ps = t[seg], p[seg]
        if ts[-1] - ts[0] < SIGMA_S + HMAX_S + 60:
            continue
        starts = np.r_[0, np.flatnonzero(np.diff(ts)) + 1]
        sec, last = ts[starts], ps[np.r_[starts[1:] - 1, len(ts) - 1]]
        hi, lo = np.maximum.reduceat(ps, starts), np.minimum.reduceat(ps, starts)
        grid = np.arange(ts[0], ts[-1] + 1)
        at = np.searchsorted(sec, grid, side="right") - 1
        printed = sec[at] == grid
        close = last[at]
        out.append(_stretch(grid, close, np.where(printed, hi[at], close), np.where(printed, lo[at], close), printed))
    return out


def oracle_stretches(root: str, coin: str, skipped: list[str] | None = None) -> list[dict]:
    """The recorder's Pyth oracle ticks for one coin."""
    return tick_stretches(*recorder_ticks(root, coin, "oracle", "e", "p", [] if skipped is None else skipped, asset=coin))


def coinbase_stretches(root: str, coin: str, skipped: list[str] | None = None) -> list[dict]:
    """The recorder's Coinbase trades for one coin (by trade time)."""
    return tick_stretches(*recorder_ticks(root, coin, "coinbase-trades", "t", "price", [] if skipped is None else skipped))


def clip(stretches: list[dict], lo: int, hi: int) -> list[dict]:
    """The part of each stretch from second lo to before hi, when it is still long enough to use."""
    out = []
    for s in stretches:
        m = (s["time"] >= lo) & (s["time"] < hi)
        if m.sum() >= SIGMA_S + PRE_S + HMAX_S + 60:
            out.append({k: v[m] for k, v in s.items()})
    return out


def span(stretches: list[dict]) -> tuple[int, int]:
    return min(s["time"][0] for s in stretches), max(s["time"][-1] for s in stretches) + 1


def covered(a: list[dict], b: list[dict]) -> list[tuple[int, int]]:
    """The intervals of seconds both sets of stretches cover (each stretch is gap-free from its first to last second)."""
    out = []
    for x in a:
        for y in b:
            lo, hi = max(x["time"][0], y["time"][0]), min(x["time"][-1], y["time"][-1]) + 1
            if hi > lo:
                out.append((int(lo), int(hi)))
    return sorted(out)


def clip_to(stretches: list[dict], intervals: list[tuple[int, int]]) -> list[dict]:
    return [part for lo, hi in intervals for part in clip(stretches, lo, hi)]


def sigma_ending(lp: np.ndarray, n: int = SIGMA_S) -> np.ndarray:
    """sigma[i]: standard deviation of the n 1 s log returns that end at or before price index i (nan before n)."""
    r = np.diff(lp)
    c1 = np.concatenate([[0.0], np.cumsum(r)])
    c2 = np.concatenate([[0.0], np.cumsum(r * r)])
    out = np.full(len(lp), np.nan)
    i = np.arange(n, len(lp))
    s1, s2 = c1[i] - c1[i - n], c2[i] - c2[i - n]
    out[i] = np.sqrt(np.maximum(s2 / n - (s1 / n) ** 2, 0.0))
    return out


def nonzero_ending(lp: np.ndarray, n: int = SIGMA_S) -> np.ndarray:
    """count[i]: how many of the n 1 s returns ending at or before price index i were not zero (-1 before n)."""
    c = np.concatenate([[0], np.cumsum(np.diff(lp) != 0)])
    out = np.full(len(lp), -1)
    i = np.arange(n, len(lp))
    out[i] = c[i] - c[i - n]
    return out


def move_z(lp: np.ndarray, sigma: np.ndarray, w: int) -> np.ndarray:
    """z[t] = (lp[t] - lp[t-w]) / (sigma[t-w] * sqrt(w)): only prices up to t, a yardstick from before the move."""
    z = np.full(len(lp), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        z[w:] = (lp[w:] - lp[:-w]) / (sigma[:-w] * math.sqrt(w))
    z[~np.isfinite(z)] = np.nan
    return z


def printed_share(printed: np.ndarray, end: np.ndarray, w: int) -> np.ndarray:
    """Share of the w seconds ending at each index (end-w+1 .. end) that had a print."""
    c = np.concatenate([[0], np.cumsum(printed)])
    return (c[end + 1] - c[end + 1 - w]) / w


def usable(lp: np.ndarray, nonzero: np.ndarray, printed: np.ndarray, w: int) -> np.ndarray:
    """ok[t]: a yardstick with enough non-zero returns, a move of at least MIN_MOVE_BP, and enough prints in the move."""
    ok = np.zeros(len(lp), dtype=bool)
    t = np.arange(w, len(lp))
    ok[w:] = (nonzero[:-w] >= MIN_NONZERO) & (np.abs(lp[w:] - lp[:-w]) * 1e4 >= MIN_MOVE_BP) \
        & (printed_share(printed, t, w) >= 1 - MAX_FILLED)
    return ok


def find_events(z: np.ndarray, k: float, n: int, ok: np.ndarray | None = None, skip: int = SKIP_S, before: int = PRE_S,
                after: int = HMAX_S) -> np.ndarray:
    """Onset seconds with |z| >= k (the second before was below k), usable, at least `skip` apart, with `before` and
    `after` seconds of path inside the stretch."""
    with np.errstate(invalid="ignore"):
        above = np.abs(z) >= k
    onset = above & ~np.r_[False, above[:-1]]
    if ok is not None:
        onset &= ok
    cand = np.flatnonzero(onset)
    cand = cand[(cand >= before) & (cand + after < n)]
    out, last = [], -(10**12)
    for c in cand:
        if c - last >= skip:
            out.append(c)
            last = c
    return np.asarray(out, dtype=np.int64)


def signed_paths(lp: np.ndarray, at: np.ndarray, sign: np.ndarray, offsets: tuple[int, ...] = OFFSETS) -> np.ndarray:
    """bp from the event's price at each offset, signed by the move: one row per event."""
    off = np.asarray(offsets)
    return (lp[at[:, None] + off[None, :]] - lp[at][:, None]) * sign[:, None] * 1e4


def at_offset(paths: np.ndarray, h: int, offsets: tuple[int, ...] = OFFSETS) -> np.ndarray:
    return paths[:, offsets.index(h)]


def phase(paths: np.ndarray, name: str, offsets: tuple[int, ...] = OFFSETS) -> np.ndarray:
    a, b = PHASES[name]
    return at_offset(paths, b, offsets) - at_offset(paths, a, offsets)


# ----------------------------------------------------------------------------------------------- slopes --


def ols_slope(lp: np.ndarray, n: int) -> np.ndarray:
    """slope[i]: least-squares slope of lp over the n prices ending at i, per second (nan before n - 1)."""
    j = np.arange(n) - (n - 1) / 2
    kernel = j / (j * j).sum()
    out = np.full(len(lp), np.nan)
    out[n - 1 :] = np.convolve(lp, kernel[::-1], mode="valid")
    return out


def slope_unit(n: int) -> float:
    """Standard deviation of the OLS slope over n prices of a random walk with unit 1 s steps.

    The slope is sum_j c_j P_j with c_j = (j - mean) / sum (j - mean)^2, and step i moves every price from i on, so its
    weight in the slope is the tail sum of c from i: the variance is the sum of those tail sums squared. (The textbook
    12 / (n (n^2 - 1)) is for white noise about a line, not a walk: about 9.5 times too small at 30 s.)
    """
    j = np.arange(n) - (n - 1) / 2
    c = j / (j * j).sum()
    tails = np.cumsum(c[::-1])[::-1][1:]  # step i (1 .. n-1) moves prices i .. n-1
    return float(math.sqrt((tails * tails).sum()))


MOMENTS = ("n", "x", "y", "xx", "yy", "xy", "big", "follow", "same")


def block_moments(x: np.ndarray, y: np.ndarray, blocks: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per block: counts and sums for the correlation, and for the seconds after a big earlier trend."""
    keys, inv = np.unique(blocks, return_inverse=True)
    big = np.abs(x) >= BIG_TREND_Z
    follow = np.where(big, np.sign(x) * y, 0.0)
    weights = (np.ones_like(x), x, y, x * x, y * y, x * y, big.astype(float), follow, (big & (follow > 0)).astype(float))
    return keys, np.stack([np.bincount(inv, weights=w, minlength=len(keys)) for w in weights])


def merge_moments(parts: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    """Sum moments that share a block (stretches of one day, or several coins on one day)."""
    keys = np.unique(np.concatenate([k for k, _ in parts]))
    total = np.zeros((len(MOMENTS), len(keys)))
    for k, m in parts:
        np.add.at(total, (slice(None), np.searchsorted(keys, k)), m)
    return keys, total


def corr_from(m: np.ndarray) -> np.ndarray:
    n, sx, sy, sxx, syy, sxy = m[:6]
    cov = sxy / n - sx * sy / n**2
    return cov / np.sqrt(np.maximum((sxx / n - (sx / n) ** 2) * (syy / n - (sy / n) ** 2), 1e-300))


def interval(boots: np.ndarray, point: float, blocks: int) -> tuple[float, float, float]:
    boots = boots[np.isfinite(boots)]
    if blocks < MIN_BLOCKS or not len(boots):
        return (point, math.nan, math.nan)
    return (point, float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5)))


def boot_moments(m: np.ndarray, rng: np.random.Generator, reps: int = BOOT) -> dict:
    """Correlation, the later slope signed by a big earlier trend, and its share the same way, each with a
    block-resampled 95% interval (the big-trend ones gated on the blocks that hold a big trend)."""
    blocks = m.shape[1]
    pick = rng.integers(0, blocks, size=(reps, blocks))
    boot = m[:, pick].sum(axis=2)
    total = m.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        follow, same = boot[7] / boot[6], boot[8] / boot[6]
    big, big_blocks = total[6], int((m[6] > 0).sum())
    return {"samples": int(total[0]), "blocks": int(blocks),
            "corr": interval(corr_from(boot), float(corr_from(total[:, None])[0]), blocks),
            "after_big_trend": {"samples": int(big), "blocks": big_blocks,
                                "mean_now_z_signed": interval(follow, float(total[7] / big) if big else math.nan, big_blocks),
                                "share_same_way": interval(same, float(total[8] / big) if big else math.nan, big_blocks)}}


# ------------------------------------------------------------------------------------------- uncertainty --


def block_boot_mean(values: np.ndarray, blocks: np.ndarray, rng: np.random.Generator, reps: int = BOOT) -> tuple[float, float, float]:
    """Mean and its 95% interval, resampling whole blocks with replacement."""
    if len(values) == 0:
        return (math.nan, math.nan, math.nan)
    keys, inv = np.unique(blocks, return_inverse=True)
    sums, counts = np.bincount(inv, weights=values, minlength=len(keys)), np.bincount(inv, minlength=len(keys))
    pick = rng.integers(0, len(keys), size=(reps, len(keys)))
    s, c = sums[pick].sum(axis=1), counts[pick].sum(axis=1)
    return interval(s[c > 0] / c[c > 0], float(values.mean()), len(keys))


def _sums(blocks: np.ndarray, keys: np.ndarray, *weights: np.ndarray) -> np.ndarray:
    idx = np.searchsorted(keys, blocks)
    return np.stack([np.bincount(idx, weights=w, minlength=len(keys)) for w in weights])


def joint_residual(events: list[dict], controls: list[dict], rng: np.random.Generator, linear: bool = False,
                   reps: int = BOOT) -> tuple[float, float, float]:
    """Mean of each event's value less its own coin's baseline, pooled over coins (weighted by events), with the
    baselines refitted inside every resample of whole blocks (events and controls drawn from the same blocks).

    Each item of `events` / `controls` is one coin: {'v': values, 'blocks', 'absz', 'scale'}. Ordinary: the baseline is
    the mean of the coin's controls. Linear: the controls' v / scale is fitted as beta * |z| through zero, and an event's
    baseline is beta * |z| * scale. Every coin given must have events and controls. A resample in which a coin with
    events has no control cannot be fitted; when more than 5% of resamples cannot, no interval is given.
    """
    if not events or any(not len(e["v"]) for e in events) or any(not len(c["v"]) for c in controls):
        return (math.nan, math.nan, math.nan)
    keys = np.unique(np.concatenate([np.r_[e["blocks"], c["blocks"]] for e, c in zip(events, controls, strict=True)]))
    ev = [_sums(e["blocks"], keys, np.ones_like(e["v"]), e["v"], e["absz"] * e["scale"]) for e in events]
    ct = [_sums(c["blocks"], keys, np.ones_like(c["v"]), c["v"], c["v"] / c["scale"] * c["absz"], c["absz"] ** 2) for c in controls]

    def residual(ev_s: list[np.ndarray], ct_s: list[np.ndarray]) -> np.ndarray:
        total, count = 0.0, 0.0
        for (n, s, sz), (cn, cs, cpz, czz) in zip(ev_s, ct_s, strict=True):
            with np.errstate(invalid="ignore", divide="ignore"):
                base = np.where(czz > 0, cpz / czz, np.nan) * sz if linear else np.where(cn > 0, cs / cn, np.nan) * n
            total = total + (s - np.where(n > 0, base, 0.0))
            count = count + n
        with np.errstate(invalid="ignore", divide="ignore"):
            return total / count

    point = float(residual([m.sum(axis=1) for m in ev], [m.sum(axis=1) for m in ct]))
    pick = rng.integers(0, len(keys), size=(reps, len(keys)))
    boots = residual([m[:, pick].sum(axis=2) for m in ev], [m[:, pick].sum(axis=2) for m in ct])
    if np.mean(~np.isfinite(boots)) > 0.05:
        return (point, math.nan, math.nan)
    return interval(boots, point, len(np.unique(np.concatenate([e["blocks"] for e in events]))))


def joint_cycle(events: list[dict], controls: list[dict], rng: np.random.Generator, reps: int = BOOT) -> dict:
    """The cycle: the share of events with O > 0 and then R < 0, less the same share at the coin's own ordinary times,
    pooled over coins by events and resampled with the same blocks for both (the main statistic). Also how far each
    share is above what independence of the two windows would give (a dependence between the windows, not the cycle).
    A tie (no move in a window) counts half each way, so a source that often does not move does not shift the share.

    Each item is one coin: {'o', 'r', 'blocks'}; every coin given must have events and controls.
    """
    if not events or any(not len(e["o"]) for e in events) or any(not len(c["o"]) for c in controls):
        return {"share_vs_control": (math.nan, math.nan, math.nan), "excess_vs_control": (math.nan, math.nan, math.nan)}
    keys = np.unique(np.concatenate([np.r_[e["blocks"], c["blocks"]] for e, c in zip(events, controls, strict=True)]))

    def parts(g):
        up = (g["o"] > 0) + 0.5 * (g["o"] == 0)
        back = (g["r"] < 0) + 0.5 * (g["r"] == 0)
        return _sums(g["blocks"], keys, np.ones_like(up), up, back, up * back)

    me, mc = [parts(e) for e in events], [parts(c) for c in controls]

    def pooled(ev_s, ct_s):
        share_sum = excess_sum = count = 0.0
        for (n, u, b, both), (cn, cu, cb, cboth) in zip(ev_s, ct_s, strict=True):
            with np.errstate(invalid="ignore", divide="ignore"):
                share_c = np.where(cn > 0, cboth / cn, np.nan)
                excess_e = both / n - (u / n) * (b / n)
                excess_c = share_c - (cu / cn) * (cb / cn)
            share_sum = share_sum + np.where(n > 0, both - n * share_c, 0.0)
            excess_sum = excess_sum + np.where(n > 0, n * (excess_e - excess_c), 0.0)
            count = count + n
        with np.errstate(invalid="ignore", divide="ignore"):
            return share_sum / count, excess_sum / count

    point_share, point_excess = (float(x) for x in pooled([m.sum(axis=1) for m in me], [m.sum(axis=1) for m in mc]))
    pick = rng.integers(0, len(keys), size=(reps, len(keys)))
    boot_share, boot_excess = pooled([m[:, pick].sum(axis=2) for m in me], [m[:, pick].sum(axis=2) for m in mc])
    blocks = len(np.unique(np.concatenate([e["blocks"] for e in events])))
    unfit = np.mean(~np.isfinite(boot_share)) > 0.05
    o_e, r_e = np.concatenate([e["o"] for e in events]), np.concatenate([e["r"] for e in events])
    o_c, r_c = np.concatenate([c["o"] for c in controls]), np.concatenate([c["r"] for c in controls])
    return {"share": float(((o_e > 0) & (r_e < 0)).mean()), "control_share": float(((o_c > 0) & (r_c < 0)).mean()),
            "share_vs_control": (point_share, math.nan, math.nan) if unfit else interval(boot_share, point_share, blocks),
            "excess_vs_control": (point_excess, math.nan, math.nan) if unfit else interval(boot_excess, point_excess, blocks),
            "ties_O": float((o_e == 0).mean()), "ties_R": float((r_e == 0).mean()),
            "control_ties_O": float((o_c == 0).mean()), "control_ties_R": float((r_c == 0).mean())}


def trade_results(st: dict, at: np.ndarray, sign: np.ndarray, side: int, fill_s: int, hold_s: int, leverage: int) -> np.ndarray:
    """Net % of collateral of a 1000x trade on each event: `side` +1 with the move, -1 against; filled at t+fill_s at
    that second's price, closed hold_s later. A bust counts at any second's high or low in between."""
    lp, hi, lo = st["lp"], st["hi"], st["lo"]
    entry = at + fill_s
    way = (sign * side)[:, None]
    window = entry[:, None] + np.arange(1, hold_s + 1)[None, :]
    favour = (np.exp(lp[entry + hold_s] - lp[entry]) - 1.0) * way[:, 0]
    # The worst price against the trade at any second of the hold, the close's second included.
    long_adverse = 1.0 - np.exp(np.minimum((lo[window] - lp[entry][:, None]).min(axis=1), 0.0))
    short_adverse = np.exp(np.maximum((hi[window] - lp[entry][:, None]).max(axis=1), 0.0)) - 1.0
    adverse = np.where(way[:, 0] > 0, long_adverse, short_adverse)
    return B.blitz_net_pct(favour, np.maximum(adverse, np.maximum(-favour, 0.0)), leverage)


# ---------------------------------------------------------------------------------------------- the study --


def _trades(st: dict, at: np.ndarray, sign: np.ndarray) -> dict[str, np.ndarray]:
    out = {}
    for name, (side, fill) in TRADES.items():
        for hold in HOLDS_S:
            if fill + hold <= HMAX_S:
                for lev in LEVERAGES:
                    out[f"{name}|{hold}|{lev}"] = trade_results(st, at, sign, side, fill, hold, lev)
    return out


def _append(store: dict, key, rows: dict) -> None:
    rec = store.setdefault(key, {})
    for name, value in rows.items():
        if isinstance(value, dict):
            sub = rec.setdefault(name, {})
            for k, v in value.items():
                sub.setdefault(k, []).append(v)
        else:
            rec.setdefault(name, []).append(value)


def _concat(store: dict) -> None:
    for rec in store.values():
        for name, value in rec.items():
            rec[name] = {k: np.concatenate(v) for k, v in value.items()} if isinstance(value, dict) else np.concatenate(value)


def _readings(st: dict, lp: np.ndarray, at: np.ndarray, z: np.ndarray, sigma: np.ndarray, ratio: np.ndarray, w: int,
              block_s: int) -> dict:
    """Everything kept about each chosen second, all of it from prices up to that second except the path after it."""
    sign = np.sign(z[at])
    return {"paths": signed_paths(lp, at, sign), "absz": np.abs(z[at]), "scale": sigma[at - w] * math.sqrt(w) * 1e4, "time": st["time"][at],
            "blocks": st["time"][at] // block_s, "moves": np.abs(lp[at] - lp[at - w]) * 1e4, "ratio": ratio[at - w],
            "trades": _trades(st, at, sign)}


def collect(stretches_by_coin: dict[str, list[dict]], block_s: int) -> dict:
    """Events, ordinary times and slope moments, per coin and window, with each one's block."""
    out = {"events": {}, "control": {}, "slopes": {}}
    pairs = tuple(dict.fromkeys(SLOPE_PAIRS + CORRELOGRAM))
    for coin, stretches in stretches_by_coin.items():
        for st in stretches:
            lp, time, printed = st["lp"], st["time"], st["printed"]
            n = len(lp)
            if n < SIGMA_S + 60 + PRE_S + HMAX_S:
                continue
            sigma, nonzero, long_sigma = sigma_ending(lp), nonzero_ending(lp), sigma_ending(lp, LONG_S)
            with np.errstate(invalid="ignore", divide="ignore"):
                ratio = sigma / long_sigma
            for w in WINDOWS_S:
                z = move_z(lp, sigma, w)
                t = np.arange(n)
                sound = np.zeros(n, dtype=bool)
                sound[w:] = (nonzero[:-w] >= MIN_NONZERO) & (printed_share(printed, t[w:], w) >= 1 - MAX_FILLED)
                grid = np.arange(max(PRE_S, SIGMA_S + w), n - HMAX_S - 1, CONTROL_STRIDE_S)
                grid = grid[np.isfinite(z[grid]) & (z[grid] != 0) & sound[grid]]
                if len(grid):
                    _append(out["control"], (coin, w), _readings(st, lp, grid, z, sigma, ratio, w, block_s))
                ok = usable(lp, nonzero, printed, w)
                for k in KS:
                    at = find_events(z, k, n, ok)
                    if len(at):
                        _append(out["events"], (coin, w, k), _readings(st, lp, at, z, sigma, ratio, w, block_s))
            # The earlier window ends `lag` seconds before the later one; both are scaled by the noise before the
            # earlier window began, in random-walk standard deviations of a slope of that length.
            slopes = {w: ols_slope(lp, w) for w in (5, 10, 30)}
            for wy, wx, lag in pairs:
                t = np.arange(SIGMA_S + lag + wx + 1, n, SLOPE_STRIDE_S)
                start = t - lag - wx + 1
                keep = (nonzero[start] >= MIN_NONZERO) & (printed_share(printed, t - lag, wx) >= 1 - MAX_FILLED) \
                    & (printed_share(printed, t, wy) >= 1 - MAX_FILLED)
                t, start = t[keep], start[keep]
                scale = sigma[start]
                with np.errstate(invalid="ignore", divide="ignore"):
                    x = slopes[wx][t - lag] / (scale * slope_unit(wx))
                    y = slopes[wy][t] / (scale * slope_unit(wy))
                keep = np.isfinite(x) & np.isfinite(y)
                if keep.any():
                    out["slopes"].setdefault((coin, wy, wx, lag), []).append(block_moments(x[keep], y[keep], time[t[keep]] // block_s))
    for name in ("events", "control"):
        _concat(out[name])
    return out


REGIMES = {"any": lambda r: np.ones(len(r), dtype=bool), "busy": lambda r: r >= BUSY_RATIO, "calm": lambda r: r < BUSY_RATIO}


def _select(rec: dict, mask: np.ndarray) -> dict:
    return {k: ({kk: vv[mask] for kk, vv in v.items()} if isinstance(v, dict) else v[mask]) for k, v in rec.items()}


def _fit_set(rec: dict) -> dict:
    """The ordinary seconds the linear-momentum baseline is fitted on: a 1 to 3 sigma move."""
    return _select(rec, (rec["absz"] >= MATCH_Z[0]) & (rec["absz"] < MATCH_Z[1]))


def _baselined(per_ev: dict, per_ct: dict, fit: bool = False) -> tuple[list[str], int]:
    """Coins that can be compared in this row (with events and ordinary times; with `fit`, also ordinary 1 to 3 sigma
    moves for the linear-momentum check), and how many events are left out because their coin has none here."""
    def has(c):
        ct = per_ct.get(c)
        if ct is None or not len(ct["blocks"]):
            return False
        return not fit or bool(((ct["absz"] >= MATCH_Z[0]) & (ct["absz"] < MATCH_Z[1])).any())
    coins = [c for c, e in per_ev.items() if len(e["blocks"]) and has(c)]
    return coins, int(sum(len(e["blocks"]) for c, e in per_ev.items() if c not in coins))


def _items(group: list[dict], values) -> list[dict]:
    return [{"v": values(g), "blocks": g["blocks"], "absz": g["absz"], "scale": g["scale"]} for g in group]


def describe(per_ev: dict[str, dict], per_ct: dict[str, dict], coin: str, w: int, k: float, regime: str,
             rng: np.random.Generator, unclassified: int = 0) -> dict | None:
    """One row: the events of the coins that have ordinary times here, against their own coins' baselines."""
    coins, left_out = _baselined(per_ev, per_ct)
    if sum(len(per_ev[c]["blocks"]) for c in coins) < 5:
        return None
    lin_coins, lin_left_out = _baselined(per_ev, per_ct, fit=True)
    ev, ct = [per_ev[c] for c in coins], [per_ct[c] for c in coins]
    lin_ev, lin_fit = [per_ev[c] for c in lin_coins], [_fit_set(per_ct[c]) for c in lin_coins]
    paths = np.concatenate([e["paths"] for e in ev])
    blocks = np.concatenate([e["blocks"] for e in ev])
    row = {"coin": coin, "w": w, "k": k, "regime": regime, "events": len(blocks), "blocks": len(np.unique(blocks)),
           "events_without_baseline": left_out, "events_without_linear_baseline": lin_left_out, "unclassified_events": unclassified,
           "median_move_bp": float(np.median(np.concatenate([e["moves"] for e in ev]))),
           "path_bp": {str(h): float(at_offset(paths, h).mean()) for h in PATH_SHOWN}}
    for name in PHASES:
        p = phase(paths, name)

        def values(g, name=name):
            return phase(g["paths"], name)

        row[name] = {"mean": block_boot_mean(p, blocks, rng), "up": float((p > 0).mean()), "down": float((p < 0).mean()),
                     "vs_ordinary": joint_residual(_items(ev, values), _items(ct, values), rng),
                     "vs_linear_momentum": joint_residual(_items(lin_ev, values), _items(lin_fit, values), rng, linear=True)
                     if lin_coins else (math.nan, math.nan, math.nan)}

    def windows(g):
        return {"o": phase(g["paths"], "O"), "r": phase(g["paths"], "R"), "blocks": g["blocks"]}

    row["cycle"] = joint_cycle([windows(e) for e in ev], [windows(c) for c in ct], rng)
    return row


def trade_rows(per_ev: dict[str, dict], per_ct: dict[str, dict], w: int, k: float, rng: np.random.Generator) -> list[dict]:
    coins, left_out = _baselined(per_ev, per_ct)
    if not coins:
        return []
    blocks = np.concatenate([per_ev[c]["blocks"] for c in coins])
    out = []
    for name in per_ev[coins[0]]["trades"]:
        trade, hold, lev = name.split("|")
        raw = np.concatenate([per_ev[c]["trades"][name] for c in coins])

        def values(g, name=name):
            return g["trades"][name]

        out.append({"w": w, "k": k, "trade": trade, "hold_s": int(hold), "leverage": int(lev), "events": len(raw),
                    "events_without_baseline": left_out, "mean_net_pct": block_boot_mean(raw, blocks, rng), "won": float((raw > 0).mean()),
                    "vs_ordinary_times": joint_residual(_items([per_ev[c] for c in coins], values), _items([per_ct[c] for c in coins], values), rng)})
    return out


def summarise(data: dict, rng: np.random.Generator) -> dict:
    ev, ctl = data["events"], data["control"]
    coins = [c for c in COINS if any(key[0] == c for key in ev)]
    report = {"events": [], "slopes": [], "correlogram": {}, "trades": []}

    def add(row):
        if row is not None:
            report["events"].append(row)

    for w in WINDOWS_S:
        for k in KS:
            per_ev = {c: ev[(c, w, k)] for c in coins if (c, w, k) in ev}
            if not per_ev:
                continue
            per_ct = {c: ctl[(c, w)] for c in per_ev if (c, w) in ctl}
            for c, e in per_ev.items():
                add(describe({c: e}, per_ct, c, w, k, "any", rng))
            add(describe(per_ev, per_ct, "all", w, k, "any", rng))
            if (w, k) not in DETAIL:
                continue
            unclassified = int(sum((~np.isfinite(e["ratio"])).sum() for e in per_ev.values()))
            for regime in ("busy", "calm"):
                with np.errstate(invalid="ignore"):
                    pick = {name: {c: _select(rec, REGIMES[regime](rec["ratio"])) for c, rec in group.items()}
                            for name, group in (("ev", per_ev), ("ct", per_ct))}
                add(describe(pick["ev"], pick["ct"], "all", w, k, regime, rng, unclassified))
            report["trades"].extend(trade_rows(per_ev, per_ct, w, k, rng))
    sl = data["slopes"]
    slope_coins = [c for c in COINS if any(key[0] == c for key in sl)]
    for wy, wx, lag in SLOPE_PAIRS:
        for who in [*slope_coins, "all"]:
            parts = [p for c in (slope_coins if who == "all" else [who]) for p in sl.get((c, wy, wx, lag), [])]
            if parts:
                report["slopes"].append({"coin": who, "now_s": wy, "then_s": wx, "lag_s": lag, **boot_moments(merge_moments(parts)[1], rng)})
    for wy, wx, lag in dict.fromkeys(CORRELOGRAM):
        parts = [p for c in slope_coins for p in sl.get((c, wy, wx, lag), [])]
        if parts:
            report["correlogram"].setdefault(f"{wy}s_vs_{wx}s", []).append({"lag_s": lag, **boot_moments(merge_moments(parts)[1], rng, reps=500)})
    return report


def run(source: str, stretches: dict, block_s: int, seed: int, skipped: list[str] | None = None) -> dict:
    out = summarise(collect(stretches, block_s), np.random.default_rng(seed))
    out["source"] = source
    out["block_s"] = block_s
    out["skipped_files"] = sorted(set(skipped or []))
    out["coins"] = {c: {"stretches": len(s), "seconds": int(sum(len(x["lp"]) for x in s)),
                        "printed_share": float(np.mean(np.concatenate([x["printed"] for x in s]))) if s else None,
                        "from": int(min(x["time"][0] for x in s)) if s else None, "to": int(max(x["time"][-1] for x in s)) if s else None}
                    for c, s in stretches.items()}
    return out


def clean(value):
    """JSON-safe: nan and infinities become null, tuples become lists."""
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [clean(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def fmt(x) -> str:
    lo = "   n/a" if math.isnan(x[1]) else f"{x[1]:+6.2f}"
    hi = "n/a" if math.isnan(x[2]) else f"{x[2]:+.2f}"
    return f"{x[0]:+6.2f} [{lo},{hi}]"


def fmt_pp(x) -> str:
    """A difference of two shares, in percentage points."""
    return fmt(tuple(v * 100 for v in x)) + " pp"


def headline(rep: dict) -> None:
    print(f"== {rep['source']} ({sum(v['seconds'] for v in rep['coins'].values())} coin-seconds, {len(rep['skipped_files'])} unreadable files)")
    for row in rep["events"]:
        if row["coin"] != "all":
            continue
        tag = f"W{row['w']:>2} k{row['k']:.0f} {row['regime']:<4} n={row['events']:>5} b={row['blocks']:>3}"
        print(tag + " | " + " | ".join(f"{p} ord {fmt(row[p]['vs_ordinary'])} lin {fmt(row[p]['vs_linear_momentum'])}" for p in ("E", "O", "R"))
              + f" | O>0 then R<0, share vs ordinary {fmt_pp(row['cycle']['share_vs_control'])}")
    for row in rep["slopes"]:
        if row["coin"] == "all":
            big = row["after_big_trend"]
            print(f"slope now {row['now_s']}s vs {row['then_s']}s ending {row['lag_s']}s ago: r {fmt(row['corr'])} | after |z|>={BIG_TREND_Z} "
                  f"({big['samples']}): same way {fmt(big['share_same_way'])}, mean z {fmt(big['mean_now_z_signed'])}")
    for row in rep["trades"]:
        print(f"W{row['w']} k{row['k']:.0f} {row['trade']:<24} {row['hold_s']}s {row['leverage']:>4}x: {fmt(row['mean_net_pct'])}% won {row['won']:.2f} "
              f"vs ordinary times {fmt(row['vs_ordinary_times'])}")


def write(out: Path, name: str, rep: dict) -> None:
    headline(rep)
    (out / f"{name}.json").write_text(json.dumps(clean(rep), indent=1, allow_nan=False))


def recorder_runs(oracle: dict, coinbase: dict):
    """The recorder runs, built one at a time: the whole oracle; for coins on both sources, the seconds both cover; and
    the oracle's hours in halves."""
    yield "oracle", oracle
    both = {c: covered(oracle[c], coinbase[c]) for c in COINS if oracle[c] and coinbase[c]}
    both = {c: iv for c, iv in both.items() if iv}
    if not both:
        print("no coin has oracle and Coinbase data over the same seconds: the same-hours runs are skipped", file=sys.stderr)
    else:
        yield "coinbase-same-hours", {c: clip_to(coinbase[c], iv) for c, iv in both.items()}
        yield "oracle-same-hours", {c: clip_to(oracle[c], iv) for c, iv in both.items()}
    have = [c for c in COINS if oracle[c]]
    lo, hi = min(span(oracle[c])[0] for c in have), max(span(oracle[c])[1] for c in have)
    mid = (lo + hi) // 2
    yield "oracle-first-half", {c: clip(oracle[c], lo, mid) for c in have}
    yield "oracle-second-half", {c: clip(oracle[c], mid, hi) for c in have}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--binance", help="folder of <COIN>USDT-1s-YYYY-MM-DD.zip daily candles")
    ap.add_argument("--archive", help="the market recorder's archive (<COIN>/oracle|coinbase-trades/<day>/<hour>.jsonl.gz)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if not args.binance and not args.archive:
        ap.error("give --binance, --archive or both")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = False
    if args.archive:
        skipped: list[str] = []
        oracle = {c: oracle_stretches(args.archive, c, skipped) for c in COINS}
        if not any(oracle.values()):
            print(f"no usable oracle stretch under {args.archive}", file=sys.stderr)
            failed = True
        else:
            coinbase = {c: coinbase_stretches(args.archive, c, skipped) for c in COINS}
            for name, data in recorder_runs(oracle, coinbase):
                rep = run(name, data, RECORDER_BLOCK_S, 7, skipped)
                if not rep["events"]:
                    print(f"{name}: no events", file=sys.stderr)
                    failed = failed or name == "oracle"
                write(out, name, rep)
    if args.binance:
        data = {c: binance_stretches(args.binance, c) for c in COINS}
        if not any(data.values()):
            print(f"no usable Binance stretch under {args.binance}", file=sys.stderr)
            failed = True
        else:
            rep = run("binance-1s", data, BINANCE_BLOCK_S, 11)
            failed = failed or not rep["events"]
            write(out, "binance", rep)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
