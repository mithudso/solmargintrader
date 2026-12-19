"""Dashboard publication and status checks never control the two studies."""

import base64
import hashlib
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_monitor as monitor


class MonitorPublication(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "share" / "paper"
        self.root.mkdir(parents=True)
        self.directory = self.root / monitor.MONITOR
        self.html = self.directory / "index.html"
        self.script = self.directory / "snapshot.js"

    def test_polling_semantics_and_no_control_actions(self):
        poll = {
            "installed": True,
            "loaded": True,
            "running": False,
            "last_exit_code": 0,
        }
        for source, overrides, expected in (
            ("walk", {}, "error"),
            ("walk", {"running": True}, "ok"),
            ("grid", {}, "ok"),
            ("grid", {"loaded": False}, "error"),
            ("grid", {"last_exit_code": 1}, "error"),
            ("grid", {"last_exit_code": None}, "unknown"),
            ("grid", {"running": True, "last_exit_code": None}, "ok"),
        ):
            with (
                self.subTest(source=source, overrides=overrides),
                patch.object(
                    monitor.SOURCES[source], "manage", return_value=poll | overrides
                ) as query,
            ):
                self.assertEqual(monitor.collector(source)["state"], expected)
                query.assert_called_once_with("status")

    def test_missing_studies_are_not_created_or_replaced_by_sample_values(self):
        with (
            patch.object(
                monitor.kraken_walk_service,
                "manage",
                side_effect=ValueError("private diagnostic"),
            ),
            patch.object(
                monitor.kraken_grid_service,
                "manage",
                side_effect=OSError("private diagnostic"),
            ),
        ):
            result = monitor.refresh(self.root)
        self.assertEqual(list(self.root.iterdir()), [self.directory])
        for name in ("walk", "grid"):
            self.assertEqual(result[name]["state"], "unavailable")
            self.assertEqual(result[name]["service"]["state"], "unknown")
            self.assertEqual(result[name]["rows"], [])
        self.assertNotIn(b"private diagnostic", self.script.read_bytes())
        for f in (self.directory, self.script, self.html):
            self.assertFalse(f.stat().st_mode & 0o077)
        self.assertEqual(
            json.loads(self.script.read_bytes()[len(monitor.CALLBACK) : -3]), result
        )

    def test_shell_has_pinned_bootstrap_and_no_remote_assets(self):
        shell = monitor.shell()
        self.assertTrue(shell.startswith(monitor.MARKER))
        boot = re.search(b"<script>(.*?)</script>", shell, re.DOTALL)[1]
        self.assertIn(
            b"'sha256-" + base64.b64encode(hashlib.sha256(boot).digest()) + b"'", shell
        )
        self.assertNotIn(b"{{SCRIPT", shell)
        self.assertIn(b"default-src 'none'", shell)
        self.assertNotRegex(shell, rb'(?:href|src)="https?://')
        self.assertIn(b"../kraken-forward/index.html", shell)
        self.assertIn(b"../kraken-grid-paper/index.html", shell)

    def test_update_preserves_shell_and_escapes_strings(self):
        data = {"generated": 1, "value": "</script><script>something()\u2028"}
        monitor.publish(self.directory, data)
        before = self.html.stat()
        previous = self.script.read_bytes()
        self.assertNotIn(b"<", previous)
        self.assertEqual(json.loads(previous[len(monitor.CALLBACK) : -3]), data)
        monitor.publish(self.directory, {"generated": 2})
        self.assertEqual(self.html.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertNotEqual(self.script.read_bytes(), previous)
        saved = self.script.read_bytes()
        with self.assertRaises(ValueError):
            monitor.publish(self.directory, data)
        with self.assertRaises(ValueError):
            monitor.publish(self.directory, {"generated": 3, "value": float("nan")})
        self.assertEqual(saved, self.script.read_bytes())

    def test_foreign_file_or_link_prevents_publication(self):
        self.directory.mkdir(mode=0o700)
        other = self.root / "unrelated"
        other.write_bytes(b"private")
        self.html.symlink_to(other)
        with self.assertRaises(ValueError):
            monitor.publish(self.directory, {"generated": 1})
        self.assertFalse(self.script.exists())
        self.assertEqual(other.read_bytes(), b"private")
        self.html.unlink()
        self.html.write_bytes(b"unrelated report")
        os.chmod(self.html, 0o600)
        with self.assertRaises(ValueError):
            monitor.publish(self.directory, {"generated": 2})
        self.assertEqual(self.html.read_bytes(), b"unrelated report")
        self.assertFalse(self.script.exists())

    def test_interrupted_write_keeps_previous_snapshot(self):
        monitor.publish(self.directory, {"generated": 1})
        before = self.script.read_bytes()
        with (
            patch.object(monitor.os, "replace", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            monitor.publish(self.directory, {"generated": 2})
        self.assertEqual(before, self.script.read_bytes())
        self.assertCountEqual(self.directory.iterdir(), [self.script, self.html])
