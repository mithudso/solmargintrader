"""2024 fixed-panel SOLUSDT and peer rotation, costed only in paper.

Symbols and coarse sectors below are fixed research assumptions, selected
retrospectively before this comparison. The sample excludes failures and
delistings. The constant eligible flag does not establish historical membership
in a broad investible market. All results are subject to survivorship bias.
Use the first 61 UTC days as common lookback. The first permitted trade is
at day 62 open. Neither fees nor available market depth are venue estimates.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from .derivative_trial import END, GLOBAL, START, fetch
from .replay import Costs, portfolio, validate
from .signals import participation, rotation_weights

SECTORS = {
    "BTC": "payments",
    "LTC": "payments",
    "ETH": "contract platform",
    "SOL": "contract platform",
    "ADA": "contract platform",
    "LINK": "oracle",
    "UNI": "DeFi",
    "AAVE": "DeFi",
}
SOURCE_LOG = (
    Path(__file__).resolve().parents[1] / "results/opportunity_rotation_sources.csv"
)
FIRST_DECISION = 60


def sources() -> list[tuple[str, str, str]]:
    rows = []
    for symbol in SECTORS:
        instrument = symbol + "USDT"
        for month in pd.date_range(START, END, freq="MS", inclusive="left"):
            stamp = month.strftime("%Y-%m")
            url = f"{GLOBAL}spot/monthly/klines/{instrument}/1d/{instrument}-1d-{stamp}.zip"
            rows.append((symbol, stamp, url))
    return rows


def _month(raw: bytes, stamp: str) -> pd.DataFrame:
    with ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist()) != 1 or z.infolist()[0].file_size > 100_000:
            raise ValueError("unexpected daily archive layout")
        payload = z.read(z.infolist()[0])
    daily = pd.read_csv(io.BytesIO(payload), header=None)
    start = pd.Timestamp(stamp + "-01", tz="UTC")
    dates = pd.date_range(start, periods=start.days_in_month, freq="1D")
    if not pd.DatetimeIndex(
        pd.to_datetime(daily.iloc[:, 0], unit="ms", utc=True)
    ).equals(dates):
        raise ValueError("incomplete or misdated daily series")
    if not (daily.iloc[:, 6] - daily.iloc[:, 0] == 86_399_999).all():
        raise ValueError("unexpected day length")
    bars = daily.iloc[:, 1:6].copy()
    bars.columns = ["open", "high", "low", "close", "volume"]
    bars.index = dates
    validate(bars)
    if not bars.volume.gt(0).all():
        raise ValueError("unobserved execution price")
    return bars


def load(cache: Path) -> dict[str, pd.DataFrame]:
    log = pd.read_csv(SOURCE_LOG)
    if (
        list(log[["kind", "period", "url"]].itertuples(index=False, name=None))
        != sources()
    ):
        raise ValueError("daily archive inventory changed")
    panel = {}
    for name, rows in log.groupby("kind"):
        months = []
        for row in rows.itertuples():
            data = (cache / f"{name}-{row.period}.zip").read_bytes()
            if len(data) != row.bytes or hashlib.sha256(data).hexdigest() != row.sha256:
                raise ValueError(f"modified archive {row.url}")
            months.append(_month(data, row.period))
        panel[name] = pd.concat(months).assign(sector=SECTORS[name], eligible=1)
    for bars in panel.values():
        bars["btc_close"] = panel["BTC"].close
    return panel


def targets(panel: dict[str, pd.DataFrame]) -> dict[tuple[str, bool], pd.DataFrame]:
    """Start every policy on the same close and retain pre-start risk history."""
    index = panel["BTC"].index
    if len(index) <= FIRST_DECISION + 1:
        raise ValueError("insufficient risk history")
    equal = pd.DataFrame(1.0 / len(panel), index=index, columns=sorted(panel))
    btc = equal * 0
    btc["BTC"] = 1.0
    programs = {("BTC hold", False): btc, ("cash", False): equal * 0}
    breadth = participation(panel)
    for gate in (False, True):
        programs["equal daily", gate] = (
            equal.where(breadth > 0.5, 0.0, axis=0) if gate else equal.copy()
        )
        for label, top, inverse, sector in (
            ("top 1", 1, False, False),
            ("top 3", 3, False, False),
            ("top 5", 5, False, False),
            ("top 5 inverse vol", 5, True, False),
            ("top 1 sector", 1, False, True),
            ("top 2 sectors", 2, False, True),
        ):
            programs[label, gate] = rotation_weights(
                panel, top, inverse, sector, use_breadth=gate
            )
    for weights in programs.values():
        weights.iloc[:FIRST_DECISION] = 0.0
        if weights.isna().any().any():
            raise ValueError("incomplete ranking inputs")
    return programs


def buy_hold(panel: dict[str, pd.DataFrame], costs: Costs) -> pd.DataFrame:
    """Equal initial allocations held without rebalancing, including final sale."""
    buy, sell = costs.factors()
    first = FIRST_DECISION + 1
    curves = []
    for frame in panel.values():
        curve = frame.close / (frame.open.iloc[first] * buy)
        curve.iloc[:first] = 1.0
        curve.iloc[-1] *= sell
        curves.append(curve)
    nav = pd.concat(curves, axis=1).mean(axis=1)
    weight = pd.Series(1.0, index=nav.index)
    weight.iloc[:first] = 0.0
    weight.iloc[-1] = 0.0
    return pd.DataFrame({"equity": nav, "weight": weight})


def _report(
    run: pd.DataFrame, label: str, breadth: bool, guarded: bool, costs: Costs
) -> dict:
    active = run.iloc[FIRST_DECISION + 1 :]
    equity = active.equity
    if not np.isfinite(equity).all() or (equity <= 0).any():
        raise ValueError("invalid simulated wealth")
    return {
        "strategy": label,
        "breadth_gate": breadth,
        "risk_gate": guarded,
        "fee_bp": costs.fee,
        "slippage_bp": costs.slippage,
        "first_open": active.index[0].isoformat(),
        "last_open": active.index[-1].isoformat(),
        "bars": len(active),
        "net_pct": 100 * (equity.iloc[-1] - 1),
        "drawdown_pct": 100 * (1 - equity / equity.cummax().clip(lower=1.0)).max(),
        "mean_close_exposure_pct": 100 * active.weight.mean(),
    }


def evaluate(panel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    programs = targets(panel)
    rows = []
    for fee in (25, 6):
        costs = Costs(fee=fee, slippage=2)
        rows.append(_report(buy_hold(panel, costs), "equal hold", False, False, costs))
        for (label, gate), weights in programs.items():
            for risk in (False,) if label in ("cash", "BTC hold") else (False, True):
                run = portfolio(panel, weights, costs, guarded=risk)
                rows.append(_report(run, label, gate, risk, costs))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        got = fetch(args.cache, sources())
        if not got.equals(pd.read_csv(SOURCE_LOG)):
            raise ValueError("provider archives differ from the pinned study")
    evaluate(load(args.cache)).to_csv(sys.stdout, index=False, float_format="%.8f")
