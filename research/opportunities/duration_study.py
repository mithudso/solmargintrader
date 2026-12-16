"""Daily rule 15 holding limits, using already inspected public histories."""

import numpy as np
import pandas as pd

from .__main__ import histories
from .paired_study import DRAWS, SEED, bands, omit_best
from .replay import Costs, replay
from .signals import STRATEGIES, exposure
from .validation import metrics

LIMITS = (5, 8, 10, 12, 15, 20, 30)
BLOCK = 60


def _row(path, cap, cost):
    values = metrics(path)
    return {
        "limit_days": cap,
        "one_way_bp": cost,
        "omit_two_recompounded_pct": round(omit_best(path), 6),
        **{
            k: round(float(v), 6)
            for k, v in values.items()
            if k
            in (
                "net_pct",
                "max_drawdown_pct",
                "worst_365d_pct",
                "episodes",
                "without_two_best_pp",
                "mean_weight",
                "traded_initial_capital",
            )
        },
    }


def run():
    histories_out = []
    for source, asset, frame in histories():
        if frame.index[1] - frame.index[0] != pd.Timedelta(days=1):
            continue
        target = exposure(frame)[STRATEGIES[14]]
        rows, effects, comparisons = [], [], []
        for multiple in (1, 2, 3):
            costs = Costs(25 * multiple, 2 * multiple)
            base = replay(frame, target, costs=costs)
            rows.append(_row(base, None, 27 * multiple))
            for days in LIMITS:
                path = replay(
                    frame, target, policy="time", level=days / 12, costs=costs
                )
                row = _row(path, days, 27 * multiple)
                delta = np.diff(np.log(path.equity / base.equity), prepend=0) * 10000
                row["paired_log_bp_per_day"] = round(float(delta.mean()), 6)
                effects.append(delta)
                rows.append(row)
                comparisons.append(row)
        for row, interval in zip(
            comparisons, bands(np.column_stack(effects), BLOCK), strict=True
        ):
            row["local_95_log_bp_per_day"] = interval.round(6).tolist()
        histories_out.append(
            {
                "source": source,
                "asset": asset,
                "first": frame.index[0].isoformat(),
                "last": frame.index[-1].isoformat(),
                "bars": len(frame),
                "rows": rows,
            }
        )
    return {
        "status": "exploratory",
        "seed": SEED,
        "draws": DRAWS,
        "block_days": BLOCK,
        "histories": histories_out,
    }
