"""Historical spot comparison only. Public Coinbase candles, no account or trial data."""

import hashlib
import json
import time
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from .breakout_study import timing
from .paired_study import bands, omit_best
from .replay import Costs, replay, validate
from .signals import STRATEGIES, exposure
from .validation import metrics


def fetch(asset, index, *, receipts=None):
    step = int((index[1] - index[0]).total_seconds())
    rows = {}
    for offset in range(0, len(index), 290):
        page = index[offset : offset + 290]
        url = (
            f"https://api.exchange.coinbase.com/products/{asset}-USD/candles"
            f"?granularity={step}&start={page[0].isoformat()[:19]}Z&end={page[-1].isoformat()[:19]}Z"
        )
        for attempt in range(3):
            try:
                with urlopen(
                    Request(
                        url, headers={"User-Agent": "solmargintrader-research/1.0"}
                    ),
                    timeout=20,
                ) as response:
                    raw = response.read()
                    data = json.loads(raw)
                    if receipts is not None:
                        receipts[url] = hashlib.sha256(raw).hexdigest()
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
        for ts, *values in data:
            stamp = pd.Timestamp(ts, unit="s", tz="UTC")
            if stamp in page:
                if stamp in rows:
                    raise ValueError("duplicate candle")
                rows[stamp] = values
        time.sleep(0.15)
    return pd.DataFrame.from_dict(
        rows, orient="index", columns=["low", "high", "open", "close", "volume"]
    ).reindex(index)


def samples():
    for asset, start, end, freq in [
        ("SOL", "2021-08-01", "2023-08-01", "D"),
        ("ZEC", "2022-01-01", "2023-01-01", "h"),
    ]:
        index = pd.date_range(start, end, freq=freq, tz="UTC", inclusive="left")
        frame = fetch(asset, index)
        if asset == "ZEC":
            frame["btc_close"] = fetch("BTC", index).close
        validate(frame)
        if (
            asset == "ZEC"
            and not (np.isfinite(frame.btc_close) & frame.btc_close.gt(0)).all()
        ):
            raise ValueError("invalid BTC reference")
        yield asset, frame


def compare(asset, frame):
    sol = asset == "SOL"
    signal = exposure(frame)[STRATEGIES[14 if sol else 1]]
    base = signal if sol else timing(frame, signal, 0, 0)
    candidate = base if sol else timing(frame, signal, 0, 2)
    rows = []
    differences = []
    for rate in (27, 54, 81):
        costs = Costs(rate - 2, 2)
        original = replay(frame, base, costs=costs)
        paths = {
            "original": original,
            "candidate": replay(
                frame, candidate, policy="time" if sol else "opposite", costs=costs
            ),
            "passive": replay(frame, pd.Series(1.0, index=frame.index), costs=costs),
        }
        if sol:
            paths["scaled"] = replay(frame, base * 0.74, costs=costs)
        for name, path in paths.items():
            m = metrics(path)
            row = {
                "bp": rate,
                "policy": name,
                "episodes": m["episodes"],
                "net": m["net_pct"],
                "drawdown": m["max_drawdown_pct"],
                "exposure": 100 * m["mean_weight"],
                "omit_two": omit_best(path),
            }
            rows.append(row)
            if name == "candidate":
                differences.append(
                    np.diff(np.log(path.equity / original.equity), prepend=0) * 10000
                )
    for row, bounds in zip(
        [r for r in rows if r["policy"] == "candidate"],
        bands(np.column_stack(differences), 60 if sol else 168),
        strict=True,
    ):
        row["interval"] = bounds.round(5).tolist()
    return {
        "asset": asset,
        "start": str(frame.index[0]),
        "end": str(frame.index[-1]),
        "bars": len(frame),
        "sha256": hashlib.sha256(frame.to_csv().encode()).hexdigest(),
        "rows": [
            {
                k: round(float(v), 5) if isinstance(v, (float, np.floating)) else v
                for k, v in r.items()
            }
            for r in rows
        ],
    }


def run():
    results = [compare(asset, frame) for asset, frame in samples()]
    if {item["asset"] for item in results} != {"SOL", "ZEC"}:
        raise ValueError("incomplete spot coverage")
    return results


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
