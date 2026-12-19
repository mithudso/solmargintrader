"""Offline matched 2 x 2 replay of two pre-existing Kraken grid rules."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import shutil
import tempfile
from collections import Counter
from datetime import UTC, datetime
from itertools import product
from pathlib import Path
from statistics import median

from backtester.core.trial_ledger import TrialLedger

from . import kraken_grid_engine as engine
from . import kraken_grid_plan as plan
from . import kraken_grid_screen as screen
from .kraken_grid_audit import audit
from .kraken_grid_replay import register, save, score, sha, table

VERSION = "1.0.0"
PRIOR_SHA = "bc3dc0d91d3159d893ad561ae68a34a58dfa9b6fa322918bf928d4d02decc281"
ARMS = ("reference", "inventory", "trend", "combined")
# Previously selected by the original, inventory and trend grids, respectively.
FIXED = (("BCH", 100, 100), ("BCH", 25, 81), ("LTC", 500, 125))
RULE = (
    "Both periods were previously inspected. No reselection. Apply the original "
    "cash, matched hold, 1% inventory discount, freshness, drawdown, cycles, years "
    "and neighbor gates in both models. For the stricter comparison the combined "
    "grid must also beat each single rule in marked return without greater "
    "drawdown in either model. Report a separate check including the reference. "
    "Interaction in percentage points = combined - trend - inventory + reference. "
    "A positive interaction alone does not imply a gain. Counts are paired by "
    "market, spacing and target. Correlated simulations preclude independent-trial inference."
)
MEASURES = ("return_pct", "max_drawdown_pct", "fees_usd", "cycles", "fills_per_day")
FLAGS = ("positive", "frequent", "positive_frequent", "above_controls")
EFFECT_FLAGS = (
    "positive_interaction",
    "beats_singles",
    "dominates_singles",
    "dominates_all",
)


def cases():
    """Retain the old IDs and controls so every original field can be checked."""
    for row in plan.cases():
        if row["model"] == "optimistic" or row["universe"] == "ZEC":
            continue
        for arm in ARMS if row["strategy"] == "grid" else ("reference",):
            yield dict(
                row, case_id=f"{arm}-{row['case_id']}", variant=arm, treatment=arm
            )


def interaction(rows: dict[str, dict]) -> dict:
    """Paired factorial contrasts on one setting, one model and one period."""
    if set(rows) != set(ARMS):
        raise ValueError("expected exactly four grid arms")
    for r in rows.values():
        if not math.isfinite(r["return_pct"]) or not math.isfinite(
            r["max_drawdown_pct"]
        ):
            raise ValueError("nonfinite paired metric")
    r, i, t, c = (rows[arm]["return_pct"] for arm in ARMS)
    interaction_pp = math.fsum((c, -t, -i, r))
    effects = {
        "interaction_pp": interaction_pp,
        "positive_interaction": interaction_pp > 1e-9,
        "trend_main_pp": ((t - r) + (c - i)) / 2,
        "inventory_main_pp": ((i - r) + (c - t)) / 2,
    }
    for arm in ARMS[:-1]:
        effects[f"vs_{arm}_pp"] = c - rows[arm]["return_pct"]
        effects[f"vs_{arm}_dd_pp"] = (
            rows["combined"]["max_drawdown_pct"] - rows[arm]["max_drawdown_pct"]
        )
    singles = c > max(i, t)
    dominates = (
        singles and max(effects["vs_inventory_dd_pp"], effects["vs_trend_dd_pp"]) <= 0
    )
    effects.update(
        beats_singles=singles,
        dominates_singles=dominates,
        dominates_all=dominates and c > r and effects["vs_reference_dd_pp"] <= 0,
    )
    return effects


def match(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Require the entire frozen design, then join both models to the same controls."""
    index = {r["case_id"]: r for r in rows}
    specs = list(cases())
    if len(index) != len(rows) or len(rows) != len(specs):
        raise ValueError("incomplete or duplicate accounts")
    controls = {}
    for spec in specs:
        key = spec["case_id"]
        if key not in index or any(index[key][k] != v for k, v in spec.items()):
            raise ValueError(f"unmatched settings for {key}")
        row = index[key]
        if spec["strategy"] != "grid":
            controls[key.removeprefix("reference-")] = row
            row.update(
                hold_pct=None,
                hold_usd=None,
                delta_pp=None,
                delta_dd_pp=None,
                matched_hold=None,
            )
            if spec["strategy"] == "cash" and row["equity_usd"] != plan.INITIAL_USD:
                raise ValueError("cash control drift")
    effects = []
    screened = []
    for window in plan.WINDOWS:
        books = {
            arm: {
                **controls,
                **{
                    k.removeprefix(arm + "-"): v
                    for k, v in index.items()
                    if v["window"] == window
                    and v["treatment"] == arm
                    and v["strategy"] == "grid"
                },
            }
            for arm in ARMS
        }
        for market, g, s in product(screen.UNIVERSES, plan.SPACING_BP, plan.TARGET_BP):
            cell = f"{market}-g{g}-s{s}"
            pair = []
            for model in screen.MODELS:
                prefix = f"{window}-{market}-{model}-"
                group = {a: book[prefix + f"g{g}-s{s}"] for a, book in books.items()}
                hold = controls[prefix + "hold"]
                base = group["reference"]
                for r in group.values():
                    r.update(
                        hold_pct=hold["return_pct"],
                        hold_usd=hold["equity_usd"],
                        delta_pp=r["return_pct"] - base["return_pct"],
                        delta_dd_pp=r["max_drawdown_pct"] - base["max_drawdown_pct"],
                        matched_hold=hold["case_id"],
                    )
                pair.append(
                    {"window": window, "model": model, "id": cell, **interaction(group)}
                )
            effects.extend(pair)
            for arm, book in books.items():
                check = screen._candidate(book, window, market, g, s)
                check.update(window=window, treatment=arm)
                for gate in ("dominates_singles", "dominates_all"):
                    check["passes_and_" + gate] = (
                        check["passes"] and all(x[gate] for x in pair)
                        if arm == "combined"
                        else None
                    )
                screened.append(check)
    return effects, screened


