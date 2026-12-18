"""Offline SOL receipt replay for experiments 6, 7 and 8.

Run python -m research.opportunities.quote_tape - with JSON on stdin, or
replace the dash with a local file. Generate a complete synthetic example
with python -m research.tests.test_opportunity_quote_tape --fixture 6
(or 7 or 8). Examples check mechanics only.

The method object fixes version (1), concept, source, venue, base (SOL),
currency, size_sol, fee_bp per side, delay_s, inclusive start/end observation
cuts and synthetic (boolean). For 8 include derivative_venue and price_kind
(mark or trade). Source/venue declarations apply to every row. Upstream must
establish market identity, level sequence/checksum continuity and high coverage.

observations and quotes are ordered arrays of complete book snapshots. Each
has event <= received <= at, all ISO UTC with seconds. bids and asks are
[[price, SOL quantity], ...] in best-first order. complete must be true.
at is the sampling cut. quotes are execution snapshots at decision + delay_s
and again 24h (6) or 4h (7/8) later. No interpolation or retry. Omit an
unavailable cut. A missing side or inadequate depth cannot fill at full size.

6. Hourly observations add the completed bar high and close. Include at
   least 168 previous hourly snapshots and earlier breakout calibration.
7. Hourly observations add high, the completed hour's maximum reference
   sell VWAP at size_sol. routes is an ordered array with event, received,
   label, size_sol, currency, sell (price per SOL) and pools (complete list
   of canonical Solana pool addresses). Latest validly formed update per
   label at the ten-second cutoff wins, even if it has gone stale.
   Jupiter's amm_key may identify a pool or a program. Require upstream
   resolution of each hop to the actual pool account and set method.pool_ids
   to "resolved_accounts". This declaration records the source's assertion.
   The replay checks supplied addresses for format and overlap only. It
   cannot certify account ownership or independent liquidity.
8. Five-minute observations add perp and oi, each an object with value,
   event and received. OI is in contracts. Use field-specific source clocks.
   Spot is the midpoint. Missing or stale inputs interrupt the path.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from . import market_signals as signals

_BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BOOK = "at event received complete bids asks"
_QUOTES = "bid ask buy sell sell_small size currency age_s"
_TIME = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|\+00:00)"


def _fields(row, required):
    if not isinstance(row, dict) or row.keys() != set(required.split()):
        raise ValueError(f"expected exactly these fields: {required}")


def _positive(value, *, zero=False):
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or value < 0
        or (not zero and value == 0)
    ):
        raise ValueError("invalid number")
    return value


def _time(value):
    if not isinstance(value, str) or not re.fullmatch(_TIME, value):
        raise ValueError("explicit ISO UTC timestamp required")
    return pd.Timestamp(value).as_unit("ns")


def _age(row, at):
    event, received = _time(row["event"]), _time(row["received"])
    if not event <= received <= at:
        raise ValueError("require event <= received <= at")
    return (at - event).value / 1e9


def _method(method):
    if not isinstance(method, dict):
        raise TypeError("method must be an object")
    concept = method.get("concept")
    if type(concept) is not int or concept not in (6, 7, 8):
        raise ValueError("concept must be 6, 7 or 8")
    _fields(
        method,
        "version concept source venue base currency size_sol fee_bp delay_s start end synthetic"
        + {6: "", 7: " pool_ids", 8: " derivative_venue price_kind"}[concept],
    )
    if (
        type(method["version"]) is not int
        or method["version"] != 1
        or method["base"] != "SOL"
        or type(method["synthetic"]) is not bool
    ):
        raise ValueError("require v1 SOL method and synthetic flag")
    for field in ["source", "venue", "currency"] + (
        ["derivative_venue"] if concept == 8 else []
    ):
        if not isinstance(method[field], str) or not method[field].strip():
            raise ValueError(f"missing {field}")
    if (
        not re.fullmatch("[A-Z][A-Z0-9]*", method["currency"])
        or method["currency"] == "SOL"
    ):
        raise ValueError("invalid quote currency")
    if concept == 7 and method["pool_ids"] != "resolved_accounts":
        raise ValueError("upstream resolution to pool accounts required")
    if concept == 8 and method["price_kind"] not in ("trade", "mark"):
        raise ValueError("perpetual price must be trade or mark")
    _positive(method["size_sol"])
    if (
        _positive(method["fee_bp"], zero=True) >= 10000
        or _positive(method["delay_s"]) < 1e-9
    ):
        raise ValueError("invalid costs or execution delay")
    start, end = _time(method["start"]), _time(method["end"])
    step = pd.Timedelta(minutes=5 if concept == 8 else 60)
    if end < start or start.floor(step) != start or end.floor(step) != end:
        raise ValueError("invalid study window")
    return concept, start, end, step


def _levels(rows, direction):
    if not isinstance(rows, list):
        raise TypeError("levels must be an array")
    levels = []
    for item in rows:
        if not isinstance(item, list) or len(item) != 2:
            raise ValueError("price and SOL quantity required")
        price, qty = (Decimal(str(_positive(v))) for v in item)
        if levels and (price - levels[-1][0]) * direction <= 0:
            raise ValueError("levels must be strictly best first")
        levels.append((price, qty))
    return levels


def _vwap(levels, size):
    remaining, cost = size, Decimal(0)
    for price, qty in levels:
        take = min(remaining, qty)
        remaining -= take
        cost += take * price
        if remaining == 0:
            return float(cost / size)
    return np.nan


def _book(row, method, cut, extra):
    _fields(row, _BOOK + " " + extra)
    if row["complete"] is not True:
        raise ValueError("incomplete book")
    bids, asks = _levels(row["bids"], -1), _levels(row["asks"], 1)
    if bids and asks and bids[0][0] >= asks[0][0]:
        raise ValueError("crossed or locked book")
    size = Decimal(str(method["size_sol"]))
    return {
        "bid": float(bids[0][0]) if bids else np.nan,
        "ask": float(asks[0][0]) if asks else np.nan,
        "sell": _vwap(bids, size),
        "buy": _vwap(asks, size),
        "sell_small": _vwap(bids, size / 10),
        "size": float(size),
        "currency": method["currency"],
        "age_s": _age(row, cut),
    }


def _table(data, index, columns):
    frame = pd.DataFrame(
        data, columns=columns.split(), index=pd.DatetimeIndex(index, tz="UTC")
    )
    if frame.empty:
        for field in set(columns.split()) - {"currency", "label", "pools"}:
            frame[field] = frame[field].astype(float)
    return frame


def _books(rows, method, *, observations=False):
    concept = method["concept"]
    extra = (
        {6: "high close", 7: "high", 8: "spot perp oi"}[concept] if observations else ""
    )
    data, index = [], []
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("book object required")
        t = _time(row.get("at"))
        if index and t <= index[-1]:
            raise ValueError("book cuts must be strictly ordered")
        index.append(t)
        book = _book(row, method, t, extra.removeprefix("spot "))
        if observations and concept == 8:
            book["spot"] = (
                (book["bid"] + book["ask"]) / 2 if book["age_s"] <= 10 else np.nan
            )
            for name in ("perp", "oi"):
                field = row[name]
                _fields(field, "event received value")
                value = _positive(field["value"])
                book[name] = value if _age(field, t) <= 10 else np.nan
        elif observations:
            book["high"] = _positive(row["high"])
            if concept == 6:
                book["close"] = _positive(row["close"])
            if book["high"] < book["close" if concept == 6 else "sell"]:
                raise ValueError("completed high below terminal observation")
        data.append(book)
    return _table(data, index, _QUOTES + " " + extra)


def _address(key):
    if not isinstance(key, str) or not 32 <= len(key) <= 44:
        return False
    n = 0
    for char in key:
        if char not in _BASE58:
            return False
        n = n * 58 + _BASE58.index(char)
    leading = len(key) - len(key.lstrip("1"))
    return n > 0 and (n.bit_length() + 7) // 8 + leading == 32


def _routes(rows, method):
    data, index = [], []
    seen = set()
    for row in rows:
        _fields(row, "event received label size_sol currency sell pools")
        t = _time(row["received"])
        if index and t < index[-1]:
            raise ValueError("route receipts must be ordered")
        label = row["label"]
        if (
            not isinstance(label, str)
            or not label.isascii()
            or not label.isprintable()
            or not label.strip()
        ):
            raise ValueError("plain route label required")
        label = " ".join(label.lower().split())
        if (t, label) in seen:
            raise ValueError("ambiguous simultaneous update per label")
        seen.add((t, label))
        pools = row["pools"]
        if (
            not isinstance(pools, list)
            or not pools
            or not all(map(_address, pools))
            or len(set(pools)) != len(pools)
        ):
            raise ValueError("complete path of distinct pool public keys required")
        size = _positive(row["size_sol"])
        if size != method["size_sol"] or row["currency"] != method["currency"]:
            raise ValueError("route market mismatch")
        index.append(t)
        data.append(
            (label, pools, size, row["currency"], _positive(row["sell"]), _age(row, t))
        )
    return _table(data, index, "label pools size currency sell age_s")


def evaluate(tape):
    """Validate the entire capture before scoring. Never infer missing samples."""
    if not isinstance(tape, dict):
        raise TypeError("JSON object required")
    method = tape.get("method")
    concept, start, end, step = _method(method)
    _fields(tape, "method observations quotes" + (" routes" if concept == 7 else ""))
    if not all(isinstance(tape[key], list) for key in tape if key != "method"):
        raise ValueError("capture sections must be arrays")
    book = _books(tape["observations"], method, observations=True)
    quotes = _books(tape["quotes"], method)
    if concept == 7:
        routes = _routes(tape["routes"], method)
    if not book.index.equals(book.index.floor(step)) or (book.index > end).any():
        raise ValueError("observation outside declared grid")
    scoring = book.index >= start
    full = book.buy.notna() & book.sell.notna()
    fresh = book.age_s.le(10)
    coverage = {
        "expected": int((end - start) // step) + 1,
        "observed": int(scoring.sum()),
        "warmup": int((~scoring).sum()),
        "stale_book": int((scoring & ~fresh).sum()),
        "insufficient_depth": int((scoring & ~full).sum()),
        "execution_snapshots": len(quotes),
        "execution_stale": int(quotes.age_s.gt(10).sum()),
        "execution_insufficient_size": int(
            (quotes.sell.isna() | quotes.buy.isna()).sum()
        ),
    }
    hours = 24 if concept == 6 else 4
    result = {
        "method": method,
        "coverage": coverage,
        "hours": hours,
        "status": "no_observations",
        "replay": None,
    }
    if concept == 7:
        result["pool_identity"] = (
            "Supplied identities only. Overlap checks cannot verify pool resolution or liquidity independence."
        )
    if not scoring.any():
        return result
    result["status"] = "insufficient_history"
    if concept == 6:
        valid = signals.liquidity_gate(book).notna()
        coverage["eligible"] = int((scoring & valid).sum())
        if not coverage["eligible"]:
            return result
        try:
            flags = signals.liquidity_signals(book, start)
        except ValueError as exc:
            if str(exc) != "no earlier eligible breakout for calibration":
                raise
            result["status"] = "insufficient_calibration"
            return result
        coverage.update(flags.attrs)
    elif concept == 7:
        book.loc[~full, "sell"] = np.nan
        valid = full & fresh
        history = valid.rolling("24h", closed="left", min_periods=24).sum().eq(24)
        coverage["eligible"] = int((valid & scoring & history).sum())
        coverage["route_receipts"] = len(routes)
        if not coverage["eligible"]:
            return result
        flags = signals.route_signals(book, routes)
    else:
        valid = book[["spot", "perp", "oi"]].notna().all(axis=1)
        eligible = valid.rolling("20min", min_periods=4).sum().eq(4)
        coverage["eligible"] = int((scoring & eligible).sum())
        coverage["stale_perp"] = int((scoring & book.perp.isna()).sum())
        coverage["stale_oi"] = int((scoring & book.oi.isna()).sum())
        if not coverage["eligible"]:
            return result
        premium = signals.premium_signals(book)
        coverage["jumps"] = int(premium.jump.loc[scoring].sum())
        flags = premium.drop(columns="jump")
    flags = flags.loc[scoring]
    coverage["signals"] = flags.sum().to_dict()
    if concept == 7:
        # A receipt outside the decision window provides no test coverage.
        windows = 0
        for t in flags.index[flags.breakout]:
            latest = routes.loc[t - pd.Timedelta(seconds=10) : t].drop_duplicates(
                "label", keep="last"
            )
            timely = latest.age_s + (t - latest.index).total_seconds() <= 10
            windows += int(timely.sum() >= 2)
        coverage["breakouts_with_two_fresh_labels"] = windows
    summary = signals.replay(
        flags,
        quotes,
        hours=hours,
        size=method["size_sol"],
        currency=method["currency"],
        fee_bp=method["fee_bp"],
        delay_s=method["delay_s"],
    )
    result["replay"] = summary
    if concept == 7 and (
        routes.empty
        or (summary["candidates"] and not coverage["breakouts_with_two_fresh_labels"])
    ):
        result["status"] = "no_routes"
    elif not summary["candidates"]:
        result["status"] = "no_signals"
    elif not any(arm["completed"] for arm in summary["arms"].values()):
        result["status"] = "no_complete_trades"
    else:
        result["status"] = "paper_replay"
    return result


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate JSON key")
    return data


def run(path):
    raw = sys.stdin.buffer.read() if str(path) == "-" else Path(path).read_bytes()
    report = evaluate(json.loads(raw, object_pairs_hook=_unique))
    return {"sha256": hashlib.sha256(raw).hexdigest(), **report}


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("input", help="local JSON tape, or - for stdin")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.input), indent=2, allow_nan=False))
    except (TypeError, ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
