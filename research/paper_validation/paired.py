"""Report the frozen 3 s and 6 s rules on the very same oracle impulses.

Never align on outcomes. Each rule sees only the forecast at its own clock.
Cash earns zero per missed opportunity. The return of a nonexistent trade is
undefined. Positive-wait training summaries are benchmarks, never selectors.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

HOUR = 3_600_000
CUT = int(pd.Timestamp("2026-12-20T17:50Z").timestamp() * 1000)
KEY = ["period", "symbol", "at", "received", "sign", "bp"]
SCREENS = (
    "all",
    "joint",
    "robust",
    "rank",
    "early_bust",
    "touch_even",
    "mfe_bp",
    "remaining_sec",
    "net",
)
COSTS = ("net", "net_slip", "net_fast", "net_slow")
COINS = ("BTC", "ETH", "SOL", "ZEC")
REFERENCE = {"historical": 3234, "later": 174, "pilot": 17, "forward": 19}


def select(data):
    """Use strictly pre-decision measurements even for a hit right on the cutoff."""
    active = ~data.retracedBefore
    keep = {key: data["keep_" + key] for key in SCREENS}
    return {
        "cash": pd.Series(False, index=data.index),
        **keep,
        "unresolved": active,
        "unresolved_short_wait": active & keep["remaining_sec"],
        "unresolved_short_wait_joint": active & keep["remaining_sec"] & keep["joint"],
    }


def match(rows):
    """Reject duplicate decisions. Preserve unmatched records in the audit count."""
    if not rows:
        raise ValueError("No observations")
    d = pd.DataFrame(rows)
    flags = [
        "retracedBefore",
        "censored",
        "touch_even",
        *["keep_" + k for k in SCREENS],
    ]
    if any(d[k].dtype != bool for k in flags):
        raise ValueError("Missing or nonboolean decision flag")
    numeric = [
        "at",
        "received",
        "sign",
        "bp",
        "observation",
        "decision",
        "decision_at",
        "entry_at",
        "eligible_close_at",
        "close_at",
        "remaining_sec",
        "active_mean",
        "active_median",
        "pred_remaining_sec",
        "mean_remaining_sec",
        "pred_joint",
        "pred_early_bust",
        "mean_early_bust",
        "early_bust",
        "bust",
        "withoutBest",
        *COSTS,
    ]
    if not np.isfinite(d[numeric].to_numpy(dtype=float)).all():
        raise ValueError("Missing or nonfinite measurement")
    if d.duplicated(["symbol", "at", "observation"]).any():
        raise ValueError("Duplicate decision")
    valid = (
        d.period.isin([*REFERENCE, "fresh"])
        & d.symbol.isin(COINS)
        & d.sign.isin([-1, 1])
        & (d.bp >= 3 - 1e-9)
        & d.observation.isin([3, 6])
        & (d.decision == d.received + d.observation * 1000)
        & (d.decision_at < d.decision)
        & (d.entry_at >= d.decision + 2000)
        & (d.eligible_close_at == d.entry_at + 15000)
        & (d.close_at >= d.eligible_close_at + 2000)
        & d.remaining_sec.between(0, 30)
        & (~d.censored | d.remaining_sec.eq(30))
        & (~d.retracedBefore | d.remaining_sec.eq(0))
        & d.bust.isin([0, 1])
        & d.early_bust.isin([0, 1])
        & (d.net.eq(-100) == d.bust)
        & d[list(COSTS)].ge(-100).all(axis=1)
        & d.keep_all
        & (d.keep_joint == d.pred_joint.gt(0))
        & (d.keep_robust == (d.keep_joint & d.withoutBest.gt(0) & ~d.retracedBefore))
    )
    if not valid.all():
        raise ValueError("Bad timing, flag or payout")
    groups = [
        d[d.observation == sec].set_index(KEY, drop=False).sort_index()
        for sec in (3, 6)
    ]
    common = groups[0].index.intersection(groups[1].index)
    audit = {
        str(sec): {"available": len(g), "unmatched": len(g) - len(common)}
        for sec, g in zip((3, 6), groups)
    }
    a, b = (g.loc[common].reset_index(drop=True) for g in groups)
    return a, b, audit


def average(x):
    return float(np.mean(x)) if len(x) else None


def policy(d, take):
    r = d.loc[take]
    net = np.sort(r.net.to_numpy())
    return {
        "entries": len(r),
        "per_signal": float(net.sum() / len(d)),
        "per_trade": average(net),
        "median": float(np.median(net)) if len(net) else None,
        "win_share": average(net > 0),
        "bust_share": average(r.bust),
        "without_best": average(net[:-1]),
        "without_two": average(net[:-2]),
        "stress_without_two": average(np.sort(r.net_slip.to_numpy())[:-2]),
        **{k: average(r[k]) for k in COSTS[1:]},
    }


def wait_scores(d):
    out = {"n": len(d), "capped_misses": int(d.censored.sum())}
    for col in (
        "pred_remaining_sec",
        "mean_remaining_sec",
        "active_mean",
        "active_median",
    ):
        err = d[col] - d.remaining_sec
        out[col] = {"mae": average(err.abs()), "mse": average(err**2)}
    return out


def clock(d):
    active = d[~d.retracedBefore]
    touches = d[d.touch_even]
    return {
        "wait_all": wait_scores(d),
        "wait_unresolved": wait_scores(active),
        "hits_at_cutoff": int(active.remaining_sec.eq(0).sum()),
        "positive_wait_diagnostic": wait_scores(active[active.remaining_sec > 0]),
        "early_bust_brier": {
            k: average((d[k] - d.early_bust) ** 2)
            for k in ("pred_early_bust", "mean_early_bust")
        },
        "cleared_cost": len(touches),
        "closed_positive_after_clear": int(touches.net.gt(0).sum()),
        "policies": {k: policy(d, v) for k, v in select(d).items()},
        "by_asset": {k: average(d.loc[d.symbol == k, "net"]) for k in COINS},
        "by_impulse": {
            label: average(d.loc[d.sign == s, "net"])
            for s, label in [(1, "up"), (-1, "down")]
        },
    }


def block_sensitivity(at, delta, hours):
    """Resample UTC blocks together across assets. A descriptive interval only."""
    totals = delta.groupby(at // (hours * HOUR)).agg(["sum", "size"]).to_numpy()
    if len(totals) < 2:
        return None
    rng = np.random.default_rng(20261220)
    sample = totals[rng.integers(0, len(totals), size=(10000, len(totals)))].sum(axis=1)
    bounds = np.percentile(sample[:, 0] / sample[:, 1], (2.5, 97.5))
    return {"blocks": len(totals), "hours": hours, "interval": bounds.tolist()}


def cohort(a, b, *, bootstrap=False):
    if not a[KEY].equals(b[KEY]):
        raise ValueError("Unmatched clock observations")
    if a.empty:
        return {"pairs": 0}
    diff = b.net - a.net
    masks_a, masks_b = select(a), select(b)
    result = {
        "pairs": len(a),
        "3": clock(a),
        "6": clock(b),
        "six_minus_three": average(diff),
        "wins_ties_losses": [int(t.sum()) for t in (diff > 0, diff == 0, diff < 0)],
        "difference_per_signal": {
            name: average(b.net.where(masks_b[name], 0) - a.net.where(masks_a[name], 0))
            for name in masks_a
        },
    }
    if bootstrap:
        result["resampled"] = [block_sensitivity(a["at"], diff, h) for h in (1, 4)]
    return result


def fresh_windows(at):
    # Preserve the running clock, including its cooldown, across the split.
    # Isolate earlier triggers whose reserved path could enter the final interval.
    return {
        "earlier_hour": at + 60_000 < CUT,
        "boundary": (at < CUT) & (at + 60_000 >= CUT),
        "prospective": at >= CUT,
    }


def report(rows):
    a, b, audit = match(rows)
    ref = a.period.ne("fresh")
    if a[ref].period.value_counts().to_dict() != REFERENCE:
        raise ValueError("Incomplete paired reference")
    if (
        not a.loc[~ref, "at"]
        .between(CUT - 50 * 60000, CUT + 9 * 60000, inclusive="left")
        .all()
    ):
        raise ValueError("Fresh trigger outside reserved window")
    groups = {"reference": ref, **{k: a.period.eq(k) for k in REFERENCE}}
    if any(r["period"] == "fresh" for r in rows):
        groups.update({k: ~ref & mask for k, mask in fresh_windows(a["at"]).items()})
    return {
        "audit": audit,
        "units": "percent of one stake, clocks in seconds, no compounding",
        "design": "Paired within complete paths. A hit on the decision boundary is unknown at decision. Positive-wait-only diagnostics exclude those hits retrospectively.",
        "cohorts": {
            k: cohort(a[m], b[m], bootstrap=k == "reference") for k, m in groups.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    raw = args.input.read_bytes()
    result = report([json.loads(line) for line in gzip.decompress(raw).splitlines()])
    result["input_sha256"] = hashlib.sha256(raw).hexdigest()
    body = json.dumps(result, allow_nan=False, indent=2) + "\n"
    if args.output:
        with os.fdopen(
            os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as file:
            file.write(body)
    else:
        print(body, end="")


if __name__ == "__main__":
    main()
