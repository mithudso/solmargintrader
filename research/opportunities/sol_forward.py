"""One manual Coinbase SOL-USD daily paper trial. No scheduling or orders.

Use freeze DIRECTORY once, refresh DIRECTORY periodically or after one year,
then explicitly final DIRECTORY and receipt DIRECTORY. A refresh rechecks the
entire frozen history, ignores today's open candle and stops at the registered
terminal close. Each accepted snapshot extends the previous CSV byte for byte.
The ledger selects the current snapshot by digest, including after a restart.
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

from . import forward, signals

DAY = 86400
BARS = 365
URL = "https://api.exchange.coinbase.com/products/SOL-USD/candles?granularity=86400"
HEADER = b"timestamp,open,high,low,close,volume\n"


def _get(url: str) -> list:
    req = Request(
        url, headers={"User-Agent": "Oraclebot-forward/1", "Accept": "application/json"}
    )
    with urlopen(req, timeout=15) as response:
        raw = response.read(1024 * 1024 + 1)
        if response.status != 200 or response.geturl() != url or len(raw) > 1024 * 1024:
            raise ValueError("invalid Coinbase response")
    return json.loads(raw)


def _page(url: str) -> dict[int, bytes]:
    rows = _get(url)
    if not isinstance(rows, list) or not 0 < len(rows) <= 400:
        raise ValueError("empty or invalid candle response")
    data = {}
    for row in rows:
        if (
            not isinstance(row, list)
            or len(row) != 6
            or not all(type(x) in (float, int) and math.isfinite(x) for x in row)
        ):
            raise ValueError("non-numeric or malformed candle")
        stamp, low, high, opening, close, volume = row
        if (
            type(stamp) is not int
            or stamp % DAY
            or stamp <= 0
            or stamp in data
            or not 0 < low <= min(opening, close) <= max(opening, close) <= high
            or volume < 0
        ):
            raise ValueError("invalid daily candle or duplicate")
        values = [stamp, *map(float, (opening, high, low, close, volume))]
        data[stamp] = (",".join(map(str, values)) + "\n").encode()
    return data


def _csv(first: int | None, stop: int) -> bytes:
    """Return [first,stop) in UTC. Check overlap even with exclusive-end providers."""
    if first is None:
        candles = _page(URL)
        if max(candles) > stop:
            raise ValueError("future candle")
        first = min(candles)
    else:
        candles = {}
        start = first
        while start < stop:
            end = min(start + 240 * DAY, stop)
            part = _page(f"{URL}&start={start}&end={end}")
            if any(t not in part for t in range(start, end, DAY)):
                raise ValueError("stale page or gap")
            for t, line in part.items():
                if t in candles and candles[t] != line:
                    raise ValueError("conflicting page overlap")
                if first <= t < stop:
                    candles[t] = line
            if end == stop:
                break
            start = end - DAY
    if first >= stop or any(t not in candles for t in range(first, stop, DAY)):
        raise ValueError("stale daily history or gap")
    return HEADER + b"".join(candles[t] for t in range(first, stop, DAY))


def _snapshot(folder: Path, raw: bytes) -> Path:
    path = folder / f"SOL-USD-{forward._sha(raw)}.csv"
    # Hard-link a complete temporary file exclusively. Never overwrite a
    # concurrent snapshot or a file left by an interrupted earlier refresh.
    with NamedTemporaryFile(dir=folder) as temp:
        temp.write(raw)
        temp.flush()
        try:
            path.hardlink_to(temp.name)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes() != raw:
                raise ValueError("conflicting snapshot") from None
    return path


def run(action: str, directory: Path) -> dict:
    folder = Path(directory).expanduser().resolve()
    if any((p / ".git").exists() for p in (folder, *folder.parents)):
        raise ValueError("choose a private trial directory outside git")
    ledger = folder / "paper.sqlite"
    if ledger.is_symlink():
        raise ValueError("symlinked trial ledger")
    today = int(time.time()) // DAY * DAY
    if action == "freeze":
        if ledger.exists():
            raise FileExistsError("already registered")
        raw = _csv(None, today)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        return forward.freeze(ledger, _snapshot(folder, raw), strategy=15, bars=BARS)
    if action == "receipt":
        return forward.receipt(ledger)
    if action not in {"refresh", "final"}:
        raise ValueError("unknown action")
    with closing(forward._connect(ledger, "ro")) as db:
        events, _ = forward._history(db)
    if events[-1]["kind"] == "final":
        raise ValueError("terminal evaluation already recorded")
    spec = events[0]["data"]
    source = events[-1]["data"]["source"]
    if (
        spec["strategy"] != signals.STRATEGIES[14]
        or spec["bars"] != BARS
        or spec["step"] != DAY
        or spec["first_open"] % DAY
    ):
        raise ValueError("wrong daily trial protocol")
    current = folder / f"SOL-USD-{source['sha256']}.csv"
    if current.is_symlink():
        raise ValueError("symlinked trial snapshot")
    old, frame = forward._read(current)
    if forward._source(old, frame) != source:
        raise ValueError("recorded snapshot changed")
    if action == "final":
        return forward.final(ledger, current)
    stop = min(today, spec["terminal_close"])
    if stop < source["last_open"] + DAY:
        raise ValueError("local clock precedes history")
    if stop > source["last_open"] + DAY:
        raw = _csv(int(frame.index[0].timestamp()), stop)
        if not raw.startswith(old):
            raise ValueError("Coinbase revised prior observations")
        current = _snapshot(folder, raw)
    return forward.record(ledger, current)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["freeze", "refresh", "final", "receipt"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                run(args.action, args.directory),
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
        )
    except (OSError, ValueError, OverflowError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
