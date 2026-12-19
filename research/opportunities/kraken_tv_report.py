"""Build the local TradingView fee study as one portable offline page."""

from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path

COVERAGE = ("id", "coin", "kind", "title", "basis", "rule", "url", "reason", "flag")
MEASURES = (
    "equity",
    "ret_pct",
    "gross_pct",
    "limit_at_taker_pct",
    "nofee_pct",
    "hold_pct",
    "max_dd_pct",
    "fees",
    "fills",
    "buys",
    "sells",
    "turnover",
    "peak_tier",
    "end_tier",
    "end_volume",
    "inventory",
    "cash",
    "rejects",
    "misses",
    "partials",
    "eligible",
)
OPTIONAL = ("peak_tier", "end_tier", "end_volume", "limit_at_taker_pct")
WINDOWS = ("development", "evaluation")
MODELS = ("maker", "stress", "taker", "app")


def _read(path: Path, fields: tuple[str, ...]):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not set(fields).issubset(reader.fieldnames or ()):
            raise ValueError(f"Missing fields in {path.name}")
        for row in reader:
            if None in row or any(row[field] is None for field in fields):
                raise ValueError(f"Malformed record in {path.name}")
            yield row


def _number(row: dict, field: str) -> float | int | None:
    value = row[field]
    if not value and field in OPTIONAL:
        return None
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Nonfinite {field}")
    return int(number) if number.is_integer() else number


def _data(folder: Path) -> dict:
    # Bind by script AND coin. Plot selection and exclusions may vary by market.
    coverage, records = [], []
    lookup = {}
    for row in _read(folder / "coverage.csv", COVERAGE):
        key = (row["id"], row["coin"])
        if not row["id"] or key in lookup:
            raise ValueError("Missing or duplicate source key")
        lookup[key] = len(coverage)
        coverage.append({k: row[k] for k in COVERAGE})

    seen = set()
    for row in _read(
        folder / "accounts.csv", ("id", "coin", "window", "model", *MEASURES)
    ):
        idx = lookup.get((row["id"], row["coin"]))
        if idx is None or not row["coin"] or coverage[idx]["reason"]:
            raise ValueError("Account has no matching evaluated source")
        key = (idx, row["window"], row["model"])
        if key in seen or key[1] not in WINDOWS or key[2] not in MODELS:
            raise ValueError("Unknown or duplicate scenario")
        seen.add(key)
        records.append([*key, *(_number(row, field) for field in MEASURES)])
    return {"coverage": coverage, "fields": MEASURES, "accounts": records}


def build(folder: Path) -> Path:
    """Publish one page. Only base64 characters from the CSVs enter the HTML."""
    data = json.dumps(_data(folder), separators=(",", ":"), ensure_ascii=False).encode()
    packed = base64.b64encode(gzip.compress(data, compresslevel=3, mtime=0)).decode()
    src = Path(__file__)
    script = src.with_suffix(".js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    page = (
        src.with_suffix(".html")
        .read_text(encoding="utf-8")
        .replace("{{HASH}}", digest)
        .replace("{{STYLE}}", src.with_suffix(".css").read_text(encoding="utf-8"))
        .replace("{{SCRIPT}}", script)
        .replace("{{DATA}}", packed)
    )
    output = folder / "index.html"
    output.write_text(page, encoding="utf-8")
    return output
