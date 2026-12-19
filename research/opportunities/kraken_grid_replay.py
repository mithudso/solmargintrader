"""Run, freeze and review the offline maker grid. No connection to forward accounts."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import shutil
import tempfile
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from backtester.core.trial_ledger import TrialLedger

from . import kraken_grid_engine as engine
from . import kraken_grid_plan as plan
from . import kraken_grid_screen as metrics
from .kraken_grid_report import render

START = plan.INITIAL_USD


def sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(path: Path, data: object) -> None:
    with path.open("x") as handle:
        json.dump(data, handle, indent=2, allow_nan=False)
        handle.write("\n")


def table(path: Path, rows: list[dict]) -> None:
    with path.open("x", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def score(rows: list[dict]) -> dict[str, list[float]]:
    """Year boundaries preserve holdings and peaks. Only the two windows reset."""
    daily = {}
    for r in rows:
        values = r.pop("daily")
        daily[r["case_id"]] = values
        start, end = (
            date.fromisoformat(r["start_utc"]),
            date.fromisoformat(r["end_exclusive_utc"]),
        )
        days = (end - start).days
        if (
            len(values) != days
            or sum(r["tier_hours"]) != days * 24
            or min(values) <= 0
            or not np.isfinite(values).all()
        ):
            raise ValueError("incomplete account path")
        prior = START
        years = []
        for year in range(start.year, end.year + 1):
            i = (min(date(year + 1, 1, 1), end) - start).days
            if date(year, 1, 1) >= end:
                break
            mark = values[i - 1]
            years.append(100 * (mark / prior - 1))
            prior = mark
        value = values[-1]
        unrealized = r["inventory_usd"] - r["open_cost_usd"]
        if abs(value - START - r["realized_usd"] - unrealized) > 1e-6:
            raise ValueError("unreconciled inventory")
        r.update(
            stale_end=bool(r["stale_end"]),
            equity_usd=value,
            return_pct=100 * (value / START - 1),
            haircut_usd=value - 0.01 * r["inventory_usd"],
            unrealized_usd=unrealized,
            positive_years=sum(x > 0 for x in years),
            year_returns_pct=years,
            fills_per_day=r["fills"] / days,
            cycles_per_day=r["cycles"] / days,
            markout_bp=r["markout_bp"] if r["markout_count"] else None,
            effective_maker_bp=10000 * r["fees_usd"] / r["turnover_usd"]
            if r["turnover_usd"]
            else None,
            peak_tier=max(i + 1 for i, n in enumerate(r["tier_hours"]) if n),
            tier_days=[h / 24 for h in r["tier_hours"]],
        )
    return daily


def register(
    ledger: TrialLedger, rows: list[dict], daily: dict[str, list[float]]
) -> None:
    for r in rows:
        values = np.array([START, *daily[r["case_id"]]])
        returns = values[1:] / values[:-1] - 1
        config = {
            "case_id": r["case_id"],
            "study": "kraken_post_only_grid",
            "v": plan.VERSION,
        }
        window = {
            "start": r["start_utc"],
            "end_exclusive": r["end_exclusive_utc"],
            "interval": "daily",
        }
        if np.ptp(returns) > 0:
            _, added = ledger.record(
                config, data_window=window, cost_scenario=r["model"], returns=returns
            )
        else:
            _, added = ledger.record_unscored(
                config,
                data_window=window,
                cost_scenario=r["model"],
                note="Constant return path",
            )
        if not added:
            raise ValueError("duplicate trial")


def prioritized(cases: list[dict], picks: list[str]) -> tuple[list[dict], list[dict]]:
    # Process frozen picks plus adjacent cells and controls ahead of diagnostics.
    wanted = set()
    for key in picks:
        name, g, t = key.split("-")
        i, j = plan.SPACING_BP.index(int(g[1:])), plan.TARGET_BP.index(int(t[1:]))
        for a, x in enumerate(plan.SPACING_BP):
            for b, y in enumerate(plan.TARGET_BP):
                if abs(i - a) + abs(j - b) <= 1:
                    wanted.add((name, x, y))
    first, rest = [], []
    for r in cases:
        match = (r["universe"], r["spacing_bp"], r["target_bp"]) in wanted
        (first if picks and (r["strategy"] != "grid" or match) else rest).append(r)
    return first, rest


def replay(archive: Path, out: Path, workers: int) -> None:
    from .kraken_grid_audit import audit

    out.mkdir(parents=True, exist_ok=False)
    cases = list(plan.cases())
    coverage = plan.coverage(archive)
    table(out / "registration.csv", cases)
    save(
        out / "protocol.json",
        {
            "plan": plan.manifest(),
            "coverage": coverage,
            "registered_at": datetime.now(UTC).isoformat(),
            "registration_sha256": sha(out / "registration.csv"),
            "sources": {
                p.name: sha(p)
                for p in [
                    *sorted(Path(__file__).parent.glob("kraken_grid_*.py")),
                    engine.KERNEL,
                ]
            },
        },
    )
    ledger = TrialLedger.open(out / "trials.jsonl", "kraken-grid-hourly-1")
    all_rows = []
    diagnostics = {}
    frozen = []
    freeze_hash = ""
    with tempfile.TemporaryDirectory() as root:
        exe = engine.compile_engine(Path(root))
        for window in ("development", "evaluation"):
            if window == "evaluation" and sha(out / "freeze.json") != freeze_hash:
                raise ValueError("development lock changed")
            subset = [r for r in cases if r["window"] == window]
            bars = engine.tape(archive, window)
            data = engine.encode(Path(root), bars)
            rows = []
            files = []
            print(window, "registered", len(subset), flush=True)
            for batch, group in enumerate(prioritized(subset, frozen)):
                if not group:
                    continue
                dest = Path(root) / f"{window}-{batch}"
                dest.mkdir()
                result, logs = engine.simulate(
                    exe, data, list(bars), group, dest, workers
                )
                rows.extend(result)
                files.extend(logs)
            daily = score(rows)
            print(
                window,
                "simulated",
                len(rows),
                "checking",
                sum(r["fills"] for r in rows),
                "fills",
                flush=True,
            )
            verified = audit(rows, bars, files)
            register(ledger, rows, daily)
            with gzip.open(out / f"{window}-fills.txt.gz", "wb", compresslevel=3) as f:
                for path in files:
                    with path.open("rb") as src:
                        shutil.copyfileobj(src, f)
            with gzip.open(out / f"{window}-daily.json.gz", "wt", compresslevel=3) as f:
                json.dump(daily, f, separators=(",", ":"), allow_nan=False)
            screen = metrics.screen(rows)
            table(out / f"{window}-candidates.csv", screen["candidates"])
            table(out / f"{window}-accounts.csv", rows)
            if window == "development":
                frozen = screen["shortlist"]
                save(
                    out / "freeze.json",
                    {
                        "frozen_at": datetime.now(UTC).isoformat(),
                        "shortlist": frozen,
                        "counts": screen["counts"],
                        "trial_head": ledger.head_hash,
                        "hashes": {
                            p.name: sha(p)
                            for p in sorted(out.iterdir())
                            if p.name != "trials.jsonl"
                        },
                    },
                )
                freeze_hash = sha(out / "freeze.json")
                print("frozen", frozen, freeze_hash, flush=True)
            else:
                save(out / "intervals.json", metrics.intervals(daily, frozen))
            diagnostics[window] = {
                "counts": screen["counts"],
                "audit": verified,
                "finalists": [c for c in screen["candidates"] if c["id"] in frozen],
            }
            print(window, screen["counts"], flush=True)
            all_rows.extend(rows)
    if ledger.raw_trials != len(cases) or ledger.verify(
        expected_entries=len(cases) + 1
    ):
        raise ValueError("incomplete trial ledger")
    if Counter(r["case_id"] for r in cases) != Counter(r["case_id"] for r in all_rows):
        raise ValueError("case mismatch")
    save(
        out / "summary.json",
        {
            "windows": diagnostics,
            "shortlist": frozen,
            "freeze_sha256": freeze_hash,
            "trial_head": ledger.head_hash,
            "accounts": ledger.raw_trials,
        },
    )
    (out / "heatmap.html").write_text(render(all_rows, frozen), encoding="utf-8")
    save(out / "hashes.json", {p.name: sha(p) for p in sorted(out.iterdir())})
    print("verified", ledger.raw_trials, "accounts", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 17))
    args = parser.parse_args()
    replay(args.archive, args.output, args.workers)


if __name__ == "__main__":
    main()
