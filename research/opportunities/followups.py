"""Run four offline exploratory studies. No forward ledger access or order path."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from . import breakout_study, duration_study, microstructure_study

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "research/results/opportunity_followups.json"
MODULE = Path(__file__).resolve().parent

# Include the native production predictor and the data manifests checked at load.
FILES = [
    *(
        MODULE / f"{name}.py"
        for name in (
            "followups",
            "duration_study",
            "paired_study",
            "breakout_study",
            "microstructure_study",
            "__main__",
            "indicator_trial",
            "signals",
            "indicators",
            "validation",
            "replay",
        )
    ),
    MODULE / "adaptive_study.mjs",
    ROOT / "backtester/core/resample.py",
    *(
        ROOT / "extension/src/1000x" / name
        for name in ("sniper-forecast.js", "scalp-indicators.js", "exit-guard.js")
    ),
    ROOT / "research/hype-suite/history/manifest.json",
    ROOT / "research/json/hype-structure-20261127/source.json",
    microstructure_study.MANIFEST,
]


def _normalize(value):
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    return round(value, 8) if isinstance(value, float) else value


def run(depth=microstructure_study.ARCHIVE):
    adaptive = subprocess.run(
        ["node", str(MODULE / "adaptive_study.mjs")],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return _normalize(
        {
            "version": 1,
            "scope": "Inspected histories only. No promotion or prospective qualification.",
            "sha256": {
                p.relative_to(ROOT).as_posix(): hashlib.sha256(
                    p.read_bytes()
                ).hexdigest()
                for p in FILES
            },
            "breakout": breakout_study.run(),
            "duration": duration_study.run(),
            "microstructure": microstructure_study.run(depth),
            "adaptive": json.loads(adaptive.stdout),
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depth", type=Path, default=microstructure_study.ARCHIVE)
    parser.add_argument(
        "--check", action="store_true", help="Require full recorded evidence"
    )
    args = parser.parse_args()
    report = run(args.depth)
    payload = json.dumps(report, sort_keys=True, indent=2, allow_nan=False)
    missing = report["microstructure"]["status"] != "exploratory"
    if args.check:
        if missing:
            parser.error(
                "cannot verify the recorded microstructure study without its private archive"
            )
        if json.loads(REPORT.read_bytes()) != report:
            parser.error("study results or source fingerprints changed")
        print("All four historical studies reproduced")
    else:
        print(payload)
        if missing:
            raise SystemExit("Partial replay. Missing depth archive.")


if __name__ == "__main__":
    main()
