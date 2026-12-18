"""Optional SOLUSDT receipt-time check using the pinned first-of-month panel.

The private 2023–25 archive records Binance spot depth and USD-M derivative
ticker data from Tardis. The derivative price is the mark, not a trade.
No downloads, orders or writes. run(path) accepts observations_5m.csv.gz.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import numpy as np
import pandas as pd

from .market_signals import premium_signals, replay

SHA256 = "83f597f86f2df26778d4117d03fac08c359737cc548fafb16d143b1da3b4ca6f"
STEP_US = 300_000_000
SIZE = 1.0
FEE_BP = 10


def prepare(table):
    """Label each row at its closing cut. Require both event and receipt times."""
    t = table.open_us + STEP_US

    def age(receipt, event):
        clocks = table[[receipt, event]]
        delta = clocks.rsub(t, axis=0)
        known = (delta >= 0).fillna(False).all(axis=1)
        return delta.max(axis=1).where(known) / 1e6

    book_age = age("book_received_us", "book_max_event_us")
    ticker_age = age("ticker_receipt_us", "ticker_event_us")
    book_ok = (
        table.book_quality.eq("ok")
        & book_age.between(0, 10)
        & table.ask.gt(table.bid)
        & table.bid.gt(0)
        & np.isfinite(table.ask)
    )
    derivative_ok = ticker_age.between(0, 10)
    panel = pd.DataFrame(
        {
            "spot": ((table.bid + table.ask) / 2).where(book_ok),
            "perp": table.mark_price.where(derivative_ok),
            "oi": table.oi_contracts.where(derivative_ok),
        }
    )
    panel = panel.where(np.isfinite(panel) & (panel > 0))
    # Only top-level quantities are known. Refuse a partial touch instead
    # of pretending the next level would fill at the same price.
    quotes = pd.DataFrame(
        {
            "size": SIZE,
            "currency": "USDT",
            "age_s": book_age,
            "bid": table.bid.where(book_ok),
            "ask": table.ask.where(book_ok),
            "buy": table.ask.where(
                book_ok & table.ask_qty.ge(SIZE) & np.isfinite(table.ask_qty)
            ),
            "sell": table.bid.where(
                book_ok & table.bid_qty.ge(SIZE) & np.isfinite(table.bid_qty)
            ),
        }
    )
    panel.index = quotes.index = pd.to_datetime(t, unit="us", utc=True)
    return panel, quotes


def run(path):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("changed SOLUSDT observation archive")
    data = pd.read_csv(io.BytesIO(raw), compression="gzip")
    panel, quotes = prepare(data)
    days = pd.date_range("2023-01-01", "2025-12-01", tz="UTC", freq="MS")
    expected = pd.DatetimeIndex(
        [day + pd.Timedelta(minutes=5 * i) for day in days for i in range(1, 289)]
    )
    if not expected.equals(panel.index.as_unit(expected.unit)):
        raise ValueError("changed monthly sample dates")
    flags = premium_signals(panel)
    complete = panel.notna().all(axis=1)
    return {
        "sha256": SHA256,
        "market": "Binance SOLUSDT spot midpoint vs USD-M perpetual mark proxy",
        "limitations": [
            "First UTC day of each month only. Overlaps the 2024 price study.",
            "Ticker receipt does not prove individual open interest field freshness.",
            "Displayed top sizes and an illustrative fee, not executed trades.",
        ],
        "days_sampled": len(days),
        "days_with_data": int(
            (panel.index[complete] - pd.Timedelta(minutes=5)).normalize().nunique()
        ),
        "rows": len(panel),
        "usable": int(complete.sum()),
        "missing": panel.isna().sum().to_dict(),
        "events": flags.sum().to_dict(),
        "delay_s": 300,
        "hours": 4,
        "size_sol": SIZE,
        "fee_bp": FEE_BP,
        "touch": replay(
            flags.drop(columns="jump"),
            quotes,
            hours=4,
            size=SIZE,
            currency="USDT",
            fee_bp=FEE_BP,
            delay_s=300,
        ),
    }
