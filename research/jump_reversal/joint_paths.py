"""Paper targets for the same oracle jumps observed after three or six seconds.

Only replay.FEATURES are forecast inputs. The duration describes the oracle path
independently of a simulated trade, while excursions stop at the first absorbing
barrier or scheduled close. Timestamps are UTC milliseconds. Observation,
remaining_sec and seconds_to_bust are durations in seconds.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from . import path_stress, replay

# Give quiet assets the same columns as an active one.
_COLUMNS = (
    "symbol",
    "observation",
    "at",
    "prev_at",
    "received",
    "decision",
    "decision_at",
    "decision_price",
    "start",
    "price",
    *replay.FEATURES,
    "scaled",
    "period",
    "hour",
    "entry_at",
    "eligible_close_at",
    "close_at",
    "entry",
    "exit_mark",
    "mark_bp",
    "bust",
    "net",
    "trend",
    "retraced",
    "slow",
    "longer",
    *path_stress._COLUMNS,
    "early_bust",
    "remaining_sec",
    "censored",
)


def _remaining(receipts, prices, i, decision, sign):
    """Restricted wait to the first half retracement, observed by receipt time."""
    end = receipts.searchsorted(decision + 30_000, side="right")
    halfway = (prices[i - 1] + prices[i]) / 2
    hits = np.flatnonzero(sign * (prices[i:end] - halfway) <= 0)
    if not hits.size:
        return 30.0, True
    elapsed = receipts[i + hits[0]] - decision
    return max(0.0, elapsed / 1000), False


def _later(times, receipts, prices, events):
    """Re-observe original eligible jumps at six seconds, with an independent fill."""
    good = (receipts >= times) & (receipts - times <= 1000)
    adjacent = good[:-1] & good[1:] & (np.diff(times) <= 1000)
    seg = np.r_[0, np.cumsum(~adjacent)]
    rows = []
    for row in events.to_dict("records"):
        i = times.searchsorted(row["at"])
        decision = row["received"] + 6000
        # The first quote received exactly at the cutoff is still unavailable.
        k, j = receipts.searchsorted([decision - 1000, decision]) - 1
        if k < i or decision - 1000 - times[k] > 1000 or decision - times[j] > 1000:
            continue
        sign = row["sign"]
        path = sign * (prices[i : j + 1] / prices[i] - 1) * 10000
        row.update(
            decision=decision,
            decision_at=times[j],
            decision_price=prices[j],
            progress=path[-1],
            retreat=path.max() - path[-1],
            last_second=sign * (prices[j] / prices[k] - 1) * 10000,
        )
        outcomes = replay._outcomes(times, prices, seg, i, row)
        if outcomes is not None:
            rows.append({**row, **outcomes})
    return pd.DataFrame(rows)


def build(root: Path, symbol: str, end_hour: str, observation: int = 3) -> pd.DataFrame:
    """Read a recorded oracle stream and label nonoverlapping, complete jumps.

    The three-second cohort is the original replay. Rechecking at six seconds
    keeps its trigger times and cooldowns and again requires fresh observations.
    Liquidation up to and including entry + 15 s is an early bust. The ordinary
    bust target continues through the delayed exit two seconds later.
    """
    if observation not in (3, 6):
        raise ValueError("Observation must be three or six seconds")
    rows = np.fromiter(
        path_stress._marks(root, symbol, end_hour),
        dtype=[("e", "i8"), ("r", "i8"), ("p", "f8")],
    )
    times, receipts, prices = (rows[k].copy() for k in ("e", "r", "p"))
    events, _ = replay.build_events(times, receipts, prices)
    if observation == 6 and not events.empty:
        events = _later(times, receipts, prices, events)
    output = []
    hurdle = path_stress.breakeven_bp()
    for event in events.itertuples(index=False):
        index = times.searchsorted(event.at)
        remaining, censored = _remaining(
            receipts, prices, index, event.decision, event.sign
        )
        stress = dict(
            zip(
                path_stress._COLUMNS,
                path_stress._labels(times, prices, event),
                strict=True,
            )
        )
        # This study requires clearing the hurdle. Treat rounding at the
        # threshold as equality, unlike the inclusive touch in the older replay.
        stress["touch_even"] = stress["mfe_bp"] > hurdle + 1e-9
        output.append(
            {
                **event._asdict(),
                **stress,
                "symbol": symbol,
                "observation": observation,
                "eligible_close_at": event.entry_at + 15_000,
                "early_bust": int(stress["seconds_to_bust"] <= 15.0),
                "remaining_sec": remaining,
                "censored": censored,
            }
        )
    return pd.DataFrame(output, columns=_COLUMNS)
