"""Import three pinned historical searches into the core trial ledger, offline."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
from itertools import pairwise
from pathlib import Path
from statistics import mean, stdev, variance

import numpy as np

from backtester.core.trial_ledger import TrialLedger
from research.lab.global_ledger import open_global

REPO = Path(__file__).resolve().parents[2]
GUM = "research/json/results/zec_gum_25x_5m_walk_forward.json.gz"
SCALP = "research/json/scalp-1s-backtest-20261129/summary.json"
EXPANDED = "research/json/zec-expanded-20261113.llms"
PINS = {
    GUM: "fcd16552f7355b2c1b4a48406859cc9e4c7c9ce1214ac55cc4adcba1e4ac15a1",
    SCALP: "5a96a813d3e8a901419e535ff537f0fad7a23534f1026c35e651cf6774900443",
    f"{EXPANDED}/manifest.json": "9d2564d8f976c69a578d4d2237fb866bcf0d90bdadd541b3fc696494339d1773",
    f"{EXPANDED}/input-provenance.json": "5cc8942aa69aa91721ff0d303b7ab4f07c7c84c626f8826ede39e5e1c32b694c",
}
GUM_LEDGER = "global/ZEC-GUM-5m-weekly.jsonl"
SCALP_LEDGER = "global/BTC-ZEC-JUPITER-1000X-1s-per-trade.jsonl"
SCALP_WINDOW = "base_first_60pct"
EXPANDED_COST = {"fee_bps_per_fill": 25, "execution": "crossing-book with latency and depth"}
SECOND = 1_000_000_000


def checked(path: Path, expected: str) -> Path:
    with path.open("rb") as handle:
        actual = hashlib.file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{path} has SHA-256 {actual}, expected {expected}")
    return path


def pinned_json(repo: Path, name: str) -> dict:
    path = checked(repo / name, PINS[name])
    payload = path.read_bytes()
    return json.loads(gzip.decompress(payload) if name.endswith(".gz") else payload)


def gum_sweep(repo: Path) -> tuple[dict, dict, dict, list[float]]:
    source = pinned_json(repo, GUM)
    weeks = source["windows"][2:6]
    if (source["market"] != "ZEC GUM" or source["step"] != 300 or len(weeks) != 4
            or any(end - start != 604800 for start, end in weeks)
            or any(a[1] != b[0] for a, b in pairwise(weeks))):
        raise ValueError("GUM development windows changed")
    ids = {(r["candidateId"], r["tp"], r["sl"]) for r in source["rows"]}
    expected = {(spec["id"], bracket["tp"], bracket["sl"])
                for spec in source["catalog"] for bracket in source["brackets"]}
    if ids != expected or len(source["rows"]) != len(ids) or len(ids) != 6048:
        raise ValueError("GUM grid is incomplete or duplicated")
    sharpes = []
    for row in source["rows"]:
        returns = [period["returnPct"] for period in row["development"]]
        if len(returns) != len(weeks) or not all(map(math.isfinite, returns)) or stdev(returns) == 0:
            raise ValueError("GUM row is missing a usable four-week development series")
        sharpes.append(mean(returns) / stdev(returns))
    window = {"asset": "ZEC", "venue": "GUM", "signal_interval": "5m",
              "observation": "weekly-reset-return", "windows_utc_epoch": weeks, "seen": True}
    cost = {"settings": source["settings"], "terms": source["terms"]}
    return {"archive": GUM, "sha256": PINS[GUM]}, window, cost, sharpes


def scalp_trials(repo: Path) -> tuple[dict, dict, list[tuple[str, float, int]]]:
    source = pinned_json(repo, SCALP)
    window_source = source["sets"][SCALP_WINDOW]
    names = set(window_source["results"])
    if len(names) != 936 or source["strategies"] != len(names) or any(
        set(split["results"]) != names for split in source["sets"].values()
    ):
        raise ValueError("scalp grid is incomplete or changes across splits")
    trials = []
    for name, row in sorted(window_source["results"].items()):
        n = row["trades"]
        if not isinstance(n, int) or n < 2 or not math.isfinite(row["meanNetPct"]) or not (
            math.isfinite(row["seNetPct"]) and row["seNetPct"] > 0
        ):
            raise ValueError(f"scalp row {name!r} has no usable trade Sharpe")
        trials.append((name, row["meanNetPct"] / (row["seNetPct"] * math.sqrt(n)), n))
    window = {"assets": ["BTC", "ZEC"], "venue": "Jupiter 1000x", "tick_interval": "1s",
              "observation": "closed-trade-net-collateral-return", "seen": True,
              "recorded_dates_utc": ["2026-11-16", "2026-11-17"], "split": SCALP_WINDOW,
              "seconds_in_split": window_source["seconds"], "sha256": PINS[SCALP]}
    cost = {"model": "Jupiter 1000x historical paper payout", "close_fee_bps": 0.2,
            "win_fee_pct": 3, "collateral_usd": 10}
    return window, cost, trials


def expanded_rows(repo: Path) -> tuple[dict, dict, dict[str, dict]]:
    manifest = pinned_json(repo, f"{EXPANDED}/manifest.json")
    provenance = pinned_json(repo, f"{EXPANDED}/input-provenance.json")
    hashes = {row["name"]: row["sha256"] for row in manifest["artifacts"]}
    archive = repo / EXPANDED
    plan_bytes = gzip.decompress((archive / "plan.json.gz").read_bytes())
    if hashlib.sha256(plan_bytes).hexdigest() != hashes["plan.json"]:
        raise ValueError("expanded ZEC plan does not match the manifest")
    candidates = json.loads(plan_bytes)["inventory"]["candidates"]
    ids = {row["candidate_id"] for row in candidates}
    if len(candidates) != len(ids) or len(ids) != 1707:
        raise ValueError("expanded ZEC candidate census is incomplete or duplicated")
    rows = {}
    csv_path = checked(archive / "results.csv", hashes["results.csv"])
    with csv_path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            candidate = row["candidate_id"]
            key = (row["market"], row["interval"], row["mode"], row["fee_bps"])
            if key != ("spot_reference", "1m", "baseline", "25") or candidate not in ids:
                continue
            if candidate in rows or row["status"] != "completed":
                raise ValueError(f"invalid baseline result for candidate {candidate}")
            rows[candidate] = row
    if rows.keys() != ids:
        raise ValueError("expanded ZEC baseline does not cover the frozen candidate census")
    return hashes, provenance, rows


def expanded_sharpes(
    repo: Path, attempt: Path, tape: Path,
) -> tuple[dict, dict, list[float], list[str], int]:
    hashes, provenance, rows = expanded_rows(repo)
    bars = checked(attempt / "bars-1m.npz", hashes["bars-1m.npz"])
    fills = checked(attempt / "fills.jsonl.gz", hashes["fills.jsonl.gz"])
    checked(tape, provenance["hashes"]["tape.npz"])
    with np.load(bars) as data:
        ts = data["ts"]
    with np.load(tape) as data:
        quote_ns = data["quote_ns"]
        books = data["books"]
        midpoint = (books[:, 0, 0, 0] + books[:, 1, 0, 0]) / 2

    if ts.size != 1439 or np.any(np.diff(ts) != 60) or np.any(np.diff(quote_ns) < 0):
        raise ValueError("invalid expanded ZEC clock")
    cutoffs = np.append(ts, ts[-1] + 60) * SECOND
    marks = np.searchsorted(quote_ns, cutoffs, side="right") - 1
    if np.any(marks < 0) or np.any(cutoffs - quote_ns[marks] > 2 * SECOND):
        raise ValueError("expanded ZEC minute boundaries lack fresh causal quotes")
    if np.any(~np.isfinite(midpoint[marks])) or np.any(midpoint[marks] <= 0):
        raise ValueError("invalid quote midpoint at a minute boundary")

    by_replay: dict[str, list[tuple[int, float, float]]] = {
        row["replay_id"]: [] for row in rows.values()
    }
    with gzip.open(fills, "rt", encoding="utf-8") as handle:
        for line in handle:
            event = json.loads(line)
            if event["replay_id"] in by_replay:
                by_replay[event["replay_id"]].append(
                    (event["fill_ns"], event["cash"], event["position"])
                )

    sharpes, unscored = [], []
    for candidate, row in sorted(rows.items()):
        events = by_replay[row["replay_id"]]
        ns = np.array([event[0] for event in events], dtype=np.int64)
        cash = np.array([10_000.0] + [event[1] for event in events])
        units = np.array([0.0] + [event[2] for event in events])
        if len(events) != int(row["fills"]) or np.any(np.diff(ns) < 0) or (
            events and events[-1][0] > quote_ns[-1]
        ):
            raise ValueError(f"invalid expanded ZEC fill history for {candidate}")
        if int(row["terminal_mark_ns"]) != quote_ns[-1] or not math.isclose(
            cash[-1] + units[-1] * midpoint[-1], float(row["end_equity"]), rel_tol=0, abs_tol=1e-6
        ):
            raise ValueError(f"endpoint equity does not reconcile for {candidate}")
        latest = np.searchsorted(ns, cutoffs, side="right")
        equity = cash[latest] + units[latest] * midpoint[marks]
        if np.any(equity <= 0) or np.any(~np.isfinite(equity)):
            raise ValueError(f"invalid expanded ZEC minute marks for {candidate}")
        returns = equity[1:] / equity[:-1] - 1
        sd = np.std(returns, ddof=1)
        if sd == 0:
            unscored.append(candidate)
        else:
            sharpes.append(float(np.mean(returns) / sd))

    window = {"asset": "ZEC", "venue": "Coinbase spot reference", "interval": "1m",
              "observation": "causal-utc-minute-midpoint-equity-return", "seen": True,
              "first_ts": int(ts[0]), "end_exclusive_ts": int(ts[-1] + 60),
              "tape_sha256": provenance["hashes"]["tape.npz"]}
    family = {"archive": EXPANDED, "mode": "baseline", "results_sha256": hashes["results.csv"],
              "plan_sha256": hashes["plan.json"], "fills_sha256": hashes["fills.jsonl.gz"],
              "bars_sha256": hashes["bars-1m.npz"]}
    return family, window, sharpes, unscored, int(ts.size)


def record_sweep(
    ledger: TrialLedger, family: dict, window: dict, cost: dict, sharpes: list[float], n_obs: int,
) -> None:
    average, spread = mean(sharpes), variance(sharpes)
    record, _ = ledger.record_sweep(
        family, n_configs=len(sharpes), sharpe_mean=average, sharpe_variance=spread,
        n_obs=n_obs, data_window=window, cost_scenario=cost,
    )
    if record.n_obs != n_obs or not (
        math.isclose(average, record.sharpe, abs_tol=1e-14)
        and math.isclose(spread, record.sharpe_variance, abs_tol=1e-14)
    ):
        raise ValueError(f"existing sweep has different moments in {ledger.path}")


def import_sweeps(repo: Path, root: Path, attempt: Path, tape: Path) -> dict:
    # Verify and derive all source populations before opening the output ledgers.
    gum = gum_sweep(repo)
    scalp_window, scalp_cost, scalp = scalp_trials(repo)
    family, window, sharpes, unscored, n_obs = expanded_sharpes(repo, attempt, tape)

    gum_ledger = TrialLedger.open(root / GUM_LEDGER, "historical-zec-gum-weekly")
    record_sweep(gum_ledger, *gum, len(gum[1]["windows_utc_epoch"]))
    scalp_ledger = TrialLedger.open(root / SCALP_LEDGER, "historical-jupiter-1000x-scalp-trade")
    for name, sharpe, n in scalp:
        record, _ = scalp_ledger.record(
            {"archive": SCALP, "strategy": name}, data_window=scalp_window, cost_scenario=scalp_cost,
            sharpe=sharpe, n_obs=n,
        )
        if record.n_obs != n or not math.isclose(sharpe, record.sharpe, abs_tol=1e-14):
            raise ValueError(f"existing scalp trial has different statistics for {name!r}")

    expanded = open_global(root, "ZEC", "1m")
    record_sweep(expanded, family, window, EXPANDED_COST, sharpes, n_obs)
    for candidate in unscored:
        expanded.record_unscored(
            {**family, "candidate_id": candidate}, data_window=window, cost_scenario=EXPANDED_COST,
            note="zero variance in the reconstructed minute return series",
        )
    return {str(ledger.path.relative_to(root)): ledger.summary()
            for ledger in (gum_ledger, scalp_ledger, expanded)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger-root", required=True, type=Path)
    parser.add_argument("--expanded-attempt", required=True, type=Path, help="pinned bars and fill archive")
    parser.add_argument("--parent-tape", required=True, type=Path, help="pinned ZEC quote tape")
    args = parser.parse_args()
    try:
        report = import_sweeps(REPO, args.ledger_root, args.expanded_attempt, args.parent_tape)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
