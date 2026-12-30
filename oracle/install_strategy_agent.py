"""Install isolated review and exit jobs. No credentials are copied into the archive."""

from __future__ import annotations

import argparse
import io
import os
import plistlib
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path

from .install_perps_api import _replace
from .perps_api import HOME, _private, policy_at
from .strategy_agent import exclusive
from .strategy_execution import DIRECTORY, arm, get, ledger, pending, require
from .strategy_lab import STEP, VERSION, encode
from .strategy_sources import Reads, account, journal

LABEL = "com.mitchhudson.solmargintrader.strategy"
JOBS = Path.home() / "Library" / "LaunchAgents"
PROGRAM = DIRECTORY / ("agent-" + VERSION + ".pyz")
FILES = {
    "oracle": (
        "gum_orders",
        "gum_signer",
        "perps_api",
        "strategy_lab",
        "strategy_sources",
        "strategy_execution",
        "strategy_agent",
    ),
    "eth_perps": ("console", "market", "gum"),
}


def archive(python):
    if not python.startswith("/") or any(c.isspace() for c in python):
        raise ValueError("absolute interpreter required")
    data = io.BytesIO()
    data.write(f"#!{python} -I\n".encode())
    root = Path(__file__).resolve().parents[1]
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("__main__.py", "from oracle.strategy_agent import main\nraise SystemExit(main())\n")
        for package, names in FILES.items():
            z.writestr(package + "/__init__.py", "")
            for name in names:
                path = f"{package}/{name}.py"
                z.writestr(path, (root / path).read_bytes())
    return data.getvalue()


def spec(name):
    config = {
        "Label": LABEL + "." + name,
        "ProgramArguments": [str(PROGRAM), "--" + name],
        "ProcessType": "Background",
        "Umask": 0o077,
        "StandardErrorPath": str(DIRECTORY / "errors.log"),
    }
    if name == "review":
        # launchd interval timers also accumulate the previous job's runtime.
        # Allow two minutes after bar close for the monitor to publish a plan.
        config["StartCalendarInterval"] = [{"Minute": m} for m in range(2, 60, STEP // 60)]
    else:
        config.update(RunAtLoad=True, StartInterval=20)
    return config


def launch(name):
    config = spec(name)
    path = JOBS / (config["Label"] + ".plist")
    domain = "gui/" + str(os.getuid())
    job = domain + "/" + config["Label"]
    command = ["/bin/launchctl"]
    running = subprocess.run([*command, "print", job], capture_output=True, check=False).returncode == 0
    if running or path.exists():
        require(path.is_file() and not path.is_symlink(), "different_job")
        prior = plistlib.loads(path.read_bytes())
        if prior != config:
            # Migrate only the original review job under the exclusive review
            # lock. Never unload a guard or replace another program's job.
            old = dict(config, RunAtLoad=True, StartInterval=STEP)
            old.pop("StartCalendarInterval", None)
            require(name == "review" and prior == old, "different_job")
            if running:
                subprocess.run([*command, "bootout", job], check=True)
                running = False
    if not running:
        _replace(path, plistlib.dumps(config), 0o600)
        subprocess.run([*command, "bootstrap", domain, str(path)], check=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", action="store_true", help="Bind the reviewed account-zero mandate once.")
    args = parser.parse_args()
    policy = policy_at(HOME)
    DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
    _private(DIRECTORY, True)
    JOBS.mkdir(parents=True, exist_ok=True)
    with exclusive(), closing(ledger(initialize=True)) as db:
        require(not get(db, "active") and not pending(db), "ownership_busy")
        if not args.arm:
            _replace(PROGRAM, archive(sys.executable), 0o700)
        else:
            with (
                zipfile.ZipFile(io.BytesIO(archive(sys.executable))) as expected,
                zipfile.ZipFile(PROGRAM) as found,
            ):
                require(
                    expected.namelist() == found.namelist()
                    and all(expected.read(n) == found.read(n) for n in expected.namelist()),
                    "wrong_build",
                )
            journal()
            account(policy, Reads())
            require(
                db.execute("SELECT 1 FROM cycles WHERE decisions IS NOT NULL").fetchone(),
                "verification_missing",
            )
        errors = DIRECTORY / "errors.log"
        if not os.path.lexists(errors):
            errors.touch(mode=0o600, exist_ok=False)
        _private(errors)
        launch("guard")
        launch("review")
        if args.arm:
            arm(db, policy)
        print(encode({"program": str(PROGRAM), "authorization": bool(get(db, "authorization"))}))


if __name__ == "__main__":
    main()