def check_prior(rows: list[dict], prior: Path) -> int:
    """Compare IDs, controls, diagnostics and every previously exported field."""
    pending = {r["case_id"]: r for r in rows if r["treatment"] != "combined"}
    count = len(pending)
    with prior.open(newline="") as h:
        for other in csv.DictReader(h):
            if other["treatment"] not in ARMS[:-1]:
                continue
            key = other["case_id"]
            if key not in pending:
                raise ValueError(f"unexpected prior account {key}")
            current = pending.pop(key)
            for field, value in other.items():
                if (
                    field not in current
                    or ("" if current[field] is None else str(current[field])) != value
                ):
                    raise ValueError(f"prior drift {key} {field}")
    if pending:
        raise ValueError("missing accounts in prior replay")
    return count


def _scenario(rows: list[dict]) -> dict:
    """Counts, account medians and a fill-weighted signed next-close markout."""
    fills = sum(r["markout_count"] for r in rows)
    total = math.fsum(
        r["markout_bp"] * r["markout_count"] for r in rows if r["markout_count"]
    )
    return {
        "n": len(rows),
        "measured_fills": fills,
        "weighted_markout_bp": total / fills if fills else None,
        "median": {k: median(r[k] for r in rows) for k in MEASURES},
        **{k: sum(r[k] for r in rows) for k in FLAGS},
    }


def _consistent(rows: list[dict], flags: tuple[str, ...], scenarios: int) -> dict:
    """Intersection by exact cell, preventing disjoint apparent wins from pooling."""
    ids = {r["id"] for r in rows}
    if len(ids) * scenarios != len(rows):
        raise ValueError("incomplete paired scenarios")
    return {f: len(ids - {r["id"] for r in rows if not r[f]}) for f in flags}


