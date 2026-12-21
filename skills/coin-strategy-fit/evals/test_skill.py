"""Run with unittest discover. All candles and settings are isolated fixtures."""

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPT = SKILL / "scripts/coin_strategy_fit.py"
DIRECT = SKILL.parent.parent / "research/scripts/coin_strategy_fit.py"


class SkillTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.link = self.work / "installed skill"
        self.link.symlink_to(SKILL, target_is_directory=True)

    def launch(self, *args, code=0, script=None, isolated=False):
        command = [sys.executable, "-I", "-B"]
        if isolated:
            command.append("-S")
        target = script or self.link / "scripts/coin_strategy_fit.py"
        result = subprocess.run(
            [*command, target, *args],
            check=False,
            env={**os.environ, "SOLTUI_CONFIG_DIR": str(self.work / "empty-config")},
            cwd=self.work,
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def test_quick_with_missing_coin_preserves_report(self):
        report = self.launch(
            "--demo",
            "--coins",
            "RANGE",
            "MISSING",
            "--days",
            "180",
            "--format",
            "json",
            code=1,
        )
        (run,) = json.loads(report.stdout)["runs"]
        self.assertTrue(run["synthetic"])
        self.assertEqual(run["mode"], "quick")
        row, error = run["rows"]
        self.assertEqual(row["coin"], "RANGE")
        self.assertEqual(row["quick_end"] - row["quick_start"], 90 * 86400)
        self.assertEqual(run["common_end"] - row["quick_end"], 30 * 86400)
        self.assertEqual(error["coin"], "MISSING")
        self.assertEqual(error["fit"], "INSUFFICIENT_DATA")
        self.assertIsNone(error["score"])
        self.assertFalse(error["metrics"])

    def test_audit_scenarios_and_template(self):
        with (SKILL / "assets/screening-fields.csv").open() as stream:
            keys = [field["metric"] for field in csv.DictReader(stream)]
        self.assertEqual(len(set(keys)), 22)
        report = self.launch(
            "--demo",
            "--days",
            "30",
            "--bot",
            "all",
            "--mode",
            "audit",
            "--format",
            "json",
        )
        runs = json.loads(report.stdout)["runs"]
        self.assertEqual([r["bot"] for r in runs], ["grid", "dca", "scheduled_dca"])
        for run in runs:
            self.assertTrue(run["synthetic"])
            self.assertEqual(len(run["rows"]), 3)
            for row in run["rows"]:
                self.assertEqual([f["metric"] for f in row["template"]], keys)
                windows = row["windows"]
                self.assertEqual(len(windows), 10)
                for stress in (False, True):
                    subset = [w for w in windows if w["stress"] == stress]
                    self.assertCountEqual(
                        [w["role"] for w in subset],
                        ["development_fold"] * 3 + ["reserved_holdout", "continuous"],
                    )
                    for w in subset:
                        for name in ("fee_bps", "slippage_bps"):
                            self.assertEqual(w[name], run[name] * (2 if stress else 1))
                primary = next(
                    w for w in windows if w["role"] == "continuous" and not w["stress"]
                )
                self.assertEqual(row["metrics"], primary["metrics"])
        rally = next(r for r in runs[-1]["rows"] if r["coin"] == "RALLY")
        self.assertGreater(rally["metrics"]["total_return"], 0)
        self.assertEqual(rally["fit"], "INSUFFICIENT_DATA")
        self.assertIn("ownership thesis", " ".join(rally["missing_evidence"]))

    def test_symlink_and_direct_cli_agree(self):
        args = ("--demo", "--days", "30", "--bot", "dca", "--format", "csv")
        self.assertEqual(
            self.launch(*args).stdout, self.launch(*args, script=DIRECT).stdout
        )

    def test_missing_cache_does_not_fall_back(self):
        missing = self.work / "no candles"
        result = self.launch("--data-dir", missing, "--coin", "SOL", code=2)
        self.assertIn("no fallback", result.stderr)
        self.assertFalse(result.stdout)
        self.assertFalse(missing.exists())

    def test_detached_skill_or_missing_dependencies(self):
        copy = self.work / "detached/scripts/coin_strategy_fit.py"
        copy.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, copy)
        result = self.launch("--help", script=copy, code=2)
        self.assertIn("checkout", result.stderr)
        result = self.launch("--help", isolated=True, code=2)
        self.assertIn("SolTUI Python environment", result.stderr)

    def test_evaluation_corpus_and_trigger_projection(self):
        cases = json.loads((HERE / "evals.json").read_text())
        self.assertEqual(cases["skill_name"], SKILL.name)
        self.assertGreaterEqual(len(cases["evals"]), 3)
        self.assertEqual(len({c["id"] for c in cases["evals"]}), len(cases["evals"]))
        for case in cases["evals"]:
            self.assertTrue(case["prompt"] and case["expected_output"])
            self.assertTrue(case["assertions"])
            for assertion in case["assertions"]:
                self.assertTrue(
                    assertion["name"] and assertion["check"] and assertion["type"]
                )
        corpus = (HERE / "trigger-corpus.jsonl").read_text().splitlines()
        source = [json.loads(line) for line in corpus if line]
        rows = json.loads((HERE / "trigger-eval.json").read_text())
        self.assertEqual(len(rows), 20)
        self.assertEqual(len({r["query"] for r in rows}), 20)
        for value in (True, False):
            self.assertEqual(sum(r["should_trigger"] is value for r in rows), 10)
        self.assertEqual(
            rows,
            [
                {key: r[key] for key in ("query", "should_trigger")}
                for r in source
                if not r.get("retired")
            ],
        )


if __name__ == "__main__":
    unittest.main()
