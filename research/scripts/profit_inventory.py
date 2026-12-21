"""Inventory the reviewed Git snapshot and recompute selected paired comparisons offline."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import subprocess
import zipfile
import zlib
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
REVIEW = "7765c071d8114368417d0534c5613d78e52099da"
PREVIOUS = "5420db908534acec2d644d09c70980b69175b5a9"


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def tree(revision: str) -> dict[str, tuple[str, str]]:
    result = {}
    for item in git("ls-tree", "-rlz", revision).decode().split("\0"):
        if item:
            header, path = item.split("\t", 1)
            _, _, blob, size = header.split()
            result[path] = (blob, size)
    return result


def role(path: str) -> str:
    for prefix, group in (
        ("research/strategy_experiment/", "frozen comparison trees"),
        ("backtester/strategy_cards/", "catalog"),
        ("research/papers/strategy_research/", "research profiles"),
        ("research/papers/", "research papers and supplements"),
        ("research/results/", "result collection"),
        ("research/json/", "study archives"),
        ("research/hype-suite/", "HYPE and ZEC bundles"),
        ("papers/", "publication collection"),
    ):
        if path.startswith(prefix):
            return group
    file = Path(path)
    if {"tests", "test", "__tests__"}.intersection(file.parts) or (
        file.name.startswith("test_") or ".test." in file.name or ".spec." in file.name
    ):
        return "software tests and fixtures"
    if path.startswith("research/"):
        return "other research including runners"
    if path.startswith("docs/"):
        return "documentation and support"
    return "other repository files"


def inspect_table(path: str, blob: str) -> tuple[str, int | str]:
    """Identify standalone research tables without conflating rows with trials."""
    if not path.startswith("research/") or not path.endswith(
        (".csv", ".json", ".jsonl", ".gz", ".zip", ".zlib")
    ):
        return "", ""
    raw = git("cat-file", "blob", blob)
    if path.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if archive.testzip() is not None:
                raise ValueError(f"ZIP integrity check failed for {path}")
            return "ZIP members", len(archive.infolist())
    if path.endswith((".gz", ".zlib")):
        raw = gzip.decompress(raw) if path.endswith(".gz") else zlib.decompress(raw)
        path = path.rsplit(".", 1)[0]
    data = raw.decode("utf-8-sig")
    if path.endswith(".jsonl"):
        count = 0
        configs = 0
        for line in io.StringIO(data):
            if line.strip():
                record = json.loads(line)
                count += 1
                if path.startswith("research/json/lab/global/"):
                    configs += record["body"].get("n_configs", 0)
        if configs:
            print(path, configs, "recorded configurations")
        return "JSONL", count
    if path.endswith(".csv"):
        rows = csv.reader(io.StringIO(data))
        header = next(rows, [])
        return f"CSV ({len(header)} columns)", sum(1 for row in rows if row)
    obj = json.loads(data)
    return type(obj).__name__, len(obj) if isinstance(obj, (list, dict)) else ""


def inventory() -> bytes:
    previous = tree(PREVIOUS)
    current = tree(REVIEW)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
        [
            "revision",
            "path",
            "role",
            "change_since_" + PREVIOUS[:7],
            "blob",
            "bytes",
            "identical_to",
            "structure",
            "data_rows_or_top_level_items",
        ]
    )
    seen = {}
    groups = Counter()
    changes = Counter()
    tables = Counter()
    for path, (blob, size) in current.items():
        group = role(path)
        groups[group] += 1
        change = (
            "added"
            if path not in previous
            else ("unchanged" if previous[path][0] == blob else "modified")
        )
        if path.startswith("research/"):
            changes[change] += 1
        structure, count = inspect_table(path, blob)
        if structure:
            tables[
                "".join(Path(path).suffixes[-2:])
                if path.endswith((".gz", ".zlib"))
                else Path(path).suffix
            ] += 1
        writer.writerow(
            [
                REVIEW,
                path,
                group,
                change,
                blob,
                size,
                seen.get(blob, ""),
                structure,
                count,
            ]
        )
        seen.setdefault(blob, path)
    removed = sum(p.startswith("research/") for p in previous.keys() - current.keys())
    print(f"{len(current)} paths, {len(seen)} distinct blobs", dict(groups))
    print("Research paths", dict(changes), "removed", removed, "parsed", dict(tables))
    return stream.getvalue().encode()


def results(name: str) -> list[dict[str, str]]:
    data = git("show", f"{REVIEW}:research/results/{name}.csv")
    return list(csv.DictReader(io.StringIO(data.decode())))


def comparisons() -> None:
    rows = results("deposit_replay")
    groups = {}
    for row in rows:
        key = row["strategy"], row["leverage"], row["costs"]
        panel = groups.setdefault(key, {})
        if row["rule"] in panel:
            raise ValueError(f"Duplicate sizing rule in {key}")
        panel[row["rule"]] = row
    rules = sorted({row["rule"] for row in rows})
    for key, panel in groups.items():
        if sorted(panel) != rules or len({r["signals"] for r in panel.values()}) != 1:
            raise ValueError(f"Incomplete or unmatched sizing panel {key}")
    print(
        "minimum signals | rule | cases | positive | stopped | higher net | "
        "higher net per 100 | deeper drawdown vs fixed"
    )
    for minimum in (1, 101):
        for rule in rules:
            pairs = [
                (p[rule], p["fixed"])
                for p in groups.values()
                if int(p["fixed"]["signals"]) >= minimum
            ]
            print(
                minimum,
                rule,
                len(pairs),
                sum(float(r["net"]) > 0 for r, _ in pairs),
                sum(int(r["n"]) < int(r["signals"]) for r, _ in pairs),
                *(
                    sum(float(r[k]) > float(f[k]) for r, f in pairs)
                    for k in ("net", "net_per_100", "drawdown")
                ),
            )
    minute = results("minute_sweep_x1_common")
    print(
        "Minute rows, gross positive, net positive",
        len(minute),
        *(
            sum(float(r[k]) > 0 for r in minute)
            for k in ("gross_return_pct", "net_return_pct")
        ),
    )
    trials = results("cpcv_results") + results("cpcv_combos_results")
    eligible = [r for r in trials if r["insufficient"] == "False"]
    positive = [r for r in eligible if float(r["median_sharpe"]) > 0]
    print(
        "CPCV total, eligible, positive Sharpe, also positive median return",
        len(trials),
        len(eligible),
        len(positive),
        sum(float(r["median_path_return"]) > 0 for r in positive),
    )


def exit_comparisons() -> None:
    """Pair the exit, cost, entry and delay variations by the same market window."""
    fields = ("strategy", "asset", "source", "first", "last", "minutes")
    exits = {
        "profit",
        "atr",
        "chandelier",
        "time",
        "momentum",
        "vwap",
        "regime",
        "volatility",
        "partial",
        "equilibrium",
        "expectancy",
        "half_life",
        "drawdown",
    }
    for rule in (
        "profit",
        "atr",
        "time",
        "partial",
        "chandelier",
        "half_life",
        "drawdown",
    ):
        exits.update((f"{rule}_0.8", f"{rule}_1.2"))
    cases = exits | {
        "opposite",
        "cost_2x",
        "cost_3x",
        "delay_2",
        "delay_3",
        "cost_gate_1.5",
        "cost_gate_2",
        "cost_gate_3",
        "cost_gate_5",
    }
    matrix = {name: {} for name in cases}
    for row in results("opportunity_matrix"):
        name = row["case"]
        if name in cases:
            key = tuple(row[field] for field in fields)
            if key in matrix[name]:
                raise ValueError(f"Duplicate path in {name}: {key}")
            matrix[name][key] = row
    base = matrix["opposite"]
    print(
        "case | paths | higher | lower | median delta pp | positive | positive"
        " excluding two largest contributions | inactive"
    )
    for name in sorted(cases):
        panel = matrix[name]
        if not base or panel.keys() != base.keys():
            raise ValueError(f"Unmatched paths in {name}")
        deltas = []
        for key, row in panel.items():
            original = float(base[key]["net_pct"])
            revised = float(row["net_pct"])
            deltas.append(revised - original)
            if name in exits and original <= 0 < revised:
                print(
                    "Exit turned positive",
                    name,
                    key,
                    original,
                    revised,
                    row["without_two_best_pp"],
                )
        print(
            name,
            len(panel),
            sum(d > 0 for d in deltas),
            sum(d < 0 for d in deltas),
            round(median(deltas), 3),
            sum(float(r["net_pct"]) > 0 for r in panel.values()),
            sum(float(r["without_two_best_pp"]) > 0 for r in panel.values()),
            sum(float(r["episodes"]) == 0 for r in panel.values()),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--write", type=Path, help="create a new private CSV")
    output.add_argument(
        "--check", type=Path, help="compare an existing CSV byte for byte"
    )
    args = parser.parse_args()
    data = inventory()
    comparisons()
    exit_comparisons()
    print("Inventory SHA-256", hashlib.sha256(data).hexdigest())
    if args.check and args.check.read_bytes() != data:
        raise SystemExit("Inventory mismatch")
    if args.write:
        fd = os.open(args.write, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)


if __name__ == "__main__":
    main()
