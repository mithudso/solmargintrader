"""Test the interval LaunchAgent in a temporary home with a simulated launchctl."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_grid_service as service


class PaperService(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.home / ".local/share/solmargintrader/kraken-grid-paper"
        self.study = self.state / "study.json"
        self.plist = self.home / "Library/LaunchAgents" / f"{service.LABEL}.plist"
        self.enterContext(patch.object(service, "_user_home", return_value=self.home))
        self.enterContext(patch.object(service.time, "sleep"))
        self.enterContext(
            patch.object(service.subprocess, "run", side_effect=self.launch)
        )
        self.state.mkdir(mode=0o700, parents=True)
        self.study.write_bytes(b"{}")
        self.actions = []
        self.loaded = False
        self.running = False
        self.interval = 900
        self.error = None

    def launch(self, args, **kwargs):
        exe, verb, *params = args
        self.assertEqual(exe, "/bin/launchctl")
        self.assertEqual(kwargs["timeout"], 15)
        domain = f"gui/{os.getuid()}"
        target = domain + "/io.skaas.solmargintrader.kraken-grid-paper"
        self.assertEqual(
            params, [domain, str(self.plist)] if verb == "bootstrap" else [target]
        )
        if self.error == verb:
            return subprocess.CompletedProcess(args, 5, "PRIVATE", "PRIVATE")
        if verb == "print":
            if not self.loaded:
                return subprocess.CompletedProcess(
                    args, 113, "", "Could not find service"
                )
            doc = service._document(self.state)
            output = "\n".join(
                [
                    f"path = {self.plist}",
                    f"working directory = {service.ROOT}",
                    f"program = {sys.executable}",
                    "arguments = {",
                    *doc["ProgramArguments"],
                    "}",
                    f"run interval = {self.interval} seconds",
                    "last exit code = 0",
                    "state = running\npid = 82"
                    if self.running
                    else "state = not running",
                    "environment = {\nPRIVATE\n}",
                ]
            )
            return subprocess.CompletedProcess(args, 0, output, "")
        self.actions.append(verb)
        if verb == "bootstrap":
            self.loaded = True
        elif verb == "bootout":
            self.loaded = False
        return subprocess.CompletedProcess(args, 0, "", "")

    def test_interval_install_idle_status_and_preserved_evidence(self):
        self.assertFalse(service.manage("status")["installed"])
        installed = service.manage("install")
        self.assertTrue(installed["loaded"])
        self.assertTrue(installed["installed"])
        self.assertFalse(installed["running"])
        self.assertEqual(installed["last_exit_code"], 0)
        self.assertNotIn("PRIVATE", str(installed))
        self.assertEqual(
            plistlib.loads(self.plist.read_bytes()),
            {
                "Label": "io.skaas.solmargintrader.kraken-grid-paper",
                "ProgramArguments": [
                    sys.executable,
                    "-E",
                    "-s",
                    "-B",
                    "-m",
                    "research.opportunities.kraken_grid_paper",
                    "step",
                ],
                "WorkingDirectory": str(Path(__file__).resolve().parents[2]),
                "RunAtLoad": True,
                "StartInterval": 900,
                "ProcessType": "Background",
                "Umask": 0o077,
                "StandardErrorPath": str(self.state / "launchd.stderr.log"),
            },
        )
        self.assertEqual(self.plist.stat().st_mode & 0o077, 0)
        service.manage("install")
        self.assertEqual(self.actions.count("bootstrap"), 1)
        self.running = True
        self.assertEqual(service.manage("status")["pid"], 82)
        self.running = False
        self.assertFalse(service.manage("uninstall")["loaded"])
        self.assertFalse(self.plist.exists())
        self.assertEqual(self.study.read_bytes(), b"{}")
        self.assertFalse(service.manage("uninstall")["installed"])
        self.assertEqual(self.actions.count("bootout"), 1)

    def test_no_install_without_a_private_study(self):
        self.study.unlink()
        with self.assertRaises(ValueError):
            service.manage("install")
        self.study.write_bytes(b"{}")
        self.state.chmod(0o755)
        with self.assertRaises(ValueError):
            service.manage("install")
        self.assertFalse(self.plist.exists())
        self.assertEqual(self.actions, [])

    def test_refuse_symlinked_logs_and_unowned_plist(self):
        (self.state / "launchd.stderr.log").symlink_to(self.study)
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            service.manage("install")
        self.plist.parent.mkdir(parents=True)
        self.plist.write_bytes(b"unrelated")
        for action in service.ACTIONS:
            with self.assertRaises(ValueError):
                service.manage(action)
        self.assertEqual(self.plist.read_bytes(), b"unrelated")
        self.assertEqual(self.actions, [])

    def test_do_not_touch_another_loaded_service(self):
        self.loaded = True
        with self.assertRaisesRegex(ValueError, "matching plist"):
            service.manage("uninstall")
        self.plist.parent.mkdir(parents=True)
        self.plist.write_bytes(plistlib.dumps(service._document(self.state)))
        self.interval = 30
        with self.assertRaisesRegex(ValueError, "does not match"):
            service.manage("uninstall")
        self.assertEqual(self.actions, [])

    def test_errors_keep_state_and_do_not_leak_control_output(self):
        self.error = "print"
        with self.assertRaisesRegex(ValueError, "print failed") as problem:
            service.manage("install")
        self.assertNotIn("PRIVATE", str(problem.exception))
        self.error = None
        service.manage("install")
        self.error = "bootout"
        with self.assertRaisesRegex(ValueError, "bootout failed"):
            service.manage("uninstall")
        self.assertTrue(self.plist.exists())
        self.assertTrue(self.study.exists())
        with self.assertRaises(ValueError):
            service.manage("run")
