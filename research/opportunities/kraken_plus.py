"""December 2026 Kraken USD history extension and same-volume cost comparisons.

The input ZIP holds the exact, short-lived public responses from Kraken.
No account, transaction API, subscriptions or protected trials are accessed.
"""

import argparse
import hashlib
import json
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import kraken_replay as study
from .replay import Costs, replay, validate
from .venue_repricing import KRAKEN

OUTPUT = study.OUTPUT.with_name("kraken_plus.json")
SYMBOLS = {"BTC": "XXBTZUSD", "ETH": "XETHZUSD", "SOL": "SOLUSD", "ZEC": "XZECZUSD"}
PAGES = {
    "app-fees": "https://www.kraken.com/app/fees",
    "pro-fees": "https://www.kraken.com/pro/fees",
    "kraken-plus": "https://www.kraken.com/app/kraken-plus",
    "kraken-faq-subscription-service-overview": "https://support.kraken.com/articles/kraken-faq-subscription-service-overview",
    "cross-platform-fee-tier-changes": "https://support.kraken.com/articles/cross-platform-fee-tier-changes",
}
MONTHLY = 4.99
YEARLY = 49.99
CAP = 10000
END = "2026-12-17"


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "svg"):
            self.skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "svg"):
            self.skip = False

    def handle_data(self, text):
        if not self.skip and text.strip():
            self.parts.append(" ".join(text.split()))


def verify_fees(html):
    """Read the published table and exemptions, failing on changed inputs."""
    page = Text()
    page.feed(html)
    rows = page.parts
    offset = rows.index("1", rows.index("Tier"))
    tiers = []
    for i in range(17):
        tier, floor, _, _, maker, taker, _, _ = rows[
            offset + 8 * i : offset + 8 * (i + 1)
        ]
        if int(tier) != i + 1 or (i == 0 and maker != "0.40%"):
            raise ValueError("unexpected Pro tier")
        amount = floor.strip("$+")
        mult = {"K": 1000, "M": 1000000}.get(amount[-1], 1)
        tiers.append(
            (Decimal(amount.rstrip("KM")) * mult, Decimal(taker.rstrip("%")) * 100)
        )
    if tuple(tiers) != KRAKEN:
        raise ValueError("Pro schedule changed")
    pairs, _ = json.JSONDecoder().raw_decode(html.split('"discountedPairs":', 1)[1])
    discounted = {row["pair"]["value"] for row in pairs}
    if len(pairs) != 634 or discounted & {a + "/USD" for a in (*SYMBOLS, "XBT")}:
        raise ValueError("discounted pairs changed")
    return {"verified_tiers": len(tiers), "discounted_pairs_checked": len(pairs)}


def verify_app(pages):
    checks = {
        "app-fees": (
            "1% trading fee on instant and recurring trades",
            "1.5% fee on custom orders",
            "Small instant trades carry a fee of up to $2",
            "does not include Spot, Futures, API, or OTC trades on Kraken Pro",
            "spreads and card processing fees still apply",
        ),
        "kraken-faq-subscription-service-overview": (
            f"{MONTHLY}/month or {YEARLY}/year",
            "Only annual subscriptions are available for now",
            f"over ${CAP:,}, only the portion exceeding this limit will be subject to fees",
        ),
        "cross-platform-fee-tier-changes": (
            "Purchases made outside Kraken Pro, for example with Instant Buy, are not included",
        ),
    }
    for name, phrases in checks.items():
        page = Text()
        page.feed(pages[name])
        if not all(term in " ".join(page.parts) for term in phrases):
            raise ValueError(f"changed terms on {name}")


