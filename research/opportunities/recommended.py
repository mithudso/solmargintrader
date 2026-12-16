"""Run the four opportunity pilots. Only --historical-spot fetches public data."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from . import book_tests, portfolio_tests, spot_check
from .study_design import diagnostics

MODULE = Path(__file__).resolve().parent
ROOT = MODULE.parents[1]
RESULTS = MODULE.parent / "results"
REPORT = RESULTS / "recommended_pilots.json"


def _sources(historical_spot: bool) -> dict:
    files = [
        MODULE / name
        for name in (
            "recommended.py",
            "portfolio_tests.py",
            "book_tests.py",
            "study_design.py",
            "volatility_tests.mjs",
            "adaptive_study.mjs",
            "signals.py",
            "replay.py",
            "validation.py",
            "__main__.py",
            "indicator_trial.py",
            "breakout_study.py",
            "paired_study.py",
            "indicators.py",
        )
    ]
    files += [
        ROOT / "extension/src/1000x" / name
        for name in (
            "sniper-forecast.js",
            "scalp-indicators.js",
            "exit-guard.js",
            "scalp-model.js",
            "scalp-model-data.js",
            "scalp-bots-data.js",
            "scalp-auto.js",
        )
    ]
    files += [
        ROOT / "extension/tools/lib/scalp-backtest.mjs",
        MODULE.parent / "scripts/zec_cycles.py",
    ]
    if historical_spot:
        files += [MODULE / "spot_check.py", RESULTS / "spot_check.json"]
    else:
        files += [
            MODULE.parent / "hype-suite/history/manifest.json",
            MODULE.parent / "json/hype-structure-20261127/source.json",
        ]
    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in files
    }


def _spot(samples: dict) -> dict:
    """Keep the earlier Coinbase windows and original data digests fixed."""
    expected = {
        r["asset"]: r["sha256"]
        for r in json.loads((RESULTS / "spot_check.json").read_bytes())
    }
    results = {"status": "Previously inspected Coinbase USD spot, separate windows"}
    for asset, frame in spot_check.samples():
        digest = hashlib.sha256(frame.to_csv().encode()).hexdigest()
        if asset in results or expected.get(asset) != digest:
            raise ValueError(f"changed or repeated {asset} spot history")
        results[asset] = [
            {"sha256": digest, **portfolio_tests.study(asset, frame, samples)}
        ]
    if not {"ZEC", "SOL"} <= results.keys():
        raise ValueError("incomplete native spot coverage")
    return results


def _checks(studies: list[dict]) -> dict:
    main = max(studies, key=lambda s: s["bars"])
    base = main["costs_bp_per_side"]["27"]
    candidate = base[main["primary"]]
    return {
        "minimum_trips": min(base["original"]["round_trips"], candidate["round_trips"]),
        "drawdown_increased": candidate["extra_drawdown_pp"] > 0,
    }


def _compact(value):
    if isinstance(value, dict):
        return {k: _compact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_compact(v) for v in value]
    return round(value, 8) if isinstance(value, float) else value


def run(
    *, book: Path | None = None, sessions=(), historical_spot: bool = False
) -> dict:
    samples = {}
    portfolio = _spot(samples) if historical_spot else portfolio_tests.run(samples)
    learner = subprocess.run(
        ["node", str(MODULE / "volatility_tests.mjs"), *map(str, sessions)],
        check=True,
        capture_output=True,
        text=True,
    )
    forecasts = json.loads(learner.stdout)
    # The standalone command emits the full issuance ledger, including gaps.
    for session in forecasts["sessions"]:
        session.pop("events")
    samples["volatility"] = forecasts.pop("blocks")
    depth = (
        book_tests.run(book, samples)
        if book is not None
        else {"status": "awaiting sequential depth and signed trades"}
    )
    checks = {
        "regime": _checks(portfolio["ZEC"]),
        "exposure": _checks(portfolio["SOL"]),
    }
    return _compact(
        {
            "version": 1,
            "scope": "Development only. No independent confirmation or execution evidence.",
            "sha256": _sources(historical_spot),
            "portfolios": portfolio,
            "forecasts": forecasts,
            "order_book": depth,
            "paired_diagnostics": diagnostics(samples, checks),
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--book", type=Path, help="normalized sequential Coinbase ZEC-USD JSONL"
    )
    parser.add_argument(
        "--session",
        action="append",
        type=Path,
        default=[],
        help="Jupiter oracle JSONL, chronological, repeatable",
    )
    parser.add_argument(
        "--historical-spot",
        action="store_true",
        help="fetch previously inspected spot samples instead of bundled bars",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare only the bundled pilot with the stored report",
    )
    args = parser.parse_args()
    if args.check and (args.book or args.session or args.historical_spot):
        parser.error("--check verifies the bundled inputs only")
    report = run(
        book=args.book, sessions=args.session, historical_spot=args.historical_spot
    )
    if args.check:
        if report != json.loads(REPORT.read_bytes()):
            parser.error("bundled pilot or source fingerprints changed")
        print(
            "Bundled regime, exposure and volatility pilots reproduced. No multiweek book tape included."
        )
    else:
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
        if args.book and report["order_book"]["status"] != "multiweek_pilot":
            raise SystemExit("Insufficient multiweek coverage or unidentified flow")


if __name__ == "__main__":
    main()
