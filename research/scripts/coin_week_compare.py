"""Compare a weekly-coin study with its reanalysis: which rows and selections moved, and why.

Rows are matched on (candidate, filter mode, interval, fee, split). Each candidate is
classed by the strategies inside its committee, so a fix that should only touch one
strategy can be checked: any changed row in another class is reported, not hidden.

    python -m research.coin_week_compare --old research/hype-suite/HYPE-31d \
        --new /absolute/path/to/reanalysis --watch voltarget
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
from research.coin_week_data import load

INTERVALS = ("1m", "5m", "10m", "1h")
KEYS = ["candidate_id", "mode", "interval", "fee_bps_per_fill", "split"]
TOLERANCE = 1e-9


def members(config: dict) -> set[str]:
    """Every strategy named anywhere in a committee config (members, gate, fallback)."""
    found: set[str] = set()
    stack = [config]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if isinstance(item.get("strategy"), str):
                found.add(item["strategy"])
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return found


def classes(plan: dict, watch: str) -> dict[str, bool]:
    return {c["candidate_id"]: watch in members(c["config"])
            for c in plan["catalogue"]["candidates"]}


def compare_rows(old: Path, new: Path, watched: dict[str, bool]) -> list[dict]:
    out = []
    for interval in INTERVALS:
        a = pd.read_csv(old / f"strategies-{interval}.csv.gz")
        b = pd.read_csv(new / f"strategies-{interval}.csv.gz")
        merged = a.merge(b, on=KEYS, how="outer", suffixes=("_old", "_new"), indicator=True)
        merged["watched"] = merged["candidate_id"].map(watched).fillna(False).astype(bool)
        both = merged[merged["_merge"] == "both"]
        status_changed = both["status_old"] != both["status_new"]
        delta = (both["total_return_new"] - both["total_return_old"]).abs()
        moved = status_changed | (delta > TOLERANCE)
        for flag in (True, False):
            part = both[both["watched"] == flag]
            out.append({
                "interval": interval, "watched": flag, "rows": len(part),
                "changed": int(moved[part.index].sum()),
                "max_abs_return_change": float(delta[part.index].max()) if len(part) else 0.0,
                "unmatched": int((merged[merged["watched"] == flag]["_merge"] != "both").sum()),
            })
    return out


def compare_selections(old: Path, new: Path, watched: dict[str, bool]) -> list[dict]:
    out = []
    for interval in INTERVALS:
        a = {s["fee_bps_per_fill"]: s for s in json.loads((old / f"selected-{interval}.json").read_text())}
        b = {s["fee_bps_per_fill"]: s for s in json.loads((new / f"selected-{interval}.json").read_text())}
        for fee in sorted(set(a) | set(b)):
            row = {"interval": interval, "fee": fee}
            for tag, sel in (("old", a.get(fee)), ("new", b.get(fee))):
                if sel is None:
                    row.update({f"{tag}_candidate": None})
                    continue
                splits = sel.get("splits", {})
                row.update({
                    f"{tag}_candidate": sel["candidate_id"], f"{tag}_mode": sel["mode"],
                    f"{tag}_watched": watched.get(sel["candidate_id"], False),
                    f"{tag}_validation": splits.get("validation", {}).get("total_return"),
                    f"{tag}_test": splits.get("test", {}).get("total_return"),
                    f"{tag}_test_exits": splits.get("test", {}).get("trade_count"),
                })
            row["same"] = (row.get("old_candidate"), row.get("old_mode")) == (row.get("new_candidate"), row.get("new_mode"))
            out.append(row)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--old", type=Path, required=True)
    parser.add_argument("--new", type=Path, required=True)
    parser.add_argument("--watch", default="voltarget", help="strategy the fix should touch")
    parser.add_argument("--json", type=Path, help="also write the comparison here")
    args = parser.parse_args(argv)
    watched = classes(load(args.old / "run-plan.json.zlib"), args.watch)
    result = {
        "old": str(args.old.resolve()), "new": str(args.new.resolve()), "watch": args.watch,
        "watched_candidates": sum(watched.values()), "candidates": len(watched),
        "rows": compare_rows(args.old, args.new, watched),
        "selections": compare_selections(args.old, args.new, watched),
    }
    leaks = [r for r in result["rows"] if not r["watched"] and (r["changed"] or r["unmatched"])]
    result["unexpected_changes"] = leaks
    text = json.dumps(result, indent=2)
    if args.json:
        args.json.write_text(text + "\n")
    print(text)
    return 1 if leaks else 0


if __name__ == "__main__":
    raise SystemExit(main())
