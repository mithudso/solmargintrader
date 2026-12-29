"""Daily strategy inventory, offline study and forward paper selection."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path

from . import bars, gum, market, ranking, signals, study

VERSION = "2.4.0"


def quotes():
    result = {}
    with ThreadPoolExecutor(max_workers=len(market.SYMBOLS) + 1) as pool:
        futures = {s: pool.submit(market.snapshot, s) for s in market.SYMBOLS}
        catalog = pool.submit(gum.snapshots)
        for symbol, future in futures.items():
            try:
                result[symbol] = future.result()
            except (ValueError, OSError):
                continue
        try:
            result.update(catalog.result())
        except (ValueError, OSError):
            pass
    return result


def history(now, symbols=ranking.SYMBOLS + bars.PEERS):
    data = {}
    for sym in symbols:
        try:
            data[sym] = bars.history(sym, now)
        except (ValueError, OSError):
            continue
    return data


def _perps(symbol, rows):
    node = shutil.which("node")
    if not node:
        raise ValueError("Node required for the board strategy inventory")
    # Node resolves the module URL but preserves the argument as given.
    # Match both paths for the CLI guard under a symlinked temporary root.
    collector = Path(__file__).with_name("perps_daily.mjs").resolve(strict=True)
    run = subprocess.run(
        [node, str(collector)],
        input=json.dumps({"symbol": symbol, "rows": rows}, allow_nan=False),
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    return json.loads(run.stdout)


def collect(symbol, rows, peers, *, focus=None):
    directions = {}
    if focus is None or focus.startswith("perps."):
        directions.update(_perps(symbol, rows))
    if focus is None or focus.startswith(("core.", "tv.")):
        from . import library

        directions.update(library.collect(symbol, rows, peers=peers))
    if focus is None or focus.startswith("sniper."):
        from . import sniper_daily

        directions.update(sniper_daily.collect(symbol, rows, peers))
    if focus and focus != "rotation.breakout":
        return directions
    # Only extract price directions. The study prices every entry
    # independently using the captured terms from its own venue.
    events = []
    rates = (
        {"funding_bps": 0, "taker_bps": 1}
        if symbol in gum.SYMBOLS
        else {"long_bps": 0, "short_bps": 0}
    )
    signals.evaluate(symbol, rows, **rates, directions=events)
    directions["rotation.breakout"] = {
        "title": "Rotation breakout",
        "rule": "Close above the prior 20 highs or below the prior 20 lows with the negative oscillator gate for shorts.",
        "target": events,
    }
    return directions


def measure(symbol, data, snap, *, contexts=False):
    rows = data[symbol]
    directions = collect(symbol, rows, data)
    return study.evaluate(
        symbol, rows, snap, directions, btc_rows=data["BTC"] if contexts else None
    )


def encode(data):
    return json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":"))


def capture():
    now = int(time.time())
    data = history(now)
    rates = quotes()
    if set(rates) != set(ranking.SYMBOLS) or set(data) != set(
        ranking.SYMBOLS + bars.PEERS
    ):
        raise ValueError("incomplete market or peer data")
    finished = int(time.time())
    if now // bars.DAY != finished // bars.DAY or any(
        not 0 <= finished - q["at"] <= market.MAX_AGE for q in rates.values()
    ):
        raise ValueError("stale study snapshot")
    return {"version": VERSION, "at": finished, "history": data, "quotes": rates}


def run(inputs):
    # The previous capture uses identical candles and venue terms. Recompute
    # all plans from those inputs, never import prior approval decisions.
    if inputs["version"] not in ("2.0.0", "2.1.0", "2.2.0", "2.3.0", VERSION):
        raise ValueError("study version mismatch")
    data = {s: [bars.Bar(*r) for r in rows] for s, rows in inputs["history"].items()}
    expected = (inputs["at"] // bars.DAY - 1) * bars.DAY
    for sym in ranking.SYMBOLS + bars.PEERS:
        rows = data[sym]
        if (
            not rows
            or rows[0].time != bars.start_for(sym)
            or rows[-1].time != expected
            or any(b.time - a.time != bars.DAY for a, b in pairwise(rows))
        ):
            raise ValueError("incomplete study history")
    results = {}
    for sym in ranking.SYMBOLS:
        q = inputs["quotes"][sym]
        if not 0 <= inputs["at"] - q["at"] <= market.MAX_AGE:
            raise ValueError("stale scenario")
        result = measure(sym, data, q)
        results[sym] = result
        print(
            sym,
            len(result["strategies"]),
            result["unique"],
            result["trials"],
            len(result["approved"]),
            "approved",
            flush=True,
        )
    return {
        "version": VERSION,
        "at": inputs["at"],
        "input_sha256": hashlib.sha256(encode(inputs).encode()).hexdigest(),
        "markets": results,
    }


def main():
    from .study_report import render

    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--replay", type=Path, help="Reuse a previous inputs.json, offline"
    )
    args = parser.parse_args()
    data = json.loads(args.replay.read_text()) if args.replay else capture()
    folder = args.output
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    (folder / "inputs.json").write_text(encode(data))
    report = run(data)
    (folder / "study.json").write_text(encode(report))
    (folder / "report.html").write_text(render(report))
    print("Input digest", report["input_sha256"])


if __name__ == "__main__":
    main()
