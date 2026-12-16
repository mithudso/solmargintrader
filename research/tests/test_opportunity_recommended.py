"""Shared pilot design, data binding and reporting contracts."""

from __future__ import annotations

import io
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import recommended, study_design


class StudyDesignTest(unittest.TestCase):
    def setUp(self):
        self.checks = {
            "regime": {"minimum_trips": 29, "drawdown_increased": True},
            "exposure": {"minimum_trips": 30, "drawdown_increased": False},
        }

    def test_sparse_or_constant_pilots_cannot_clear_evidence_floors(self):
        rows = study_design.diagnostics(
            {"regime": [1000.0] * 25, "volatility": list(range(13))}, self.checks
        )
        self.assertEqual(len(rows["regime"]["limits"]), 3)
        self.assertEqual(len(rows["exposure"]["limits"]), 1)
        self.assertIsNone(rows["book"]["mean_gain_bp"])
        self.assertEqual(rows["volatility"]["blocks"], 13)
        for row in rows.values():
            self.assertNotIn("planning", row)
            self.assertNotIn("holm_p", row)

    def test_paired_sign_family_size_and_power_are_reproducible(self):
        # Even a uniformly strong endpoint pays for three missing comparisons.
        x = {"volatility": [0.49, 0.51] * 8}
        result = study_design.diagnostics(x, self.checks)
        self.assertEqual(result, study_design.diagnostics(x, self.checks))
        row = result["volatility"]
        self.assertAlmostEqual(row["holm_p"], 4 / (study_design.DRAWS + 1))
        self.assertGreater(row["one_sided_lower_bp"], 0.25)
        self.assertGreaterEqual(row["planning"]["power"], 0.8)
        self.assertEqual(row["planning"]["grid_blocks"], 14)
        x["volatility"] = -np.asarray(x["volatility"])
        worse = study_design.diagnostics(x, self.checks)["volatility"]
        self.assertEqual(worse["holm_p"], 1)
        self.assertLess(worse["one_sided_upper_bp"], 0)

    def test_power_planning_depends_on_dispersion_not_observed_gain(self):
        sample = np.array([1.0, -1.0] * 10)

        def plan(x):
            return study_design.diagnostics({"book": x}, self.checks)["book"]

        noisy = plan(sample)
        self.assertGreater(noisy["planning"]["grid_blocks"], 20)
        self.assertIn("below planning size", noisy["limits"])
        self.assertEqual(noisy["planning"], plan(sample + 50)["planning"])

    def test_reject_misaligned_nonfinite_or_extra_endpoints(self):
        for x in ({"book": [[1], [2]]}, {"exposure": [np.nan]}, {"other": []}):
            with self.assertRaises(ValueError):
                study_design.diagnostics(x, self.checks)


class PilotReportTest(unittest.TestCase):
    def test_refuse_revised_or_absent_native_source_before_replay(self):
        for inputs in ([], [("SOL", pd.DataFrame({"close": [1.0]}))]):
            with (
                patch.object(recommended.spot_check, "samples", return_value=inputs),
                patch.object(recommended.portfolio_tests, "study") as study,
                self.assertRaises(ValueError),
            ):
                recommended._spot({})
            study.assert_not_called()

    def test_check_does_not_accept_overrides_or_revised_summary(self):
        for args in (["--session", "x"], ["--book", "x"], ["--historical-spot"]):
            with (
                patch("sys.argv", ["recommended", "--check", *args]),
                patch("sys.stderr", new=io.StringIO()),
                patch.object(recommended, "run") as run,
                self.assertRaises(SystemExit) as raised,
            ):
                recommended.main()
            run.assert_not_called()
            self.assertNotEqual(raised.exception.code, 0)
        with (
            patch("sys.argv", ["recommended", "--check"]),
            patch("sys.stderr", new=io.StringIO()),
            patch.object(recommended, "run", return_value={}),
            self.assertRaises(SystemExit) as raised,
        ):
            recommended.main()
        self.assertNotEqual(raised.exception.code, 0)

    def test_partial_book_keeps_diagnostics_and_exits_nonzero(self):
        partial = {"order_book": {"status": "unidentified_flow"}}
        with (
            patch("sys.argv", ["recommended", "--book", "incomplete"]),
            patch("sys.stdout", new_callable=io.StringIO) as output,
            patch.object(recommended, "run", return_value=partial),
            self.assertRaises(SystemExit) as raised,
        ):
            recommended.main()
        self.assertNotEqual(raised.exception.code, 0)
        self.assertEqual(json.loads(output.getvalue()), partial)
