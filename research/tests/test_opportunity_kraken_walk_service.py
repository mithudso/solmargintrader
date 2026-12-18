"""Exercise the user LaunchAgent with a temporary home and simulated launchctl."""

from __future__ import annotations

import os
import plistlib
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_walk_service as service


class PaperService(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.state = self.home / ".local/share/solmargintrader/kraken-forward"
        self.plist = self.home / "Library/LaunchAgents" / f"{service.LABEL}.plist"
        self.doc = service._document(self.state)
        self.loaded = False
        self.ready = True
        self.conflict = False
        self.actions = []
        self.error = None
        self.enterContext(patch.object(service, "_user_home", return_value=self.home))
        self.enterContext(patch.object(service.time, "sleep"))
        self.enterContext(
            patch.object(service.subprocess, "run", side_effect=self.launchctl)
        )

    def launchctl(self, args, **kwargs):
        self.assertEqual(args[0], "/bin/launchctl")
        self.assertIn("timeout", kwargs)
        action = args[1]
        target = f"gui/{os.getuid()}/{service.LABEL}"
        if action == "bootstrap":
            self.assertEqual(args[2:], [f"gui/{os.getuid()}", str(self.plist)])
        else:
            self.assertEqual(args[2:], [target])
        if self.error == action:
            return subprocess.CompletedProcess(args, 5, "DO_NOT_ECHO", "domain missing")
        output = ""
        if action == "print":
            if not self.loaded:
                return subprocess.CompletedProcess(
                    args, 113, "", "Could not find service"
                )
            argv = list(self.doc["ProgramArguments"])
            if self.conflict:
                argv[-1] = "different"
            output = "\n".join(
                [
                    f"{target} = {{",
                    f"\tpath = {self.plist}",
                    f"\tprogram = {argv[0]}",
                    "\targuments = {",
                    *(f"\t\t{x}" for x in argv),
                    "\t}",
                    f"\tworking directory = {service.ROOT}",
                    "\tstate = running",
                    "\tpid = 618" if self.ready else "",
                    "}",
                ]
            )
        else:
            self.actions.append(action)
            if action == "bootstrap":
                self.assertFalse(self.loaded)
                self.loaded = True
            elif action == "bootout":
                self.loaded = False
        return subprocess.CompletedProcess(args, 0, output, "")

    def test_install_stop_resume_remove_preserves_data(self):
        self.assertFalse(service.manage("status")["installed"])
        self.assertFalse(self.state.exists())
        self.assertFalse(self.plist.exists())
        result = service.manage("install")
        self.assertTrue(result["running"])
        doc = plistlib.loads(self.plist.read_bytes())
        self.assertEqual(
            doc["ProgramArguments"],
            [
                sys.executable,
                "-E",
                "-s",
                "-B",
                "-m",
                "research.opportunities.kraken_walk",
                "run",
            ],
        )
        self.assertEqual(
            doc["WorkingDirectory"], str(Path(__file__).resolve().parents[2])
        )
        self.assertTrue(doc["KeepAlive"] and doc["RunAtLoad"])
        self.assertGreaterEqual(doc["ThrottleInterval"], 30)
        self.assertEqual(doc["Umask"], 0o077)
        self.assertEqual(stat.S_IMODE(self.plist.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(Path(result["stderr"]).stat().st_mode), 0o600)
        evidence = self.state / "paper.db"
        evidence.write_bytes(b"balances")
        self.assertEqual(service.manage("install")["pid"], 618)
        self.assertEqual(service.manage("status")["pid"], 618)
        self.assertEqual(self.actions.count("bootstrap"), 1)
        self.assertFalse(service.manage("stop")["loaded"])
        self.assertTrue(service.manage("stop")["installed"])
        self.assertEqual(self.actions.count("bootout"), 1)
        self.assertEqual(service.manage("start")["pid"], 618)
        self.assertFalse(service.manage("uninstall")["installed"])
        self.assertFalse(service.manage("uninstall")["loaded"])
        self.assertFalse(self.plist.exists())
        self.assertEqual(evidence.read_bytes(), b"balances")

    def test_foreign_plist_and_symlink_are_untouched(self):
        self.plist.parent.mkdir(parents=True)
        self.plist.write_bytes(b"mine")
        for action in service.ACTIONS:
            with self.assertRaisesRegex(ValueError, "differs"):
                service.manage(action)
        self.assertEqual(self.plist.read_bytes(), b"mine")
        self.plist.unlink()
        self.plist.symlink_to(self.home / "elsewhere")
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            service.manage("install")
        self.assertTrue(self.plist.is_symlink())
        self.assertEqual(self.actions, [])

    def test_loaded_job_requires_matching_arguments_and_disk_identity(self):
        self.loaded = True
        with self.assertRaisesRegex(ValueError, "ownership"):
            service.manage("stop")
        self.plist.parent.mkdir(parents=True)
        self.plist.write_bytes(plistlib.dumps(self.doc))
        self.conflict = True
        for action in service.ACTIONS:
            with self.assertRaisesRegex(ValueError, "does not match"):
                service.manage(action)
        self.assertTrue(self.plist.exists())
        self.assertEqual(self.actions, [])

    def test_bootstrap_failure_and_missing_pid_are_not_success(self):
        self.error = "print"
        with self.assertRaisesRegex(ValueError, "print failed") as exc:
            service.manage("install")
        self.assertNotIn("DO_NOT_ECHO", str(exc.exception))
        self.assertFalse(self.plist.exists())
        self.error = "bootstrap"
        with self.assertRaisesRegex(ValueError, "bootstrap failed"):
            service.manage("install")
        self.error = None
        self.ready = False
        with self.assertRaisesRegex(ValueError, "did not reach"):
            service.manage("start")
        self.assertFalse(service.manage("status")["running"])
        self.error = "bootout"
        with self.assertRaisesRegex(ValueError, "bootout failed"):
            service.manage("uninstall")
        self.assertTrue(self.plist.exists())

    def test_symlinked_log_cannot_overwrite_evidence(self):
        self.state.mkdir(parents=True)
        evidence = self.state / "evidence"
        evidence.write_bytes(b"history")
        Path(self.doc["StandardErrorPath"]).symlink_to(evidence)
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            service.manage("install")
        self.assertEqual(self.actions, [])
        self.assertEqual(evidence.read_bytes(), b"history")

    def test_late_conflicting_plist_survives_install(self):
        publish = os.link

        def competing_writer(source, target):
            self.plist.write_bytes(b"foreign")
            publish(source, target)

        with (
            patch.object(service.os, "link", side_effect=competing_writer),
            self.assertRaises(FileExistsError),
        ):
            service.manage("install")
        self.assertEqual(self.plist.read_bytes(), b"foreign")
        self.assertEqual(self.actions, [])

    def test_no_start_without_install_and_no_generic_command(self):
        with self.assertRaisesRegex(ValueError, "Install"):
            service.manage("start")
        with self.assertRaisesRegex(ValueError, "Unknown"):
            service.manage("anything-else")
        self.assertEqual(self.actions, [])


class UserDomain(unittest.TestCase):
    def test_root_and_non_macos_rejected_before_any_control_call(self):
        with patch.object(service.subprocess, "run") as launch:
            for platform, uid in (("darwin", 0), ("linux", 501)):
                with (
                    patch.object(sys, "platform", platform),
                    patch.object(os, "getuid", return_value=uid),
                    self.assertRaisesRegex(ValueError, "regular macOS user"),
                ):
                    service.manage("install")
            launch.assert_not_called()
