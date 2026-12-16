"""Retrospective check of ask-heavy hours outside first-of-month quotes.

Public, hash-bound Binance USD-M archives only. Candle opens are a price proxy.
There are no observed fills, executable sizes or independent forward trials here.
"""

from __future__ import annotations

import argparse
import hashlib
import json

import numpy as np
import pandas as pd

from .frontier import candles, snapshot
from .market_archive import MANIFEST, read
from .quote_replication import FUNDING, SECOND, rates

EXTRA = MANIFEST.with_name("frontier_extra_sources.json")
OUTPUT = MANIFEST.with_name("depth_complement.json")
COSTS = (2, 5, 10)
YEARS = (2023, 2024, 2025)
STEP = pd.Timedelta("5min")


def grid(year):
    """Match the quote study's 01:00–23:00 UTC schedule on all other days.

    A midnight decision would use yesterday's snapshot. Keep both the snapshot
    and entire five-minute round trip strictly within one eligible date.
    """
    h = pd.date_range(str(year), str(year + 1), freq="h", inclusive="left", tz="UTC")
    return h[(h.day > 1) & (h.hour > 0)]


def panel(hours, depth, prices, funding):
    """Keep the missingness census. Never advance to the next available row."""
    end = hours + 2 * STEP
    if (
        str(hours.tz) != "UTC"
        or not hours.is_unique
        or not hours.equals(hours.floor("h"))
        or (hours.day == 1).any()
        or (hours.hour == 0).any()
        or not hours.normalize().equals(end.normalize())
        or not np.all(np.diff(funding) > 0)
    ):
        raise ValueError("invalid complement schedule")
    book = depth.reindex(hours)
    pressure = (book[-1] - book[1]) / (book[-1] + book[1])
    op = np.column_stack([prices.reindex(hours + n * STEP) for n in range(3)])
    valid = np.isfinite(op).all(axis=1) & (op > 0).all(axis=1)
    entry = hours.as_unit("us").asi8 + 300 * SECOND
    overlap = np.searchsorted(funding, entry, side="left") != np.searchsorted(
        funding, entry + 300 * SECOND, side="right"
    )
    ratio = np.divide(op[:, 2], op[:, 1], out=np.full(len(op), np.nan), where=valid)
    return pd.DataFrame(
        {"pressure": pressure, "ratio": ratio, "funding": overlap}, index=hours
    )


def sample(asset, year, archive, payments):
    symbol = f"{asset}USDT"
    prefix = f"futures/um/monthly/klines/{symbol}/5m/{symbol}-5m-"
    months = pd.date_range(str(year), periods=12, freq="MS", tz="UTC")
    keys = [prefix + f"{m:%Y-%m}.zip" for m in months]
    prices = candles({k: archive[k] for k in keys}, asset, False, year).open
    funding = []
    for month in months:
        ts = rates(month, asset, payments)
        boundary = (month + pd.offsets.MonthBegin()).value // 1000
        if abs(boundary - ts[-1] - (ts[-1] - ts[-2])) > SECOND:
            raise ValueError("incomplete month of funding")
        funding.append(ts)
    books, missing = [], []
    hours = grid(year)
    for day in hours.normalize().unique():
        key = f"futures/um/daily/bookDepth/{symbol}/{symbol}-bookDepth-{day.date()}.zip"
        if archive[key] is None:
            missing.append(str(day.date()))
            continue
        level = snapshot(read(key, archive[key]))
        books.append(level.loc[level.index.normalize() == day])
    return panel(hours, pd.concat(books), prices, np.concatenate(funding)), missing


def _stats(signals):
    """Linear contract P&L per entry notional with each leg charged separately."""
    if signals.empty:
        return {"signals": 0}
    ratio = signals.ratio.mean()
    paired = signals.dropna(subset=["control"])
    result = {
        "signals": len(signals),
        "mean_gross_bp": round(float((ratio - 1) * 1e4), 6),
        "break_even_one_way_bp": round(float((ratio - 1) / (1 + ratio) * 1e4), 6),
        "matched": len(paired),
        "net_bp_by_one_way_cost": {},
    }

    def net(r, cost):
        return round(float(((r - 1) * 1e4 - cost * (r + 1)).mean()), 6)

    for cost in COSTS:
        row = {"all_signals": net(signals.ratio, cost)}
        if len(paired):
            row.update(
                paired_signals=net(paired.ratio, cost),
                control=net(paired.control, cost),
                excess=round(
                    float(((paired.ratio - paired.control) * (1e4 - cost)).mean()), 6
                ),
            )
        result["net_bp_by_one_way_cost"][str(cost)] = row
    return result


def summarize(data):
    available = data.pressure.notna()
    ask = data.pressure.le(-0.2)
    valid = available & data.ratio.notna() & ~data.funding
    # Equal-weight the non-signal hours within a calendar month and UTC hour.
    # Reuse their mean for each matched signal, including in the trim sensitivity.
    controls = (
        data.ratio.where(valid & ~ask)
        .groupby([data.index.year, data.index.month, data.index.hour])
        .transform("mean")
    )
    signals = data.loc[valid & ask].assign(control=controls)
    winners = signals.ratio[signals.ratio > 1].nlargest(2).index
    return {
        "scheduled_hours": len(data),
        "missing_depth": int((~available).sum()),
        "missing_price_path_with_depth": int((available & data.ratio.isna()).sum()),
        "funding_overlaps_with_prices_and_depth": int(
            (available & data.ratio.notna() & data.funding).sum()
        ),
        "eligible": int(valid.sum()),
        "observed_ask_heavy": int(ask.sum()),
        "usable": _stats(signals),
        "omitted_utc": [t.isoformat() for t in winners],
        "without_two_best": _stats(signals.drop(winners)),
    }


def run():
    archive = json.loads(MANIFEST.read_bytes()) | json.loads(EXTRA.read_bytes())
    payments = json.loads(FUNDING.read_bytes())
    results = {}
    for asset in ("SOL", "ZEC"):
        parts = []
        missing = []
        scores = {}
        for year in YEARS:
            data, dates = sample(asset, year, archive, payments)
            parts.append(data)
            missing.extend(dates)
            scores[str(year)] = summarize(data)
        results[asset] = {
            "unavailable_days": missing,
            "years": scores,
            "pooled": summarize(pd.concat(parts)),
        }
    return {
        "scope": "Retrospective Binance USD-M price proxy. Dates disjoint from quote samples but previously inspected. No fill, capacity or independent replication claim.",
        "schedule": "Days 2 through month-end, hours 01-23 UTC. Last complete depth within 60 s strictly before decision. Buy if 1% (bid-ask)/(bid+ask) <= -0.2. Use opens at +5 and +10 min, requiring all three bars and excluding funding touches.",
        "estimator": "Arithmetic mean bp per entry notional. Costs per side include all modeled frictions. Each signal uses mean non-signal return in the same year, month and UTC hour. Drop up to two highest positive gross returns per reported sample.",
        "source_manifest_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (MANIFEST, EXTRA, FUNDING)
        },
        "assets": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = run()
    if args.check:
        if result != json.loads(OUTPUT.read_bytes()):
            parser.error("complement replay changed")
        print("Depth complement reproduced")
    else:
        print(json.dumps(result, indent=2, allow_nan=False))
