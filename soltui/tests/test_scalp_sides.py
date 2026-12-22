"""Scalp backtest and read-only Sniper scan through the soltui native host."""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from soltui import commands, scalp_sides

REPORT = {"strategies": 936, "verdict": "long", "anyShortOnlyPositive": False,
          "sets": [{"set": "base_first_60pct", "compared": 936, "shortBeatsLong": 246}]}


def done(stdout: str = "", stderr: str = "", code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=code, stdout=stdout, stderr=stderr)


class ScalpSidesTest(unittest.TestCase):
    def test_paper_monitor_refuses_unconfirmed_calls_and_client_paths(self):
        self.assertFalse(commands.COMMANDS["paper.monitor"].read_only)
        for payload in ({"action": "auto", "enabled": True}, {"action": "status", "path": "/tmp/custom"},
                        {"action": "trade", "live": True}):
            env = commands.dispatch("paper.monitor", {"request": payload}, surface="cli")
            self.assertFalse(env["ok"])
            self.assertEqual(env["error"]["code"], "paper_monitor")

    def test_registered_once_as_a_long_running_command(self):
        cmd = commands.COMMANDS["scalp.sides"]
        self.assertTrue(cmd.long_running)
        self.assertFalse(cmd.read_only)
        self.assertFalse(scalp_sides.register(commands), "a second registration is skipped, never a duplicate error")

    def test_register_adds_to_a_registry_without_it(self):
        registry: dict = {}

        def command(name, describe, params=(), **flags):
            def wrap(fn):
                registry[name] = (fn, flags)
                return fn
            return wrap

        fake = types.SimpleNamespace(COMMANDS=registry, command=command, CommandError=commands.CommandError)
        self.assertTrue(scalp_sides.register(fake))
        self.assertEqual(registry["scalp.sides"][1], {"read_only": False, "long_running": True})

    def test_runs_the_helper_with_this_interpreter_and_returns_its_report(self):
        with mock.patch.object(scalp_sides, "find_node", return_value="/opt/homebrew/bin/node"), \
             mock.patch.object(scalp_sides.subprocess, "run", return_value=done("exporting\n" + json.dumps(REPORT) + "\n")) as run:
            self.assertEqual(scalp_sides.run_sides(commands.CommandError), REPORT)
        argv = run.call_args.args[0]
        self.assertEqual(argv[0], "/opt/homebrew/bin/node")
        self.assertTrue(argv[1].endswith("extension/tools/scalp-sides.mjs"))
        self.assertEqual(argv[2:4], ["--json", "--python"])
        self.assertEqual(run.call_args.kwargs["timeout"], scalp_sides.TIMEOUT_S)

    def test_failures_are_plain_errors(self):
        cases = [
            ({"return_value": done(stderr="Traceback\nModuleNotFoundError: No module named 'numpy'\n", code=1)}, "failed", "numpy"),
            ({"side_effect": subprocess.TimeoutExpired(cmd="node", timeout=1)}, "timeout", "did not finish"),
            ({"return_value": done("not json\n")}, "failed", "no report"),
            ({"return_value": done(json.dumps({"verdict": "x"}) + "\n")}, "failed", "no sets"),
        ]
        for patch, code, words in cases:
            with self.subTest(code=code, words=words), \
                 mock.patch.object(scalp_sides, "find_node", return_value="/opt/homebrew/bin/node"), \
                 mock.patch.object(scalp_sides.subprocess, "run", **patch):
                with self.assertRaises(commands.CommandError) as caught:
                    scalp_sides.run_sides(commands.CommandError)
                self.assertEqual(caught.exception.code, code)
                self.assertIn(words, caught.exception.message)
        with mock.patch.object(scalp_sides, "find_node", return_value=None):
            with self.assertRaises(commands.CommandError) as caught:
                scalp_sides.run_sides(commands.CommandError)
            self.assertIn("node was not found", caught.exception.message)

    def test_runs_from_the_checkout_the_host_serves(self):
        repo = Path(__file__).resolve().parents[2]
        with mock.patch.dict(scalp_sides.os.environ, {"SOLTUI_EXTENSION_DIR": str(repo / "extension")}):
            self.assertEqual(scalp_sides.repo_root(), repo)
        with mock.patch.dict(scalp_sides.os.environ, {"SOLTUI_EXTENSION_DIR": "/nowhere/extension"}):
            self.assertEqual(scalp_sides.repo_root(), repo, "an unusable setting falls back to this checkout")


