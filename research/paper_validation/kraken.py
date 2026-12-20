"""Offline Kraken paper evidence tests. The live walk is read only.

A continuously traded, independent control supplies the daily evidence.
At each UTC midnight observe the control after that open. Apply the screen
to the next six four-hour targets, starting at 04:00. Reprice the screened
wallet from scratch, including transitions to cash and its own fee tier.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from ..opportunities import kraken_turnover as k
from ..opportunities import kraken_walk as walk
from ..opportunities import kraken_walk_report as dashboard

DAY = 86400
BARS = DAY // walk.ex.BAR
RULES = k.CANDIDATES + k.CONTROLS
FILTERS = ("history_only", "positive", "without_best", "without_two")


def _utc(at: int) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat()


def _anchors(db: sqlite3.Connection, status: dict) -> list[dict]:
    """Match the dashboard's decision instants on the verified memory snapshot."""
    last = status["decision"]
    if last is None:
        return []
    anchors = []
    for i in range(dashboard.LOOKBACK + 1):
        day = last - i * DAY
        row = db.execute(
            "SELECT at,summary FROM observations WHERE decision=? AND at BETWEEN ? AND ?",
            (day, day, day + walk.DECISION_WINDOW),
        ).fetchone()
        if not row:
            break
        at, raw = row
        point = walk.unpack(raw)
        if (
            point["at"] != at
            or at > status["at"]
            or point["decision"] != day
            or any(point[x] != status[x] for x in ("gaps", "skipped"))
        ):
            break
        anchors.append(point["accounts"])
    return anchors


def forward(directory: Path) -> dict:
    """Copy one consistent image, then release the source before any verification."""
    path = directory / walk.DATABASE
    if directory.is_symlink() or path.is_symlink():
        raise ValueError("Expected the paper walk directory and regular ledger")
    with closing(sqlite3.connect(":memory:")) as snapshot:
        uri = path.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as source:
            source.backup(snapshot)
        proof = walk.verify(snapshot)
        _, status = walk.read(snapshot)
        anchors = _anchors(snapshot, status)
    fresh = dashboard._ready(status)
    rows = [
        dashboard._evidence(current, name, anchors, fresh)
        for name, current in status["accounts"].items()
    ]
    if len(rows) != proof["verified_accounts"]:
        raise ValueError("Account census changed")
    return {
        **proof,
        "observed_utc": _utc(status["at"]),
        "started_utc": _utc(status["started"]),
        "skipped": status["skipped"],
        "feed_ready": fresh,
        "matched_anchor_count": len(anchors),
        "accounts_with_fills_in_window": sum(r["fills"] > 0 for r in rows),
        "days_by_count": dict(Counter(str(r["days"]) for r in rows)),
        "verdicts": dict(Counter(r["label"] for r in rows)),
        "anchor_sha256": hashlib.sha256(walk.encode(anchors).encode()).hexdigest(),
    }


def _anchor(nav: float, filled: int) -> dict:
    # The historical study uses taker orders only.
    return {"control": {"nav": nav, "maker": 0, "taker": filled, "unpriced": []}}


def daily_masks(
    nav: np.ndarray, fills: np.ndarray, broken: np.ndarray
) -> dict[str, np.ndarray]:
    """One row per decision day. broken[d] concerns the day *ending* at d+1."""
    days = len(nav) - 1
    if (
        days < 1
        or len(fills) != days + 1
        or len(broken) != days
        or not np.isfinite(nav).all()
        or np.min(nav) < 0
        or fills.dtype.kind not in "iu"
        or np.any(fills < 0)
        or np.any(fills[1:] < fills[:-1])
        or broken.dtype.kind != "b"
    ):
        raise ValueError("Invalid daily control history")
    masks = {name: np.zeros(days, dtype=bool) for name in FILTERS}
    history = []
    for day in range(days):
        if day and broken[day - 1]:
            history.clear()
        point = _anchor(float(nav[day]), int(fills[day]))
        history.insert(0, point)
        del history[dashboard.LOOKBACK + 1 :]
        evidence = dashboard._evidence(point["control"], "control", history, True)
        if evidence["label"] == "Wait":
            continue
        masks["history_only"][day] = True
        for name, total in zip(FILTERS[1:], evidence["totals"], strict=True):
            masks[name][day] = total > 0
    return masks


