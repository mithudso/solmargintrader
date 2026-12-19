"""Read finalized public Kraken hours for the BCH and LTC paper grid.

https://docs.kraken.com/api-reference/market-data/get-ohlc-data
https://docs.kraken.com/api-reference/market-data/get-server-time
"""

from __future__ import annotations

import json
import re
import time
from decimal import Decimal
from email.utils import parsedate_to_datetime
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from .kraken_grid_engine import SCALES

HOUR = 3600
SYMBOLS = {"BCH": "BCHUSD", "LTC": "XLTCZUSD"}
_PUBLIC = "https://api.kraken.com/0/public/"
_URLS = {
    "Time": _PUBLIC + "Time",
    **{coin: _PUBLIC + f"OHLC?pair={coin}USD&interval=60" for coin in SYMBOLS},
}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _read(key: str) -> dict:
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    with opener.open(_URLS[key], timeout=8) as response:
        raw = response.read(1_000_001)
        if response.status != 200 or len(raw) > 1_000_000:
            raise ValueError(f"invalid Kraken {key} response")
        stamp = parsedate_to_datetime(response.headers.get("Date", ""))
        if stamp.tzinfo is None or not -2 <= time.time() - stamp.timestamp() <= 15:
            raise ValueError(f"stale Kraken {key} response")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("error") != []:
        raise ValueError(f"Kraken {key} request rejected")
    if not isinstance(data.get("result"), dict):
        raise TypeError(f"missing Kraken {key} result")
    return data["result"]


def _units(value: str, scale: int) -> int:
    # A fractional tick must never become a fill through float rounding.
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{1,19}(?:\.[0-9]{1,18})?", value
    ):
        raise ValueError("invalid Kraken decimal")
    numerator, denominator = Decimal(value).as_integer_ratio()
    whole, remainder = divmod(numerator * scale, denominator)
    if remainder or whole >= 2**63:
        raise ValueError("Kraken candle outside the replay grid")
    return whole


def _closed(coin: str, page: dict, current: int) -> dict[int, list[int]]:
    symbol = SYMBOLS[coin]
    if set(page) != {symbol, "last"} or type(page["last"]) is not int:
        raise ValueError(f"unexpected Kraken {coin} pair or cursor")
    rows = page[symbol]
    if not isinstance(rows, list) or len(rows) < 2:
        raise ValueError(f"missing Kraken {coin} candle history")
    bars = {}
    previous = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != 8:
            raise ValueError(f"invalid Kraken {coin} candle")
        stamp, opening, high, low, close, _, volume, count = row
        if type(stamp) is not int or stamp % HOUR or not previous < stamp <= current:
            raise ValueError(f"invalid Kraken {coin} hourly clock")
        previous = stamp
        # Kraken always returns the uncommitted candle, even before its first fill.
        if stamp == current:
            continue
        quantity = _units(volume, 10**8)
        if type(count) is not int or count < 0 or bool(count) != bool(quantity):
            raise ValueError(f"invalid Kraken {coin} trade count or volume")
        if not count:
            continue  # A carried price is not a new observation.
        o, h, l, c = (_units(p, SCALES[coin]) for p in (opening, high, low, close))
        if not 0 < l <= min(o, c) <= max(o, c) <= h or h >= 2**63 // 20000:
            raise ValueError(f"invalid Kraken {coin} candle range")
        bars[stamp] = [o, h, l, c, quantity]
    if previous != current or rows[-2][0] != page["last"] or not bars:
        raise ValueError(f"stale or incomplete Kraken {coin} candle page")
    return bars


def fetch() -> dict[str, dict[int, list[int]]]:
    """Return closed hours in UTC seconds, integer ticks and 1e-8 coin units.

    Preserve gaps. A rejected read, rate limit or rollover invalidates this
    observation. The caller can try again at the next scheduled observation.
    """
    pages = {}
    for coin in SYMBOLS:
        pages[coin] = _read(coin)
        time.sleep(1)
    server = _read("Time").get("unixtime")
    if type(server) is not int or not -2 <= time.time() - server <= 15:
        raise ValueError("invalid Kraken server clock")
    current = server // HOUR * HOUR
    return {coin: _closed(coin, page, current) for coin, page in pages.items()}
