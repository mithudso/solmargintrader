"""Offline Kraken spot study. No keys, network, live orders or paper workspace."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections import Counter, deque
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import kraken_allowance, kraken_data, kraken_plus
from .venue_repricing import KRAKEN

OUTPUT = kraken_data.SOURCES.with_name("kraken_turnover.json")
ARCHIVE_SHA = "42139d5a1b9c5f435fd0d0cbd1b125cd4e8d47a7183524e88f0831c79b6da496"
COINS = ("BTC", "ETH", "SOL")
MINIMUM = (0.00006, 0.002, 0.05)
MAKER = (40, 30, 22, 20, 15, 12, 10, 8, 6, 4, 2, 0, 0, 0, 0, 0, 0)
ASSETS = (
    0,
    None,
    20000,
    50000,
    100000,
    200000,
    400000,
    600000,
    1000000,
    2500000,
    5000000,
    10000000,
    20000000,
    25000000,
    50000000,
    80000000,
    100000000,
)
START = 2500
SCALE = 10000  # USD ledger precision, independent of the quantity precision
LOTS = 100000000
CANDIDATES = (
    "chase",
    "fade",
    "recoil",
    "shelter",
    "release",
    "relay",
    "breadth",
    "band",
)
CONTROLS = ("btc", "basket", "trend")
WINDOWS = {
    "discovery": ("2022-01-01", "2025-01-01"),
    "evaluation": ("2025-01-01", "2026-12-18"),
    "2025": ("2025-01-01", "2026-01-01"),
    "2026": ("2026-01-01", "2026-12-18"),
    "continuous": ("2022-01-01", "2026-12-18"),
}


def history(
    path: Path,
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame], dict]:
    """Read only the fixed members, including the overlap and the terminal open."""
    if hashlib.sha256(path.read_bytes()).hexdigest() != ARCHIVE_SHA:
        raise ValueError("unexpected archive")
    prices, hourly, receipt = {}, {}, {}
    late = set()
    with ZipFile(path) as z:
        pages = {name: z.read(name + ".html").decode() for name in kraken_plus.PAGES}
        kraken_plus.verify_app(pages)
        kraken_plus.verify_fees(pages["pro-fees"])
        parsed = kraken_plus.Text()
        parsed.feed(pages["pro-fees"])
        start = parsed.parts.index("1", parsed.parts.index("Tier"))
        for n, (fee, assets) in enumerate(zip(MAKER, ASSETS, strict=True)):
            row = parsed.parts[start + 8 * n : start + 8 * (n + 1)]
            label = row[3].strip("$+")
            floor = (
                None
                if label == "—"
                else float(label.rstrip("KM")) * {"K": 1000, "M": 1000000}[label[-1]]
            )
            if floor != (assets or None) or row[4] != f"{fee / 100:.2f}%":
                raise ValueError("changed asset or maker threshold")
        terms = json.loads(z.read("terms.json"))
        if terms["error"]:
            raise ValueError("pair metadata unavailable")
        for j, coin in enumerate(COINS):
            symbol = kraken_plus.SYMBOLS[coin]
            pair = terms["result"][symbol]
            if (
                float(pair["ordermin"]),
                float(pair["costmin"]),
                pair["lot_decimals"],
                pair["cost_decimals"],
            ) != (MINIMUM[j], 0.5, 8, 5):
                raise ValueError("changed pair constraints")
            member = pair["altname"] + "_60.csv"
            manifest = (
                kraken_data.SOURCES
                if j == 0
                else kraken_data.SOURCES.with_name("btc_filter_sources.json")
            )
            pin = json.loads(manifest.read_bytes())[member]
            raw = kraken_data.checked(z.read(member), pin)
            old = pd.read_csv(
                io.BytesIO(raw),
                header=None,
                names=["time", "open", "high", "low", "close", "volume", "trades"],
            )
            old.index = pd.to_datetime(old.pop("time"), unit="s", utc=True)
            old = old.loc["2021-10-01":"2026-09-30"]
            reply = json.loads(z.read(coin + ".json"))
            if reply["error"]:
                raise ValueError("market data unavailable")
            new = pd.DataFrame(
                reply["result"][symbol][:-1],
                columns=[
                    "time",
                    "open",
                    "high",
                    "low",
                    "close",
                    "vwap",
                    "volume",
                    "trades",
                ],
            )
            new.index = pd.to_datetime(new.pop("time"), unit="s", utc=True)
            new = new.astype(float)
            for frame, seconds in [(old, 3600), (new, 14400)]:
                if (
                    not frame.index.is_monotonic_increasing
                    or not frame.index.is_unique
                    or not frame.index.equals(frame.index.floor(f"{seconds}s"))
                    or not np.isfinite(frame.to_numpy()).all()
                    or (frame <= 0).any().any()
                    or (frame.high < frame[["open", "close"]].max(axis=1)).any()
                    or (frame.low > frame[["open", "close"]].min(axis=1)).any()
                ):
                    raise ValueError("bad candles")
            bars = old.resample("4h").agg(
                {"open": "first", "high": "max", "low": "min", "close": "last"}
            )
            overlap = bars.index.intersection(new.index)
            if len(overlap) != 249 or not np.array_equal(
                bars.loc[overlap].values, new.loc[overlap, bars.columns].values
            ):
                raise ValueError("price overlap changed")
            cut = pd.Timestamp("2026-10-01", tz="UTC")
            end = pd.Timestamp("2026-12-18", tz="UTC")
            tape = pd.concat([bars, new.loc[cut:end, bars.columns]])
            if not tape.index.equals(
                pd.date_range("2021-10-01", "2026-12-18", freq="4h", tz="UTC")
            ):
                raise ValueError("missing calendar")
            missing = bars.index[~bars.index.isin(old.index) & bars.open.notna()]
            late.update(stamp.isoformat() for stamp in missing)
            prices[coin] = tape
            hourly[coin] = old
            receipt[coin] = {
                "matched": len(overlap),
                "no_print": int(tape.open.isna().sum()),
                "url": f"https://api.kraken.com/0/public/OHLC?pair={pair['altname']}&interval=240",
                "hourly": pin["sha256"],
            }
        receipt["late_hours"] = sorted(late)
        receipt["files"] = {
            name: hashlib.sha256(z.read(name)).hexdigest() for name in z.namelist()
        }
    return prices, hourly, receipt


def inputs(path: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    prices, _, receipt = history(path)
    return tuple(
        pd.DataFrame({k: v[col] for k, v in prices.items()})
        for col in ("open", "close")
    ) + (receipt,)


def level(volume: float, assets: float) -> int:
    """One-based public tier. The second tier has no assets-only route."""
    if not np.isfinite(volume) or not np.isfinite(assets) or min(volume, assets) < 0:
        raise ValueError("invalid tier inputs")
    return max(
        i + 1
        for i, ((floor, _), held) in enumerate(zip(KRAKEN, ASSETS, strict=True))
        if volume >= floor or (held is not None and assets >= held)
    )


@dataclass
class Volume:
    fills: deque = field(default_factory=deque)
    units: int = 0

    def prior(self, hour: int) -> float:
        while self.fills and self.fills[0][0] <= hour - 720:
            self.units -= self.fills.popleft()[1]
        return self.units / SCALE

    def record(self, hour: int, booked: int) -> None:
        if booked <= 0 or (self.fills and self.fills[-1][0] > hour):
            raise ValueError("invalid fill")
        self.fills.append((hour, booked))
        self.units += booked


def book(lots: int, price: float, bp: int) -> tuple[int, int]:
    """Kraken CLI cost.rs rounds cost independently and USD fees twice."""
    cost = Decimal(int(lots)) * Decimal(str(price)) / LOTS
    fee = (cost * bp / SCALE).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
    return tuple(
        int((v * SCALE).to_integral_value(rounding=ROUND_HALF_UP)) for v in (cost, fee)
    )


def plan(close: pd.DataFrame, name: str) -> np.ndarray:
    """At open i we know the signal at close i-2. Hold sizes until a transition."""
    p = close.ffill().shift(2)
    day, month = p.pct_change(6, fill_method=None), p.pct_change(180, fill_method=None)
    avg = p.rolling(360).mean()
    target = np.full(p.shape, np.nan)
    if name in ("btc", "basket"):
        target[:] = [0.98, 0, 0] if name == "btc" else [0.98 / 3] * 3
    elif name == "trend":
        target[:] = 0
        target[:, 0] = 0.95 * (p.BTC > avg.BTC)
    elif name in ("chase", "fade"):
        target[:] = 0
        ix = np.flatnonzero((p.index.hour % 8 == 0) & day.notna().all(axis=1))
        order = day.iloc[ix].values
        target[ix, (order if name == "chase" else -order).argmax(axis=1)] = 0.10
    elif name in ("recoil", "shelter"):
        move = p.pct_change(fill_method=None) if name == "recoil" else day
        if name == "recoil":
            fire = (move.min(axis=1) <= -0.02) & (p.BTC > p.BTC.shift(120))
            choice, size, hold = (-move.values).argmax(axis=1), 0.5, 2
        else:
            fire = (day.BTC <= -0.03) & (day.max(axis=1) > 0)
            choice, size, hold = move.values.argmax(axis=1), 0.6, 18
        target[:] = 0
        free = 0
        for i in np.flatnonzero(fire):
            if i >= free:
                target[i : i + hold, choice[i]] = size
                free = i + hold + 1
    elif name == "release":
        ret = p.pct_change(fill_method=None)
        high = p.shift(1).rolling(120).max()
        breaks = (
            (ret.shift(1).rolling(42).std() < ret.shift(1).rolling(180).std())
            & (p > high)
        ).mul((p > p.rolling(180).mean()).sum(axis=1) >= 2, axis=0)
        scores = (p / high).where(breaks, 0).values
        leave = (p < p.shift(1).rolling(60).min()).values
        target[:] = 0
        held = None
        for i, row in enumerate(scores):
            if held is not None and leave[i, held]:
                held = None
            elif held is None and row.max() > 0:
                held = int(row.argmax())
            if held is not None:
                target[i, held] = 0.95
    elif name == "relay":
        eligible = (p > avg).values
        scores = month.where(p > avg, -np.inf).values
        target[:] = 0
        held = None
        for i, row in enumerate(scores):
            if p.index[i].weekday() == 0 and p.index[i].hour == 0:
                best = int(row.argmax())
                if not eligible[i, 0]:
                    held = None
                elif held is None or row[best] > row[held] + 0.08:
                    held = best
            if held is not None:
                target[i, held] = 0.95
    elif name in ("breadth", "band"):
        budget = ((p.BTC / avg.BTC - 0.95) / 0.10).clip(0, 1).fillna(0) * 0.95
        target = (p > p.rolling(120).mean()).mul(budget / 3, axis=0).to_numpy()
    else:
        raise ValueError(name)
    return target


@dataclass
class Account:
    role: str = "taker"
    slip: int = 5
    cash: int = START * SCALE
    volume: Volume = field(default_factory=Volume)
    lots: list[int] = field(default_factory=lambda: [0, 0, 0])
    trades: list[dict] = field(default_factory=list)
    skips: int = 0
    months: np.ndarray | None = None
    billed: Counter = field(default_factory=Counter)
    excess: int = 0

    def fill(
        self,
        hour: int,
        coin: int,
        ref: float,
        delta: float,
        assets: float,
        close: bool = False,
    ) -> None:
        """Sell before buying. No synthetic volume, borrowing or partial dust exits."""
        prior = self.volume.prior(hour)
        tier = 0 if self.role == "app" else level(prior, assets)
        rate = {
            "maker": MAKER[tier - 1],
            "taker": KRAKEN[tier - 1][1],
            "fixed": KRAKEN[0][1],
            "app": 0,
        }[self.role]
        buy = delta > 0
        price = ref * (1 + (1 if buy else -1) * self.slip / SCALE)
        minimum = round(MINIMUM[coin] * LOTS)
        if buy:
            # Reserve one ledger tick for independent cost and fee rounding.
            budget = min(delta, max(0, self.cash - 2) / (SCALE + rate))
            units = int(budget * LOTS / price)
        else:
            units = min(self.lots[coin], int(-delta * LOTS / ref))
            if close or self.lots[coin] - units < minimum:
                units = self.lots[coin]
        if units < minimum or units * price / LOTS < 0.50:
            self.skips += 1
            return
        cost, fee = book(units, price, rate)
        if self.role == "app":
            if self.months is None:
                raise ValueError("missing subscription calendar")
            billing = self.months[hour // 4]
            prior = self.billed[billing] / SCALE
            excess = max(
                0, cost - max(0, kraken_plus.CAP * SCALE - self.billed[billing])
            )
            self.billed[billing] += cost
            self.excess += excess
            # Bound the unknown small-instant charge on a wholly uncovered small order.
            fee = (excess + 50) // 100
            if excess and cost < 200 * SCALE:
                fee = round(2 * SCALE * excess / cost)
        else:
            self.volume.record(hour, cost)
        self.cash += (-cost if buy else cost) - fee
        self.lots[coin] += units if buy else -units
        if self.cash < 0 or self.lots[coin] < 0:
            raise ValueError("unfunded")
        self.trades.append(
            {
                "hour": hour,
                "asset": COINS[coin],
                "side": "buy" if buy else "sell",
                "ref": ref,
                "price": price,
                "lots": units,
                "usd": cost / SCALE,
                "fee": fee / SCALE,
                "execution": abs(price - ref) * units / LOTS,
                "prior": prior,
                "tier": tier,
                "bp": rate,
                "cash": self.cash / SCALE,
                "assets": assets,
            }
        )


def replay(
    prices: np.ndarray,
    weights: np.ndarray,
    name: str,
    role: str = "taker",
    slip: int = 5,
    months: np.ndarray | None = None,
) -> tuple[dict, np.ndarray, list[dict]]:
    """Last row is the pre-scheduled liquidation open. Each row is four hours."""
    if (
        len(prices) != len(weights)
        or len(prices) % 6 != 1
        or len(prices) < 7
        or not np.isfinite(weights).all()
        or (weights < 0).any()
        or (weights.sum(axis=1) > 1).any()
        or not np.isfinite(prices[[0, -1]]).all()
        or (prices <= 0).any()
        or np.isinf(prices).any()
    ):
        raise ValueError("invalid replay")
    a = Account(role, slip, months=months)
    last = None
    mark = prices[0]
    equity = []
    exposure = []
    for i, row in enumerate(prices):
        hour = i * 4
        mark = np.where(np.isnan(row), mark, row)
        values = np.array(a.lots) * mark / LOTS
        nav = a.cash / SCALE + values.sum()
        target = weights[i] if i < len(prices) - 1 else np.zeros(3)
        # Hold unchanged directional positions. Only the two allocation rules rebalance.
        if not np.isnan(row).any() and (
            name in ("breadth", "band")
            or last is None
            or not np.array_equal(last, target)
            or i == len(prices) - 1
        ):
            delta = target * nav - values
            for j in np.argsort(delta, kind="stable"):
                exit_all = target[j] == 0 and a.lots[j] > 0
                band = (
                    10 if name == "breadth" else (nav * 0.06 if name == "band" else 0)
                )
                if not exit_all and (abs(delta[j]) < band or abs(delta[j]) < 0.0001):
                    continue
                current = a.cash / SCALE + np.dot(a.lots, mark) / LOTS
                a.fill(
                    hour,
                    int(j),
                    float(row[j]),
                    float(delta[j]),
                    float(current),
                    exit_all,
                )
            last = target
        held = np.dot(a.lots, mark) / LOTS
        equity.append(a.cash / SCALE + held)
        exposure.append(held / equity[-1])
    if any(a.lots):
        raise ValueError("unliquidated position")
    days = (len(prices) - 1) // 6
    daily = np.r_[START, np.array(equity)[6::6]]
    curve = np.r_[START, equity]
    traded = Counter(min(t["hour"] // 24, days - 1) for t in a.trades)
    tiers = Counter(t["tier"] for t in a.trades)
    total = sum(t["usd"] for t in a.trades)
    fees = sum(t["fee"] for t in a.trades)
    execution = sum(t["execution"] for t in a.trades)
    tail = a.volume.prior(days * 24)
    gross = sum(
        (1 if t["side"] == "sell" else -1) * t["lots"] / LOTS * t["ref"]
        for t in a.trades
    )
    if (
        abs((daily[-1] - START) - (gross - fees - execution))
        > 0.000051 * len(a.trades) + 1e-7
    ):
        raise ValueError("ledger reconciliation")
    stats = {
        "end": daily[-1],
        "return_pct": (daily[-1] / START - 1) * 100,
        "drawdown_pct": 100 * (1 - np.min(curve / np.maximum.accumulate(curve))),
        "gross": gross,
        "fees": fees,
        "execution": execution,
        "turnover": total,
        "fee_bp": fees * SCALE / total if total else 0,
        "days": days,
        "fills": len(a.trades),
        "fills_day": len(a.trades) / days,
        "active_days": len(traded),
        "multi_days": sum(n >= 2 for n in traded.values()),
        "skipped": a.skips,
        "invested_pct": 100 * np.mean(exposure[:-1]),
        "tiers": {str(k): v for k, v in sorted(tiers.items())},
        "end_30d": tail,
        "next_tier": level(tail, daily[-1]),
        "peak_30d": max((t["prior"] + t["usd"] for t in a.trades), default=0),
        "best_day_pct": 100 * np.max(np.diff(daily) / daily[:-1]),
    }
    if role == "app":
        for key in ("tiers", "next_tier", "peak_30d", "end_30d"):
            del stats[key]
        stats.update(
            peak_month=max(a.billed.values(), default=0) / SCALE,
            uncovered=a.excess / SCALE,
        )
    return stats, np.diff(np.log(daily)), a.trades


def cadence(rounds: int, fraction: float, role: str, days: int = 30) -> dict:
    """Flat $100 SOL illustration, no execution penalty. App starts on renewal day."""
    if not 0 < fraction <= 1 or rounds not in (1, 2, 3, 4, 5, 6) or days < 1:
        raise ValueError("invalid cadence")
    if role == "app":
        if days != 30:
            raise ValueError("single renewal period only")
        cash, volume, fees = START, 0, 0
        for _ in range(days * rounds):
            free = max(0, 10000 - volume)
            # Budget contains any fee on the excess. Illustrative 1% instant orders.
            size = min(cash * fraction, (cash + free * 0.01) / 1.01)
            fee = max(0, 2 * size - free) * 0.01
            cash -= fee
            fees += fee
            volume += 2 * size
        return {"volume": volume, "fees": fees, "end": cash}
    a = Account(role, 0)
    for i in range(rounds * days):
        hour = i * 24 // rounds
        nav = a.cash / SCALE
        a.fill(hour, 2, 100.0, nav * fraction, nav)
        if a.lots[2]:
            a.fill(
                hour + 1, 2, 100.0, -nav, a.cash / SCALE + a.lots[2] * 100 / LOTS, True
            )
    volume = a.volume.prior(24 * days - 1)
    next_tier = level(volume, a.cash / SCALE)
    first = {}
    for t in a.trades:
        first.setdefault(str(t["tier"]), t["hour"] // 24 + 1)
    return {
        "volume": volume,
        "fees": START - a.cash / SCALE,
        "end": a.cash / SCALE,
        "fills": len(a.trades),
        "tier": next_tier,
        "first_day": first,
        "maker_bp": MAKER[next_tier - 1],
        "taker_bp": KRAKEN[next_tier - 1][1],
    }


def run_window(
    opens: pd.DataFrame, plans: dict, window: str, delay: int = 0, **kw
) -> dict:
    start, end = WINDOWS[window]
    i, j = [opens.index.get_loc(pd.Timestamp(s, tz="UTC")) for s in (start, end)]
    rows = opens.iloc[i : j + 1].to_numpy()
    if kw.get("role") == "app":
        dates = opens.index[i : j + 1]
        kw["months"] = (dates.year * 100 + dates.month).to_numpy()
    return {
        k: replay(rows, v[i - delay : j + 1 - delay], k, **kw) for k, v in plans.items()
    }


def score(results: dict) -> str:
    return max(
        CANDIDATES,
        key=lambda k: results[k][0]["return_pct"] - results[k][0]["drawdown_pct"],
    )


def digest(results: dict) -> dict:
    return {k: row[0] for k, row in results.items()}


def uncertainty(results: dict) -> dict:
    """Paired 14-day circular blocks. Adjust both comparisons across eight trials."""
    daily = np.column_stack([results[k][1] for k in (*CANDIDATES, "basket")])
    days = len(daily)
    rng = np.random.default_rng(18122026)
    width = 14
    block_totals = np.array([np.roll(daily, -j, axis=0) for j in range(width)]).cumsum(
        axis=0
    )
    count, tail = divmod(days, width)
    draws = rng.integers(0, days, (9999, count + 1))
    sums = block_totals[-1][draws[:, :count]].sum(axis=1)
    if tail:
        sums += block_totals[tail - 1][draws[:, -1]]
    alpha = 0.05 / (2 * 2 * len(CANDIDATES))

    def bounds(x: np.ndarray) -> list:
        return (np.quantile(x, [alpha, 1 - alpha]) * 10000 / days).tolist()

    return {
        k: {
            "vs_cash_bp_day": bounds(sums[:, j]),
            "vs_basket_bp_day": bounds(sums[:, j] - sums[:, -1]),
        }
        for j, k in enumerate(CANDIDATES)
    }


def follow_up(opens: pd.DataFrame, closes: pd.DataFrame, plans: dict) -> dict:
    """Report every variant, including sensitivity to the quote and the best episode."""
    output = {}
    for window in ("discovery", "evaluation", "2025", "2026", "continuous"):
        rules = kraken_allowance.targets(closes, *WINDOWS[window])
        rules.update({"small_" + n: plans[n] * 0.2 for n in ("chase", "fade")})
        cases = {"pro": {}, "app50": {"role": "app", "slip": 50}}
        if window == "evaluation":
            for slip in (10, 25, 100):
                cases[f"app{slip}"] = {"role": "app", "slip": slip}
            cases["late"] = {"role": "app", "slip": 50, "delay": 1}
        output[window] = {}
        for label, params in cases.items():
            results = run_window(opens, rules, window, **params)
            for name, (stats, _, fills) in results.items():
                held = 0
                start = START
                trips = []
                for t in fills:
                    held += t["lots"] * (1 if t["side"] == "buy" else -1)
                    if not held:
                        trips.append(t["cash"] / start)
                        start = t["cash"]
                stats.update(
                    trips=len(trips),
                    winning=sum(r > 1 for r in trips),
                    omit_best_pct=(stats["end"] / START / max(trips, default=1) - 1)
                    * 100,
                )
                if window != "evaluation" or label not in ("pro", "app50"):
                    results[name] = (
                        {k: stats[k] for k in ("return_pct", "trips", "drawdown_pct")},
                        None,
                        None,
                    )
            output[window][label] = digest(results)
    return output


def experiment(path: Path, ledger: Path | None = None) -> dict:
    opens, closes, receipt = inputs(path)
    plans = {n: plan(closes, n) for n in CANDIDATES + CONTROLS}
    first = run_window(opens, plans, "discovery")
    pick = score(first)
    main = run_window(opens, plans, "evaluation")
    if ledger:
        with ledger.open("x", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["strategy", "utc", *main["chase"][2][0]])
            for rule, (_, _, fills) in main.items():
                for fill in fills:
                    stamp = pd.Timestamp(
                        WINDOWS["evaluation"][0], tz="UTC"
                    ) + pd.Timedelta(hours=fill["hour"])
                    writer.writerow([rule, stamp.isoformat(), *fill.values()])
    scenarios = {"discovery": digest(first), "evaluation": digest(main)}
    for window in ("2025", "2026", "continuous"):
        scenarios[window] = digest(run_window(opens, plans, window))
    strict = opens.copy()
    if receipt["late_hours"]:
        strict.loc[pd.to_datetime(receipt["late_hours"]), :] = np.nan
    scenarios["opening_hour_only"] = digest(run_window(strict, plans, "evaluation"))
    for name, params in (
        ("stress", {"slip": 20}),
        ("delayed", {"delay": 1}),
        ("maker_rates_only", {"role": "maker"}),
        ("fixed_tier_1", {"role": "fixed"}),
    ):
        run = run_window(opens, plans, "evaluation", **params)
        scenarios[name] = {
            key: {k: stats[k] for k in ("end", "fees", "return_pct", "drawdown_pct")}
            for key, stats in digest(run).items()
        }
    table = {}
    for rounds in (1, 2, 3, 5):
        for pct in (10, 25, 50, 100):
            table[f"{rounds}x{pct}pct"] = {
                role: cadence(rounds, pct / 100, role)
                for role in ("taker", "maker", "app")
            }
    checkpoints = {
        str(day): cadence(3, 0.25, "taker", day)
        for day in (1, 3, 7, 15, 30, 31, 45, 60, 90)
    }
    return {
        "study_version": 3,
        "archive_sha256": ARCHIVE_SHA,
        "sources": receipt,
        "three_round_trips_25pct": checkpoints,
        "exploratory": follow_up(opens, closes, plans),
        "terms": kraken_plus.PAGES,
        "terms_url": "https://api.kraken.com/0/public/AssetPairs?pair=XBTUSD,ETHUSD,SOLUSD",
        "schedule": [
            {
                "tier": i + 1,
                "spot_usd": x,
                "assets_usd": ASSETS[i],
                "maker_bp": MAKER[i],
                "taker_bp": y,
            }
            for i, (x, y) in enumerate(KRAKEN)
        ],
        "windows": WINDOWS,
        "selection": pick,
        "scenarios": scenarios,
        "flat_30_days": table,
        "simultaneous_intervals": uncertainty(main),
    }


def tidy(value):
    if isinstance(value, dict):
        return {k: tidy(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [tidy(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return round(float(value), 6)
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--ledger", type=Path, help="New evaluation fills CSV")
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--report", type=Path, help="Write a new offline calculator and study summary"
    )
    args = parser.parse_args()
    result = tidy(experiment(args.archive, args.ledger))
    text = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.check:
        if OUTPUT.read_text() != text:
            raise SystemExit("saved results differ")
        print("Reproduced the saved Kraken study.")
    else:
        print(text, end="")
    if args.report:
        from .kraken_report import write_report

        write_report(result, cadence, args.report)


if __name__ == "__main__":
    main()
