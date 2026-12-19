"""Worker for the pinned PyneCore community collection. Run via kraken_tv_study.

A fresh child process isolates each chart's Pine state. The parent receives
only the signal at each close. No broker connection or external data feeds.
"""

from __future__ import annotations

import json
import math
import os
import re
import signal
import sys
from pathlib import Path

TICKS = {
    "ADA": 6,
    "BCH": 2,
    "BTC": 1,
    "DOT": 4,
    "ETH": 2,
    "LINK": 5,
    "LTC": 2,
    "SOL": 2,
    "XRP": 5,
    "ZEC": 2,
}
PAIRS = (("buy", "sell"), ("long", "short"), ("bull", "bear"), ("bullish", "bearish"))


def number(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (ValueError, TypeError, OverflowError):
        return None


class Plots:
    """Lock the first usable signal as it appears, without looking at returns."""

    def __init__(self):
        self.events = None
        self.line = None
        self.series = {}
        self.held = False
        self.rule = ""

    def update(self, plots):
        if not self.events and self.line is None:
            names = {re.sub("[^a-z]", "", str(k).lower()): k for k in plots}
            for a, b in PAIRS:
                for suffix in ("", "signal", "signals", "entry"):
                    if a + suffix in names and b + suffix in names:
                        buy, sell = names[a + suffix], names[b + suffix]
                        self.events = buy, sell
                        self.rule = f"Hold from nonzero {buy!r} until nonzero {sell!r}. Sell has priority."
                        break
                if self.events:
                    break
        if self.events:
            a, b = self.events
            if number(plots.get(b)):
                self.held = False
            elif number(plots.get(a)):
                self.held = True
            return self.held
        for key in list(plots) if self.line is None else [self.line]:
            value = number(plots.get(key))
            buf = self.series.setdefault(key, [])
            if value is None:
                buf.clear()
                continue
            buf.append(value)
            if len(buf) > 20:
                buf.pop(0)
            if len(buf) == 20:
                if self.line is None:
                    if min(buf) == max(buf):
                        continue
                    self.line = key
                    self.rule = f"Long when {key!r} exceeds its trailing 20-day mean. Flat otherwise."
                return value > math.fsum(buf) / 20
        return False


def symbol(coin):
    from pynecore.core.syminfo import SymInfo

    scale = 10 ** TICKS[coin]
    return SymInfo(
        prefix="KRAKEN",
        ticker=coin + "USD",
        currency="USD",
        basecurrency=coin,
        description=coin,
        period="1D",
        type="crypto",
        mintick=1 / scale,
        pricescale=scale,
        pointvalue=1.0,
        mincontract=1e-8,
        timezone="UTC",
        volumetype="base",
        opening_hours=[],
        session_starts=[],
        session_ends=[],
    )


PERIODS = (
    "60",
    "120",
    "180",
    "240",
    "360",
    "480",
    "720",
    "1D",
    "2D",
    "3D",
    "4D",
    "5D",
    "6D",
    "7D",
    "1W",
    "1M",
    "3M",
    "12M",
)
MINUTES = ("1", "3", "5", "10", "14", "15", "25", "30")
RETRY_SECONDS = 900


def make_feeds(folder, coin, split):
    from dataclasses import replace

    from pynecore.core.aggregator import aggregate_ohlcv
    from pynecore.core.ohlcv import OHLCVWriter
    from pynecore.types.ohlcv import OHLCV

    info = symbol(coin)
    data = json.load(sys.stdin)
    for size in ((data[-1][0] - 1640995200) // 86400 + 1, split):
        if size == split and coin != "BTC":
            continue
        base = folder / f"{size}_{coin}_60.ohlcv"
        with (
            OHLCVWriter(
                base, "60", minmove=1, pricescale=info.pricescale, truncate=True
            ) as f,
            f.batched(),
        ):
            for t, *values in data:
                if t >= 1640995200 + size * 86400:
                    break
                f.write(OHLCV(t * 1000, *values))
        for tf in PERIODS:
            path = folder / f"{size}_{coin}_{tf}.ohlcv"
            if tf != "60":
                aggregate_ohlcv(
                    base, path, tf, sym_type="crypto", source_tf="60", prefix="KRAKEN"
                )
            replace(info, period=tf).save_toml(path.with_suffix(".toml"))


def chart(path, rows, coin):
    from pynecore.core.script_runner import ScriptRunner
    from pynecore.lib import strategy
    from pynecore.types.ohlcv import OHLCV

    info = symbol(coin)
    secondary = {}
    if len(sys.argv) >= 3:
        for tf in PERIODS + MINUTES if len(sys.argv) == 4 else PERIODS:
            feed = Path(sys.argv[2]) / f"{len(rows)}_{coin}_{tf}.ohlcv"
            if not feed.exists():
                continue
            secondary[f"KRAKEN:{coin}USD:{tf}"] = feed
            if tf in {"1D", "1W", "1M"}:
                secondary[f"KRAKEN:{coin}USD:{tf[1:]}"] = feed
    candles = [OHLCV(t * 1000, *bar) for t, *bar in rows]
    runner = ScriptRunner(
        path,
        candles,
        info,
        last_bar_index=len(rows) - 1,
        last_bar_time=candles[-1].timestamp,
        security_data=secondary,
    )
    intent = path.name.startswith("strategy_")
    plots = Plots()
    target = []
    for i, row in enumerate(runner.run_iter()):
        if row[0].timestamp != candles[i].timestamp or (len(row) == 3) != intent:
            raise ValueError("misaligned output")
        if intent:
            position = number(strategy.position_size())
            if position is None:
                raise ValueError("nonfinite position")
            active = position > 0
        else:
            active = plots.update(row[1])
        target.append("1" if active else "0")
    if len(target) != len(rows):
        raise ValueError("missing bars")
    if not intent and not plots.rule:
        return {"reason": "No eligible paired signals or varying 20-day numeric plot"}
    rule = (
        "Mirror a positive strategy position at close. Flat on short or zero."
        if intent
        else plots.rule
    )
    return {"target": "".join(target), "rule": rule}


def run_one(path, rows, coin):
    read, write = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(read)
        # Some scripts emit chart alerts. Keep them off the result channel.
        os.dup2(2, 1)
        seconds = 240 if len(sys.argv) == 4 else 60
        signal.alarm(RETRY_SECONDS if sys.argv[-1] == "--retry" else seconds)
        try:
            value = chart(path, rows, coin)
        except Exception as exc:
            if isinstance(exc, PermissionError):
                import logging

                logger = logging.getLogger(__name__)
                logger.exception("Chart worker permission error")
            error = " ".join(str(exc).replace(str(path.parent), "scripts").split())
            value = {"reason": type(exc).__name__ + " " + error[:230]}
        os.write(write, json.dumps(value).encode())
        os.close(write)
        raise SystemExit(0)
    os.close(write)
    with os.fdopen(read) as stream:
        value = stream.read()
    _, status = os.waitpid(child, 0)
    if status or not value:
        return {"reason": f"Isolated worker exited with status {status}"}
    return json.loads(value)


def main():
    from importlib.metadata import version

    if (
        version("pynesys-pynecore") != "6.12.1"
        or os.getenv("PYNE_SAVE_SCRIPT_TOML") != "0"
    ):
        raise RuntimeError("Wrong PyneCore runtime or writable configuration")
    # Amortize the imports, then fork before importing any chart.
    import pynecore.core.script_runner  # noqa: F401
    from pynecore.lib import strategy  # noqa: F401

    root = Path(sys.argv[1])
    sys.path.append(str(root))
    jobs = json.loads(sys.stdin.readline())
    data = json.loads(sys.stdin.readline())
    for name, coin, length in jobs:
        path = root / name
        result = run_one(path, data[coin][:length], coin)
        print(
            json.dumps(dict(file=name, coin=coin, length=length, **result)), flush=True
        )


if __name__ == "__main__":
    if sys.argv[1] == "--build":
        make_feeds(Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
    else:
        main()
