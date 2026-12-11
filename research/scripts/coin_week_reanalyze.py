"""Re-run a finished weekly-coin study's analysis on its frozen inputs, under the current code.

A finished `research.coin_week` study is immutable: its plan binds the code that produced
it (`identity`), and `analyze` refuses to run once that code has changed. Refetching to
start over would also change the data, because venues revise and back-fill candles, so a
rerun after a code fix would mix two changes. This keeps the data fixed and changes only
the code:

1. check that the source study's raw inputs still match the ledger it froze;
2. copy those inputs byte for byte into a NEW, empty directory;
3. write a new plan with the source plan's parameters and template catalogue, stamped
   with the current code identity, plus `reanalysis.json` recording where it came from;
4. run the offline analyze phase there.

The source study is only read. Use the same interpreter and library versions as the
source run (see its plan's `identity`), so that the only difference is the code.

    python -m research.coin_week_reanalyze --source research/hype-suite/HYPE-31d \
        --output /absolute/path/to/new-dir --workers 8
"""
from __future__ import annotations

import argparse
import contextlib
import platform
import shutil
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from research import coin_week, coin_week_data

PLAN_SCHEMA = "weekly-coin-plan/v2"
# Mirrors the bound coin_week.main enforces. It is checked here as well because that
# check runs only after the inputs are copied, and a late refusal would leave a
# non-empty directory behind that blocks the retry.
MAX_WORKERS = 16


class SourceStudy(NamedTuple):
    """What the source study proved about itself, read once so later steps cannot drift."""

    plan: dict
    plan_sha256: str
    input_sha256: dict


def check_source(source: Path) -> SourceStudy:
    """The source plan, after proving its inputs are the ones it analysed."""
    plan_path, ledger_path = source / "run-plan.json.zlib", source / "run-inputs.json"
    for path in (plan_path, ledger_path):
        if not path.is_file():
            raise ValueError(f"{source} is not a frozen study: {path.name} is missing")
    plan_sha256 = coin_week_data.digest(plan_path.read_bytes())
    plan = coin_week_data.load(plan_path)
    # load() reads the file itself, so prove the bytes parsed are the bytes hashed.
    if coin_week_data.digest(plan_path.read_bytes()) != plan_sha256:
        raise ValueError("source plan changed while it was being read")
    if plan.get("schema") != PLAN_SCHEMA:
        raise ValueError(
            f"source plan schema {plan.get('schema')!r} is not {PLAN_SCHEMA!r}; "
            "this tool cannot re-score it"
        )
    ledger = coin_week_data.load(ledger_path)
    if ledger.get("plan_sha256") != plan_sha256:
        raise ValueError("source input ledger belongs to another plan")
    # Hashed once: this value, not a later re-hash of the live source, is what the
    # copy is held to, so a source that changes mid-copy cannot pass for the original.
    input_sha256 = coin_week.input_hashes(source)
    if ledger.get("input_sha256") != input_sha256:
        raise ValueError("source inputs no longer match the ledger they were analysed with")
    # Fail now, not after the copy: analyze loads exactly these files.
    needed = {f"inputs/{coin}.json.zlib" for coin in [plan["coin"], *plan["references"]]}
    if missing := sorted(needed - input_sha256.keys()):
        raise ValueError(f"source study lacks the inputs its plan names: {', '.join(missing)}")
    return SourceStudy(plan, plan_sha256, input_sha256)


def current_runtime() -> dict:
    return {"python": platform.python_version(), "numpy": np.__version__,
            "pandas": pd.__version__}


def runtime_matches(plan: dict) -> list[str]:
    """Names of runtime components that differ from the source run's."""
    return [k for k, v in current_runtime().items() if plan["identity"].get(k) != v]


def claim_output(source: Path, output: Path) -> None:
    """Take ownership of a new or empty output directory, or refuse.

    Creating `inputs/` without `exist_ok` is the claim: two runs racing for the same
    directory cannot both pass an emptiness check and then interleave their copies.
    """
    # resolve() does not fold case, and macOS volumes usually ignore it, so also ask the
    # filesystem whether any existing ancestor of the output is the source itself.
    if (output == source or source in output.parents or output in source.parents
            or any(p.exists() and p.samefile(source) for p in (output, *output.parents))):
        raise ValueError("output and source study must be separate, non-nested directories")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("output must be a new or empty directory")
    try:
        (output / "inputs").mkdir(parents=True)
    except FileExistsError:
        raise ValueError("output must be a new or empty directory") from None


