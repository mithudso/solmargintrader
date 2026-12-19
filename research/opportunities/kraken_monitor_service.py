"""Schedule read-only Kraken dashboard updates in the current macOS login."""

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

LABEL = "io.skaas.solmargintrader.kraken-monitor"
MODULE = "research.opportunities.kraken_monitor"
ROOT = Path(__file__).resolve().parents[2]
INTERVAL = 30
ACTIONS = ("install", "status", "uninstall")


def _document(state: Path) -> dict:
    return {
        "Label": LABEL,
        # Keep the venv interpreter path, including the symlink.
        "ProgramArguments": [sys.executable, "-E", "-s", "-B", "-m", MODULE, "refresh"],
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
    # launchctl diagnostic text can contain the user's private environment.
    raise ValueError(
        f"launchctl {args[0]} failed with exit {result.returncode} for {LABEL}"
    )


def _probe(target: str, path: Path, doc: dict) -> dict:
    output = _control("print", target)
    if output is None:
        return {
            "loaded": False,
            "running": False,
            "pid": None,
            "last_exit_code": None,
            "runs": None,
        }
    # Check the actual job independently of the on-disk plist. Match top-level
    # fields only, ignoring nested environment, resource and child records.
    fields = dict(re.findall(r"(?m)^\t([a-z ]+) = (.*)$", output))
    argv = "\n".join("\t\t" + arg for arg in doc["ProgramArguments"])
    if (
        not output.startswith(f"{target} = {{\n")
        or fields.get("path") != str(path)
        or fields.get("program") != sys.executable
        or fields.get("working directory") != doc["WorkingDirectory"]
        or fields.get("stderr path") != doc["StandardErrorPath"]
        or fields.get("run interval") != f"{INTERVAL} seconds"
        or "\n\targuments = {\n" + argv + "\n\t}\n" not in output
    ):
        raise ValueError(f"Loaded service does not match {path}")

    def number(name: str) -> int | None:
        value = fields.get(name, "")
        return int(value) if re.fullmatch(r"-?\d+", value) else None

    pid = number("pid")
    return {
        "loaded": True,
        "running": fields.get("state") == "running" and bool(pid),
        "pid": pid,
        "runs": number("runs"),
        "last_exit_code": number("last exit code"),
    }


def _prepare(home: Path, state: Path, log: Path) -> None:
    parent = home
    for part in state.relative_to(home).parts:
        parent /= part
        if not _checked(parent, directory=True):
            raise ValueError(f"Refresh the Kraken monitor first at {state}")
    dashboard = state / "index.html"
    if (
        not _checked(dashboard)
        or (state.stat().st_mode | dashboard.stat().st_mode) & 0o077
    ):
        raise ValueError(f"Expected a private Kraken dashboard at {dashboard}")
    if not _checked(log):
        log.touch(mode=0o600, exist_ok=False)
    elif log.stat().st_mode & 0o077:
        raise ValueError(f"Expected a private service log at {log}")


def manage(action: str) -> dict:
    """Install, inspect or remove only the dashboard timer. Preserve all data."""
    if action not in ACTIONS:
        raise ValueError("Unknown Kraken monitor service action")
    home = _user_home()
    state = home / ".local/share/solmargintrader/kraken-monitor"
    path = home / "Library/LaunchAgents" / f"{LABEL}.plist"
    doc = _document(state)
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{LABEL}"
    for directory in (path.parent.parent, path.parent):
        _checked(directory, directory=True)
    installed = _installed(path, doc)
    job = _probe(target, path, doc)
    if job["loaded"] and not installed:
        raise ValueError("Loaded monitor has no matching plist")
    if action == "install":
        _prepare(home, state, Path(doc["StandardErrorPath"]))
        if not installed:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent) as stream:
                stream.write(plistlib.dumps(doc))
                stream.flush()
                os.link(stream.name, path)  # Never replace a competing writer.
        if not _installed(path, doc):
            raise ValueError(f"Missing LaunchAgent at {path}")
        _control("enable", target)
        if not _probe(target, path, doc)["loaded"]:
            _control("bootstrap", domain, str(path))
    elif action == "uninstall" and job["loaded"]:
        _control("bootout", target)
    if action != "status":
        # A successful timer normally sits idle between updates.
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
        "dashboard": str(state / "index.html"),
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
