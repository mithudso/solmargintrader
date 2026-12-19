"""Exercise the dashboard timer without starting or stopping any real jobs."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_monitor_service as service


class MonitorService(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.home / ".local/share/solmargintrader/kraken-monitor"
        self.state.mkdir(mode=0o700, parents=True)
        self.page = self.state / "index.html"
        self.page.write_bytes(b"paper")
        self.page.chmod(0o600)
        self.log = self.state / "launchd.stderr.log"
        self.plist = self.home / "Library/LaunchAgents" / f"{service.LABEL}.plist"
        self.enterContext(patch.object(service, "_user_home", return_value=self.home))
        self.enterContext(patch.object(service.time, "sleep"))
        self.enterContext(patch.object(subprocess, "run", side_effect=self.launchctl))
        self.domain = f"gui/{os.getuid()}"
        self.target = f"{self.domain}/io.skaas.solmargintrader.kraken-monitor"
        self.actions = []
        self.error = None
        self.loaded = False
        self.response = f"""{self.target} = {{
\tpath = {self.plist}
\tstate = not running
\tprogram = {sys.executable}
\targuments = {{
\t\t{sys.executable}
\t\t-E
\t\t-s
\t\t-B
\t\t-m
\t\tresearch.opportunities.kraken_monitor
\t\trefresh
\t}}
\tworking directory = {Path(__file__).resolve().parents[2]}
\tstderr path = {self.log}
\tenvironment = {{
\t\tPRIVATE
\t\tpid = 999
\t}}
\truns = 3
\tlast exit code = 0
\trun interval = 30 seconds
}}"""

    def launchctl(self, args, **kwargs):
        exe, action, *params = args
        self.assertEqual(exe, "/bin/launchctl")
        self.assertEqual(kwargs["timeout"], 15)
        self.assertEqual(
            params,
            [self.domain, str(self.plist)] if action == "bootstrap" else [self.target],
        )
        if self.error == action:
            return subprocess.CompletedProcess(args, 5, "PRIVATE", "PRIVATE")
        if action == "print":
            if self.loaded:
                return subprocess.CompletedProcess(args, 0, self.response, "")
            return subprocess.CompletedProcess(args, 113, "", "Could not find service")
        self.actions.append(action)
        if action == "bootstrap":
            self.loaded = True
        elif action == "bootout":
            self.loaded = False
        return subprocess.CompletedProcess(args, 0, "", "")

    def test_idle_timer_only_refreshes_dashboard_and_preserves_artifacts(self):
        self.assertFalse(service.manage("status")["installed"])
        self.assertFalse(self.log.exists())
        status = service.manage("install")
        self.assertTrue(status["loaded"] and status["installed"])
        self.assertFalse(status["running"])
        self.assertEqual(status["runs"], 3)
        self.assertIsNone(status["pid"])
        self.assertEqual(status["last_exit_code"], 0)
        self.assertNotIn("PRIVATE", str(status))
        self.assertEqual(
            plistlib.loads(self.plist.read_bytes()),
            {
                "Label": "io.skaas.solmargintrader.kraken-monitor",
                "ProgramArguments": [
                    sys.executable,
                    "-E",
                    "-s",
                    "-B",
                    "-m",
                    "research.opportunities.kraken_monitor",
                    "refresh",
                ],
                "WorkingDirectory": str(Path(__file__).resolve().parents[2]),
                "RunAtLoad": True,
                "StartInterval": 30,
                "ProcessType": "Background",
                "Umask": 0o077,
                "StandardErrorPath": str(self.log),
            },
        )
        self.assertEqual(
            (self.plist.stat().st_mode | self.log.stat().st_mode) & 0o077, 0
        )
        service.manage("install")
        self.assertEqual(self.actions.count("bootstrap"), 1)
        self.assertFalse(service.manage("uninstall")["loaded"])
        self.assertFalse(self.plist.exists())
        self.assertFalse(service.manage("uninstall")["installed"])
        self.assertEqual(self.actions.count("bootout"), 1)
        self.assertEqual(self.page.read_bytes(), b"paper")
        self.assertTrue(self.log.exists())

    def test_running_job_preserves_last_exit_failure(self):
        service.manage("install")
        self.response = self.response.replace(
            "not running", "running\n\tpid = 41"
        ).replace("exit code = 0", "exit code = 7")
        status = service.manage("status")
        self.assertTrue(status["running"])
        self.assertEqual(status["pid"], 41)
        self.assertEqual(status["last_exit_code"], 7)

    def test_refuse_foreign_or_ambiguous_job(self):
        self.loaded = True
        with self.assertRaisesRegex(ValueError, "matching plist"):
            service.manage("install")
        self.assertFalse(self.log.exists())
        self.plist.parent.mkdir(parents=True)
        self.plist.write_bytes(plistlib.dumps(service._document(self.state)))
        original = self.response
        for field in (
            self.target,
            str(self.plist),
            str(self.log),
            "program =",
            "working directory =",
            "refresh",
            "30 seconds",
        ):
            with self.subTest(field=field):
                self.response = original.replace(field, "different")
                with self.assertRaisesRegex(ValueError, "does not match"):
                    service.manage("uninstall")
        self.plist.write_bytes(b"another service")
        for action in service.ACTIONS:
            with self.assertRaisesRegex(ValueError, "differs"):
                service.manage(action)
        self.assertEqual(self.plist.read_bytes(), b"another service")
        self.assertEqual(self.actions, [])

    def test_refuse_missing_or_unsafe_paths(self):
        self.log.symlink_to(self.page)
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            service.manage("install")
        self.log.unlink()
        self.page.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "private"):
            service.manage("install")
        self.page.unlink()
        with self.assertRaisesRegex(ValueError, "private"):
            service.manage("install")
        self.state.rmdir()
        with self.assertRaisesRegex(ValueError, "Refresh"):
            service.manage("install")
        self.assertFalse(self.plist.exists())
        self.assertEqual(self.actions, [])

    def test_control_errors_preserve_plist_and_hide_environment(self):
        self.error = "print"
        with self.assertRaisesRegex(ValueError, "print failed") as problem:
            service.manage("install")
        self.assertNotIn("PRIVATE", str(problem.exception))
        self.error = "bootout"
        service.manage("install")
        with self.assertRaisesRegex(ValueError, "bootout failed"):
            service.manage("uninstall")
        self.assertTrue(self.plist.exists())
        self.assertEqual(self.page.read_bytes(), b"paper")
        with self.assertRaisesRegex(ValueError, "Unknown"):
            service.manage("start")
