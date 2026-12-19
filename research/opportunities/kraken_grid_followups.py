"""Paired, historical research on six changes to the post-only Kraken grid."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import shutil
import tempfile
from collections import Counter
from datetime import UTC, datetime
from itertools import product
from pathlib import Path

from backtester.core.trial_ledger import TrialLedger

from . import kraken_grid_engine as engine
from . import kraken_grid_plan as plan
from . import kraken_grid_screen as screen
from .kraken_grid_audit import audit
from .kraken_grid_followup_report import render
from .kraken_grid_replay import register, save, score, sha, table

VERSION = "1.0.0"
PRIOR_SHA = "683fc58437cb0381d37737cc3ae2c45e7362cc4ed2aa1842768c2310d4d09aa2"
RESERVES = {f"cash{p}": p * plan.INITIAL_USD // 100 for p in (20, 40, 60, 80)}
ARMS = (
    "reference",
    "inventory",
    "trend",
    "volatility",
    "pool",
    *RESERVES,
    "specialist",
)
RULE = (
    "Both fill models must pass every original screen. Interventions must also beat "
    "the paired grid's marked return without increasing maximum drawdown in either model. "
    "For the duo compare each metric with the mean of separate BCH and LINK grids. "
    "Freeze one survivor per arm by highest development worst-case excess over adjusted "
    "controls, then lowest worst drawdown, then ID. Never replace a failed selection."
)


def cases():
    """Share only identical controls. Each other row has its own cash and fee history."""
    for scenario in plan.cases():
        if scenario["universe"] == "ZEC" or scenario["model"] == "optimistic":
            continue
        for arm in ARMS:
            row = scenario.copy()
            if row["strategy"] == "cash" and arm != "reference":
                continue
            if row["strategy"] == "hold" and arm not in (
                "reference",
                *RESERVES,
                "specialist",
            ):
                continue
            if arm == "specialist":
                if row["universe"] != "majors":
                    continue
                row.update(
                    universe="duo",
                    assets="BCH+LINK",
                    case_id=row["case_id"].replace("-majors-", "-duo-"),
                )
            yield dict(
                row,
                case_id=arm + "-" + row["case_id"],
                variant="cash" if arm in RESERVES else arm,
                treatment=arm,
                reserve_usd=RESERVES.get(arm, plan.RESERVE_USD),
            )


def check_reference(rows: list[dict], previous: dict) -> int:
    """Require equality in every previously published column for every common account."""
    for row in rows:
        prior = previous[row["case_id"].removeprefix("reference-")]
        for field, old in prior.items():
            value = row[field]
            if field == "case_id":
                value = value.removeprefix("reference-")
            if ("" if value is None else str(value)) != old:
                raise ValueError(
                    f"reference drift {row['case_id']} {field} {old} -> {value}"
                )
    return len(rows)


def compare(rows: list[dict], window: str) -> tuple[list[dict], dict]:
    """Evaluate contemporaneous matched grids, using exactly the original gate function."""
    original = {
        r["case_id"].removeprefix("reference-"): r
        for r in rows
        if r["treatment"] == "reference"
    }
    all_candidates = []
    by_arm = {}
    for arm in ARMS:
        by_id = {
            **original,
            **{
                r["case_id"].removeprefix(arm + "-"): r
                for r in rows
                if r["treatment"] == arm
            },
        }
        markets = ("duo",) if arm == "specialist" else screen.UNIVERSES
        candidates = []
        for market, g, s in product(markets, plan.SPACING_BP, plan.TARGET_BP):
            result = screen._candidate(by_id, window, market, g, s)
            result.update(window=window, treatment=arm, original_gates=result["passes"])
            for model in screen.MODELS:
                prefix = f"{window}-{market}-{model}-"
                cell = by_id[f"{prefix}g{g}-s{s}"]
                hold = by_id[prefix + "hold"]
                if (
                    hold["reserve_usd"] != cell["reserve_usd"]
                    or cell["treatment"] != arm
                ):
                    raise ValueError("unmatched case")
                ref_markets = ("BCH", "LINK") if market == "duo" else (market,)
                refs = [
                    original[f"{window}-{m}-{model}-g{g}-s{s}"] for m in ref_markets
                ]
                gain = cell["return_pct"] - sum(r["return_pct"] for r in refs) / len(
                    refs
                )
                risk = cell["max_drawdown_pct"] - sum(
                    r["max_drawdown_pct"] for r in refs
                ) / len(refs)
                cell.update(
                    hold_pct=hold["return_pct"],
                    hold_usd=hold["equity_usd"],
                    delta_pp=gain,
                    delta_dd_pp=risk,
                    matched_hold=hold["case_id"],
                )
                result[model + "_delta_pp"] = gain
                result[model + "_delta_dd_pp"] = risk
                if arm != "reference" and (gain <= 0 or risk > 0):
                    result["passes"] = False
                    result["reasons"] = (
                        result["reasons"] + "," + model + "_paired"
                    ).strip(",")
            candidates.append(result)
        valid = [c for c in candidates if c["passes"]]
        winner = (
            min(
                valid,
                key=lambda c: (-c["worst_excess_pct"], c["worst_dd_pct"], c["id"]),
                default=None,
            )
            if window == "development"
            else None
        )
        by_arm[arm] = {
            "cells": len(candidates),
            "survivors": len(valid),
            "selected": winner["id"] if winner else None,
            **{
                gate: sum(c[gate] for c in candidates)
                for gate in (*screen.GATES, "frequent", "original_gates")
            },
        }
        all_candidates.extend(candidates)
    return all_candidates, by_arm


def replay(archive: Path, prior: Path, out: Path, workers: int) -> None:
    """Register before simulating and independently audit every logged fill."""
    if workers < 1 or sha(prior) != PRIOR_SHA:
        raise ValueError("invalid worker count or prior results digest")
    coverage = plan.coverage(archive)
    # The fixed archive has real gaps. The engine forbids quotes across them.
    if {name: w["expected"] - w["all_nine"] for name, w in coverage.items()} != {
        "development": 49,
        "evaluation": 16,
    }:
        raise ValueError("unexpected coverage for primary coins")
    with prior.open(newline="") as h:
        previous = {r["case_id"]: r for r in csv.DictReader(h)}
    specs = list(cases())
    if len(specs) != 38626 or len({x["case_id"] for x in specs}) != len(specs):
        raise ValueError("incomplete or duplicate design")
    out.mkdir(parents=True, exist_ok=False)
    table(out / "registration.csv", specs)
    save(
        out / "protocol.json",
        {
            "version": VERSION,
            "registered_at": datetime.now(UTC).isoformat(),
            "counts": dict(Counter(r["strategy"] for r in specs)),
            "coverage": coverage,
            "prior_sha256": PRIOR_SHA,
            "archive_sha256": plan.ARCHIVE_SHA,
            "tiers": plan.manifest()["tiers"],
            "selection": RULE,
            "previously_seen": True,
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
    ledger = TrialLedger.open(out / "trials.jsonl", "kraken-followups-hourly-1")
    checks = {}
    identical = 0
    locked = ""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        exe = engine.compile_engine(root)
        for window in plan.WINDOWS:
            if window == "evaluation" and sha(out / "freeze.json") != locked:
                raise ValueError("selection changed")
            bars = engine.tape(archive, window)
            data = engine.encode(root, bars)
            rows = []
            for arm in ARMS:
                batch = [
                    x for x in specs if x["window"] == window and x["treatment"] == arm
                ]
                key = window + "-" + arm
                with tempfile.TemporaryDirectory(dir=root) as tmp:
                    results, files = engine.simulate(
                        exe, data, list(bars), batch, Path(tmp), workers
                    )
                    daily = score(results)
                    if arm == "reference":
                        identical += check_reference(results, previous)
                    checks[key] = audit(results, bars, files)
                    register(ledger, results, daily)
                    with gzip.open(
                        out / (key + "-fills.txt.gz"), "wb", compresslevel=2
                    ) as f:
                        for path in files:
                            with path.open("rb") as src:
                                shutil.copyfileobj(src, f)
                    with gzip.open(
                        out / (key + "-daily.json.gz"), "wt", compresslevel=2
                    ) as h:
                        json.dump(daily, h, allow_nan=False, separators=(",", ":"))
                    rows.extend(results)
                    print(
                        key,
                        len(batch),
                        "audited",
                        sum(x["fills"] for x in results),
                        "fills",
                        flush=True,
                    )
            candidates, summary = compare(rows, window)
            table(out / (window + "-screen.csv"), candidates)
            save(out / (window + ".json"), {"rows": rows, "screen": summary})
            if window == "development":
                save(
                    out / "freeze.json", {k: v["selected"] for k, v in summary.items()}
                )
                locked = sha(out / "freeze.json")
                print("Locked", locked, flush=True)
    save(
        out / "audit.json",
        {"verified": checks, "matched_prior": identical, "freeze_sha256": locked},
    )
    report(out)


def report(out: Path) -> None:
    """Use only saved account marks. No refitting in the later period."""
    from .kraken_grid_paired import summarize

    checks = json.loads((out / "audit.json").read_text())
    if checks["freeze_sha256"] != sha(out / "freeze.json"):
        raise ValueError("development selection changed")
    picks = json.loads((out / "freeze.json").read_text())
    observations = []
    screens = {}
    tested = []
    survivors = {}
    for window in plan.WINDOWS:
        block = json.loads((out / (window + ".json")).read_text())
        observations.extend(block["rows"])
        screens[window] = block["screen"]
        with (out / (window + "-screen.csv")).open(newline="") as h:
            candidates = list(csv.DictReader(h))
        survivors[window] = {
            (r["treatment"], r["id"]) for r in candidates if r["passes"] == "True"
        }
        if window == "evaluation":
            tested = [r for r in candidates if picks[r["treatment"]] == r["id"]]
    if len(tested) != sum(bool(v) for v in picks.values()):
        raise ValueError("missing selected grid")
    grids = [r for r in observations if r["strategy"] == "grid"]
    paired = summarize(grids)
    combined = sorted(survivors["development"] & survivors["evaluation"])
    for row in observations:
        for field in (
            "hold_pct",
            "hold_usd",
            "delta_pp",
            "delta_dd_pp",
            "matched_hold",
        ):
            row.setdefault(field, None)
    table(out / "accounts.csv", observations)
    summary = {
        "version": VERSION,
        "windows": plan.WINDOWS,
        "archive_sha256": plan.ARCHIVE_SHA,
        "selection": RULE,
        "accounts": len(observations),
        "grids": len(grids),
        "matched_prior": checks["matched_prior"],
        "fills": sum(r["fills"] for r in observations),
        "screen": screens,
        "locked_evaluation": tested,
        "both_windows": combined,
        "paired": paired,
        "hashes": {
            f: sha(out / f)
            for f in ("accounts.csv", "registration.csv", "freeze.json", "audit.json")
        },
    }
    save(out / "summary.json", summary)
    (out / "report.html").write_text(
        render([dict(r, variant=r["treatment"]) for r in grids]), encoding="utf-8"
    )
    print(
        len(observations), "accounts", len(combined), "passed both windows", flush=True
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    replay(args.archive, args.prior, args.out, args.workers)


if __name__ == "__main__":
    main()
