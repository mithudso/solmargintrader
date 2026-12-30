"""Read-only observations. Account data never goes to the public providers."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from eth_perps import console, gum, market

from .gum_orders import CONTRACTS, GumError, _decimal, _http, _market
from .perps_api import BOOK, HOME, PerpsOrders, _private
from .strategy_lab import (
    BRACKETS,
    FAMILIES,
    HOUR,
    MODES,
    digest,
    encode,
    features,
    number,
    replay,
    rules,
)

ROOT = Path.home() / ".local/share/solmargintrader"
NEWS = ROOT / "position-news" / "news.sqlite3"
PAGE = 320
SOURCES = ["Jupiter monitor", "GUM", "GUM fills", "Jupiter BTC oracle", "local news"]


class Reads:
    """Serial I/O in one process. The daemon also enforces a wall-clock deadline."""

    def __init__(self, maximum=192, call=_http):
        self.remaining = maximum
        self.call = call

    def take(self):
        if self.remaining <= 0:
            raise GumError("request_budget")
        self.remaining -= 1

    def __call__(self, method, path, owner, body=None):
        self.take()
        if method != "GET" or body is not None:
            raise GumError("reads_only")
        return self.call(method, path, owner)


def journal(path=HOME / BOOK):
    """Use actual transactions, never a configured fee or zero latency fallback."""
    _private(path)
    observed = []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        for a, b in db.execute("SELECT plan,receipt FROM attempts"):
            if not b:
                raise GumError("monitor_pending")
            observed.append((json.loads(a), json.loads(b)))
    return observed


def calibration(history):
    samples = []
    for plan, receipt in history:
        if receipt["status"] != "filled" or plan["subaccount_id"] != 0:
            continue
        fills = [t for t in receipt["transactions"] if t["type"] == "fill"]
        value = sum(float(_decimal(t["size"]) * _decimal(t["price"])) for t in fills)
        fee = sum(float(_decimal(t["fee"], zero=True)) for t in fills)
        delay = max(t["timestamp"] for t in fills) - plan["observed_at"]
        depth = float(_decimal(plan["depth"]["notional"]))
        if delay < -1 or not math.isfinite(delay):
            raise ValueError("invalid_fill_clock")
        samples.append((fee * 10000 / value, abs(value / depth - 1), max(1, math.ceil(delay))))
    if not samples:
        raise ValueError("no_observed_fills")
    fee, impact, delay = map(max, zip(*samples, strict=True))
    return {"observed_fee": fee, "impact": impact, "delay": delay, "samples": len(samples)}


def account(policy, reads):
    """Capture the aggregate and verify every isolated child before declaring flat."""
    v = PerpsOrders(policy, "BNB", "5", call=reads)
    rows = v._account()
    family = [r for r in rows if r["subaccountId"] == 0]
    markets = {r["market"] for r in family if r["isolated"]}
    if policy["subaccount"] != 0 or not family:
        raise GumError("outside_mandate")
    parent = "/tradingAccount/" + policy["account"]
    positions = v._get(parent + "/positions")
    direct = []
    orders = []
    for row in family:
        path = "/tradingAccount/" + row["pubkey"]
        if row["isolated"]:
            child = v._get(path + "/positions")
            if not isinstance(child, list) or any(p["symbol"] != row["market"] for p in child):
                raise GumError("inconsistent_child")
            direct.extend(child)
        for route in ("/orders", "/conditionalOrders"):
            book = v._get(path + route)
            if not isinstance(book, list):
                raise GumError("unknown_orders")
            for order in book:
                if not isinstance(order.get("symbol"), str) or not order["symbol"]:
                    raise GumError("unknown_order")
                orders.append(order["symbol"])

    def identity(ps):
        return sorted(
            (p["symbol"], p["side"], _decimal(p["size"]), _decimal(p["avgEntryPrice"]), p["isolated"])
            for p in ps
        )

    if (
        not isinstance(positions, list)
        or identity(positions) != identity(direct)
        or len({p["symbol"] for p in positions}) != len(positions)
    ):
        raise GumError("inconsistent_inventory")
    views = {}
    for p in positions:
        if p["symbol"] not in markets or p["isolated"] is not True or p["side"] not in ("Bid", "Ask"):
            raise GumError("invalid_position")
        mark, entry = float(_decimal(p["markPrice"])), float(_decimal(p["avgEntryPrice"]))
        views[p["symbol"]] = {
            "side": p["side"],
            "units": p["size"],
            "entry": entry,
            "mark": mark,
            "collateral": float(_decimal(p["collateral"])),
            "move": (mark / entry - 1) * (1 if p["side"] == "Bid" else -1),
        }
    balance = v._get(parent + "/balances")
    free = min(
        _decimal(balance["availableToTrade"], zero=True),
        _decimal(balance["freeBalance"], zero=True),
        _decimal(balance["tokenBalance"], zero=True) / 1000000,
    )
    return {
        "positions": views,
        "reserved": sorted(set(orders)),
        "free_usdc": float(free),
        "at": int(time.time()),
    }


def news(now, path=NEWS):
    events = defaultdict(list)
    _private(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        (stamp,) = db.execute("SELECT at FROM runs WHERE id=1").fetchone()
        if not 0 <= now - stamp <= 300:
            raise ValueError("stale_news")
        for asset, source, seen in db.execute(
            "SELECT asset,source,max(seen,published) FROM articles WHERE kind!='ignored' "
            "AND published>0 AND seen>0 AND max(seen,published) BETWEEN ? AND ?",
            (now - 960 * HOUR, now),
        ):
            events[asset].append((seen, source))
    return events


def candles(symbol, end, reads):
    result = []
    for page in (3, 2, 1):
        start = end - page * PAGE * HOUR
        finish = start + PAGE * HOUR
        reads.take()
        if symbol == "BTC":
            raw = market._read(
                f"/v1/pyth/fixed_rate%40200ms/history?symbol=BTCUSD&resolution=60&from={start}&to={finish}"
            )
            if raw["s"] != "ok":
                raise ValueError("bad_btc")
            rows = zip(*(raw[k] for k in "tohlc"), strict=True)
        else:
            raw = gum._read(f"ohlcv/{symbol}?from={start}&to={finish}&interval=1h")
            if not isinstance(raw, list) or any(
                r["s"] != symbol or r["i"] != "1h" or r["t"] % 1000 or r["T"] != r["t"] + HOUR * 1000
                for r in raw
            ):
                raise ValueError("bad_history")
            rows = ((r["t"] // 1000, *(r[k] for k in "ohlc")) for r in raw)
        for t, o, h, low, c in rows:
            if t == finish:
                continue
            if (
                type(t) is not int
                or t % HOUR
                or not start <= t < finish
                or (result and t <= result[-1][0])
                or not 0 < number(low) <= min(number(o), number(c)) <= max(o, c) <= number(h)
            ):
                raise ValueError("bad_bar")
            result.append([t, o, h, low, c])
    if len(result) < 50 or result[-1][0] != end - HOUR:
        raise ValueError("incomplete_history")
    return result


def minute_range(symbol, reads):
    """Closed one-minute extremes between two ten-minute decisions."""
    end = int(time.time()) // 60 * 60
    start = end - 16 * 60
    reads.take()
    rows = gum._read(f"ohlcv/{symbol}?from={start}&to={end}&interval=1m")
    result = []
    for at, row in zip(range(start, end, 60), rows, strict=True):
        if (
            row["s"] != symbol
            or row["i"] != "1m"
            or row["t"] != at * 1000
            or row["T"] != (at + 60) * 1000
            or not 0
            < number(row["l"])
            <= min(number(row["o"]), number(row["c"]))
            <= max(row["o"], row["c"])
            <= number(row["h"])
        ):
            raise ValueError("invalid_minute")
        result.append([at, row["l"], row["h"]])
    return result


def quote(policy, symbol, reads, calibration):
    minutes = minute_range(symbol, reads)
    reads.take()
    funding, stamp = gum._funding(symbol) or (None, None)
    if stamp is None or not 0 <= time.time() - stamp <= gum.MAX_FUNDING_AGE:
        raise ValueError("stale_funding")
    contract = CONTRACTS[symbol]
    v = PerpsOrders(policy, symbol, "5", call=reads)
    m = _market(v._get("/market/" + symbol), contract)
    if m["status"] != "active" or m["maxLeverage"] < 10:
        raise ValueError("inactive")
    limits = m["orderLimitConfig"]["market"]
    mark = float(_decimal(m["markPrice"]))
    spread = 2 * max(abs(float(m[k]) / mark - 1) for k in ("bestAsk", "bestBid"))
    tier = m["riskTiers"][0]
    maintenance = sum(float(_decimal(x)) for x in (tier["maintenanceMarginRatioBps"], m["liquidationFeeBps"]))
    return dict(
        mark=mark,
        minutes=minutes,
        fee=float(_decimal(m["takerFeeBps"])),
        stamp=m["timestamp"],
        spread=spread,
        funding=funding,
        funding_at=stamp,
        minimum=float(limits["minOrderNotional"]),
        min_qty=float(limits["minOrderQty"]),
        maintenance=maintenance / 10000,
        step=float(contract.step),
        tick=float(contract.tick),
        **calibration,
    )


def monitor(now, path=console.DB):
    with closing(console.connect(path, False)) as db:
        db.execute("BEGIN")
        desk = db.execute("SELECT * FROM monitor WHERE id=1").fetchone()
        if not 0 <= now - desk["heartbeat"] <= console.HEARTBEAT:
            raise ValueError("monitor_stale")
        rows = json.loads(desk["markets"])
        if not rows or len({r["market"] for r in rows}) != len(rows):
            raise ValueError("monitor_incomplete")
        histories = {r["market"]: dict(r) for r in db.execute("SELECT * FROM paper_replays")}
        counts = {r["listing"]: {} for r in histories.values()}
        for r in db.execute("SELECT listing,strategy,closed,net FROM forward_tests"):
            counts.setdefault(r["listing"], {})[r["strategy"]] = [r["closed"], r["net"]]
    result = []
    for row in rows:
        key, sym = row["market"], row["symbol"]
        matched = (
            sym in CONTRACTS
            and key == "GUM:" + sym
            and row["venue"] == "GUM"
            and row.get("address") == CONTRACTS[sym].address
        )
        hist = histories.get(key)
        variants, stats = {}, {}
        if hist:
            listing = json.loads(hist["listing"])
            if all(listing.get(k) == row.get(k) for k in ("market", "symbol", "venue", "address")):
                stats = counts[hist["listing"]]
                if hist["tested"] == row.get("tested_at"):
                    variants = json.loads(hist["data"])
        seen = set()
        for detail in row.get("details", []):
            name = detail["id"]
            if name in seen:
                raise ValueError("duplicate_strategy")
            seen.add(name)
            live = detail.get("live") or {}
            for variant, data in [("", detail), *variants.get(name, {}).items()]:
                label = variant + "|" + name if variant else name
                rec = {
                    "market": key,
                    "name": label,
                    "training_net": data.get("net"),
                    "training_n": data.get("trades", 0),
                    "prior_paper": stats.get(label),
                    "signal": 0,
                    "reason": "outside_mandate" if not matched else "missing_plan",
                }
                result.append(rec)
                if not matched or not live:
                    continue
                interval = live["interval"]
                if (
                    row["tradable"] is not True
                    or not 0 <= now - row["at"] < console.MAX_AGE
                    or interval not in (HOUR, 86400)
                    or live["bar"] + interval != now // interval * interval
                    or row["at"] < live["bar"] + interval
                    or live["side"] != detail["side"]
                    or not re.fullmatch("[0-9a-f]{32}", live["planId"])
                    or live["side"] not in ("long", "short")
                    or (variant and (variant not in console.VARIANTS or row.get("btc_missing")))
                ):
                    rec["reason"] = "stale_or_unknown_plan"
                    continue
                scale = number(data["scale"]) if variant else 1
                try:
                    rule = rules(
                        sym,
                        label,
                        live["stop"] * scale,
                        live["target"] * scale,
                        live["hold"],
                        plan=live["planId"],
                        flat=live["on_flat"],
                    )
                except ValueError:
                    rec["reason"] = "unsupported_limits"
                    continue
                if variant:
                    rule["source"] = data["source"]
                sign = 1 if live["side"] == "long" else -1
                valid = live.get("eligible") is True and (not variant or data["passes"] is True)
                rec.update(
                    rule=rule,
                    bar=live["bar"] + interval,
                    interval=interval,
                    signal=sign if valid else 0,
                    lost=live["current"] != sign,
                    reason="observed",
                )
    return rows, result


def experiments(sym, bars, btc, events, q, end):
    frames = features(bars, btc, events or [])
    frame = frames.get(end, {})
    q.update(turn=frame.get("turn", 0), bar=end)
    records = []
    for family in FAMILIES:
        for bracket in BRACKETS:
            for mode in MODES:
                rule = rules(sym, family, *bracket, mode)
                record = {
                    "market": "GUM:" + sym,
                    "name": family,
                    "bar": end,
                    "interval": HOUR,
                    "training_net": None,
                    "training_n": 0,
                    "signal": 0,
                    "reason": "missing_factor",
                }
                records.append(record)
                if (
                    not frame
                    or ("btc" in family and (end - 2 * HOUR not in btc or end - 3 * HOUR not in btc))
                    or ("news" in family and events is None)
                ):
                    continue
                normal, stress = (replay(rule, bars, frames, q, late) for late in (False, True))
                nets = normal["net"], stress["net"]
                record.update(
                    rule=rule,
                    training_net=min(nets) if None not in nets else None,
                    training_n=min(normal["trades"], stress["trades"]),
                    historical_usdc=nets,
                    signal=frame[family],
                    reason="observed",
                )
    return records


def signal_current(record):
    """Fresh board snapshot for every actual board order, including variants."""
    now = int(time.time())
    if now // record["interval"] * record["interval"] != record["bar"]:
        return False
    if not record["rule"]["plan"]:
        return True
    _, records = monitor(now)
    return any(
        r.get("rule") == record["rule"] and r["signal"] == record["signal"] and r.get("bar") == record["bar"]
        for r in records
    )


def packed(value):
    import zlib

    return zlib.compress(encode(value).encode(), 5)


def unpack(blob):
    import zlib

    return json.loads(zlib.decompress(blob))


def discover(db, policy, reads, history, now):
    """Keep independent research running when one feed fails."""
    end = now // HOUR * HOUR
    information = {"sources": SOURCES, "markets": None, "monitored": None, "gaps": [], "quotes": {}}
    errors = (OSError, ValueError, GumError, KeyError, TypeError, sqlite3.Error, ArithmeticError)
    records = []
    try:
        events = news(now)
    except errors:
        events = None
        information["gaps"].append("news")
    try:
        costs = calibration(history)
        information["fills"] = costs
    except errors:
        information["gaps"].append("execution_samples")
        costs = None

    def cached(key, compute):
        row = db.execute("SELECT value FROM cache WHERE key=? AND hour=?", (key, end)).fetchone()
        if row:
            return unpack(row[0])
        value = compute()
        with db:
            db.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?)", (key, end, packed(value)))
        return value

    try:
        btc_bars = cached("BTC", lambda: candles("BTC", end, reads))
        btc = {b[0]: b[-1] for b in btc_bars}
        information["btc_turn"] = features(btc_bars[-9:], {}, []).get(end, {}).get("turn")
    except errors:
        btc = {}
        information["gaps"].append("BTC_lead")
    for sym in CONTRACTS:
        if not costs:
            break
        try:
            bars = cached(sym, lambda sym=sym: candles(sym, end, reads))
            q = quote(policy, sym, reads, costs)
            incoming = None if events is None else events[sym]

            # Historical screen is fixed for this hour. Forward marks are always fresh.
            def screen(sym=sym, bars=bars, incoming=incoming, q=q):
                return experiments(sym, bars, btc, incoming, q, end), q["turn"]

            batch, turn = cached(
                "screen:" + sym + ":" + digest(["reversal", FAMILIES, bool(btc), incoming])[:12], screen
            )
            q.update(turn=turn, bar=end)
            information["quotes"][sym] = q
            records.extend(batch)
        except errors:
            information["gaps"].append(sym)
    try:
        rows, existing = monitor(int(time.time()))
        records.extend(existing)
        information.update(
            markets=len(rows),
            monitored=len(existing),
            empty_markets=[r["market"] for r in rows if not r.get("details")],
        )
    except errors:
        information["gaps"].append("monitor")
    with db:
        db.execute("DELETE FROM cache WHERE hour<?", (end - HOUR,))
    return records, information
