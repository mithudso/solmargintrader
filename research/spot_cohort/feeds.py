"""Read-only BTC-USD captures with native source and receipt clocks."""
from __future__ import annotations

import base64
import os
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from research.validation.journal import canonical, decode, sha256, utc_ms
from research.validation.replay import EvidenceError, number

VENUE = "coinbase-advanced"
MARKET = "BTC-USD"
COINBASE = "https://api.coinbase.com/api/v3/brokerage"
PRODUCT = f"{COINBASE}/market/products/{MARKET}"
BOOK = f"{COINBASE}/market/product_book?product_id={MARKET}&limit=1"
REFERENCE = "https://www.bitstamp.net/api/v2/order_book/btcusd/?group=1"
TIME = f"{COINBASE}/time"
FEE = f"{COINBASE}/transaction_summary?product_type=SPOT"
HOUR = 3600
BYTE_LIMIT = 4_000_000


@dataclass(frozen=True)
class Capture:
    """One request/receipt interval and its exact response body."""
    source: str
    sent_ms: int
    seen_ms: int
    body: bytes

    def body_object(self) -> dict[str, Any]:
        value = decode(self.body.decode())
        if not isinstance(value, dict):
            raise EvidenceError("provider response must be an object")
        return value

    def envelope(self) -> bytes:
        return encode({"source": self.source, "sent_ms": self.sent_ms, "seen_ms": self.seen_ms,
                       "body_base64": base64.b64encode(self.body).decode()})


def encode(value: Any) -> bytes:
    return (canonical(value) + "\n").encode()


def write_once(path: Path, data: bytes) -> None:
    """Publish complete bytes atomically, allowing only byte-identical retries."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    draft = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(draft, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise EvidenceError(f"previously published evidence differs at {path}") from None
        parent_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
    finally:
        draft.unlink(missing_ok=True)


def store(root: Path, capture: Capture) -> str:
    data = capture.envelope()
    digest = sha256(data)
    write_once(root / "sources" / f"{digest}.json", data)
    return digest


def get(source: str) -> Capture:
    allowed = (PRODUCT, BOOK, REFERENCE, TIME)
    if source not in allowed and not source.startswith(f"{PRODUCT}/candles?"):
        raise EvidenceError("unexpected provider endpoint")
    start = utc_ms()
    request = Request(source, headers={"Accept": "application/json", "Cache-Control": "no-cache",
                                       "User-Agent": "SolMarginTrader-spot-research/1.0"})
    with urlopen(request, timeout=8) as response:
        if response.geturl() != source or response.status != 200:
            raise EvidenceError("unexpected provider HTTP response")
        body = response.read(BYTE_LIMIT + 1)
    end = utc_ms()
    if end < start or len(body) > BYTE_LIMIT:
        raise EvidenceError("invalid provider clock or response size")
    return Capture(source, start, end, body)


def fee_read() -> Capture:
    """Use the official CLI credentials without persisting account totals."""
    start = utc_ms()
    projection = "{fee_tier:{taker_fee_rate:.fee_tier.taker_fee_rate},has_cost_plus_commission,goods_and_services_tax}"
    completed = subprocess.run(["coinbase", "fees", "product_type==SPOT", "--jq", projection],
                               capture_output=True, check=False, timeout=15)
    if completed.returncode:
        raise EvidenceError("authenticated Coinbase spot fee read failed")
    capture = Capture(FEE, start, utc_ms(), completed.stdout)
    fee_bps(capture)
    return capture


def fee_bps(capture: Capture) -> str:
    """Convert fractional rate to basis points and refuse known special charges."""
    data = capture.body_object()
    tier = data.get("fee_tier")
    if not isinstance(tier, dict) or data.get("has_cost_plus_commission") is True:
        raise EvidenceError("spot fee tier cannot be modeled as a flat taker rate")
    tax = data.get("goods_and_services_tax")
    if tax and (not isinstance(tax, dict) or number(tax.get("rate"), "tax") != 0):
        raise EvidenceError("spot fee evidence reports additional tax")
    return format(number(tier.get("taker_fee_rate"), "taker fee fraction", maximum="0.1") * 10_000, "f")


def rules(capture: Capture) -> dict[str, str]:
    d = capture.body_object()
    flags = ("trading_disabled", "cancel_only", "limit_only", "post_only", "auction_mode", "is_disabled")
    if (d.get("product_id"), d.get("product_type"), str(d.get("status")).lower()) != (MARKET, "SPOT", "online"):
        raise EvidenceError("product is not the registered online native spot pair")
    if any(d.get(key) is not False for key in flags):
        raise EvidenceError("product cannot support marketable simulation under current venue rules")
    out = {key: format(number(d.get(provider), key, minimum="0.000000000001"), "f")
           for key, provider in {"price_tick": "price_increment", "size_step": "base_increment",
                                 "cash_step": "quote_increment", "min_notional": "quote_min_size"}.items()}
    if number(d.get("base_min_size"), "base minimum") != number(out["size_step"], "size step"):
        raise EvidenceError("product requires a separate minimum base size")
    return out


def timestamp(value: Any) -> int:
    if not isinstance(value, str):
        raise EvidenceError("missing Coinbase book timestamp")
    at = datetime.fromisoformat(value)
    if at.utcoffset() != UTC.utcoffset(at):
        raise EvidenceError("book timestamp must be UTC")
    delta = at - datetime(1970, 1, 1, tzinfo=UTC)
    return delta // timedelta(milliseconds=1)


def clock_bound(capture: Capture) -> int:
    value = capture.body_object().get("epochMillis")
    if not isinstance(value, str) or not value.isdigit():
        raise EvidenceError("missing Coinbase server epoch milliseconds")
    venue = int(value)
    return max(abs(venue - capture.sent_ms), abs(capture.seen_ms - venue))


def candle_capture(getter, end_sec: int, count: int) -> tuple[Capture, list[dict]]:
    start_sec = end_sec - count * HOUR
    query = urlencode({"start": start_sec, "end": end_sec, "limit": count + 1, "granularity": "ONE_HOUR"})
    capture = getter(f"{PRODUCT}/candles?{query}")
    rows = capture.body_object().get("candles")
    if not isinstance(rows, list):
        raise EvidenceError("missing Coinbase candle rows")
    selected = {}
    for row in rows:
        raw = row.get("start")
        if not isinstance(raw, str) or not raw.isdigit():
            raise EvidenceError("invalid Coinbase candle timestamp")
        t = int(raw)
        if start_sec <= t < end_sec:
            if t in selected:
                raise EvidenceError("duplicate historic candle")
            values = {key: number(row.get(key), key) for key in ("open", "high", "low", "close", "volume")}
            o, h, low, close = (values[k] for k in ("open", "high", "low", "close"))
            if min(o, low, close) <= 0 or h < max(o, close) or low > min(o, close):
                raise EvidenceError("invalid Coinbase candle geometry")
            selected[t] = {"timestamp": t, **values}
    if set(selected) != set(range(start_sec, end_sec, HOUR)) or end_sec * 1000 > capture.seen_ms:
        raise EvidenceError("missing or unfinished hourly candle")
    return capture, [selected[t] for t in sorted(selected)]