def depth_check(archive):
    """Walk the four frozen public L2 snapshots. Never execute archive code."""
    pins = json.loads(archive.read("depth/depth_pins.json"))
    results = {}
    for a, symbol in SYMBOLS.items():
        raw = archive.read(f"depth/{a}.json")
        if hashlib.sha256(raw).hexdigest() != pins[a]["sha256"]:
            raise ValueError("depth hash mismatch")
        payload = json.loads(raw)
        if payload["error"] or set(payload["result"]) != {symbol}:
            raise ValueError("invalid depth market")
        book = payload["result"][symbol]
        bid, ask = (float(book[side][0][0]) for side in ("bids", "asks"))
        if not 0 < bid < ask:
            raise ValueError("crossed market")
        mid = (bid + ask) / 2
        sizes = {f"usd_{n}": n / mid for n in (100, 1000, 10000)}
        sizes["units_0.1"] = 0.1
        costs = {}
        for side, sign in (("asks", 1), ("bids", -1)):
            px, qty, _ = np.asarray(book[side], float).T
            if (
                not np.isfinite(px + qty).all()
                or min(px) <= 0
                or min(qty) <= 0
                or (sign * np.diff(px) <= 0).any()
            ):
                raise ValueError("invalid price ladder")
            taken = np.r_[0.0, qty.cumsum()[:-1]]
            for name, size in sizes.items():
                fills = np.clip(size - taken, 0, qty)
                if not np.isclose(fills.sum(), size, atol=1e-12, rtol=1e-10):
                    raise ValueError("insufficient published depth")
                costs[f"{name}/{side}"] = sign * 1e4 * (px @ fills / (size * mid) - 1)
        results[a] = {"receipt": pins[a], "cost_bp_from_mid": costs}
    return results


def bars(raw, asset, minutes):
    payload = json.loads(raw)
    symbol = SYMBOLS[asset]
    if payload["error"] or set(payload["result"]) != {symbol, "last"}:
        raise ValueError("wrong Kraken response")
    rows = payload["result"][symbol]
    # Frozen snapshot. Never score the last, still mutable candle.
    start = 1794963600 if minutes == 60 else 1790812800
    stop = 1797555600 if minutes == 60 else 1797552000
    if [row[0] for row in rows] != list(range(start, stop + 1, minutes * 60)):
        raise ValueError("incomplete calendar")
    frame = pd.DataFrame(
        rows[:-1],
        columns=["time", "open", "high", "low", "close", "vwap", "volume", "trades"],
    )
    frame.index = pd.to_datetime(frame.pop("time"), unit="s", utc=True)
    frame = frame.astype(float)
    validate(frame)
    if not (frame.trades > 0).all():
        raise ValueError("missing trade count")
    return frame.drop(columns=["trades", "vwap"])