def prepare(source: Path, output: Path, workers: int, allow_runtime_change: bool) -> dict:
    source, output = source.resolve(), output.resolve()
    if not 1 <= workers <= MAX_WORKERS:
        raise ValueError(f"workers must be 1..{MAX_WORKERS}")
    frozen = check_source(source)
    old = frozen.plan
    differ = runtime_matches(old)
    if differ and not allow_runtime_change:
        raise ValueError(
            f"runtime differs from the source run ({', '.join(differ)}); use the source "
            "interpreter, or pass --allow-runtime-change and say so wherever results are quoted"
        )
    # Built before the output directory is touched, so a failure here leaves nothing behind.
    plan = coin_week.make_plan(
        coin=old["coin"], provider=old["provider"], quote=old["quote"],
        references=old["references"], start=old["start"], stop=old["end_exclusive"],
        days=old["days"], replicates=old["replicates"],
        candidate_limit=old["candidate_limit"], workers=workers,
        gap_policy=old["gap_policy"],
        family_multiplier=old.get("correlation_family_multiplier", 1),
        # The source catalogue, not today's: the same templates are re-scored.
        catalogue=old["catalogue"],
    )
    before, after = old["identity"]["files"], plan["identity"]["files"]
    added, removed = sorted(after.keys() - before.keys()), sorted(before.keys() - after.keys())
    changed = sorted(p for p in after.keys() & before.keys() if after[p] != before[p])
    runtime = current_runtime()
    # make_plan takes fees, slippage, selection rules and the like from today's constants,
    # not the source plan, so say where the two differ instead of implying the same terms.
    ignored = {"identity", "coverage", "source_commit", "workers", "version"}
    parameter_changes = {k: {"source": old.get(k), "current": v} for k, v in plan.items()
                         if k not in ignored and old.get(k) != v}
    manifest = source / "manifest.json"
    provenance = {
        "schema": "weekly-coin-reanalysis/v1",
        "source": str(source),
        "source_plan_sha256": frozen.plan_sha256,
        "source_commit": old.get("source_commit"),
        # Absent for a source whose analysis never finished; the result is then not comparable.
        "source_manifest_sha256": (coin_week_data.digest(manifest.read_bytes())
                                   if manifest.is_file() else None),
        "parameter_changes": parameter_changes,
        "source_input_sha256": frozen.input_sha256,
        "runtime_differs": differ,
        "source_runtime": {k: old["identity"].get(k) for k in runtime},
        "current_runtime": runtime,
        # Every path whose bytes differ between the two identities, including files the
        # current code added or no longer has, so the count never understates the change.
        "changed_code_files": sorted([*changed, *added, *removed]),
        "added_code_files": added,
        "removed_code_files": removed,
    }
    created_output = not output.exists()
    claim_output(source, output)
    plan_path, ledger_path = output / "run-plan.json.zlib", output / "run-inputs.json"
    # The ledger goes last: a directory holding one is complete and verified.
    writes = [(output / "reanalysis.json", provenance),
              (output / "coverage.json", plan["coverage"]),
              (plan_path, plan)]
    try:
        for path in sorted((source / "inputs").glob("*.json.zlib")):
            shutil.copyfile(path, output / "inputs" / path.name)
        if coin_week.input_hashes(output) != frozen.input_sha256:
            raise ValueError("copied inputs do not match the source ledger")
        for path, value in writes:
            coin_week_data.save(path, value)
        # Freeze the verified hashes now. Left to analyze, the ledger would be taken from
        # whatever the directory holds at that moment, and nothing would tie it to the source.
        coin_week_data.save(ledger_path, {
            "plan_sha256": coin_week_data.digest(plan_path.read_bytes()),
            "input_sha256": frozen.input_sha256,
        })
    except BaseException:
        # Only what this call wrote, so the directory is empty again and the run can be retried.
        for path in [*(output / "inputs").glob("*.json.zlib"), *(p for p, _ in writes), ledger_path]:
            path.unlink(missing_ok=True)
            path.with_name(path.name + ".tmp").unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            (output / "inputs").rmdir()
            if created_output:
                output.rmdir()
        raise
    return provenance


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", type=Path, required=True, help="finished study directory")
    parser.add_argument("--output", type=Path, required=True, help="new, empty directory")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--allow-runtime-change", action="store_true")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    provenance = prepare(args.source.resolve(), output, args.workers, args.allow_runtime_change)
    print(f"re-analysing {provenance['source']} into {output}: "
          f"{len(provenance['changed_code_files'])} code files differ from its plan", flush=True)
    return coin_week.main(["--output", str(output), "--phase", "analyze",
                           "--workers", str(args.workers)])


if __name__ == "__main__":
    raise SystemExit(main())
