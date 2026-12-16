"""Read-only ZEC-USD touch imbalance study on the pinned Coinbase depth tape.

Every 40 seconds take the first received quote within two seconds. Forecast
the midpoint at 1, 5 and 30 seconds with the current midpoint and microprice.
For the 30-second endpoint compare long event markouts on strong bid pressure
with strong ask pressure. Both sides use the same delayed long fill policy.
These are conditional event means, never an account or compounded P&L.
"""

import hashlib
import io
import json
from collections import Counter
from pathlib import Path

import numpy as np

MANIFEST = (
    Path(__file__).resolve().parents[1]
    / "json/zec-granular-20261113.llms/manifest.json"
)
ARCHIVE = (
    Path.home()
    / ".local/state/solmargintrader/zec-granular-backtests-20261113/attempt-03"
)
NS = 1_000_000_000
QUANTITY = 0.1
HORIZONS = (1, 5, 30)


def _verified(directory, name, manifest):
    data = (directory / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["artifacts"][name]:
        raise ValueError(f"unverified ZEC archive artifact {name}")
    return data


def _cross(levels):
    """Average paid for the full quantity or no price if depth runs out."""
    cost = 0.0
    left = QUANTITY
    for price, size in levels:
        take = min(left, size)
        cost += take * price
        if size >= left:
            return float(cost / QUANTITY)
        left -= take
    return None


def _mean(items):
    return float(np.mean(items)) if items else None


def _score(times, books, info):
    if (
        times.ndim != 1
        or times.dtype != np.int64
        or not len(times)
        or len(times) != info["quote_samples"]
        or np.any(np.diff(times) <= 0)
        or times[0] < info["start_ns"]
        or times[-1] >= info["end_ns"]
        or books.shape != (len(times), 2, info["book_depth"], 2)
    ):
        raise ValueError("invalid depth tape clock or dimensions")
    price, size = books[..., 0], books[..., 1]
    if (
        not np.isfinite(books).all()
        or np.any(books < 0)
        or np.any((price == 0) != (size == 0))
        or np.any(price[:, :, 0] <= 0)
        or np.any(price[:, 0, 0] >= price[:, 1, 0])
    ):
        raise ValueError("invalid or crossed depth tape")
    for side, sign in enumerate((-1, 1)):
        p = price[:, side]
        if np.any((p[:, 1:] > 0) & ((p[:, :-1] == 0) | (sign * np.diff(p) <= 0))):
            raise ValueError("unordered depth levels")
    bid, ask = price[:, 0, 0], price[:, 1, 0]
    midpoint = (bid + ask) / 2
    qb, qa = size[:, 0, 0], size[:, 1, 0]
    imbalance = (qb - qa) / (qb + qa)
    micro = midpoint + imbalance * (ask - bid) / 2
    # Receipt time only. Disallow an intervening outage even if endpoints exist.
    breaks = np.r_[0, np.cumsum(np.diff(times) > 2 * NS)]
    groups = ("bid_heavy", "ask_heavy", "other")
    marks = {g: [] for g in groups}
    failures = {g: Counter() for g in groups}
    errors = {h: [] for h in HORIZONS}
    skipped = Counter()

    def observed(deadline):
        i = int(np.searchsorted(times, deadline))
        return i if i < len(times) and times[i] <= deadline + 2 * NS else None

    def continuous(i, j):
        return (
            j is not None
            and breaks[i] == breaks[j]
            and not any(a <= times[j] and b >= times[i] for a, b, _ in info["gaps"])
        )

    for clock in range(info["start_ns"], info["end_ns"] - 40 * NS + 1, 40 * NS):
        i = observed(clock)
        if i is None or not continuous(i, i):
            skipped["no_decision_quote"] += 1
            continue
        g = (
            "bid_heavy"
            if imbalance[i] >= 0.5
            else "ask_heavy"
            if imbalance[i] <= -0.5
            else "other"
        )
        for h in HORIZONS:
            j = observed(times[i] + h * NS)
            if continuous(i, j):
                errors[h].append(
                    [
                        1e4 * abs(midpoint[j] - v) / midpoint[i]
                        for v in (midpoint[i], micro[i])
                    ]
                )
        # Both legs have one second of latency after their scheduled decisions.
        entry = observed(times[i] + NS)
        if not continuous(i, entry):
            failures[g]["entry_gap"] += 1
            continue
        paid = _cross(books[entry, 1])
        if paid is None:
            failures[g]["insufficient_ask"] += 1
            continue
        exit_idx = observed(times[i] + 31 * NS)
        if not continuous(i, exit_idx):
            failures[g]["unresolved_exit_gap"] += 1
            continue
        received = _cross(books[exit_idx, 0])
        if received is None:
            failures[g]["unresolved_exit_depth"] += 1
            continue
        marks[g].append(received / paid)

    return {
        "decision_blocks": (info["end_ns"] - info["start_ns"]) // (40 * NS),
        "no_decision_quote": skipped["no_decision_quote"],
        "forecast_mae_bp": {
            str(h): {
                "n": len(rows),
                "mid": _mean([r[0] for r in rows]),
                "micro": _mean([r[1] for r in rows]),
            }
            for h, rows in errors.items()
        },
        "long_markouts": {
            g: {
                "completed": len(values),
                "excluded": dict(failures[g]),
                "gross_bp": _mean([1e4 * (v - 1) for v in values]),
                "net_bp_by_fee_per_side": {
                    str(fee): _mean(
                        [
                            1e4
                            * (
                                v
                                * (1 - fee / 1e4)
                                * 0.9998
                                / ((1 + fee / 1e4) * 1.0002)
                                - 1
                            )
                            for v in values
                        ]
                    )
                    for fee in (10, 25, 60)
                },
            }
            for g, values in marks.items()
        },
    }


def run(directory=ARCHIVE):
    """Use the original private archive, checking bytes against the tracked manifest."""
    directory = Path(directory)
    manifest = json.loads(MANIFEST.read_bytes())
    result = {
        "status": "missing_depth_archive",
        "venue": "Coinbase ZEC-USD",
        "wal_sha256": manifest["capture_sha256"],
        "tape_sha256": manifest["artifacts"]["tape.npz"],
    }
    if not directory.exists():
        return result
    info = json.loads(_verified(directory, "capture.json", manifest))
    if (
        info["tape_sha256"] != result["tape_sha256"]
        or info["wal_sha256"] != result["wal_sha256"]
    ):
        raise ValueError("inconsistent depth provenance")
    with np.load(
        io.BytesIO(_verified(directory, "tape.npz", manifest)), allow_pickle=False
    ) as tape:
        scores = _score(tape["quote_ns"], tape["books"], info)
    return {
        **result,
        **scores,
        "status": "exploratory",
        "quotes": info["quote_samples"],
        "quantity_zec": QUANTITY,
        "slippage_bp_per_side": 2,
        "latency_s": 1,
        "decision_stride_s": 40,
        "max_wait_s": 2,
        "imbalance_cutoff": 0.5,
        "start_ns": info["start_ns"],
        "end_ns": info["end_ns"],
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