def subscription(volume):
    """USD fee sensitivity. One shared allowance. Count both buy and sell legs."""
    if (
        volume.empty
        or not isinstance(volume.index, pd.DatetimeIndex)
        or not volume.index.equals(
            pd.date_range(volume.index[0], volume.index[-1], freq="D", tz="UTC")
        )
        or not np.isfinite(volume).all()
        or (volume < 0).any()
    ):
        raise ValueError("expected nonnegative daily UTC notionals")
    months = volume.resample("MS").sum()
    covered = months.clip(upper=CAP).sum()
    total = volume.sum()
    # All fills on a date use the same prior 30 complete UTC days.
    previous = volume.shift(1, fill_value=0).rolling(30, min_periods=1).sum()
    floors, fees = np.array(KRAKEN).T
    pro = (
        volume * (fees[np.searchsorted(floors, previous, side="right") - 1] + 2)
    ).sum() / 10000
    result = {
        "total_usd": total,
        "covered_usd": covered,
        "monthly_usd": months.tolist(),
        "rolling_pro_plus_2bp_usd": pro,
    }
    for label, bp in (("standard_1pct", 100), ("custom", 150)):
        cost = (total - covered) * bp / 10000
        result[label] = {
            "monthly_plan_saving_usd": covered * bp / 10000 - MONTHLY * len(months),
            "annual_plan_saving_usd": covered * bp / 10000
            - YEARLY * ((len(months) + 11) // 12),
            "months_above_monthly_cost": int(
                (months.clip(upper=CAP) * bp / 10000 > MONTHLY).sum()
            ),
            "annual_plan_max_app_bp_vs_pro": (
                pro - cost - YEARLY * ((len(months) + 11) // 12)
            )
            * 10000
            / total
            if total
            else None,
            "monthly_plan_max_extra_app_bp_vs_pro": (pro - cost - MONTHLY * len(months))
            * 10000
            / total
            if total
            else None,
        }
    return result


def account(flows, size):
    if len(flows) != len(SYMBOLS) or any(
        not s.index.equals(flows[0].index) for s in flows
    ):
        raise ValueError("incomplete portfolio")
    dollars = pd.concat(flows, axis=1) * size / len(flows)
    result = subscription(dollars.sum(axis=1, skipna=False))
    # An asset-day can include more than one terminal fill. This is a size
    # diagnostic only. Kraken does not state a $20 cutoff on the fee page.
    active = dollars.to_numpy()[dollars.to_numpy() > 1e-8]
    result["traded_asset_days"] = len(active)
    result["asset_days_below_20_usd"] = int((active < 20).sum())
    return result


def portfolios(daily, first, last):
    """Hold paper trade sizes fixed across price schedules, including final sale."""
    flows = {}
    results = {}
    for a, frame in daily.items():
        pos = study.base._daily(frame.loc[:last], daily["BTC"].close.loc[:last])
        f = frame.loc[
            pd.Timestamp(first, tz="UTC") - pd.Timedelta("1D") : pd.Timestamp(
                last, tz="UTC"
            )
        ]
        orders = pd.DataFrame(pos).loc[f.index].shift().fillna(0.0)
        orders["band"] = study.buffered(f, pos["vol_only"].loc[f.index])
        rows, _ = study.score(f, orders, a, True)
        results[a] = {k: r["net_pct"]["kraken_1"] for k, r in rows.items()}
        for name in ("vol_only", "vol_only_control", "band", "btc"):
            path = replay(f, orders[name].shift(-1), costs=Costs(80, 2))
            flows.setdefault(name, []).append(path.turnover.iloc[1:])
    # Equal initial sleeves. The monthly subscription applies to the whole account.
    return {
        "tier_one_net_pct": results,
        "same_volume": {
            k: {str(size): account(v, size) for size in (1000, 10000)}
            for k, v in flows.items()
        },
    }


def run(archive):
    sources = {}

    def read(name, url):
        raw = archive.read(name)
        sources[name] = {"url": url, "sha256": hashlib.sha256(raw).hexdigest()}
        return raw

    pages = {name: read(name, url).decode() for name, url in PAGES.items()}
    verify_app(pages)
    verified = verify_fees(pages["pro-fees"])

    def history(a, step):
        code = "XBT" if a == "BTC" else a
        name = f"{code}.json" if step == 1440 else f"{code}USD_{step}.json"
        url = f"https://api.kraken.com/0/public/OHLC?pair={code}USD&interval={step}&since=1790812800"
        return bars(read(name, url), a, step)

    daily = {}
    for asset in SYMBOLS:
        start = "2021-06-20" if asset == "SOL" else "2021"
        full = pd.concat([study.data.load(asset, 1440), history(asset, 1440)])
        daily[asset] = study.window(full, start, END)

    intraday = {}
    for step in (60, 240):
        btc, zec = (history(asset, step) for asset in ("BTC", "ZEC"))
        for coin, frame in (("BTC", btc), ("ZEC", zec)):
            # Compare only complete UTC days.
            whole = frame.loc["2026-11-19":END] if step == 60 else frame
            study.reconcile(whole, daily[coin])
        for date in ("2026-11-26", "2026-12-18"):
            sample = zec.loc[:date].assign(btc_close=btc.close)
            weights = pd.DataFrame(study.base._pilot(sample, "ZEC")).shift().fillna(0.0)
            scored, _ = study.score(sample, weights, "ZEC", True)
            intraday[f"{step}/{date}"] = {
                "bars": len(sample),
                "first": sample.index[0].isoformat(),
                "last": sample.index[-1].isoformat(),
                "paths": {
                    k: {
                        "net_pct": r["net_pct"]["kraken_1"],
                        "episodes": r["round_trips"],
                    }
                    for k, r in scored.items()
                },
            }
    return study.rounded(
        {
            "sources": sources,
            "pro": verified,
            "depth": depth_check(archive),
            "archive_manifest_sha256": hashlib.sha256(
                study.data.SOURCES.read_bytes()
            ).hexdigest(),
            "intraday": intraday,
            "terms_usd": {"monthly": MONTHLY, "annual": YEARLY, "monthly_cap": CAP},
            "scope": "Fixed 82 bp Kraken Pro paper orders. Equal starting USD across four assets. Separate same-volume app scenarios assume qualifying percentage fees, calendar-month caps, no taxes, payment charges, small-trade pricing or trial. Live account terms unknown.",
            "2022_2025": portfolios(daily, "2022-01-01", "2025-12-31"),
            "2026_through_dec17": portfolios(daily, "2026-01-01", END),
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        payload = json.dumps(run(archive), sort_keys=True, indent=2, allow_nan=False)
    if args.check:
        if json.loads(payload) != json.loads(OUTPUT.read_bytes()):
            parser.error("Kraken inputs or outputs changed")
        print("Kraken fee and history checks reproduced")
    else:
        print(payload)
