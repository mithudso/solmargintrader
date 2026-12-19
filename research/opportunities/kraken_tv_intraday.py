"""Build same-market Kraken request feeds without interpolating missing minutes."""

import csv
import sys
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

STEPS = (1, 3, 5, 10, 14, 15, 25, 30)
START = 1640995200


def aggregate(rows, writers, days):
    """Use the first and last observed trade within each UTC bucket."""
    active = {}
    last = START - 60
    for line in rows:
        t = int(line[0])
        if t >= START + days * 86400:
            break
        if t <= last or t % 60:
            raise ValueError("out of order minute")
        last = t
        o, h, l, c, v = map(float, line[1:6])
        for period, write in writers.items():
            stamp = t - (t % 86400) % (period * 60)
            block = active.get(period)
            if not block or block[0] != stamp:
                if block:
                    write(block)
                active[period] = [stamp, o, h, l, c, v]
            else:
                block[2] = max(h, block[2])
                block[3] = min(l, block[3])
                block[4] = c
                block[5] += v
    for step, block in active.items():
        writers[step](block)


def build(root, coin, days, steps=STEPS):
    from pynecore.core.ohlcv import OHLCVWriter
    from pynecore.core.syminfo import SymInfo
    from pynecore.types.ohlcv import OHLCV

    info = SymInfo.load_toml(root / "feeds" / f"{days}_{coin}_60.toml")
    writers = {}
    with ExitStack() as stack:
        for period in steps:
            path = root / "feeds" / f"{days}_{coin}_{period}.ohlcv"
            w = stack.enter_context(
                OHLCVWriter(
                    path,
                    str(period),
                    minmove=1,
                    pricescale=info.pricescale,
                    truncate=True,
                )
            )
            stack.enter_context(w.batched())
            replace(info, period=str(period)).save_toml(path.with_suffix(".toml"))
            writers[period] = lambda row, w=w: w.write(OHLCV(1000 * row[0], *row[1:]))
        with (root / "minutes" / f"{coin}.csv").open() as source:
            aggregate(csv.reader(source), writers, days)
    print("Built", coin, days, flush=True)


if __name__ == "__main__":
    build(
        Path(sys.argv[1]),
        sys.argv[2],
        int(sys.argv[3]),
        tuple(map(int, sys.argv[4:])) or STEPS,
    )
