"""Offline report checks use the same synthetic accounts as the factorial tests."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_grid_factorial as study
from research.opportunities import kraken_grid_factorial_report as report
from research.tests.test_opportunity_kraken_grid_factorial import observations


class FactorialReport(unittest.TestCase):
    def test_matched_report_and_protected_output(self) -> None:
        rows = observations()
        for row in rows:
            row["fills"] = 80
            row["return_pct"] = float(row["return_pct"])
            row["max_drawdown_pct"] = float(row["max_drawdown_pct"])
        effects, checks = study.match(rows)
        summary = study.summarize(rows, effects, checks)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            study.table(directory / "accounts.csv", rows)
            study.table(directory / "effects.csv", effects)
            summary.update(
                grids=16896,
                accounts=len(rows),
                fills=80 * len(rows),
                hashes={
                    k: study.sha(directory / k) for k in ("accounts.csv", "effects.csv")
                },
            )
            study.save(directory / "summary.json", summary)
            out = directory / "report.html"
            with patch.object(
                sys, "argv", ["report", "--study", temp, "--out", str(out)]
            ):
                report.main()
            page = out.read_text()
            data = json.loads(page.split("const d=", 1)[1].split(";\n", 1)[0])
            self.assertEqual(len(data["groups"]), 4224)
            self.assertEqual(len(data["failures"]), 8448)
            arms, interaction, better, all_better = data["groups"][
                "evaluation/base/BCH-g25-s81"
            ]
            self.assertEqual([row[0] for row in arms], [1, 3, 4, 8])
            self.assertEqual((interaction, better, all_better), (2, True, True))
            self.assertEqual(
                data["hashes"]["summary.json"], study.sha(directory / "summary.json")
            )
            self.assertNotIn("fetch(", page)
            with (
                patch.object(
                    sys, "argv", ["report", "--study", temp, "--out", str(out)]
                ),
                patch.object(report, "render", return_value="new"),
                self.assertRaises(FileExistsError),
            ):
                report.main()
            self.assertEqual(out.read_text(), page)

    def test_rejects_changed_inputs(self) -> None:
        raw = b"window,model\nevaluation,base\n"
        digest = hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as temp:
            for name in ("accounts.csv", "effects.csv"):
                path = Path(temp) / name
                path.write_bytes(raw)
                self.assertEqual(next(report._checked(path, digest))["model"], "base")
                path.write_bytes(raw.replace(b"base", b"stress"))
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    report._checked(path, digest)

    def test_rejects_nonfinite_and_mismatched_account(self) -> None:
        row = {k: "0" for k in report._INPUTS}
        row.update(case_id="valid", stale_end="False", fees_usd="inf")
        with self.assertRaisesRegex(ValueError, "nonfinite"):
            report._account(row, {"case_id": "valid"})
        with self.assertRaisesRegex(ValueError, "registered design"):
            report._account(row, {"case_id": "other"})
