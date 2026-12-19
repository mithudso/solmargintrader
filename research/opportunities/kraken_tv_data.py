"""Daily Kraken USD bars from the pinned hourly archive. Never forward fill."""

from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

import numpy as np

from . import kraken_grid_engine as engine
from . import kraken_grid_plan as plan

START = 1640995200
SPLIT = (date(2025, 1, 1) - date(2022, 1, 1)).days


def aggregate(prices: np.ndarray, scale: int) -> np.ndarray:
    blocks = prices.reshape(-1, 24, 5)
    daily = []
    for block in blocks:
        rows = block[block[:, 0] > 0]
        if not len(rows):
            raise ValueError("missing full day")
        daily.append(
            [
                rows[0, 0],
                rows[:, 1].max(),
                rows[:, 2].min(),
                rows[-1, 3],
                rows[:, 4].sum(),
            ]
        )
    return np.array(daily) / [scale, scale, scale, scale, 1e8]


def prepare(archive: Path, dest: Path) -> None:
    prices = [engine.tape(archive, w) for w in plan.WINDOWS]
    payload = {}
    for coin, scale in engine.SCALES.items():
        data = aggregate(np.concatenate([p[coin] for p in prices]), scale)
        payload[coin] = [
            [START + i * 86400, *row.tolist()] for i, row in enumerate(data)
        ]
    dest.write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False))


def feeds(archive: Path, python: Path, folder: Path) -> None:
    """Supply matching UTC timeframes for same-market data requests."""
    history = [engine.tape(archive, w) for w in plan.WINDOWS]
    folder.mkdir(exist_ok=True)
    for coin, scale in engine.SCALES.items():
        data = np.concatenate([h[coin] for h in history])
        rows = [
            [START + i * 3600, *v.tolist()]
            for i, v in enumerate(data / [scale, scale, scale, scale, 1e8])
            if v[0] > 0
        ]
        subprocess.run(
            [
                str(python),
                "-I",
                "-B",
                str(Path(__file__).with_name("kraken_tv_pyne.py")),
                "--build",
                str(folder),
                coin,
                str(SPLIT),
            ],
            input=json.dumps(rows),
            text=True,
            check=True,
        )
