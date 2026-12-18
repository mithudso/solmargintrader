"""Collect one bounded public Kraken spot snapshot. No authentication or order routes.

The REST Trades cursor is inclusive. Store its exact nanoseconds and the last
trade ID together. Neither application clock time nor a rounded float timestamp
can safely replace this cursor. See https://docs.kraken.com/api-reference/market-data/get-recent-trades
"""

from __future__ import annotations

import json
import math
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from . import kraken_passive as sim
from . import kraken_turnover as k

BAR = 4 * 3600
HISTORY = 719
PAIRS = {"BTC": "XBTUSD", "ETH": "ETHUSD", "SOL": "SOLUSD"}
PUBLIC = "https://api.kraken.com/0/public/"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _get(endpoint: str, **query) -> dict:
    if endpoint not in ("SystemStatus", "AssetPairs", "OHLC", "Trades", "Depth"):
        raise ValueError("unknown Kraken public feed")
    url = PUBLIC + endpoint + ("?" + urlencode(query) if query else "")
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    with opener.open(url, timeout=8) as response:
        raw = response.read(1_000_001)
        stamp = parsedate_to_datetime(response.headers["Date"])
        if response.status != 200 or len(raw) > 1_000_000:
            raise ValueError(f"invalid Kraken {endpoint} response")
        if stamp.tzinfo is None or not -2 <= time.time() - stamp.timestamp() <= 15:
            raise ValueError(f"stale Kraken {endpoint} response")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("error") != []:
        raise ValueError(f"Kraken {endpoint} request rejected")
    if not isinstance(data.get("result"), dict):
        raise TypeError(f"missing Kraken {endpoint} data")
    return data["result"]


def _positive(x) -> float:
    if isinstance(x, bool) or not isinstance(x, (float, int, str)):
        raise TypeError("invalid market value")
    value = float(x)
    if not math.isfinite(value) or value <= 0:
        raise ValueError("nonpositive or nonfinite market value")
    return value


def _terms(coin: str, pair: dict) -> None:
    index = k.COINS.index(coin)
    if (
        pair["status"] != "online"
        or pair["altname"] != PAIRS[coin]
        or _positive(pair["tick_size"]) != 1 / sim.TICKS[index]
        or _positive(pair["ordermin"]) != k.MINIMUM[index]
        or _positive(pair["costmin"]) != 0.5
        or pair["lot_decimals"] != 8
        or pair["cost_decimals"] != 5
    ):
        raise ValueError(f"Kraken {coin} offline or pair terms changed")


def _closes(rows: list, bar: int) -> list:
    # Kraken always includes a final, still-forming candle. Never pass it on.
    if len(rows) <= HISTORY or rows[-1][0] != bar:
        raise ValueError("missing current Kraken candle or insufficient history")
    closes = []
    for i, row in enumerate(rows[-HISTORY - 1 : -1]):
        if len(row) != 8 or row[0] != bar - (HISTORY - i) * BAR:
            raise ValueError("discontinuous Kraken candle history")
        opening, high, low, close = map(_positive, row[1:5])
        if low > min(opening, close) or high < max(opening, close):
            raise ValueError("invalid Kraken candle range")
        closes.append([row[0], close])
    return closes


def _book(depth: dict, now: float) -> dict:
    book = {}
    newest = 0
    for side, direction in (("bids", -1), ("asks", 1)):
        levels = []
        for price, quantity, updated in depth[side]:
            p, q = _positive(price), _positive(quantity)
            if levels and (p - levels[-1][0]) * direction <= 0:
                raise ValueError("unsorted Kraken depth")
            if type(updated) is not int or not 0 < updated <= now:
                raise ValueError("invalid Kraken level timestamp")
            newest = max(newest, updated)
            levels.append([p, q])
        if not levels:
            raise ValueError("empty Kraken depth")
        book[side] = levels
    # A single resting level may be old. Require recent activity in the book.
    if newest < now - 45 or book["bids"][0][0] >= book["asks"][0][0]:
        raise ValueError("stale or crossed Kraken book")
    return book


def _cursor(token: str) -> tuple[str, int]:
    ns, _, last_id = token.partition(":")
    if not (
        ns.isdecimal() and len(ns) == 19 and last_id.isdecimal() and int(last_id) > 0
    ):
        raise ValueError("invalid Kraken walk cursor")
    return ns, int(last_id)