class SniperTest(unittest.TestCase):
    def setUp(self):
        self.cmd = commands.COMMANDS["scalp.sniper"]
        self.params = {"asset": "SOL", "step": 300}
        self.report = {
            "version": 1, **self.params, "source": "Coinbase spot", "regime": "Compression",
            "bars": 300, "as_of": 1800000000, "expires_at": 1800000300,
            "rows": [{"id": n, "name": str(n), "status": "cash", "weight": 0,
                      "reason": "", "net_pct": 0, "trades": 0} for n in range(1, 26)],
        }
        self.enterContext(mock.patch.object(scalp_sides.time, "time", return_value=1800000123))

    def test_wrapper_supplies_missing_scan_without_replacing_existing_sides(self):
        registry = {"scalp.sides": object()}
        existing = registry["scalp.sides"]
        wrapper = runpy.run_path(scalp_sides.__file__)
        with mock.patch.object(commands, "COMMANDS", registry):
            self.assertTrue(wrapper["register"](commands))
            self.assertFalse(wrapper["register"](commands))
        self.assertIs(registry["scalp.sides"], existing)
        self.assertTrue(registry["scalp.sniper"].read_only)
        self.assertTrue(registry["scalp.sniper"].long_running)
        self.assertEqual([p.name for p in self.cmd.params if p.required], ["asset", "step"])

    def test_scan_passes_only_known_arguments_to_host_python(self):
        def runner(argv, **opts):
            self.assertEqual(argv, [sys.executable, "-E", "-s", "-m", "research.opportunities.sniper",
                                    "--asset", "SOL", "--step", "300"])
            self.assertEqual(opts["cwd"], str(scalp_sides.repo_root()))
            self.assertEqual(opts["timeout"], 25)
            self.assertEqual(opts["stdin"], subprocess.DEVNULL)
            self.assertEqual(opts["stderr"], subprocess.DEVNULL)
            opts["stdout"].write(json.dumps(self.report).encode())
            return done()

        with mock.patch.object(scalp_sides.subprocess, "run", side_effect=runner):
            self.assertEqual(self.cmd.handler(None, self.params), self.report)

    def test_invalid_input_is_rejected_before_running(self):
        with mock.patch.object(scalp_sides.subprocess, "run") as run:
            for asset, step in (("SOL-USD", 300), ("--sell", 300), ("SOL\n", 300),
                                ("SOL", 0), ("SOL", 300.0), ("SOL", True), ("SOL", "300")):
                with self.subTest(asset=asset, step=step), self.assertRaises(commands.CommandError) as caught:
                    self.cmd.handler(None, {"asset": asset, "step": step})
                self.assertEqual(caught.exception.code, "bad_params")
            run.assert_not_called()

    def test_failed_process_keeps_diagnostics_private(self):
        for patch, code in [
            ({"return_value": done(stderr="private", code=1)}, "failed"),
            ({"return_value": done(stderr="private", code=3)}, "insufficient_history"),
            ({"side_effect": subprocess.TimeoutExpired("private", 1)}, "timeout"),
            ({"side_effect": OSError("private")}, "failed"),
        ]:
            with self.subTest(patch=patch), mock.patch.object(scalp_sides.subprocess, "run", **patch), \
                 self.assertRaises(commands.CommandError) as caught:
                self.cmd.handler(None, self.params)
            self.assertEqual(caught.exception.code, code)
            self.assertNotIn("private", caught.exception.message)

    def test_malformed_oversize_stale_or_mismatched_scan_is_not_forwarded(self):
        rows = self.report["rows"]
        samples = [
            b"private", b" " * scalp_sides.SNIPER_MAX_BYTES + json.dumps(self.report).encode(),
            *[json.dumps({**self.report, **mismatch}).encode() for mismatch in (
                {"asset": "BTC"}, {"step": 3600}, {"as_of": 1799999700, "expires_at": 1800000000},
                {"rows": rows[:-1]}, {"rows": [rows[1], *rows[1:]]}, {"private": "private"},
                {"rows": [{**rows[0], "net_pct": float("nan")}, *rows[1:]]},
            )],
        ]
        for index, sample in enumerate(samples):
            def runner(argv, data=sample, **opts):
                opts["stdout"].write(data)
                return done()

            with self.subTest(index=index), mock.patch.object(scalp_sides.subprocess, "run", side_effect=runner), \
                 self.assertRaises(commands.CommandError) as caught:
                self.cmd.handler(None, self.params)
            self.assertEqual(caught.exception.code, "failed")
            self.assertNotIn("private", caught.exception.message)


if __name__ == "__main__":
    unittest.main()
