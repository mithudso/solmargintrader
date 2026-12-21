"""Closed-bar research context for Jupiter 1000x paper bots. No order path."""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from . import signals, sniper_v2
from .replay import replay, validate
from .rotation_trial import SECTORS
from .sniper_market import PANEL, CandleGap, load_market

# Explain gaps explicitly. A missing observation is never a flat signal.
_NEEDS = {
    2: "BTC bars",
    3: "liquidations, open interest and aggressor buys",
    4: "a distinct BTC leader",
    5: "daily membership in the complete five-asset panel",
    6: "published funding and open interest",
    9: "aggressor buys and bid replenishment",
    10: "51 completed UTC days of intraday bars. Try hourly",
    11: "paired spot and perpetual prices",
    12: "a second venue",
    13: "ask depth and spread",
    14: "an aligned peer",
    16: "BTC and the full daily breadth panel",
    20: "verified event scores",
    21: "dated circulating supply and unlocks",
    22: "exchange stablecoin flows",
    23: "daily sector membership in the complete five-asset panel",
}


def _unavailable(number, name, step):
    if name in signals.HEDGED:
        return "Hedged package. Cannot confirm a directional entry."
    low, high = signals.TIMEFRAMES[name]
    if not pd.Timedelta(low) <= pd.Timedelta(seconds=step) <= pd.Timedelta(high):
        return f"Requires {low}–{high} bars."
    if number in _NEEDS:
        return f"Needs {_NEEDS[number]}."
    return "Insufficient history or undefined indicator."


def _targets(asset, step, market):
    frame = market[asset].copy()
    if "BTC" in market:
        frame["btc_close"] = market["BTC"].close
    peer = "ETH" if asset == "BTC" else "BTC"
    if peer in market:
        frame["peer_close"] = market[peer].close

    panel = {}
    if step == 86400 and all(symbol in market for symbol in PANEL):
        # Fixed, retrospective comparison universe. Never shrink it on a feed gap.
        panel = {
            symbol: market[symbol].assign(
                eligible=1, sector=SECTORS[symbol], btc_close=frame.btc_close
            )
            for symbol in PANEL
        }
        frame["breadth"] = signals.participation(panel)

    targets = signals.exposure(frame)
    if asset == "BTC":  # BTC can confirm its own trend but cannot lead itself.
        targets[signals.STRATEGIES[3]] = float("nan")
    if asset in panel:
        # Use the canonical portfolio allocations, including ties and warm-up.
        # Only the selected asset's slice is replayed against cash.
        for number, top in ((5, 3), (23, 2)):
            targets[signals.STRATEGIES[number - 1]] = signals.rotation_weights(
                panel, top=top, by_sector=number == 23
            )[asset]
    return frame, targets


def scan(asset, step, market):
    """Evaluate one aligned snapshot. The current target has no realized future."""
    if asset not in market or step not in (300, 3600, 86400):
        raise ValueError("missing asset or unsupported interval")
    interval = pd.Timedelta(seconds=step)
    last = market[asset].index[-1]
    for bars in market.values():
        validate(bars)
        if (
            bars.index[-1] != last
            or bars.index[1] - bars.index[0] != interval
            or last.floor(interval) != last
        ):
            raise ValueError("misaligned close")
    frame, targets = _targets(asset, step, market)
    rows = []
    for number, name in enumerate(signals.STRATEGIES, 1):
        target = targets[name]
        weight = target.iloc[-1]
        row = {"id": number, "name": name}
        if name in signals.HEDGED or pd.isna(weight):
            row.update(
                status="unavailable",
                reason=_unavailable(number, name, step),
                weight=None,
                net_pct=None,
                trades=None,
            )
        else:
            history = replay(frame, target, settle=False)
            invested = history.weight > 0
            entries = int((invested & ~invested.shift(fill_value=False)).sum())
            row.update(
                status="long" if weight > 0 else "cash",
                reason="",
                weight=float(weight),
                net_pct=float(100 * (history.equity.iloc[-1] - 1)) if entries else None,
                trades=entries,
            )
        rows.append(row)
    regime = signals.regimes(frame).iloc[-1]
    as_of = int(last.timestamp()) + step
    return {
        "version": 1,
        "asset": asset,
        "step": step,
        "source": "Coinbase spot",
        "as_of": as_of,
        "expires_at": as_of + step,
        "bars": len(frame),
        "regime": regime if pd.notna(regime) else "Unavailable",
        "rows": rows,
    }


def current_scan(asset: str, step: int, *, signal_only: bool = False) -> dict:
    """Keep the original 25 rows on peer loss. A v2-only reader skips their replays."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        extra = pool.submit(load_market, asset, 86400) if step != 86400 else None
        market = load_market(asset, step)
        if signal_only:
            # snapshot validates the v2 input series independently. Preserve
            # the decision clock and expiry even when the table isn't requested.
            as_of = int(market[asset].index[-1].timestamp()) + step
            report = {"as_of": as_of, "expires_at": as_of + step}
        else:
            report = scan(asset, step, market)
        try:
            daily = extra.result() if extra else market
            report["v2"] = sniper_v2.snapshot(
                asset, step, market, daily, report["as_of"]
            )
        except (ValueError, OSError, ArithmeticError):
            report["v2"] = None
    if not report["as_of"] <= time.time() < report["expires_at"]:
        raise ValueError("snapshot expired during evaluation")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset", required=True)
    parser.add_argument("--step", type=int, choices=(300, 3600, 86400), required=True)
    args = parser.parse_args()
    try:
        report = current_scan(args.asset, args.step)
    except CandleGap as exc:
        # Code 3 is reserved for missing consecutive selected-market bars.
        print(exc, file=sys.stderr)
        raise SystemExit(3) from None
    print(json.dumps(report, allow_nan=False))


if __name__ == "__main__":
    main()
