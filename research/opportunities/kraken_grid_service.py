"""Manage the macOS user LaunchAgent for the independent Kraken grid paper study."""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .kraken_walk_service import _checked, _installed, _user_home

LABEL = "io.skaas.solmargintrader.kraken-grid-paper"
MODULE = "research.opportunities.kraken_grid_paper"
ROOT = Path(__file__).resolve().parents[2]
INTERVAL = 900
ACTIONS = ("install", "status", "uninstall")


def _document(state: Path) -> dict:
    # Resolving the venv interpreter symlink would lose the research packages.
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-E", "-s", "-B", "-m", MODULE, "step"],
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "StartInterval": INTERVAL,
        "ProcessType": "Background",
        "Umask": 0o077,
        "StandardErrorPath": str(state / "launchd.stderr.log"),
    }


def _control(*args: str) -> str | None:
    result = subprocess.run(
        ["/bin/launchctl", *args],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if result.returncode == 0:
        return result.stdout
    if args[0] == "print" and "could not find service" in result.stderr.lower():
        return None
    # launchctl can include private environment variables in diagnostics.
    raise ValueError(
        f"launchctl {args[0]} failed with exit {result.returncode} for {LABEL}"
    )


def _probe(target: str, path: Path, doc: dict) -> dict:
    output = _control("print", target)
    if output is None:
        return {"loaded": False, "running": False, "pid": None, "last_exit_code": None}
    lines = [line.strip() for line in output.splitlines()]
    try:
        start = lines.index("arguments = {") + 1
        args = lines[start : lines.index("}", start)]
    except ValueError:
        args = []
    interval = re.search(r"(?m)^\s*run interval = (\d+)", output)
    if (
        f"path = {path}" not in lines
        or f"working directory = {ROOT}" not in lines
        or f"program = {sys.executable}" not in lines
        or args != doc["ProgramArguments"]
        or (interval and int(interval[1]) != INTERVAL)
    ):
        raise ValueError(f"Loaded service does not match {path}")
    pid = re.search(r"(?m)^[ \t]*pid = ([1-9][0-9]*)[ \t]*$", output)
    code = re.search(r"(?m)^[ \t]*last exit code = (-?\d+)[ \t]*$", output)
    return {
        "loaded": True,
        "running": "state = running" in lines and pid is not None,
        "pid": int(pid[1]) if pid else None,
        "last_exit_code": int(code[1]) if code else None,
    }


def _check_study(home: Path, state: Path, log: Path) -> None:
    parent = home
    for part in state.relative_to(home).parts:
        parent /= part
        if not _checked(parent, directory=True):
            raise ValueError("Initialize the Kraken grid paper study first.")
    if state.stat().st_mode & 0o077 or not _checked(state / "study.json"):
        raise ValueError(f"Expected a private initialized paper study at {state}")
    if not _checked(log):
        log.touch(mode=0o600, exist_ok=False)


def manage(action: str) -> dict:
    """Verify both the exact plist and the loaded program before taking control."""
    if action not in ACTIONS:
        raise ValueError("Unknown grid paper service action")
    home = _user_home()
    state = home / ".local/share/solmargintrader/kraken-grid-paper"
    path = home / "Library/LaunchAgents" / f"{LABEL}.plist"
    doc = _document(state)
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{LABEL}"
    for directory in (path.parent.parent, path.parent):
        _checked(directory, directory=True)
    installed = _installed(path, doc)
    if action == "install":
        _check_study(home, state, Path(doc["StandardErrorPath"]))
    job = _probe(target, path, doc)
    if job["loaded"] and not installed:
        raise ValueError("Loaded grid job has no matching plist")
    if action == "install":
        if not installed:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Publish atomically without replacing a late competing writer.
            with tempfile.NamedTemporaryFile(dir=path.parent) as stream:
                stream.write(plistlib.dumps(doc))
                stream.flush()
                os.link(stream.name, path)
        if not _installed(path, doc):
            raise ValueError(f"Missing LaunchAgent at {path}")
        _control("enable", target)
        if not _probe(target, path, doc)["loaded"]:
            _control("bootstrap", domain, str(path))
    elif action == "uninstall" and installed and job["loaded"]:
        _control("bootout", target)
    if action != "status":
        # A one-shot step may finish before the first probe. Idle is healthy.
        for _ in range(20):
            job = _probe(target, path, doc)
            if job["loaded"] == (action == "install"):
                break
            time.sleep(0.25)
        else:
            raise ValueError(f"LaunchAgent did not reach requested state for {LABEL}")
        if action == "uninstall" and installed and _installed(path, doc):
            path.unlink()
    return {
        "label": LABEL,
        "plist": str(path),
        "state_dir": str(state),
        "stderr": doc["StandardErrorPath"],
        "working_directory": str(ROOT),
        "installed": _installed(path, doc),
        "start_interval": INTERVAL,
        **job,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    try:
        result = manage(parser.parse_args().action)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
