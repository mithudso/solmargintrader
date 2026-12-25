"""Closed-bar context for parallel paper tests on fixed strategy plans."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import NamedTuple

from .bars import Bar

UP = {"trend_up", "v_rebound", "bowl"}
DOWN = {"trend_down", "inverted_v", "cap"}
NEUTRAL = {"range", "compression"}


class Frame(NamedTuple):
    shape: str | None
    ratio: float | None
    btc: int | None
    is_btc: bool

    def filters(self, sign: int) -> dict[str, bool]:
        shape = self.shape in NEUTRAL or self.shape in (UP if sign == 1 else DOWN)
        volatility = self.ratio is not None and self.ratio <= 1.5
        btc = self.is_btc or self.btc == sign
        return {
            "original": True,
            "shape": shape,
            "volatility": volatility,
            "btc": btc,
            "consensus": shape + volatility + btc >= 2,
            "shape+volatility": shape and volatility,
            "shape+btc": shape and btc,
            "volatility+btc": volatility and btc,
            "shape+volatility+btc": shape and volatility and btc,
        }

    def description(self) -> str:
        shape = self.shape.replace("_", " ") if self.shape else "warming up"
        ratio = "unavailable" if self.ratio is None else f"{self.ratio:.2f}×"
        lead = (
            "bypassed"
            if self.is_btc
            else {1: "up", -1: "down", 0: "flat", None: "unavailable"}[self.btc]
        )
        return f"Shape {shape} · Volatility {ratio} · Prior BTC {lead}"

    def scale(self) -> float | None:
        return None if self.ratio is None else min(1.5, max(0.5, self.ratio))


def frames(
    rows: Sequence[Bar], btc_rows: Sequence[Bar], interval: int, is_btc: bool
) -> list[Frame]:
    """Rewarm geometry and both volatility windows after any missing bar."""
    import numpy as np
    import pandas as pd
    from research.shape_study import WINDOW, detect_shapes

    # A BTC return ending at the PREVIOUS close is already known when
    # the signal bar opens. A gap or a flat return casts no directional vote.
    leads = {
        b.time + interval: (b.close > a.close) - (b.close < a.close)
        for a, b in pairwise(btc_rows)
        if b.time == a.time + interval
    }
    shapes = [None] * len(rows)
    ratios = [None] * len(rows)
    gaps = [
        i for i, (a, b) in enumerate(pairwise(rows), 1) if b.time != a.time + interval
    ]
    for left, right in pairwise([0, *gaps, len(rows)]):
        run = rows[left:right]
        if len(run) >= WINDOW:
            tape = pd.DataFrame(run).rename(columns={"time": "timestamp"})
            labels = detect_shapes(tape, WINDOW)["shape"]
            shapes[left + WINDOW - 1 : right] = labels.iloc[WINDOW - 1 :].tolist()
        if len(run) >= 26:
            # Each window ends at a signal close and contains disjoint return
            # samples. A zero denominator cannot define a stop multiplier.
            returns = np.diff(np.log([bar.close for bar in run]))
            samples = np.lib.stride_tricks.sliding_window_view(returns, 25)
            prior = samples[:, :20].std(axis=1)
            recent = samples[:, 20:].std(axis=1)
            ratios[left + 25 : right] = [
                float(s / p) if p > 0 else None
                for s, p in zip(recent, prior, strict=True)
            ]
    return [
        Frame(shapes[i], ratios[i], leads.get(row.time), is_btc)
        for i, row in enumerate(rows)
    ]


def compare(
    frames: Sequence[Frame],
    starts: Sequence[int],
    side: str,
    replay: Callable[[list[int], dict[int, float] | None], tuple[float, int, int]],
) -> dict[str, dict]:
    """Replay each filter independently so a skipped fill frees later signals.

    Adaptive reports the in-sample winner for this plan. Its prospective
    outcomes belong to a separate forward account. Ties favor the original.
    """
    if side not in ("long", "short") or not frames:
        raise ValueError("missing side or closed-bar context")
    sign = 1 if side == "long" else -1
    latest = frames[-1].filters(sign)
    warm = frames[-1].shape is not None
    # Index i denotes an opening bar, so its signal frame is i-1. The
    # provisional next opening at len(frames) has no historical fill.
    # The 48-close warmup also applies to the original comparison, including
    # after gaps. Never change the production strategy's own trade history.
    votes = {
        i: frames[i - 1].filters(sign)
        for i in starts
        if 1 <= i < len(frames) and frames[i - 1].shape is not None
    }
    results = {}
    histories = {}
    for source, passes in latest.items():
        selected = tuple(i for i, flags in votes.items() if flags[source])
        if selected not in histories:
            histories[selected] = replay(list(selected), None)
        net, trades, wins = histories[selected]
        results[source] = {
            "net": net,
            "trades": trades,
            "wins": wins,
            "passes": warm and passes,
            "scale": 1.0,
            "source": source,
        }
    adaptive = max(
        (result for result in results.values() if result["trades"]),
        key=lambda result: result["net"],
        default=results["original"],
    )
    # Scale only the bracket and retain the original entry conditions.
    scales = {i: s for i in votes if (s := frames[i - 1].scale()) is not None}
    net, trades, wins = replay(list(scales), scales)
    scale = frames[-1].scale() if warm else None
    return {
        **{
            key: results[key]
            for key in ("original", "shape", "volatility", "btc", "consensus")
        },
        "adaptive": adaptive.copy(),
        "vol_exits": {
            "net": net,
            "trades": trades,
            "wins": wins,
            "passes": scale is not None,
            "scale": scale if scale is not None else 1.0,
            "source": "vol_exits",
        },
    }