def challenge(
    nav: np.ndarray, fills: np.ndarray, broken: np.ndarray, mask: np.ndarray
) -> dict:
    """Apply independent data faults only to genuine positive control windows."""
    failures = Counter({"stale": 0, "lost_continuity": 0, "no_activity": 0})
    for day in np.flatnonzero(mask):
        last_break = np.flatnonzero(broken[:day])
        start = max(
            day - dashboard.LOOKBACK, last_break[-1] + 1 if last_break.size else 0
        )
        points = [
            _anchor(float(nav[d]), int(fills[d])) for d in range(day, start - 1, -1)
        ]
        account = points[0]["control"]
        if (
            dashboard._evidence(account, "control", points, True)["label"]
            != "Positive after exclusions"
        ):
            raise ValueError("Evidence mask disagrees with the dashboard")
        # Freeze cumulative counts at the latest count. This retains lifetime
        # activity but removes every fill *inside* the evaluation window.
        idle = [_anchor(p["control"]["nav"], account["taker"]) for p in points]
        for name, history, fresh in (
            ("stale", points, False),
            ("lost_continuity", points[:1], True),
            ("no_activity", idle, True),
        ):
            if (
                dashboard._evidence(account, "control", history, fresh)["label"]
                != "Wait"
            ):
                failures[name] += 1
    if any(failures.values()):
        raise ValueError(f"Unexpected verdict on degraded evidence: {failures}")
    return {
        "challenged_positive_windows": int(mask.sum()),
        "unexpected_verdicts": dict(failures),
    }


def screened(target: np.ndarray, mask: np.ndarray) -> np.ndarray:
    if len(target) != BARS * len(mask) + 1 or mask.dtype.kind != "b":
        raise ValueError("Misaligned evidence and execution clocks")
    out = np.zeros_like(target)
    permit = np.repeat(mask, BARS)
    # Midnight's observation may first affect 04:00. The final scheduled
    # liquidation always wins, regardless of the remaining signal.
    out[1:] = np.where(permit[:, None], target[1:], 0)
    out[-1] = 0
    return out


def _marks(result: tuple) -> tuple[np.ndarray, np.ndarray]:
    stats, logs, trades = result
    nav = k.START * np.exp(np.r_[0.0, logs.cumsum()])
    if not np.isclose(nav[-1], stats["end"], atol=1e-7, rtol=0):
        raise ValueError("Daily control path failed terminal reconciliation")
    # The initial anchor is flat, before the first open. The next anchor
    # includes all prior fills plus the 00:00 trades at the new boundary.
    hours = [t["hour"] for t in trades]
    fills = np.searchsorted(hours, np.arange(len(nav)) * 24, side="right")
    fills[0] = 0
    return nav, fills


def _daily(result: tuple) -> np.ndarray:
    nav, _ = _marks(result)
    return np.diff(np.rint(nav * k.SCALE).astype(np.int64))


def paired(trial: np.ndarray, control: np.ndarray) -> dict:
    """Conditional sensitivity to the observed sequence of marked P&L."""
    # Match calendar days including inactivity and use the original turnover
    # study's circular block size. Do not select a winner using these bounds.
    if trial.shape != control.shape or trial.ndim != 1 or not len(trial):
        raise ValueError("A common daily calendar is required")
    delta = (trial - control) / k.SCALE
    days = len(delta)
    width = 14
    count, tail = divmod(days, width)
    blocks = np.cumsum([np.roll(delta, -i) for i in range(width)], axis=0)
    draws = np.random.default_rng(18122026).integers(0, days, (9999, count + 1))
    simulated = blocks[-1, draws[:, :count]].sum(axis=1)
    if tail:
        simulated += blocks[tail - 1, draws[:, -1]]
    return {
        "delta_usd_per_day": float(delta.mean()),
        "middle_95pct_usd_per_day": np.quantile(
            simulated / days, [0.025, 0.975]
        ).tolist(),
    }


