"""Hourly CPCV for the trend-gated vol-target rules, before and after the cadence fix.

Audit R1 found `voltarget` and `garch_voltarget` annualising volatility with 365
periods a year on every interval. On hourly bars that reads volatility about
sqrt(24) too low, so the cap `min(1, target/sigma)` bound on almost every bar and
both rules returned the plain `sma_regime` row (median path Sharpe -2.282, 292
trades on the August hourly run). Both rules now annualise from the bar spacing.

This reruns the three rules at the short-horizon presets on ONE contiguous hourly
stretch, twice:

- `daily-annualisation`: the old behaviour, reproduced by forcing 365 periods a
  year. It should match `sma_regime`, which is the defect made visible. The
  forcing is a patch on `indicators.periods_per_year_from_spacing`; a patch that
  no vol-target rule ever reads would leave this row equal to the shipped code
  under the old label, so the run stops if either rule scored without ever
  calling the helper.
- `observed-cadence`: the shipped code.

Why a contiguous stretch and not the published 8,823-bar window: that window has
two 6-hour gaps, and a volatility target now refuses an irregular cadence rather
than guessing one, so the published window can no longer be evaluated for these
two rules. The longest gap-free run in the cache is used instead (or pass
--start/--end, both unix seconds).

    python3 research/scripts/voltarget_cadence_cpcv.py
    python3 research/scripts/voltarget_cadence_cpcv.py --start 1677967200 --end 1761404400

The second line spells out the default window's own bounds (they are the
`first_ts` and `last_ts` in the JSON), so it reproduces the first line.

Each rule's first block has no bars before it to warm its indicators, so it is
never scored: 7 of the 8 blocks are usable and `n_paths` is C(7,2) = 21, not
C(8,2) = 28, and the first eighth of the window is never in a test path. The exit
status is 1 when any row could not be scored (too few usable blocks, too few
trades, or a window too short to split); the CSV is still written, and its
`insufficient` and `reason` columns say which.

Simulation only. Historical figures, not a forecast; NOT investment advice.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from research.sweep import HORIZONS, load_horizon

from backtester.core import indicators
from backtester.core.cpcv import cpcv_evaluate
from backtester.core.strategies import build

OUT = REPO / "research" / "results"
ASSET = "SOL"
RULES = ("sma_regime", "voltarget", "garch_voltarget")
# The two rules that annualise from bar spacing; sma_regime never reads the helper.
CADENCE_RULES = ("voltarget", "garch_voltarget")
INTERVAL = "1h"
HOUR = 3600  # INTERVAL in seconds; the gap test below depends on it.
DAILY_PERIODS_PER_YEAR = 365.0
# cpcv_evaluate materialises every C(groups, k) path; the default is 28.
MAX_PATHS = 10_000
# Captured at import so the patch below can never end up wrapping itself.
SHIPPED_HELPER = indicators.periods_per_year_from_spacing


def daily_periods_per_year(timestamps: np.ndarray) -> float:
    """The old behaviour: 365 periods a year whatever the bar spacing."""
    return DAILY_PERIODS_PER_YEAR


VARIANTS: dict[str, Callable[[np.ndarray], float]] = {
    "daily-annualisation": daily_periods_per_year,
    "observed-cadence": SHIPPED_HELPER,
}


def longest_regular_run(ts: np.ndarray, step: int) -> tuple[int, int]:
    """[start, end) of the longest stretch whose consecutive bars are `step` apart."""
    if len(ts) == 0:
        return 0, 0
    breaks = np.flatnonzero(np.diff(ts) != step) + 1
    edges = np.concatenate(([0], breaks, [len(ts)]))
    lengths = np.diff(edges)
    best = int(np.argmax(lengths))
    return int(edges[best]), int(edges[best + 1])


def select_window(arrays: dict[str, np.ndarray], start: int | None, end: int | None
                  ) -> dict[str, np.ndarray]:
    """Slice every array to [start, end] by timestamp, or to the longest regular run."""
    ts = arrays["ts"]
    if start is None and end is None:
        lo, hi = longest_regular_run(ts, HOUR)
    else:
        keep = np.flatnonzero((ts >= (start if start is not None else ts[0]))
                              & (ts <= (end if end is not None else ts[-1])))
        if len(keep) == 0:
            raise SystemExit("error: no bars inside --start/--end")
        lo, hi = int(keep[0]), int(keep[-1]) + 1
    window = {key: value[lo:hi] for key, value in arrays.items()}
    if np.any(np.diff(window["ts"]) != HOUR):
        raise SystemExit("error: the selected window has a gap; a volatility target refuses it")
    return window


def run_rule(name: str, arrays: dict[str, np.ndarray], cfg, n_groups: int, k_test: int,
             helper: Callable[[np.ndarray], float]) -> tuple[str, object]:
    """CPCV of one rule with `helper` standing in for periods_per_year_from_spacing.

    Counting the calls is what proves the stand-in was reached. Both strategies
    look the helper up on the module at run time, so a refactor that bound it at
    import would make the patch a no-op and the "old behaviour" row would quietly
    be the shipped code. An insufficient result may legitimately never reach it.
    """
    params = HORIZONS["short"]["params"][name]
    label = build(name, **params).name
    calls = 0

    def counted(timestamps: np.ndarray) -> float:
        nonlocal calls
        calls += 1
        return helper(timestamps)

    with patch.object(indicators, "periods_per_year_from_spacing", counted):
        res = cpcv_evaluate(label, lambda: build(name, **params), arrays, cfg,
                            n_groups=n_groups, k_test=k_test)
    if name in CADENCE_RULES and calls == 0 and not res.insufficient:
        raise SystemExit(f"error: {name} never called periods_per_year_from_spacing, "
                         "so the patched variant did not change what it measured")
    return label, res


def evaluate(arrays: dict[str, np.ndarray], cfg, n_groups: int, k_test: int) -> pd.DataFrame:
    rows = []
    for variant, helper in VARIANTS.items():
        for name in RULES:
            label, res = run_rule(name, arrays, cfg, n_groups, k_test, helper)
            rows.append({
                "variant": variant, "strategy": name, "label": label,
                "n_paths": res.n_paths, "median_sharpe": res.median_sharpe,
                "q1_sharpe": res.q1_sharpe, "frac_paths_positive": res.frac_positive,
                "median_path_return": res.median_return, "total_trades": res.total_trades,
                "insufficient": res.insufficient, "reason": res.reason,
            })
    return pd.DataFrame(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--start", type=int, default=None, help="first bar, unix seconds")
    ap.add_argument("--end", type=int, default=None, help="last bar, unix seconds")
    ap.add_argument("--groups", type=int, default=8)
    ap.add_argument("--k", type=int, default=2)
    ap.add_argument("--out", type=Path, default=OUT / "voltarget_cadence_cpcv_1h.csv")
    args = ap.parse_args(argv)
    if args.groups < 2 or not 1 <= args.k <= args.groups:
        ap.error("need --groups >= 2 and 1 <= --k <= --groups")
    if math.comb(args.groups, args.k) > MAX_PATHS:
        ap.error(f"C({args.groups}, {args.k}) paths exceed {MAX_PATHS}; lower --groups or --k")
    # The metadata sits beside the CSV with a .json suffix; a .json --out would
    # make both writes target one file and the second would erase the first.
    if args.out.suffix != ".csv":
        ap.error("--out must be a .csv path; the metadata is written beside it as .json")

    arrays, cfg = load_horizon("short", ASSET)
    if cfg.interval != INTERVAL:
        raise SystemExit(f"error: the short horizon is {cfg.interval}, not {INTERVAL}; "
                         "HOUR and the gap test assume hourly bars")
    window = select_window(arrays, args.start, args.end)
    frame = evaluate(window, cfg, args.groups, args.k)

    digest = hashlib.sha256(np.ascontiguousarray(window["ts"]).tobytes()
                            + np.ascontiguousarray(window["close"]).tobytes()).hexdigest()
    # Fills happen at the next open and liquidation reads high/low, so a cache that
    # differs only there leaves the ts/close digest unchanged but moves the numbers.
    all_arrays = hashlib.sha256()
    for key in sorted(window):
        all_arrays.update(key.encode() + np.ascontiguousarray(window[key]).tobytes())
    fill = ("fill at next open" if cfg.fill_delay == 1
            else f"fill {cfg.fill_delay} bars after the signal")
    meta = {
        "asset": ASSET, "interval": cfg.interval, "bars": len(window["ts"]),
        "first_ts": int(window["ts"][0]), "last_ts": int(window["ts"][-1]),
        "first_utc": pd.to_datetime(int(window["ts"][0]), unit="s", utc=True).isoformat(),
        "last_utc": pd.to_datetime(int(window["ts"][-1]), unit="s", utc=True).isoformat(),
        "ts_close_sha256": digest, "arrays_sha256": all_arrays.hexdigest(), "groups": args.groups, "k": args.k,
        # Read from the config that ran, so the record cannot drift from the numbers.
        "costs": (f"{cfg.costs.fee_bps:g} bps fee + {cfg.costs.slippage_bps:g} bps "
                  f"slippage per fill, {fill} (short-horizon engine config)"),
        "params": {name: HORIZONS["short"]["params"][name] for name in RULES},
    }
    meta_path = args.out.with_suffix(".json")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.out, index=False)
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")

    print(f"{ASSET} {cfg.interval}, {meta['bars']} contiguous bars, "
          f"{meta['first_utc']} .. {meta['last_utc']}")
    print(frame[["variant", "strategy", "n_paths", "median_sharpe", "q1_sharpe",
                 "frac_paths_positive", "median_path_return", "total_trades"]]
          .to_string(index=False, float_format=lambda v: f"{v:+.3f}"))
    print(f"wrote {args.out} and {meta_path.name}")

    # The table above has no `reason` column, and an unscored row prints as NaN or
    # as a thin trade count that reads like a measurement; say why and fail the run.
    unscored = frame[frame["insufficient"]]
    for row in unscored.itertuples():
        print(f"warning: {row.variant} {row.strategy} not scored: {row.reason}", file=sys.stderr)
    return 1 if len(unscored) else 0


if __name__ == "__main__":
    raise SystemExit(main())
