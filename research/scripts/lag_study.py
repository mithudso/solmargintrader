"""After a big move: does price correct, and is there a response gap of about 30 seconds?

The idea under test: a trade that closes now was opened by someone who reacted to a
move about 30 seconds ago, so activity should follow price with a gap, and a big move
should be followed by a correction. Four views of it, each on data nobody tuned:

* ``binance``: 1 second candles from data.binance.vision (weeks of data, so the event
  counts are large enough to mean something).
* ``tick``: the recorder's Pyth oracle ticks (the price Jupiter settles against) and
  Coinbase trades, which only cover the hours recorded so far.
* ``1000x``: the 1000x ``totalVolume`` counter the recorder samples every 15 s, the only
  recorded signal of Jupiter user volume, against earlier price moves.
* ``gum``: who trades on the Jupiter Perps page.

Nothing here touches an exchange or places an order. Sources are read from disk.

    python -m research.lag_study binance --binance <dir of daily zips>
    python -m research.lag_study tick --archive <recorder archive>
    python -m research.lag_study 1000x --archive <recorder archive>
    python -m research.lag_study gum --archive <recorder archive>
"""

from __future__ import annotations

import argparse
import collections
import glob
import gzip
import io
import itertools
import json
import math
import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np

HORIZONS = [1, 5, 10, 15, 20, 30, 45, 60, 90, 120, 300]
COINS = ["SOL", "BTC", "ETH", "ZEC", "HYPE"]


# ---------------------------------------------------------------- loading
def read_jsonl(path: str) -> Iterator[dict]:
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue  # the hour still being written can end mid-line


def archive_rows(root: str, coin: str, stream: str) -> Iterator[dict]:
    for path in sorted(glob.glob(f"{root}/{coin}/{stream}/*/*")):
        yield from read_jsonl(path)


def numbers(row: dict, *keys: str) -> list[float] | None:
    """The named fields as floats, or None when any is missing, null, boolean or not finite.

    The recorder writes null for a figure the venue did not send, never zero, so a row
    with a hole in it has to be skipped rather than read as a number.
    """
    out = []
    for key in keys:
        v = row.get(key)
        if (
            isinstance(v, bool)
            or not isinstance(v, int | float)
            or not math.isfinite(v)
        ):
            return None
        out.append(float(v))
    return out


def oracle_1s(root: str, coin: str):
    """Last Pyth price at or before each whole second, as (seconds, price)."""
    t, p = [], []
    for r in archive_rows(root, coin, "oracle"):
        got = numbers(r, "e", "p")
        if (
            r.get("a") == coin and got and got[1] > 0
        ):  # a log of zero would poison every move
            t.append(int(got[0]))
            p.append(got[1])
    if not t:
        return None, None
    t = np.array(t) // 1000
    p = np.array(p)
    order = np.argsort(t, kind="stable")
    t, p = t[order], p[order]
    grid = np.arange(t[0], t[-1] + 1)
    return grid, p[np.searchsorted(t, grid, side="right") - 1]