def metrics(result: tuple, enabled: int) -> dict:
    stats = result[0]
    changes = _daily(result)
    ordered = np.sort(changes)[::-1]
    days = len(changes)
    net = int(changes.sum()) / k.SCALE
    return {
        "enabled_days": enabled,
        "skipped_days": days - enabled,
        "net_usd": net,
        "mean_usd_per_day": net / days,
        "without_best_mean_usd": float(ordered[1:].mean()) / k.SCALE,
        "without_two_mean_usd": float(ordered[2:].mean()) / k.SCALE,
        "without_two_net_usd": int(ordered[2:].sum()) / k.SCALE,
        **{
            key: stats[key]
            for key in (
                "end",
                "return_pct",
                "drawdown_pct",
                "fills",
                "fees",
                "execution",
                "tiers",
            )
        },
    }


def hindsight(
    prices: np.ndarray, target: np.ndarray, rule: str, slip: int, changes: np.ndarray
) -> dict:
    """Stress the original path's two best UTC days. Never use this to signal."""
    if len(changes) < 2 or len(prices) != len(changes) * BARS + 1:
        raise ValueError("Expected original daily changes and a liquidation open")
    # Rank only once. A tied zero day on an inactive account is still a day.
    days = np.sort(np.argsort(-changes, kind="stable")[:2])
    if not np.isfinite(prices[days * BARS]).all():
        raise ValueError("No executable midnight exit for hindsight stress")
    skip = np.zeros(len(prices), dtype=bool)
    for day in days:
        skip[day * BARS : (day + 1) * BARS] = True
    weights = target.copy()
    weights[skip] = 0
    stats, _, fills = k.replay(prices, weights, rule, slip=slip)
    # Do not silently treat a rejected dust exit as flat.
    inventory = np.zeros_like(prices, dtype=np.int64)
    for fill in fills:
        i = fill["hour"] * 3600 // walk.ex.BAR
        j = k.COINS.index(fill["asset"])
        inventory[i, j] += fill["lots"] if fill["side"] == "buy" else -fill["lots"]
    if np.any(inventory.cumsum(axis=0)[skip]):
        raise ValueError("Nonzero exposure during a forced cash interval")
    start = pd.Timestamp(k.WINDOWS["evaluation"][0], tz="UTC")
    net = stats["end"] - k.START
    arithmetic = int(changes.sum() - changes[days].sum()) / k.SCALE
    return {
        "cash_days_utc": [
            (start + pd.Timedelta(days=int(day))).date().isoformat() for day in days
        ],
        "original_day_net_usd": (changes[days] / k.SCALE).tolist(),
        "arithmetic_net_usd": arithmetic,
        "net_usd": net,
        "mean_usd_per_day": net / len(changes),
        "delta_vs_arithmetic_usd": net - arithmetic,
        **{
            field: stats[field]
            for field in ("end", "fills", "fees", "execution", "tiers")
        },
    }


def _study(
    prices: np.ndarray, target: np.ndarray, rule: str, slip: int, broken: np.ndarray
) -> dict:
    baseline = k.replay(prices, target, rule, slip=slip)
    nav, fills = _marks(baseline)
    masks = daily_masks(nav, fills, broken)
    control = metrics(baseline, len(broken))
    control["hindsight_cash"] = hindsight(prices, target, rule, slip, _daily(baseline))
    outcomes = {"unfiltered": control}
    marked = {}
    for key, mask in masks.items():
        weights = screened(target, mask)
        trial = k.replay(prices, weights, rule, slip=slip)
        marked[key] = _daily(trial)
        row = metrics(trial, int(mask.sum()))
        row["hindsight_cash"] = hindsight(prices, weights, rule, slip, marked[key])
        row["paired_delta_usd_per_day"] = (
            row["mean_usd_per_day"] - control["mean_usd_per_day"]
        )
        if key == "without_two":
            row["data_quality"] = challenge(nav, fills, broken, mask)
        outcomes[key] = row
    outcomes["without_two"]["paired_vs_history_only"] = paired(
        marked["without_two"], marked["history_only"]
    )
    return outcomes


