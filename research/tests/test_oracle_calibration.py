"""Tests for the read-only oracle calibration report."""

from __future__ import annotations

import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path

import numpy as np

from research.scripts import oracle_calibration as oc

SCHEMA = """
CREATE TABLE forecasts (id TEXT PRIMARY KEY, strategy TEXT NOT NULL, version TEXT NOT NULL,
    issued REAL NOT NULL, target REAL NOT NULL, direction INTEGER NOT NULL,
    reference REAL NOT NULL, body TEXT NOT NULL);
CREATE TABLE resolutions (forecast TEXT PRIMARY KEY REFERENCES forecasts(id),
    outcome INTEGER, hit INTEGER, resolved_at REAL NOT NULL, body TEXT NOT NULL);
"""


def make_archive(path: Path, informed: bool) -> None:
    rng = np.random.default_rng(1)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA)
        for i in range(600):
            outcome = int(rng.choice([-1, 0, 1], p=[0.4, 0.2, 0.4]))
            direction = outcome if (informed and rng.random() < 0.4 and outcome != 0) else int(rng.choice([-1, 1]))
            db.execute("INSERT INTO forecasts VALUES(?,?,?,?,?,?,?,?)",
                       (f"f{i}", "informed" if informed else "random", "1", float(i), float(i + 60),
                        direction, 100.0, "{}"))
            db.execute("INSERT INTO resolutions VALUES(?,?,?,?,?)",
                       (f"f{i}", outcome, int(outcome == direction), float(i + 60), "{}"))
        db.execute("INSERT INTO forecasts VALUES('open','random','1',9999,10059,1,100.0,'{}')")
        db.execute("INSERT INTO resolutions VALUES('open',NULL,NULL,10059,'{}')")   # unresolved


class TestOracleCalibration(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "history.sqlite3"

    def test_unresolved_forecasts_are_not_scored(self) -> None:
        make_archive(self.path, informed=False)
        calls = oc.collect(self.path)[("random", "1")]
        self.assertEqual(len(calls[0]), 600)

    def test_an_informed_strategy_is_reported_useful_and_a_random_one_is_not(self) -> None:
        make_archive(self.path, informed=True)
        res = oc.report(self.path, n_boot=300, block=None, seed=1)
        self.assertEqual(res["strategies"][0]["status"], "useful")
        other = Path(self.tmp.name) / "r.sqlite3"
        make_archive(other, informed=False)
        res = oc.report(other, n_boot=300, block=None, seed=1)
        self.assertEqual(res["strategies"][0]["status"], "not shown to beat the base rate")

    def test_the_archive_is_opened_read_only(self) -> None:
        make_archive(self.path, informed=False)
        before = self.path.read_bytes()
        oc.report(self.path, n_boot=300, block=None, seed=1)
        self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaises(sqlite3.OperationalError):
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("DELETE FROM forecasts")

    def test_a_strategy_with_too_few_calls_is_listed_but_not_scored(self) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            for i in range(5):
                db.execute("INSERT INTO forecasts VALUES(?,?,?,?,?,?,?,?)",
                           (f"f{i}", "tiny", "1", float(i), float(i + 1), 1, 1.0, "{}"))
                db.execute("INSERT INTO resolutions VALUES(?,?,?,?,?)", (f"f{i}", 1, 1, float(i + 1), "{}"))
        row = oc.report(self.path, n_boot=300, block=None, seed=1)["strategies"][0]
        self.assertTrue(row["status"].startswith("not scored"))

    def test_the_cli_prints_a_table_and_refuses_a_missing_file(self) -> None:
        make_archive(self.path, informed=True)
        out = io.StringIO()
        with redirect_stdout(out):
            code = oc.main(["--archive", str(self.path), "--n-boot", "300"])
        self.assertEqual(code, 0)
        self.assertIn("| informed |", out.getvalue())
        self.assertEqual(oc.main(["--archive", str(Path(self.tmp.name) / "none.sqlite3")]), 2)

    def test_strategy_filter(self) -> None:
        make_archive(self.path, informed=False)
        res = oc.report(self.path, n_boot=300, block=None, seed=1, strategy="nope")
        self.assertEqual(res["strategies"], [])


if __name__ == "__main__":
    unittest.main()
