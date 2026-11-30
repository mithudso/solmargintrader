"""scalp.sides: the scalp window's short-only backtest, launched through the soltui native host."""

from __future__ import annotations

import json
import subprocess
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
            (dict(return_value=done(stderr="Traceback\nModuleNotFoundError: No module named 'numpy'\n", code=1)), "failed", "numpy"),
            (dict(side_effect=subprocess.TimeoutExpired(cmd="node", timeout=1)), "timeout", "did not finish"),
            (dict(return_value=done("not json\n")), "failed", "no report"),
            (dict(return_value=done(json.dumps({"verdict": "x"}) + "\n")), "failed", "no sets"),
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


if __name__ == "__main__":
    unittest.main()