def summarize(rows: list[dict], effects: list[dict], screened: list[dict]) -> dict:
    """Summarize all settings and all prespecified sentinels without reranking."""
    grid = []
    fixed = []
    for r in rows:
        if r["strategy"] != "grid":
            continue
        setting = r["universe"], r["spacing_bp"], r["target_bp"]
        if setting in FIXED:
            fixed.append(
                {
                    k: r[k]
                    for k in (
                        "case_id",
                        *MEASURES,
                        "hold_pct",
                        "equity_usd",
                        "realized_usd",
                        "unrealized_usd",
                        "markout_bp",
                        "peak_tier",
                        "effective_maker_bp",
                    )
                }
            )
        positive = r["return_pct"] > 0
        frequent = r["fills_per_day"] >= 2
        grid.append(
            dict(
                r,
                id=f"{setting[0]}-g{setting[1]}-s{setting[2]}",
                positive=positive,
                frequent=frequent,
                positive_frequent=positive and frequent,
                above_controls=r["return_pct"] > max(0, r["hold_pct"]),
            )
        )
    if len(fixed) != len(FIXED) * len(ARMS) * len(plan.WINDOWS) * len(screen.MODELS):
        raise ValueError("missing fixed comparison")
    result = {"rule": RULE, "fixed": fixed, "windows": {}}
    for window in plan.WINDOWS:
        models = {}
        for model in screen.MODELS:
            observations = [
                r for r in grid if r["window"] == window and r["model"] == model
            ]
            subset = [
                e for e in effects if e["window"] == window and e["model"] == model
            ]
            models[model] = {
                "arms": {
                    a: _scenario([r for r in observations if r["treatment"] == a])
                    for a in ARMS
                },
                "paired": {k: sum(e[k] for e in subset) for k in EFFECT_FLAGS},
                "median": {
                    k: median(e[k] for e in subset)
                    for k in subset[0]
                    if k.endswith("_pp")
                },
            }
        gates = {
            a: [r for r in screened if r["window"] == window and r["treatment"] == a]
            for a in ARMS
        }
        result["windows"][window] = {
            "models": models,
            "gates": {
                a: {
                    k: sum(r[k] for r in g)
                    for k in (*screen.GATES, "passes", "frequent")
                }
                for a, g in gates.items()
            },
            "combined_passes_and_dominates_singles": sum(
                r["passes_and_dominates_singles"] for r in gates["combined"]
            ),
            "combined_passes_and_dominates_all": sum(
                r["passes_and_dominates_all"] for r in gates["combined"]
            ),
            "both_models": _consistent(
                [e for e in effects if e["window"] == window], EFFECT_FLAGS, 2
            ),
        }
    # Intersect identical settings across all paths. Smaller losses alone
    # can beat either rule and give a positive interaction.
    combined = [r for r in grid if r["treatment"] == "combined"]
    joint = {}
    for control in ("positive", "above_controls"):
        eligible = {r["id"] for r in combined} - {
            r["id"] for r in combined if not r[control]
        }
        joint[control] = {
            flag: len(eligible - {e["id"] for e in effects if not e[flag]})
            for flag in EFFECT_FLAGS
        }
    result["all_scenarios"] = {
        "combined_intersections": joint,
        "arms": {
            a: _consistent([r for r in grid if r["treatment"] == a], FLAGS, 4)
            for a in ARMS
        },
        "paired": _consistent(effects, EFFECT_FLAGS, 4),
    }
    result["both_windows"] = {
        a: _consistent(
            [r for r in screened if r["treatment"] == a],
            ("passes", "passes_and_dominates_singles", "passes_and_dominates_all")
            if a == "combined"
            else ("passes",),
            2,
        )
        for a in ARMS
    }
    return result


