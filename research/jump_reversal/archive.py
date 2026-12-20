"""Frozen gzip market archives. Only closed shards selected by the caller."""

import gzip
import json
import re
from pathlib import Path


def records(root: Path, symbol: str, stream: str, end_hour: str):
    """Yield in recorded order. Never reorder by exchange publication time."""
    if not re.fullmatch(r"[A-Z0-9]+", symbol) or not re.fullmatch(
        r"[a-z0-9-]+", stream
    ):
        raise ValueError("Invalid archive name")
    if not re.fullmatch(r"[0-9]{8}T[0-9]{2}", end_hour):
        raise ValueError("Use a UTC hour like 20261220T07")
    directory = root / symbol / stream
    for path in sorted(directory.glob(f"*/{symbol}-{stream}-*.jsonl.gz")):
        hour = path.name.removesuffix(".jsonl.gz").split("-")[-1]
        if not re.fullmatch(r"[0-9]{8}T[0-9]{2}", hour):
            raise ValueError(f"Unexpected shard {path.name}")
        if hour <= end_hour:
            with gzip.open(path, "rb") as f:
                for line in f:
                    yield json.loads(line)
