"""Pinned Kraken hourly candles and an offline C++17 kernel for the grid experiment."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

from . import kraken_data
from . import kraken_grid_plan as plan

KERNEL = Path(__file__).with_name("kraken_grid_kernel.cpp")
SCALES = {c: 10 ** len(t.tick_usd.split(".")[1]) for c, t in plan.TERMS.items()}
VARIANTS = {
    "reference",
    "inventory",
    "trend",
    "combined",
    "volatility",
    "pool",
    "cash",
    "specialist",
}


def tape(path: Path, window: str) -> dict[str, np.ndarray]:
    """Validate fixed members and retain missing hours explicitly."""
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != plan.ARCHIVE_SHA:
            raise ValueError("unexpected Kraken hourly archive")
    source = kraken_data.SOURCES
    pins = {
        **json.loads(source.read_bytes()),
        **json.loads(source.with_name("btc_filter_sources.json").read_bytes()),
    }
    start, end = plan.WINDOWS[window]
    clock = pd.date_range(start, end, freq="h", inclusive="left", tz="UTC")
    result = {}
    with ZipFile(path) as z:
        for coin, scale in SCALES.items():
            name = ("XBT" if coin == "BTC" else coin) + "USD_60.csv"
            raw = kraken_data.checked(z.read("kraken-2026q3/" + name), pins[name])
            frame = pd.read_csv(
                io.BytesIO(raw), header=None, float_precision="round_trip"
            )
            frame.index = pd.to_datetime(frame.pop(0), unit="s", utc=True)
            if (
                not frame.index.is_monotonic_increasing
                or not frame.index.is_unique
                or not frame.index.equals(frame.index.floor("h"))
            ):
                raise ValueError(f"bad clock for {coin}")
            bars = frame.loc[clock[0] : clock[-1]]
            if (
                not np.isfinite(bars.values).all()
                or (bars <= 0).any().any()
                or (bars[2] < bars[[1, 4]].max(axis=1)).any()
                or (bars[3] > bars[[1, 4]].min(axis=1)).any()
            ):
                raise ValueError(f"invalid OHLCVT for {coin}")
            values = bars.reindex(clock, fill_value=0).iloc[:, :5].to_numpy(dtype=float)
            values[:, :4] *= scale
            if not np.allclose(
                values[:, :4], np.rint(values[:, :4]), atol=1e-6, rtol=0
            ):
                raise ValueError(f"price outside tick grid for {coin}")
            # Archive volumes are floating sums of 8-decimal trades.
            values[:, 4] *= 10**8
            result[coin] = np.rint(values).astype(np.int64)
    return result


def compile_engine(dest: Path) -> Path:
    exe = dest / "grid"
    subprocess.run(
        ["c++", "-std=c++17", "-O3", "-Wall", "-Wextra", str(KERNEL), "-o", str(exe)],
        check=True,
    )
    return exe


def encode(dest: Path, bars: dict[str, np.ndarray]) -> Path:
    data = dest / "hours"
    tiers = plan.manifest()["tiers"]
    n = len(next(iter(bars.values())))
    with data.open("w") as f:
        print(n, len(bars), len(tiers), file=f)
        for row in tiers:
            held = row["eligible_assets_usd"]
            print(
                row["prior_volume_usd"] * 10000,
                -1 if held is None else held * 10000,
                row["maker_bp"],
                file=f,
            )
        for coin, prices in bars.items():
            terms = plan.TERMS[coin]
            if prices.shape != (n, 5) or prices.dtype != np.int64:
                raise ValueError("expected aligned integer candles")
            print(
                coin,
                SCALES[coin],
                round(float(terms.min_base) * 10**8),
                10**terms.cost_decimals,
                file=f,
            )
            np.savetxt(f, prices, fmt="%d")
    return data


def simulate(
    exe: Path,
    data: Path,
    coins: list[str],
    cases: list[dict],
    dest: Path,
    workers: int = 1,
    *,
    warmup: int = 0,
) -> tuple[list[dict], list[Path]]:
    """Start flat, optionally seeding indicators and marks from 168 previous bars.

    Log offsets and 24-hour marks start at the first tradable hour. A partial
    last day contributes one final mark, so daily[-1] is the current equity.
    """
    if type(warmup) is not int or warmup not in (0, 168):
        raise ValueError("warmup must be 0 or 168 hours")
    args = [str(warmup)] if warmup else []
    if warmup:
        with data.open() as stream:
            if int(stream.readline().split()[0]) <= warmup:
                raise ValueError("warmup must leave at least one trading hour")

    def batch(worker: int) -> tuple[Path, Path]:
        specs = dest / f"{worker}.spec"
        fills = dest / f"{worker}.fills"
        result = dest / f"{worker}.rows"
        with specs.open("w") as f:
            for c in cases[worker::workers]:
                if c["forced_exit"] or (
                    c["strategy"] != "cash"
                    and (not c["post_only"] or c["order_type"] != "limit")
                ):
                    raise ValueError("maker-only contract changed")
                variant = c.get("variant", "reference")
                reserve = c["reserve_usd"]
                if variant not in VARIANTS:
                    raise ValueError(f"unknown grid variant {variant!r}")
                if (
                    c["initial_usd"] != plan.INITIAL_USD
                    or not 0 <= reserve <= plan.INITIAL_USD
                    or int(reserve) != reserve
                ):
                    raise ValueError("invalid reserve or initial capital")
                ids = [coins.index(a) for a in c["assets"].split("+") if a]
                print(
                    c["case_id"],
                    variant if "variant" in c else "legacy",
                    int(reserve),
                    c["slots_per_pair"],
                    c["spacing_bp"] or 0,
                    c["target_bp"] or 0,
                    c["strict_through_bp"] or 0,
                    c["max_original_leg_pct"] or 0,
                    c["pair_volume_cap_bp"] or 0,
                    len(ids),
                    *ids,
                    file=f,
                )
        with result.open("w") as out:
            subprocess.run([exe, data, specs, fills, *args], check=True, stdout=out)
        return result, fills

    outputs = {}
    logs = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for file, fills in pool.map(batch, range(min(workers, len(cases)))):
            logs.append(fills)
            with file.open() as f:
                for line in f:
                    r = json.loads(line)
                    if r["case_id"] in outputs:
                        raise ValueError("duplicate account")
                    outputs[r["case_id"]] = r
    if len(outputs) != len(cases):
        raise ValueError("incomplete batch")
    return [{**c, **outputs[c["case_id"]]} for c in cases], logs