def replay(archive: Path, prior: Path, out: Path, workers: int) -> None:
    """Register every account first. Archive raw paths separately from the summary."""
    if workers < 1 or sha(prior) != PRIOR_SHA:
        raise ValueError("invalid worker count or prior digest")
    coverage = plan.coverage(archive)
    specs = list(cases())
    counts = Counter(r["strategy"] for r in specs)
    if (
        counts != {"cash": 2, "hold": 44, "grid": 16896}
        or len({r["case_id"] for r in specs}) != 16942
    ):
        raise ValueError("incomplete or duplicate factorial design")
    out.mkdir(parents=True, exist_ok=False)
    table(out / "registration.csv", specs)
    source = Path(__file__).parent
    files = [
        source / ("kraken_grid_" + name + ".py")
        for name in ("factorial", "engine", "plan", "screen", "replay", "audit")
    ]
    save(
        out / "protocol.json",
        {
            "version": VERSION,
            "registered_at": datetime.now(UTC).isoformat(),
            "counts": dict(counts),
            "coverage": coverage,
            "windows": plan.WINDOWS,
            "archive_sha256": plan.ARCHIVE_SHA,
            "prior_sha256": PRIOR_SHA,
            "registration_sha256": sha(out / "registration.csv"),
            "fixed": FIXED,
            "rule": RULE,
            "arms": ARMS,
            "tiers": plan.manifest()["tiers"],
            "sources": {
                f.name: sha(f)
                for f in [*files, engine.KERNEL, source / "kraken_turnover.py"]
            },
        },
    )
    ledger = TrialLedger.open(out / "trials.jsonl", "kraken-grid-factorial-hourly-1")
    rows = []
    checks = {}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        exe = engine.compile_engine(root)
        for window in plan.WINDOWS:
            bars = engine.tape(archive, window)
            data = engine.encode(root, bars)
            for arm in ARMS:
                batch = [
                    r for r in specs if r["window"] == window and r["treatment"] == arm
                ]
                key = f"{window}-{arm}"
                with tempfile.TemporaryDirectory(dir=root) as tmp:
                    result, logs = engine.simulate(
                        exe, data, list(bars), batch, Path(tmp), workers
                    )
                    daily = score(result)
                    checks[key] = audit(result, bars, logs)
                    register(ledger, result, daily)
                    with gzip.open(
                        out / (key + "-fills.txt.gz"), "wb", compresslevel=2
                    ) as handle:
                        for file in logs:
                            with file.open("rb") as src:
                                shutil.copyfileobj(src, handle)
                    with gzip.open(
                        out / (key + "-daily.json.gz"), "wt", compresslevel=2
                    ) as handle:
                        json.dump(daily, handle, allow_nan=False, separators=(",", ":"))
                    rows.extend(result)
                    print(
                        key,
                        len(batch),
                        "audited",
                        sum(r["fills"] for r in result),
                        "fills",
                        flush=True,
                    )
    effects, screened = match(rows)
    matched = check_prior(rows, prior)
    if matched != 12718:
        raise ValueError("prior coverage mismatch")
    table(out / "accounts.csv", rows)
    table(out / "effects.csv", effects)
    table(out / "screen.csv", screened)
    save(out / "audit.json", {"verified": checks, "matched_prior": matched})
    summary = summarize(rows, effects, screened)
    summary.update(
        version=VERSION,
        accounts=len(rows),
        grids=counts["grid"],
        matched_prior=matched,
        fills=sum(r["fills"] for r in rows),
        archive_sha256=plan.ARCHIVE_SHA,
        prior_sha256=PRIOR_SHA,
        hashes={
            name: sha(out / name)
            for name in (
                "registration.csv",
                "accounts.csv",
                "effects.csv",
                "screen.csv",
                "audit.json",
            )
        },
    )
    save(out / "summary.json", summary)
    print(
        len(rows),
        "accounts",
        matched,
        "identical prior",
        summary["both_windows"],
        flush=True,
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