def coinbase_volume_1s(root: str, coin: str, grid: np.ndarray):
    """USD traded per second on Coinbase over `grid`, and the number of trades read."""
    vol = np.zeros(len(grid))
    n = 0
    for r in archive_rows(root, coin, "coinbase-trades"):
        got = numbers(r, "t", "price", "size")
        if not got:
            continue
        s = int(got[0] // 1000) - int(grid[0])
        if 0 <= s < len(grid):
            vol[s] += got[1] * got[2]
            n += 1
    return vol, n


def binance_1s(folder: str, symbol: str):
    """(seconds, close, quote volume, taker net-buy volume) from the daily zips of one symbol."""
    chunks = []
    for path in sorted(glob.glob(f"{folder}/{symbol}-1s-*.zip")):
        with zipfile.ZipFile(path) as z, z.open(z.namelist()[0]) as fh:
            a = np.atleast_2d(
                np.genfromtxt(
                    io.TextIOWrapper(fh), delimiter=",", usecols=(0, 4, 7, 10)
                )
            )
        a = a[np.isfinite(a).all(axis=1) & (a[:, 1] > 0)] if a.shape[1] == 4 else a[:0]
        if len(a):
            # Files from 2025 on carry microseconds, older ones milliseconds: decide per file.
            a[:, 0] = a[:, 0] / (1e6 if a[0, 0] > 1e14 else 1e3)
            chunks.append(a)
    if not chunks:
        return None
    a = np.vstack(chunks)
    a = a[np.argsort(a[:, 0], kind="stable")]
    t = a[:, 0].astype(np.int64)
    for i in np.where(np.diff(t) > 600)[0]:
        # A missing day would otherwise be filled with one flat price and no volume.
        print(
            f"warning: {symbol} has no candles for {int(t[i + 1] - t[i])} s after second {int(t[i])}",
            file=sys.stderr,
        )
    grid = np.arange(t[0], t[-1] + 1)
    pos = t - grid[0]
    close = np.full(len(grid), np.nan)
    qv = np.zeros(len(grid))
    sv = np.zeros(len(grid))
    close[pos] = a[:, 1]
    qv[pos] = a[:, 2]
    sv[pos] = 2 * a[:, 3] - a[:, 2]  # taker buy minus taker sell
    seen = ~np.isnan(close)
    idx = np.where(seen, np.arange(len(grid)), 0)
    np.maximum.accumulate(idx, out=idx)  # no trade that second: carry the last price
    return grid, close[idx], qv, sv


# ---------------------------------------------------------------- statistics
def rolling_sigma(r: np.ndarray, win: int = 1800) -> np.ndarray:
    """Std of the previous `win` one-second returns, never including the current one."""
    c1 = np.concatenate([[0], np.cumsum(r)])
    c2 = np.concatenate([[0], np.cumsum(r * r)])
    sig = np.full(len(r), np.nan)
    end = np.arange(win, len(r))
    s1 = c1[end] - c1[end - win]
    s2 = c2[end] - c2[end - win]
    sig[end] = np.sqrt(np.maximum(s2 / win - (s1 / win) ** 2, 0))
    return sig


def acf(r: np.ndarray, lags) -> dict[int, float]:
    r = r - r.mean()
    d = float((r * r).sum())
    return {k: float((r[:-k] * r[k:]).sum() / d) for k in lags}


def trailing_move(price: np.ndarray, window: int = 30, win: int = 1800):
    """Log price, the trailing `window` s log move, and that move in units of usual noise (z)."""
    lp = np.log(price)
    r1 = np.diff(lp, prepend=lp[0])
    rw = np.full(len(lp), np.nan)
    rw[window:] = lp[window:] - lp[:-window]
    with np.errstate(divide="ignore", invalid="ignore"):
        z = rw / (rolling_sigma(r1, win) * np.sqrt(window))
    return lp, rw, z


def pick_events(hit: np.ndarray, lock: int, limit: int) -> np.ndarray:
    """First second of each run of qualifying seconds, then `lock` seconds of silence."""
    picks, last = [], -(10**12)
    for i in hit:
        if i - last >= lock and i < limit:
            picks.append(i)
            last = i
    return np.array(picks, dtype=int)


def event_table(price: np.ndarray, ks=(3, 4, 5, 6), window: int = 30, lock: int = 120):
    """What happened next, for each size of move. Forward returns are signed with the move:
    positive means the move went on, negative means it was corrected."""
    lp, rw, z = trailing_move(price, window)
    out = {}
    for k in ks:
        hit = np.where((np.abs(z) >= k) & np.isfinite(z))[0]
        picks = pick_events(hit, lock, len(lp) - max(HORIZONS) - 1)
        if not len(picks):
            out[k] = None
            continue
        d = np.sign(rw[picks])
        move = np.abs(rw[picks])
        fwd = {h: d * (lp[picks + h] - lp[picks]) for h in HORIZONS}
        path = np.stack(
            [d * (lp[picks + h] - lp[picks]) for h in range(1, 121)], axis=1
        )
        out[k] = {
            "n": len(picks),
            "move_bp": float(np.median(move) * 1e4),
            "fwd": fwd,
            "deepest": -path.min(axis=1) / move,
        }
    return out, lp, rw, z


def baseline_deepest(
    lp: np.ndarray, move: float, n: int = 20000, seed: int = 7
) -> np.ndarray:
    """The 'deepest pullback within 120 s' measure at random times and a random direction.

    A path wanders against any direction at some point, so 'it pulled back' proves nothing
    until it is set against this. `move` is the log move to divide by.
    """
    rng = np.random.default_rng(seed)
    i = rng.integers(1800, len(lp) - 130, n)
    d = rng.choice([-1.0, 1.0], n)
    path = np.stack([d * (lp[i + h] - lp[i]) for h in range(1, 121)], axis=1)
    return -path.min(axis=1) / move


def dose_response(lp, rw, z, h=30, edges=(1, 2, 3, 4, 6, 99), lock=30):
    """Forward h-second return, as a share of the trailing move, by size of that move."""
    rows = []
    for lo, hi in itertools.pairwise(edges):
        hit = np.where((np.abs(z) >= lo) & (np.abs(z) < hi) & np.isfinite(z))[0]
        picks = pick_events(hit, lock, len(lp) - h)
        if len(picks) < 20:
            rows.append((lo, hi, len(picks), None, None, None, None))
            continue
        d = np.sign(rw[picks])
        move = np.abs(rw[picks])
        f = d * (lp[picks + h] - lp[picks])
        share = f / move
        rows.append(
            (
                lo,
                hi,
                len(picks),
                float(np.median(move) * 1e4),
                float(f.mean() * 1e4),
                float(share.mean()),
                float(share.std(ddof=1) / np.sqrt(len(share))),
            )
        )
    return rows


def lagged(x: np.ndarray, y: np.ndarray, steps) -> list[float]:
    """mean(x[t] * y[t - k]) for standardised series: positive means y leads x by k steps."""
    return [
        float(np.mean(x[k:] * y[: len(y) - k])) if k else float(np.mean(x * y))
        for k in steps
    ]


def zscore(x: np.ndarray) -> np.ndarray:
    s = x.std()
    return (x - x.mean()) / (s if s else 1.0)


def detrend(x: np.ndarray, width: int = 180) -> np.ndarray:
    """Subtract a centred moving average, so slow volume and volatility regimes drop out."""
    c = np.cumsum(np.concatenate([[0], x]))
    idx = np.arange(len(x))
    lo = np.clip(idx - width // 2, 0, len(x))
    hi = np.clip(idx + width // 2, 0, len(x))
    return x - (c[hi] - c[lo]) / np.maximum(hi - lo, 1)


# ---------------------------------------------------------------- printing
def print_events(tab: dict, label: str, lp: np.ndarray) -> None:
    hs = [5, 15, 30, 60, 120]
    print(f"\n{label}")
    print(
        "  k  events  median move bp | mean forward return in the move's direction, bp | share corrected (fwd < 0)"
    )
    print(
        f"{'':>34}| "
        + " ".join(f"{h:>6}s" for h in hs)
        + " | "
        + " ".join(f"{h:>5}s" for h in hs)
    )
    for k, v in tab.items():
        if not v:
            print(f"{k:>3}  none")
            continue
        means = " ".join(f"{v['fwd'][h].mean() * 1e4:>7.2f}" for h in hs)
        neg = " ".join(f"{(v['fwd'][h] < 0).mean() * 100:>5.0f}%" for h in hs)
        print(f"{k:>3} {v['n']:>7} {v['move_bp']:>14.1f}  | {means} | {neg}")
        dp = v["deepest"]
        b = baseline_deepest(lp, v["move_bp"] / 1e4)
        print(
            f"{'':>34}  deepest pullback inside 120 s as a share of the move: median {np.median(dp):.2f}; "
            f">=50% in {(dp >= 0.5).mean() * 100:.0f}% of events, >=100% in {(dp >= 1).mean() * 100:.0f}%"
        )
        print(
            f"{'':>34}  the same at random times, no event:                  median {np.median(b):.2f}; "
            f">=50% in {(b >= 0.5).mean() * 100:.0f}%, >=100% in {(b >= 1).mean() * 100:.0f}%"
        )
        # Why the pullbacks run deeper after an event: the market is simply more active afterwards.
        calm = np.abs(lp[60:] - lp[:-60]).mean() * 1e4
        print(
            f"{'':>34}  size of the next 60 s move, either way: {np.abs(v['fwd'][60]).mean() * 1e4:.1f} bp "
            f"after an event, {calm:.1f} bp on average"
        )


def print_dose(rows, label: str, h: int) -> None:
    print(
        f"\n{label}: forward {h} s return by size of the trailing 30 s move (z = move over usual 30 s noise)"
    )
    print(
        f"{'z band':>8} {'events':>7} {'median move bp':>15} {'fwd mean bp':>12} {'share kept (+) / given back (-)':>33} {'+-se':>7}"
    )
    for lo, hi, n, mv, f, sh, se in rows:
        band = f"{lo}-{hi if hi < 99 else '+'}"
        if f is None:
            print(f"{band:>8} {n:>7}  too few")
        else:
            print(f"{band:>8} {n:>7} {mv:>15.1f} {f:>12.2f} {sh:>33.3f} {se:>7.3f}")


# ---------------------------------------------------------------- commands
def cmd_binance(args) -> None:
    lags = [1, 2, 3, 5, 10, 15, 20, 25, 30, 35, 40, 45, 60, 90, 120]
    steps = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 18, 24]  # 5 s bins
    for sym in args.symbols:
        d = binance_1s(args.binance, sym)
        if d is None:
            print(f"{sym}: no files in {args.binance}")
            continue
        grid, p, qv, sv = d
        r = np.diff(np.log(p), prepend=np.log(p[0]))
        print(
            f"\n{'=' * 19} {sym}: {len(grid) / 86400:.1f} days of 1 s candles, 1 s sd {r.std() * 1e4:.2f} bp, "
            f"{np.mean(qv > 0) * 100:.0f}% of seconds traded"
        )
        print(
            f"return autocorrelation (noise +-{2 / np.sqrt(len(r)):.4f}): "
            + " ".join(f"{k}s:{v:+.3f}" for k, v in acf(r, lags).items())
        )
        n5 = len(r) // 5
        q5 = np.log1p(qv[: n5 * 5].reshape(n5, 5).sum(1))
        r5 = r[: n5 * 5].reshape(n5, 5).sum(1)
        s5 = sv[: n5 * 5].reshape(n5, 5).sum(1)
        vol, mag, flow, mv = (
            zscore(detrend(q5)),
            zscore(detrend(zscore(np.abs(r5)))),
            zscore(s5),
            zscore(r5),
        )
        label = " ".join(f"{k * 5}s" for k in steps)
        print(f"lag steps (5 s bins): {label}")
        print(
            "volume now vs |move| L earlier, slow regime removed: "
            + " ".join(f"{v:+.3f}" for v in lagged(vol, mag, steps))
        )
        print(
            "taker net buying now vs signed move L earlier     : "
            + " ".join(f"{v:+.3f}" for v in lagged(flow, mv, steps))
        )
        print(
            "taker net buying now vs signed move L LATER       : "
            + " ".join(f"{v:+.3f}" for v in lagged(mv, flow, steps))
        )
        tab, lp, rw, z = event_table(p)
        print_events(tab, f"{sym} events: trailing 30 s move of at least k sigma", lp)
        for h in (30, 60):
            print_dose(dose_response(lp, rw, z, h=h), sym, h)


def cmd_tick(args) -> None:
    lags = [1, 2, 3, 5, 10, 15, 20, 25, 30, 35, 40, 60, 90, 120]
    for coin in COINS:
        grid, p = oracle_1s(args.archive, coin)
        if grid is None:
            print(f"{coin}: no oracle rows")
            continue
        r = np.diff(np.log(p))
        print(
            f"\n=== {coin}: {len(grid)} s of Pyth oracle ({(grid[-1] - grid[0]) / 3600:.2f} h), "
            f"1 s sd {r.std() * 1e4:.2f} bp"
        )
        print(
            f"return autocorrelation (noise +-{2 / np.sqrt(len(r)):.3f}): "
            + " ".join(f"{k}s:{v:+.3f}" for k, v in acf(r, lags).items())
        )
        vol, n = coinbase_volume_1s(args.archive, coin, grid)
        print(f"Coinbase trades read: {n}, USD {vol.sum():,.0f}")
        tab, lp, _, _ = event_table(p, ks=(2, 3, 4))
        print_events(tab, f"{coin} oracle events", lp)


def thousand_x_series(root: str, coin: str, bin_s: int):
    # Sorted, because rows the fill job added later carry their own receive times and
    # np.searchsorted below silently returns nonsense on an unsorted array.
    pairs = sorted(
        (got[0], got[1])
        for r in archive_rows(root, coin, "1000x-market")
        if (got := numbers(r, "r", "totalVolume"))
    )
    grid, p = oracle_1s(root, coin)
    if grid is None or len(pairs) < 3:
        return None
    t = (np.array([a for a, _ in pairs]) // 1000).astype(np.int64)
    tv = np.array([b for _, b in pairs])
    lo, hi = max(grid[0], t[0]), min(grid[-1], t[-1])
    if hi - lo < 4 * bin_s:
        return None
    edges = np.arange(lo, hi, bin_s)
    total = tv[np.searchsorted(t, edges, side="right") - 1]
    opened = np.maximum(
        np.diff(total), 0
    )  # the counter also steps down now and then; keep the rises
    ret = np.diff(np.log(p[edges - grid[0]]))
    cvol, _ = coinbase_volume_1s(root, coin, grid)
    cb = np.add.reduceat(
        cvol[edges[0] - grid[0] : edges[-1] - grid[0]],
        np.arange(0, edges[-1] - edges[0], bin_s),
    )
    n = min(len(opened), len(ret), len(cb))
    return {
        "v": zscore(opened[:n]),
        "a": zscore(np.abs(ret[:n])),
        "cb": zscore(cb[:n]),
        "n": n,
    }


def cmd_1000x(args) -> None:
    bin_s = 15
    series = {}
    for c in COINS:
        got = thousand_x_series(args.archive, c, bin_s)
        if got is None:
            print(f"{c}: no usable 1000x-market rows or oracle ticks; skipped")
        else:
            series[c] = got
    if not series:
        print("nothing to analyse")
        return
    steps = list(range(9))
    head = "".join(f"{k * bin_s:>7}s" for k in steps)
    bins = min(s["n"] for s in series.values())
    print(
        f"bin {bin_s} s, about {bins} bins per coin; noise band per coin +-{2 / np.sqrt(bins):.3f}\n"
    )
    print(
        "1000x volume now vs |price move| L seconds earlier (a bump at 30 s would be the response gap)"
    )
    print(f"{'':6}{head}")
    pooled = np.zeros(len(steps))
    for c, s in series.items():
        row = lagged(s["v"], s["a"], steps)
        pooled += row
        print(f"{c:6}" + "".join(f"{v:>+8.3f}" for v in row))
    pooled /= len(series)
    print(f"{'pool':6}" + "".join(f"{v:>+8.3f}" for v in pooled))
    rng = np.random.default_rng(1)
    n = bins
    if n <= 100:
        print("too few bins for the chance test")
        return

    def pooled_at(shift: int) -> np.ndarray:
        out = np.zeros(len(steps))
        for s in series.values():
            out += lagged(np.roll(s["v"], shift), s["a"], steps)
        return out / len(series)

    null = np.array([pooled_at(int(rng.integers(40, n - 40))) for _ in range(3000)])
    print(
        "\nsame, with the volume series slid by a random 10+ minutes (3000 times) to see what chance gives:"
    )
    print(
        f"{'p/lag':6}"
        + "".join(
            f"{(null[:, i] >= pooled[i]).mean():>8.3f}" for i in range(len(steps))
        )
    )
    top = null.max(axis=1)
    print(
        f"largest of the {len(steps)} lags: {pooled.max():+.3f} at {steps[int(pooled.argmax())] * bin_s} s; "
        f"chance of one that big at any lag: p = {(top >= pooled.max()).mean():.3f}"
    )
    print(
        f"the 30 s lag alone: {pooled[2]:+.3f}, p = {(null[:, 2] >= pooled[2]).mean():.3f}"
    )
    print("\n1000x volume now vs Coinbase USD volume L seconds earlier")
    for c, s in series.items():
        print(
            f"{c:6}"
            + "".join(f"{v:>+8.3f}" for v in lagged(s["v"], s["cb"], steps[:5]))
        )


def cmd_gum(args) -> None:
    print("Jupiter Perps page trades: count, notional, clockwork check")
    for coin in sorted(
        p.name
        for p in Path(args.archive).iterdir()
        if p.is_dir() and not p.name.startswith("_")
    ):
        rows = [
            r
            for r in archive_rows(args.archive, coin, "gum-trades")
            if numbers(r, "t", "price", "size")
        ]
        if len(rows) < 3:
            continue
        t = np.sort(np.array([r["t"] for r in rows]) / 1000.0)
        gap = np.diff(t)
        who = collections.Counter(a for r in rows for a in (r.get("accounts") or []))
        size, n_size = collections.Counter(
            round(r["size"], 6) for r in rows
        ).most_common(1)[0]
        notional = [r["price"] * r["size"] for r in rows]
        top_share = who.most_common(1)[0][1] / len(rows) * 100 if who else 0.0
        print(
            f"{coin:8} {len(rows):5} trades  median ${np.median(notional):>5.0f}  total ${sum(notional):>9,.0f}  "
            f"gap median {np.median(gap):4.1f}s p90 {np.percentile(gap, 90):4.1f}s  "
            f"top account in {top_share:3.0f}% of trades  "
            f"one size ({size}) in {n_size / len(rows) * 100:3.0f}%"
        )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("binance")
    b.add_argument(
        "--binance", required=True, help="folder of <SYMBOL>-1s-<date>.zip daily files"
    )
    b.add_argument("--symbols", nargs="+", default=[f"{c}USDT" for c in COINS])
    b.set_defaults(fn=cmd_binance)
    for name, fn in (("tick", cmd_tick), ("1000x", cmd_1000x), ("gum", cmd_gum)):
        s = sub.add_parser(name)
        s.add_argument(
            "--archive",
            required=True,
            help="recorder archive folder (one folder per coin)",
        )
        s.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    folder = Path(args.binance if args.cmd == "binance" else args.archive)
    if not folder.is_dir():
        ap.error(f"{folder} is not a folder")
    args.fn(args)


if __name__ == "__main__":
    main()