def _prints(rows: list, last: str, previous: int, now: float) -> tuple[list, str, bool]:
    if (
        not rows
        or len(rows) > 1000
        or not isinstance(last, str)
        or not last.isdecimal()
        or len(last) != 19
    ):
        raise ValueError("invalid Kraken trade page")
    # A full page could stop short of the latest trade even when IDs line up.
    gap = previous == 0 or len(rows) == 1000
    prints = []
    prior_stamp = prior_id = 0
    for price, size, stamp, side, _, _, trade_id in rows:
        p, q, t = map(_positive, (price, size, stamp))
        if (
            side not in ("b", "s")
            or type(trade_id) is not int
            or trade_id <= prior_id
            or not prior_stamp <= t <= now
        ):
            raise ValueError("invalid Kraken trades or ordering")
        prior_stamp, prior_id = t, trade_id
        if trade_id <= previous:
            continue  # Kraken 'since' is inclusive, including tied timestamps.
        if trade_id != previous + 1:
            gap = True
        previous = trade_id
        # Public prints describe the aggressor. A sell can fill a resting bid.
        prints.append([t, p, q, side, trade_id])
    if prior_id < previous or abs(int(last) / 1e9 - prior_stamp) > 0.001:
        raise ValueError("stale or inconsistent Kraken trade cursor")
    return prints, f"{last}:{prior_id}", gap


def fetch(cursors: dict[str, str], *, signals: bool) -> dict:
    """Get a synchronized observation. Discard ALL fills on gap, keep new cursors.

    Requests start at least a second apart. Check the venue state last, just
    before releasing the snapshot. Callers commit data and cursors together.
    """
    if cursors and set(cursors) != set(PAIRS):
        raise ValueError("incomplete Kraken cursors")
    started = time.time()
    bar = int(started) // BAR * BAR
    deadline = time.monotonic() + 30
    next_call = time.monotonic()

    def read(endpoint, **query):
        nonlocal next_call
        time.sleep(max(0, next_call - time.monotonic()))
        if time.monotonic() >= deadline:
            raise TimeoutError("Kraken observation timed out")
        next_call = time.monotonic() + 1
        return _get(endpoint, **query)

    result = {"books": {}, "observed": {}, "trades": {}, "cursors": {}, "gap": False}
    symbols = k.kraken_plus.SYMBOLS
    if signals:
        terms = read("AssetPairs", pair=",".join(PAIRS.values()))
        result["closes"] = {}
        for coin, pair in PAIRS.items():
            _terms(coin, terms[symbols[coin]])
            rows = read("OHLC", pair=pair, interval=240)[symbols[coin]]
            result["closes"][coin] = _closes(rows, bar)

    # Requests are sequential. Hold their tails for the following observation
    # so a later SOL trade cannot jump ahead of a BTC trade still in flight.
    result["through"] = time.time() - 2
    for coin, pair in PAIRS.items():
        since, previous = _cursor(cursors[coin]) if cursors else (None, 0)
        query = {"since": since} if since else {"count": 1}
        page = read("Trades", pair=pair, **query)
        if len(page[symbols[coin]]) == 1000:
            # Reset at the latest print instead of replaying a stale backlog.
            result["gap"] = True
            page = read("Trades", pair=pair, count=1)
        prints, cursor, gap = _prints(
            page[symbols[coin]], page["last"], previous, time.time()
        )
        if since and page["last"] < since:
            raise ValueError("regressing Kraken trade timestamp")
        result["trades"][coin] = prints
        result["cursors"][coin] = cursor
        result["gap"] |= gap

    for coin, pair in PAIRS.items():
        depth = read("Depth", pair=pair, count=100)[symbols[coin]]
        observed = time.time()
        result["books"][coin] = _book(depth, observed)
        result["observed"][coin] = observed

    status = read("SystemStatus")
    received = time.time()
    venue = datetime.fromisoformat(status["timestamp"])
    if (
        status["status"] != "online"
        or venue.tzinfo is None
        or not 0 <= received - venue.timestamp() <= 15
    ):
        raise ValueError("Kraken offline or stale status")
    if (
        time.monotonic() >= deadline
        or not 0 <= received - started <= 30
        or received - min(result["observed"].values()) > 10
        or int(received) // BAR * BAR != bar
    ):
        raise ValueError("stale Kraken snapshot or crossed a bar boundary")
    result.update(at=int(received), received_at=received, status_at=venue.timestamp())
    return result
