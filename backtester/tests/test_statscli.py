"""Tests for the statistical-gates command line."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import numpy as np

from backtester import statscli
from backtester.core.holdout import SealedHoldout
from backtester.core.trial_ledger import TrialLedger

WINDOW = {"asset": "SOL", "interval": "1h"}


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = statscli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TestCli(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_ledger_summary_and_verify(self) -> None:
        path = self.dir / "l.jsonl"
        ledger = TrialLedger.open(path, "study")
        for i in range(3):
            ledger.record({"i": i}, data_window=WINDOW, cost_scenario="c", sharpe=0.01 * i, n_obs=100)
        code, out, _ = run("ledger", "summary", str(path))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["raw_trials"], 3)
        code, out, _ = run("ledger", "verify", str(path))
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))

    def test_verify_exits_one_on_a_tampered_ledger(self) -> None:
        path = self.dir / "l.jsonl"
        ledger = TrialLedger.open(path, "study")
        ledger.record({"i": 0}, data_window=WINDOW, cost_scenario="c", sharpe=0.1, n_obs=100)
        path.write_text(path.read_text().replace('"sharpe":0.1', '"sharpe":0.9'))
        code, out, _ = run("ledger", "verify", str(path))
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["ok"])

    def test_summary_of_a_missing_ledger_is_a_usage_error(self) -> None:
        code, _, err = run("ledger", "summary", str(self.dir / "none.jsonl"))
        self.assertEqual(code, 2)
        self.assertIn("no ledger", err)

    def test_compare_hold_reads_two_csv_files(self) -> None:
        rng = np.random.default_rng(1)
        hold = rng.normal(0.0, 0.01, 400)
        strat = hold * 0.5 + rng.normal(0.0004, 0.004, 400)
        for name, data in (("s.csv", strat), ("h.csv", hold)):
            (self.dir / name).write_text("ret\n" + "\n".join(repr(float(x)) for x in data))
        code, out, _ = run("compare-hold", "--strategy", str(self.dir / "s.csv"),
                           "--benchmark", str(self.dir / "h.csv"), "--n-boot", "300",
                           "--periods-per-year", "8760")
        self.assertEqual(code, 0)
        res = json.loads(out)
        self.assertIn(res["verdict"], {"strategy_better", "benchmark_better", "no_detectable_difference"})
        self.assertIsNotNone(res["sharpe_strategy_annual"])

    def test_compare_hold_needs_a_named_column_when_there_are_several(self) -> None:
        (self.dir / "a.csv").write_text("x,y\n" + "\n".join("0.1,0.2" for _ in range(30)))
        code, _, err = run("compare-hold", "--strategy", str(self.dir / "a.csv"),
                           "--benchmark", str(self.dir / "a.csv"))
        self.assertEqual(code, 2)
        self.assertIn("--column", err)

    def test_fdr_submit_then_status(self) -> None:
        gate = str(self.dir / "g.json")
        code, out, _ = run("fdr", "submit", gate, "cand-1", "--e", "1000")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["promoted"])
        code, out, _ = run("fdr", "submit", gate, "cand-1", "--e", "1")          # idempotent
        self.assertTrue(json.loads(out)["promoted"])
        code, out, _ = run("fdr", "status", gate)
        self.assertEqual(json.loads(out)["promoted"], ["cand-1"])

    def test_fdr_status_of_a_missing_gate_is_a_usage_error(self) -> None:
        code, _, err = run("fdr", "status", str(self.dir / "none.json"))
        self.assertEqual(code, 2)

    def test_holdout_status_never_spends_it(self) -> None:
        h = SealedHoldout.seal(self.dir / "h", np.random.default_rng(0).normal(0, 0.01, 50),
                               description={"asset": "ZEC"})
        code, out, _ = run("holdout", "status", str(self.dir / "h"))
        self.assertEqual(code, 0)
        self.assertFalse(json.loads(out)["spent"])
        self.assertFalse(h.spent)


if __name__ == "__main__":
    unittest.main()
