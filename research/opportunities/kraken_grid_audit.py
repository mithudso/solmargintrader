"""Independent fill-ledger and hourly valuation checks for the Kraken grid replay."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from itertools import groupby
from operator import itemgetter
from pathlib import Path

import numpy as np

from . import kraken_grid_plan as plan
from . import kraken_turnover as fees

USD = 10_000
SCALE = {c: int(1 / Decimal(v.tick_usd)) for c, v in plan.TERMS.items()}
MINIMUM = {c: int(Decimal(v.min_base) * 10**8) for c, v in plan.TERMS.items()}
ROUNDING = {c: 10 ** (v.cost_decimals - 4) for c, v in plan.TERMS.items()}
VOLUME = np.array([v * USD for v, _ in fees.KRAKEN])
ASSETS = np.array([v * USD for v in fees.ASSETS[2:]])


def _half_up(value: int, scale: int) -> int:
    q, r = divmod(value, scale)
    return q + (2 * r >= scale)


def _reconcile(
    row: dict,
    marks: dict,
    size: dict,
    cost: np.ndarray,
    cash: np.ndarray,
    fills: list[tuple[int, int]],
    basis: int,
    realized: int,
    fees_paid: int,
) -> None:
    """Rebuild marked balances and trailing eligibility on the full clock, including gaps."""
    np.cumsum(cash, out=cash)
    if np.any(cash < row["reserve_usd"] * USD):
        raise ValueError("cash reserve breached")
    equity = cash.astype(float)
    for coin, position in size.items():
        equity += np.cumsum(position) * marks[coin]

    # P[h] is gross turnover strictly before hour h. Drop fills exactly 720h old.
    p = np.empty(len(cost) + 1, dtype=np.int64)
    p[0] = 0
    np.cumsum(cost, out=p[1:])
    prior = p[:-1].copy()
    prior[720:] -= p[1:-720]
    vol = np.searchsorted(VOLUME, prior, side="right")
    held = np.searchsorted(ASSETS, equity[:-1], side="right")
    vol[1:] = np.maximum(vol[1:], np.where(held, held + 2, 1))
    if any(vol[h] != tier for h, tier in fills):
        raise ValueError("incorrect pre-fill tier")
    histogram = np.bincount(vol, minlength=len(VOLUME) + 1)[1:]
    if not np.array_equal(histogram, row["tier_hours"]):
        raise ValueError("hourly tier durations differ")
    peak = np.maximum.accumulate(equity)
    # A prefunded grid can buy and lose money during trading hour zero.
    np.maximum(peak, plan.INITIAL_USD * USD, out=peak)
    dd = float(np.max(1 - equity / peak)) * 100
    if abs(dd - row["max_drawdown_pct"]) > 1e-7:
        raise ValueError("drawdown drift")
    if "daily" in row:
        # Raw kernel output records the current partial day as its final sample.
        day_ends = np.arange(23, len(equity) + 23, 24).clip(max=len(equity) - 1)
        if len(row["daily"]) != len(day_ends) or not np.allclose(
            np.asarray(row["daily"]), equity[day_ends] / USD, rtol=0, atol=1e-6
        ):
            raise ValueError("daily equity differs")
        if "equity_usd" not in row:
            row = {**row, "equity_usd": row["daily"][-1]}
    expected = {
        "cash_usd": cash[-1],
        "open_cost_usd": basis,
        "inventory_usd": equity[-1] - cash[-1],
        "equity_usd": equity[-1],
        "fees_usd": fees_paid,
        "turnover_usd": p[-1],
        "end_volume_usd": p[-1] - p[max(0, len(cost) - 720)],
        "realized_usd": realized,
    }
    for field, value in expected.items():
        if not abs(row[field] - value / USD) < 1e-6:
            raise ValueError(f"{field} failed reconciliation")


def _signals(close: np.ndarray, variants: set[str]) -> dict[str, np.ndarray]:
    """Align rolling indicators with the first hour permitted to use them."""
    result = {}
    n = len(close)
    if variants & {"trend", "combined"}:
        trend = result["trend"] = np.zeros(n, dtype=bool)
        if n > 168:
            past = np.lib.stride_tricks.sliding_window_view(close[:-1], 168)
            trend[168:] = (past.min(axis=1) > 0) & (
                past[:, -1] * 168 > past.sum(axis=1)
            )
    if "volatility" in variants:
        vol = result["volatility"] = np.full(n, -1, dtype=np.int64)
        if n > 25:
            past = np.lib.stride_tricks.sliding_window_view(close[:-1], 25)
            valid = past.min(axis=1) > 0
            history = past[valid]
            returns = np.diff(history, axis=1) / history[:, :-1]
            vol[25:][valid] = np.ceil(15_000 * returns.std(axis=1)).astype(np.int64)
    return result


@dataclass(slots=True)
class _Lot:
    since: int
    tier: int
    entry: int
    quantity: int
    basis: int
    original: int


class _Book:
    """Per-symbol reservations and open lots reconstructed solely from historical fills."""

    def __init__(
        self,
        row: dict,
        coin: str,
        cap: int,
        close: np.ndarray,
        signals: dict[str, np.ndarray],
        warmup: int,
    ):
        self.variant = row.get("variant", "reference")
        self.slots = row["slots_per_pair"]
        self.floor = 50_000_000 * SCALE[coin]
        self.scale = SCALE[coin]
        self.minimum = MINIMUM[coin]
        self.target = row["target_bp"]
        self.base_gap = row["spacing_bp"]
        self.cap = cap
        self.funds = [cap] * self.slots
        self.close = close
        self.signal = signals.get(
            "trend" if self.variant == "combined" else self.variant
        )
        self.active: dict[int, _Lot] = {}
        self.pool: dict[tuple[int, int], _Lot] = {}
        self.tied = [0] * self.slots
        self.realized = self.pooled_sales = self.hold_original = self.transfers = 0
        self.held = 0
        self.pool_sales = 0
        self.already_sold: set[int] = set()
        self.anchor = self.occupied = 0
        self.warmup = warmup
        self.last = max(0, warmup - 1)

    def _ask(self, lot: _Lot, previous: int) -> int:
        return (max(lot.entry * (USD + self.target), previous * 10015) + USD - 1) // USD

    def _small(self, lot: _Lot, previous: int) -> bool:
        return (
            lot.quantity < self.minimum
            or lot.quantity * self._ask(lot, previous) < self.floor
        )

    def _move_residuals(self, h: int) -> None:
        # No-fill hours still transfer residuals. The minimum valid previous close
        # suffices because the dollar-value eligibility test is monotone in the ask.
        for index, lot in list(self.active.items()):
            if not self._small(lot, 0):
                continue
            if lot.quantity >= self.minimum or not (
                self.close[h - 1] and self.close[h]
            ):
                prices = self.close[self.last : h]
                usable = (prices > 0) & (self.close[self.last + 1 : h + 1] > 0)
                if not usable.any() or not self._small(lot, int(prices[usable].min())):
                    continue
            self.pool[lot.since, index] = self.active.pop(index)
            self.tied[index] += lot.basis
            self.transfers += 1

    def prepare(self, h: int) -> None:
        if self.last == h:
            return
        self.already_sold.clear()
        if self.variant == "pool":
            self._move_residuals(h)
        self.occupied = len(self.active)
        if self.variant == "volatility" and self.slots == 3 and not self.occupied:
            # During flat intervals the anchor may reset even when no bid fills.
            for hour in range(self.last + 1, h + 1):
                raw = int(self.signal[hour])
                if raw < 0 or not self.close[hour]:
                    continue
                step = USD + min(3 * self.base_gap, max(self.base_gap, raw))
                previous = int(self.close[hour - 1])
                if (
                    previous * USD**3 > self.anchor * step**3
                    or previous * step**3 < self.anchor * USD**3
                ):
                    self.anchor = previous
        self.last = h

    def buy(
        self, slot: int, price: int, offered: int, original: int, lot: _Lot
    ) -> None:
        h = lot.since
        budget = min(self.cap - self.tied[slot], self.funds[slot])
        if self.slots == 1:
            if not self.hold_original:
                self.hold_original = original
            if (
                price != int(self.close[h - 1]) * 9985 // USD
                or self.hold_original != original
            ):
                raise ValueError("hold benchmark mismatch")
            self.held += lot.basis
        else:
            if slot in self.active or offered != original:
                raise ValueError("duplicate purchase or grid size mismatch")
            if self.variant in ("inventory", "combined"):
                budget = budget * (3 - self.occupied) // 3
            if self.variant in ("trend", "combined") and not self.signal[h]:
                raise ValueError("unconfirmed trend")
            if self.variant == "volatility":
                raw = int(self.signal[h])
                gap = min(3 * self.base_gap, max(self.base_gap, raw))
                if raw < 0 or price != self.anchor * USD ** (slot + 1) // (
                    USD + gap
                ) ** (slot + 1):
                    raise ValueError("volatility warmup or spacing differs")
            self.active[slot] = lot
        if offered != (budget - 1) * self.scale * 10**8 // (price * 10040):
            raise ValueError("incorrect reserved bid quantity")
        self.funds[slot] -= lot.basis
        if self.funds[slot] < 0:
            raise ValueError("unfunded purchase")

    def sale(
        self,
        slot: int,
        price: int,
        offered: int,
        original: int,
        quantity: int,
        proceeds: int,
        parts: list[str],
        tier: int,
        margins: dict,
    ) -> int:
        previous = int(self.close[self.last - 1])
        if slot == 3:
            order = [
                (index, self.pool[since, index]) for since, index in sorted(self.pool)
            ]
            self.pooled_sales += proceeds
            self.pool_sales += 1
        elif self._small(self.active[slot], previous):
            # The unchanged grid also offers dust jointly, without releasing slots.
            order = [
                (i, x)
                for i, x in self.active.items()
                if x.since < self.last
                and i not in self.already_sold
                and self._small(x, previous)
            ]
            if self.variant == "pool" or min(i for i, _ in order) != slot:
                raise ValueError("unexpected residual sale")
            order.sort(key=lambda pair: (pair[1].since, pair[0]))
        else:
            order = [(slot, self.active[slot])]
        if (
            not order
            or sum(item.quantity for _, item in order) != offered
            or sum(item.original for _, item in order) != original
            or price != max(self._ask(item, previous) for _, item in order)
        ):
            raise ValueError("sale size or target differs")
        closed = 0
        for j, part in enumerate(parts):
            index, lot = order[j]
            amount = min(quantity, lot.quantity)
            if not amount or lot.since >= self.last:
                raise ValueError("invalid or same-hour sale")
            net = _half_up(proceeds * amount, quantity)
            released = _half_up(lot.basis * amount, lot.quantity)
            expected = [index, amount, lot.tier, lot.entry, released, net]
            if self.variant == "pool":
                expected.append(lot.since - self.warmup)
            if list(map(int, part.split(":"))) != expected:
                raise ValueError("sale identity, FIFO or cost mismatch")
            self.funds[index] += net
            if slot == 3:
                self.tied[index] -= released
            else:
                self.already_sold.add(index)
            lot.quantity -= amount
            lot.basis -= released
            if not lot.quantity:
                closed += 1
                if slot == 3:
                    del self.pool[lot.since, index]
                else:
                    del self.active[index]
            quantity -= amount
            proceeds -= net
            group = margins[lot.tier, tier]
            group[0] += 1
            group[1] += released
            group[2] += net - released
            group[3] += (price / lot.entry - 1) * USD
            self.realized += net - released
        if quantity or proceeds:
            raise ValueError("incomplete matched sale")
        return closed


def _account(
    row: dict,
    bars: dict,
    marks: dict,
    indicators: dict,
    lines: Iterable[list[str]],
    report: Counter,
    margins: dict,
    warmup: int,
) -> None:
    n = len(next(iter(bars.values()))) - warmup
    assets = row["assets"].split("+") if row["assets"] else []
    slots = row["slots_per_pair"]
    reserve = row["reserve_usd"]
    if row["initial_usd"] != plan.INITIAL_USD or not (
        0 <= reserve <= plan.INITIAL_USD and int(reserve) == reserve
    ):
        raise ValueError("invalid initial funding")
    cap = (plan.INITIAL_USD - int(reserve)) * USD // max(1, len(assets) * slots)
    books = {
        c: _Book(row, c, cap, bars[c][:, 3], indicators[c], warmup) for c in assets
    }
    size = {c: np.zeros(n, dtype=np.int64) for c in assets}
    cash = np.zeros(n, dtype=np.int64)
    cash[0] = plan.INITIAL_USD * USD
    cost = np.zeros(n, dtype=np.int64)
    fills = []
    paid = buys = closed = partials = 0
    last_hour = -1
    through = row["strict_through_bp"]
    for fields in lines:
        h, coin, side = int(fields[1]), fields[2], fields[3]
        # Keep all funding and eligibility checks on the trading clock while
        # looking up the bar, prior close and signals on the full market clock.
        hour = h + warmup
        k, price, q, gross, fee, tier, offered, original, split = map(int, fields[4:13])
        key = coin, k
        if not (
            last_hour <= h < n
            and h >= 0
            and hour > 0
            and coin in books
            and (
                0 <= k < slots
                or (k == 3 and side == "S" and row.get("variant") == "pool")
            )
            and side in ("B", "S")
            and 0 < q <= offered
            and 1 <= tier <= len(fees.MAKER)
            and split in (0, 1)
        ):
            raise ValueError("invalid fill")
        if h != last_hour:
            consumed = {}
            seen = set()
            last_hour = h
        if key in seen:
            raise ValueError("slot reused in same hour")
        seen.add(key)
        opening, high, low, close, volume = map(int, bars[coin][hour])
        previous = int(bars[coin][hour - 1, 3])
        scale = SCALE[coin]
        if not (
            previous
            and close
            and offered >= MINIMUM[coin]
            and price * offered >= 50_000_000 * scale
        ):
            raise ValueError("stale prices or subminimum order")
        if side == "B":
            if not (
                0 < price < min(opening, previous)
                and low * USD < price * (USD - through)
            ):
                raise ValueError("buy crossed, touched or failed penetration")
        elif not (
            price > opening
            and price * USD >= previous * 10015
            and high * USD > price * (USD + through)
        ):
            raise ValueError("sale crossed, touched or failed penetration")
        # All orders for this pair share the cap fixed before seeing which sides filled.
        available = volume * row["pair_volume_cap_bp"] // (USD * (1 + split))
        sides = consumed.setdefault(coin, [0, 0, split])
        sides[side == "B"] += q
        if (
            sides[2] != split
            or max(sides[:2]) > available
            or (not split and min(sides[:2]))
            or q > (original * row["max_original_leg_pct"] + 99) // 100
        ):
            raise ValueError("participation or original quantity cap breached")

        sub = ROUNDING[coin]
        subfee = _half_up(q * price * fees.MAKER[tier - 1] * sub, scale * 10**8)
        if gross != _half_up(q * price, scale * USD) or fee != _half_up(subfee, sub):
            raise ValueError("cost or fee differs")
        fills.append((h, tier))
        paid += fee
        cost[h] += gross
        partials += q < offered
        book = books[coin]
        book.prepare(hour)
        if side == "B":
            if len(fields) != 13:
                raise ValueError("invalid purchase")
            book.buy(
                k, price, offered, original, _Lot(hour, tier, price, q, gross + fee, q)
            )
            buys += 1
            cash[h] -= gross + fee
            size[coin][h] += q
        else:
            if slots != 3:
                raise ValueError("sale by hold control")
            closed += book.sale(
                k, price, offered, original, q, gross - fee, fields[13:], tier, margins
            )
            cash[h] += gross - fee
            size[coin][h] -= q

    if row.get("variant") == "pool":
        for book in books.values():
            if book.last < n + warmup - 1:
                book._move_residuals(n + warmup - 1)
        pool_stats = {
            "pool_transfers": sum(b.transfers for b in books.values()),
            "pool_sells": sum(b.pool_sales for b in books.values()),
            "pool_open_lots": sum(len(b.pool) for b in books.values()),
            "pool_cost_usd": sum(sum(b.tied) for b in books.values()) / USD,
            "pool_sale_usd": sum(b.pooled_sales for b in books.values()) / USD,
        }
        if any(abs(row[name] - value) > 1e-6 for name, value in pool_stats.items()):
            raise ValueError("residual inventory mismatch")
    realized = sum(b.realized for b in books.values())
    basis = sum(
        b.held
        + sum(lot.basis for lot in b.active.values())
        + sum(lot.basis for lot in b.pool.values())
        for b in books.values()
    )
    counts = {"fills": len(fills), "buys": buys, "cycles": closed, "partials": partials}
    if any(row[k] != v for k, v in counts.items()):
        raise ValueError("summary counts differ")
    _reconcile(row, marks, size, cost, cash, fills, basis, realized, paid)
    report.update(counts)
    report["sells"] += len(fills) - buys
    report["accounts"] += 1


def audit(
    rows: list[dict], bars: dict[str, np.ndarray], files: list[Path], *, warmup: int = 0
) -> dict[str, int]:
    """Verify contiguous account logs and also reconcile every account with no fills.

    Tier pair keys report sale fragments, released basis and net profit in 1e-4 USD,
    plus their equal-weight mean realized price markup, rounded to whole basis points.
    Accept raw or scored rows. Use raw rows for a partial 24-hour trading day.
    """
    pending = {r["case_id"]: r for r in rows}
    if len(pending) != len(rows) or len({len(b) for b in bars.values()}) != 1:
        raise ValueError("duplicate account or misaligned bars")
    if type(warmup) is not int or warmup not in (0, 168):
        raise ValueError("warmup must be 0 or 168 hours")
    if len(next(iter(bars.values()))) <= warmup:
        raise ValueError("warmup must leave at least one trading hour")
    marks = {}
    variants = {row.get("variant", "reference") for row in rows}
    indicators = {}
    for coin, tape in bars.items():
        close = tape[:, 3]
        indicators[coin] = _signals(close, variants)
        idx = np.maximum.accumulate(np.where(close, np.arange(len(tape)), 0))
        marks[coin] = close[idx[warmup:]].astype(float) / (SCALE[coin] * USD)
    report = Counter()
    margins = defaultdict(lambda: [0, 0, 0, 0.0])
    for path in files:
        with path.open(encoding="ascii") as handle:
            for key, lines in groupby(map(str.split, handle), itemgetter(0)):
                if key not in pending:
                    raise ValueError(f"unexpected or repeated account {key}")
                try:
                    _account(
                        pending.pop(key),
                        bars,
                        marks,
                        indicators,
                        lines,
                        report,
                        margins,
                        warmup,
                    )
                except (ValueError, KeyError, IndexError) as exc:
                    raise ValueError(f"fill audit failed for {key}: {exc}") from exc
    for row in pending.values():
        _account(row, bars, marks, indicators, (), report, margins, warmup)
    report["matched_parts"] = sum(v[0] for v in margins.values())
    for (buy, sell), (parts, basis, pnl, markup) in sorted(margins.items()):
        label = f"tier_{buy}_{sell}_"
        report[label + "parts"] = parts
        report[label + "basis_units"] = basis
        report[label + "pnl_units"] = pnl
        report[label + "markup_bp"] = round(markup / parts)
    return dict(report)
