"""Publish a private, read-only overview of the two Kraken paper studies."""

from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from . import kraken_grid_service, kraken_walk_service
from .kraken_monitor_data import snapshot
from .kraken_monitor_guides import describe
from .kraken_walk_service import _checked

ROOT = Path.home() / ".local/share/solmargintrader"
MONITOR = "kraken-monitor"
SOURCES = {"walk": kraken_walk_service, "grid": kraken_grid_service}
MARKER = b"<!-- Kraken paper monitor v1 -->"
CALLBACK = b"window.krakenSnapshot("


def collector(name: str) -> dict:
    """A scheduled one-shot grid job is normally idle. The walk must stay up."""
    try:
        result = SOURCES[name].manage("status")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"state": "unknown", "label": "Job status unavailable"}
    if not result["loaded"] or not result["installed"]:
        return {"state": "error", "label": "Collector offline"}
    if result["running"]:
        return {"state": "ok", "label": "Running"}
    if name == "walk":
        return {"state": "error", "label": "Walk stopped"}
    if result["last_exit_code"] is None:
        return {"state": "unknown", "label": "Awaiting first poll"}
    if result["last_exit_code"] != 0:
        return {"state": "error", "label": "Last poll failed"}
    return {"state": "ok", "label": "Scheduled"}


def shell() -> bytes:
    base = Path(__file__)
    html, css, js = (
        base.with_suffix(ext).read_text(encoding="utf-8")
        for ext in (".html", ".css", ".js")
    )
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    return (
        html.replace("{{SCRIPT_HASH}}", digest)
        .replace("{{STYLES}}", css)
        .replace("{{SCRIPT}}", js)
    ).encode()


def payload(data: dict) -> bytes:
    # One JSON argument. In particular, never emit strings as JS source or HTML.
    raw = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return CALLBACK + raw.replace("<", r"\u003c").encode() + b");\n"


def _check_target(path: Path, marker: bytes) -> bool:
    if _checked(path):
        if path.stat().st_mode & 0o077:
            raise ValueError("Monitor file is not private")
        with path.open("rb") as f:
            if f.read(len(marker)) != marker:
                raise ValueError("Refusing to replace an unrelated file")
        return True
    return False


def _replace(path: Path, contents: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(contents)
            file.flush()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def publish(folder: Path, data: dict) -> None:
    """Use the directory as the publication lock. Never write to either source."""
    page, state = shell(), payload(data)
    folder.mkdir(mode=0o700, exist_ok=True)
    if not _checked(folder, directory=True) or folder.stat().st_mode & 0o077:
        raise ValueError("Expected a private monitor directory")
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        main, current = folder / "index.html", folder / "snapshot.js"
        installed = _check_target(main, MARKER)
        if _check_target(current, CALLBACK):
            raw = current.read_bytes()
            previous = json.loads(raw[len(CALLBACK) : -3])
            if previous["generated"] > data["generated"]:
                raise ValueError("Refusing an older monitor snapshot")
        _replace(current, state)
        if not installed or main.read_bytes() != page:
            _replace(main, page)
    finally:
        os.close(fd)


def refresh(root: Path) -> dict:
    for path in (root.parent.parent, root.parent, root):
        if not _checked(path, directory=True):
            raise ValueError("Missing paper data directory")
    data = snapshot(root, int(time.time()))
    for key in SOURCES:
        data[key]["service"] = collector(key)
        for row in data[key]["rows"]:
            try:
                row["guide"] = describe(key, row)
            except KeyError:
                # Preserve the ledger and the other rows if a future rule is unknown.
                row["warning"] = (
                    row["warning"] + " Strategy description unavailable."
                ).strip()
    data["generated"] = int(time.time())
    publish(root / MONITOR, data)
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("refresh",))
    parser.parse_args()
    os.umask(0o077)
    data = refresh(ROOT)
    print(
        json.dumps(
            {
                "dashboard": str(ROOT / MONITOR / "index.html"),
                "generated": data["generated"],
                **{
                    k: {
                        "accounts": len(data[k]["rows"]),
                        "state": data[k]["state"],
                        "collector": data[k]["service"]["label"],
                    }
                    for k in SOURCES
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
