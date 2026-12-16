"""Separate Coinbase spot venue. Overlapping dates are not independent trials."""

import hashlib
import json

import pandas as pd

from .frontier import ASSETS, daily
from .replay import validate
from .spot_check import fetch


def run():
    dates = pd.date_range(
        "2021-01-01", "2026-01-01", inclusive="left", freq="D", tz="UTC"
    )
    receipts = {}
    frames = {
        a: fetch(
            a, dates[dates >= "2021-06-20"] if a == "SOL" else dates, receipts=receipts
        )
        for a in ASSETS
    }
    for frame in frames.values():
        validate(frame)
    scores = daily(frames)
    scores["sha256"] = {
        a: hashlib.sha256(f.to_csv().encode()).hexdigest() for a, f in frames.items()
    }
    scores["pages"] = receipts
    return scores


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
