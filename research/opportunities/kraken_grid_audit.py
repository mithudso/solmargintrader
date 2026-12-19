"""Independent fill-ledger and hourly valuation checks for the Kraken grid replay."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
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
    if np.any(cash < plan.RESERVE_USD * USD):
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
    dd = float(np.max(1 - equity / peak)) * 100
    if abs(dd - row["max_drawdown_pct"]) > 1e-7:
        raise ValueError("drawdown drift")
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


def _account(
    row: dict,
    bars: dict,
    marks: dict,
    lines: Iterable[list[str]],
    report: Counter,
    margins: dict,
) -> None:
    n = len(next(iter(bars.values())))
    assets = row["assets"].split("+") if row["assets"] else []
    slots = row["slots_per_pair"]
    cap = (plan.INITIAL_USD - plan.RESERVE_USD) * USD // max(1, len(assets) * slots)
    funds = {(c, k): cap for c in assets for k in range(slots)}
    size = {c: np.zeros(n, dtype=np.int64) for c in assets}
    cash = np.zeros(n, dtype=np.int64)
    cash[0] = plan.INITIAL_USD * USD
    cost = np.zeros(n, dtype=np.int64)
    fills = []
    lots = {}
    originals = {}
    paid = realized = buys = closed = partials = 0
    last_hour = -1
    through = row["strict_through_bp"]
    for fields in lines:
        h, coin, side = int(fields[1]), fields[2], fields[3]
        k, price, q, gross, fee, tier, offered, original, split = map(int, fields[4:13])
        key = coin, k
        if not (
            last_hour <= h < n
            and h > 0
            and key in funds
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
        opening, high, low, close, volume = map(int, bars[coin][h])
        previous = int(bars[coin][h - 1, 3])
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
        if side == "B":
            if len(fields) != 13 or (slots > 1 and key in lots):
                raise ValueError("duplicate purchase")
            if slots == 1:
                if (
                    price != previous * 9985 // USD
                    or originals.setdefault(key, original) != original
                ):
                    raise ValueError("hold benchmark mismatch")
            elif original != offered:
                raise ValueError("grid order size mismatch")
            if _half_up(price * offered, scale * USD) > min(cap, funds[key]):
                raise ValueError("unfunded order")
            funds[key] -= gross + fee
            if funds[key] < 0:
                raise ValueError("unfunded purchase")
            buys += 1
            cash[h] -= gross + fee
            size[coin][h] += q
            if slots > 1:
                lots[key] = (h, tier, price, q, gross + fee)
            continue

        if slots != 3:
            raise ValueError("sale by hold control")
        cash[h] += gross - fee
        size[coin][h] -= q
        left, net = q, gross - fee
        for part in fields[13:]:
            index, amount, entry_tier, bid, released, credit = map(int, part.split(":"))
            lot_key = coin, index
            start, buy_tier, entry, remaining, basis = lots[lot_key]
            if not (
                start < h
                and 0 < amount <= min(remaining, left)
                and (buy_tier, entry) == (entry_tier, bid)
                and price * USD >= entry * (USD + row["target_bp"])
                and released == _half_up(basis * amount, remaining)
                and credit == _half_up(net * amount, left)
            ):
                raise ValueError("invalid matched sale or basis")
            net -= credit
            left -= amount
            realized += credit - released
            funds[lot_key] += credit
            if remaining == amount:
                closed += 1
                del lots[lot_key]
            else:
                lots[lot_key] = (
                    start,
                    buy_tier,
                    entry,
                    remaining - amount,
                    basis - released,
                )
            group = margins[buy_tier, tier]
            group[0] += 1
            group[1] += released
            group[2] += credit - released
            group[3] += (price / entry - 1) * USD
        if net or left:
            raise ValueError("incomplete matched sale")
    basis = sum(v[-1] for v in lots.values()) if slots != 1 else int(cost.sum()) + paid
    counts = {"fills": len(fills), "buys": buys, "cycles": closed, "partials": partials}
    if any(row[k] != v for k, v in counts.items()):
        raise ValueError("summary counts differ")
    _reconcile(row, marks, size, cost, cash, fills, basis, realized, paid)
    report.update(counts)
    report["sells"] += len(fills) - buys
    report["accounts"] += 1


def audit(
    rows: list[dict], bars: dict[str, np.ndarray], files: list[Path]
) -> dict[str, int]:
    """Verify contiguous account logs and also reconcile every account with no fills.

    Tier pair keys report sale fragments, released basis and net profit in 1e-4 USD,
    plus their equal-weight mean realized price markup, rounded to whole basis points.
    """
    pending = {r["case_id"]: r for r in rows}
    if len(pending) != len(rows) or len({len(b) for b in bars.values()}) != 1:
        raise ValueError("duplicate account or misaligned bars")
    marks = {}
    for coin, tape in bars.items():
        close = tape[:, 3]
        idx = np.maximum.accumulate(np.where(close, np.arange(len(tape)), 0))
        marks[coin] = close[idx].astype(float) / (SCALE[coin] * USD)
    report = Counter()
    margins = defaultdict(lambda: [0, 0, 0, 0.0])
    for path in files:
        with path.open(encoding="ascii") as handle:
            for key, lines in groupby(map(str.split, handle), itemgetter(0)):
                if key not in pending:
                    raise ValueError(f"unexpected or repeated account {key}")
                try:
                    _account(pending.pop(key), bars, marks, lines, report, margins)
                except (ValueError, KeyError, IndexError) as exc:
                    raise ValueError(f"fill audit failed for {key}: {exc}") from exc
    for row in pending.values():
        _account(row, bars, marks, (), report, margins)
    report["matched_parts"] = sum(v[0] for v in margins.values())
    for (buy, sell), (parts, basis, pnl, markup) in sorted(margins.items()):
        label = f"tier_{buy}_{sell}_"
        report[label + "parts"] = parts
        report[label + "basis_units"] = basis
        report[label + "pnl_units"] = pnl
        report[label + "markup_bp"] = round(markup / parts)
    return dict(report)
