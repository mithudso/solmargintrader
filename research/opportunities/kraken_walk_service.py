"""User LaunchAgent for the public-data Kraken walk. No trading credentials."""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LABEL = "io.skaas.solmargintrader.kraken-forward"
MODULE = "research.opportunities.kraken_walk"
ROOT = Path(__file__).resolve().parents[2]
ACTIONS = ("install", "start", "stop", "uninstall", "status")


def _user_home() -> Path:
    if sys.platform != "darwin" or os.getuid() == 0 or os.getuid() != os.geteuid():
        raise ValueError("Run as a regular macOS user in a logged-in session.")
    import pwd

    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    if not home.is_absolute() or home != Path.home():
        raise ValueError("Home does not match the current macOS user.")
    return home


def _document(state: Path) -> dict:
    # Keep the venv path. Resolving the interpreter symlink loses its packages.
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-E", "-s", "-B", "-m", MODULE, "run"],
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 60,
        "ProcessType": "Background",
        "Umask": 0o077,
        "StandardErrorPath": str(state / "launchd.stderr.log"),
    }


def _checked(path: Path, *, directory: bool = False) -> bool:
    """Reject links, other owners, special files and writable-by-others paths."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (
        info.st_uid != os.getuid()
        or not kind(info.st_mode)
        or (not directory and info.st_nlink != 1)
        or info.st_mode & 0o022
    ):
        raise ValueError(f"Unsafe service path {path}")
    return True


def _installed(path: Path, doc: dict) -> bool:
    if not _checked(path):
        return False
    if path.read_bytes() != plistlib.dumps(doc):
        raise ValueError(
            f"Existing LaunchAgent differs from this checkout or Python at {path}"
        )
    return True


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
    # launchctl print can include process environment. Never forward its dump.
    raise ValueError(
        f"launchctl {args[0]} failed with exit {result.returncode} for {LABEL}"
    )


def _probe(target: str, path: Path, doc: dict) -> dict:
    output = _control("print", target)
    if output is None:
        return {"loaded": False, "running": False, "pid": None}
    # Require the loaded job to match independently of the on-disk plist.
    lines = [line.strip() for line in output.splitlines()]
    try:
        begin = lines.index("arguments = {") + 1
        argv = lines[begin : lines.index("}", begin)]
    except ValueError:
        argv = []
    if (
        f"path = {path}" not in lines
        or f"working directory = {doc['WorkingDirectory']}" not in lines
        or argv != doc["ProgramArguments"]
        or f"program = {argv[0]}" not in lines
    ):
        raise ValueError(f"Loaded service does not match {path}")
    match = re.search(r"(?m)^[ \t]*pid = ([1-9][0-9]*)[ \t]*$", output)
    pid = int(match[1]) if match else None
    return {
        "loaded": True,
        "running": "state = running" in lines and pid is not None,
        "pid": pid,
    }


def _wait(target: str, path: Path, doc: dict, *, running: bool) -> dict:
    previous = None
    for _ in range(24):
        job = _probe(target, path, doc)
        if not running and not job["loaded"]:
            return job
        if running and job["running"] and job["pid"] == previous:
            return job
        previous = job["pid"] if job["running"] else None
        time.sleep(0.5)
    raise ValueError(
        f"LaunchAgent did not reach the requested state. Check {doc['StandardErrorPath']}"
    )


def manage(action: str) -> dict:
    """Install starts immediately. Stop persists across logins until start."""
    if action not in ACTIONS:
        raise ValueError("Unknown LaunchAgent action")
    home = _user_home()
    state = home / ".local/share/solmargintrader/kraken-forward"
    path = home / "Library/LaunchAgents" / f"{LABEL}.plist"
    doc = _document(state)
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{LABEL}"
    for directory in (path.parent.parent, path.parent):
        _checked(directory, directory=True)
    installed = _installed(path, doc)
    job = _probe(target, path, doc)
    if job["loaded"] and not installed:
        raise ValueError("Cannot establish ownership of a loaded job without its plist")
    if action in ("install", "start"):
        if action == "start" and not installed:
            raise ValueError("Install the Kraken paper LaunchAgent first.")
        parent = home
        for part in state.parent.relative_to(home).parts:
            parent = parent / part
            _checked(parent, directory=True)
        if not _checked(state, directory=True):
            state.mkdir(mode=0o700, parents=True, exist_ok=False)
        state.chmod(0o700)
        log = Path(doc["StandardErrorPath"])
        if not _checked(log):
            log.touch(mode=0o600, exist_ok=False)
        log.chmod(0o600)
        if not installed:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Publish the complete document in one step, without replacing a
            # conflicting plist that might have appeared after the initial probe.
            with tempfile.NamedTemporaryFile(dir=path.parent) as stream:
                stream.write(plistlib.dumps(doc))
                stream.flush()
                os.link(stream.name, path)
        path.chmod(0o600)
        _control("enable", target)
        job = _probe(target, path, doc)
        if not job["loaded"]:
            _control("bootstrap", domain, str(path))
        elif not job["running"]:
            _control("kickstart", target)
        job = _wait(target, path, doc, running=True)
    elif action in ("stop", "uninstall") and installed:
        _control("disable", target)
        job = _probe(target, path, doc)
        if job["loaded"]:
            _control("bootout", target)
            job = _wait(target, path, doc, running=False)
        if action == "uninstall" and _installed(path, doc):
            path.unlink()
    return {
        "label": LABEL,
        "plist": str(path),
        "state_dir": str(state),
        "stderr": doc["StandardErrorPath"],
        "working_directory": str(ROOT),
        "installed": _installed(path, doc),
        **job,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    args = parser.parse_args()
    try:
        result = manage(args.action)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