def historical(archive: Path) -> dict:
    opens, closes, receipt = k.inputs(archive)
    start, end = k.WINDOWS["evaluation"]
    span = opens.index.slice_indexer(start, end)
    frame = opens.iloc[span]
    prices = frame.to_numpy()
    late = frame.index.isin(pd.to_datetime(receipt["late_hours"], utc=True))
    # A late first print is a data-quality break for evidence. The reference
    # execution still uses the recorded price and skips bars with no print.
    unreliable = late | frame.isna().any(axis=1).to_numpy()
    if unreliable[0] or unreliable[-1]:
        raise ValueError("Unavailable boundary price")
    broken = unreliable[1:].reshape(-1, BARS).any(axis=1)
    # Both intervals adjacent to an unusable midnight must be excluded.
    broken |= unreliable[:-1:BARS]
    plans = {rule: k.plan(closes, rule)[span] for rule in RULES}
    reference = json.loads(k.OUTPUT.read_text())["scenarios"]["evaluation"]
    scenarios = {}
    for slip in (5, 20):
        rows = {
            rule: _study(prices, plan, rule, slip, broken)
            for rule, plan in plans.items()
        }
        if slip == 5:
            for rule, row in rows.items():
                for field in ("end", "fees", "fills"):
                    if abs(row["unfiltered"][field] - reference[rule][field]) > 1e-5:
                        raise ValueError(f"{rule} reference {field} changed")
        scenarios[str(slip)] = rows
    return {
        "archive_sha256": k.ARCHIVE_SHA,
        "start_utc": start,
        "terminal_liquidation_utc": end,
        "days": len(broken),
        "broken_intervals_ending_utc": [
            v.isoformat() for v in frame.index[BARS::BARS][broken]
        ],
        "initial_usd_per_account": k.START,
        "cash_net_usd": 0,
        "coins": k.COINS,
        "candidate_rules": k.CANDIDATES,
        "control_rules": k.CONTROLS,
        "per_side_slip_bp": scenarios,
    }


def run(archive: Path, directory: Path) -> dict:
    return {
        "version": "1.1.0",
        "delta": "Add a hindsight cash replay alongside arithmetic trimming.",
        "method": {
            "historical": "Retrospective Kraken Pro spot. Dynamic December 18 taker schedule. Both slippage scenarios recompute evidence and execution separately.",
            "gate": "Each midnight use only the continuously running reference wallet's earlier marked NAV changes through that open. Require a fill inside the window. Apply the mask to the next six opens starting 04:00 UTC, selling when disabled.",
            "history_only": "Matched history and activity, without a profit requirement.",
            "positive": "History plus positive prior net.",
            "without_best": "History plus positive prior net excluding the best day.",
            "without_two": "History plus positive prior net excluding the best two days.",
            "minimum_days": dashboard.MIN_DAYS,
            "maximum_days": dashboard.LOOKBACK,
            "denominators": "All UTC days including skips and transition costs. Without-best means remove days from realized daily changes and reduce the denominator accordingly. The controlled result is a new fee-aware simulation.",
            "hindsight_cash": "Noncausal sensitivity only. Choose the original account's two highest marked daily dollar changes once, earliest UTC day first on ties. Force cash at each selected 00:00 UTC open until the next 00:00 UTC open. Preserve the original signals and independent evidence masks. Replay all 716 days from $2,500 with fresh holdings, sizing, fee tiers and slippage. Pay for required sales and reentries. Adjacent exclusions share a single flat interval. The final open always liquidates. Replay net minus arithmetic net captures the path change including boundary costs.",
            "paired_vs_history_only": "Difference between the strict two-exclusion strategy and the same activity and history requirements alone. Resample daily differences in circular 14-day blocks, 9999 draws with seed 18122026. Individual descriptive ranges condition on realized fees and positions. No correction for strategy selection.",
            "data_quality": "Count verdicts other than Wait after marking each originally positive control window stale, breaking continuity at its latest point or removing all in-window fills. These are fault injections.",
            "limitations": "The archive and rules were examined previously. BTC, ETH and SOL are a retrospectively selected universe. Omitted and delisted markets were not represented, so selection and survivorship bias remain possible. Historical marks use four-hour openings with terminal liquidation. The forward dashboard uses sampled exit values and separate execution assumptions. No maker fill, app waiver or funded execution is inferred.",
        },
        "historical": k.tidy(historical(archive)),
        "forward_snapshot": forward(directory),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--state", type=Path, default=walk.HOME)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    text = json.dumps(
        run(args.archive, args.state), allow_nan=False, indent=2, sort_keys=True
    )
    if args.output:
        with os.fdopen(
            os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as f:
            f.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
