"""Controlled depth tests independent of private capture availability."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from research.opportunities.microstructure_study import NS, _cross, _score, run


class DepthStudyTests(unittest.TestCase):
    def setUp(self):
        self.times = np.arange(40, dtype=np.int64) * NS
        self.books = np.tile(np.array([[[99.0, 3.0]], [[101.0, 1.0]]]), (40, 1, 1, 1))
        self.info = {
            "start_ns": 0,
            "end_ns": 40 * NS,
            "book_depth": 1,
            "quote_samples": 40,
            "gaps": [],
        }

    def score(self):
        return _score(self.times, self.books, self.info)

    def test_forecast_and_fills_use_different_clocks(self):
        self.books[1, :, 0, 0] += 0.5
        self.books[31, :, 0, 0] += 3
        scores = self.score()
        self.assertEqual(
            scores["forecast_mae_bp"]["1"], {"n": 1, "mid": 50, "micro": 0}
        )
        self.assertEqual(scores["forecast_mae_bp"]["30"]["mid"], 0)
        row = scores["long_markouts"]["bid_heavy"]
        self.assertEqual(row["completed"], 1)
        self.assertAlmostEqual(row["gross_bp"], 1e4 * (102 / 101.5 - 1))
        net = row["net_bp_by_fee_per_side"]
        self.assertGreater(net["10"], net["25"])
        self.assertGreater(net["25"], net["60"])
        self.assertLess(net["25"], 0)

    def test_gap_is_an_unresolved_exit_and_cancels_only_later_outcomes(self):
        self.info["gaps"] = [(10 * NS, 12 * NS, "receipt_gap")]
        scores = self.score()
        row = scores["long_markouts"]["bid_heavy"]
        self.assertEqual(row["excluded"], {"unresolved_exit_gap": 1})
        self.assertIsNone(row["gross_bp"])
        self.assertEqual(scores["forecast_mae_bp"]["30"]["n"], 0)
        self.assertEqual(scores["forecast_mae_bp"]["5"]["n"], 1)

    def test_silent_gap_breaks_continuity_even_without_metadata(self):
        self.times = np.delete(self.times, [8, 9])
        self.books = np.delete(self.books, [8, 9], axis=0)
        self.info["quote_samples"] = 38
        self.assertEqual(self.score()["forecast_mae_bp"]["30"]["n"], 0)

    def test_cross_uses_multiple_levels_or_abstains(self):
        self.assertAlmostEqual(_cross([(100, 0.05), (102, 1.0)]), 101)
        self.assertIsNone(_cross([(100, 0.05)]))
        self.books[1, 1, 0, 1] = 0.05
        row = self.score()["long_markouts"]["bid_heavy"]
        self.assertEqual(row["excluded"], {"insufficient_ask": 1})

    def test_crossed_book_and_duplicate_clock_rejected(self):
        self.books[1, 0, 0, 0] = 102
        with self.assertRaisesRegex(ValueError, "crossed"):
            self.score()
        self.times[1] = 0
        with self.assertRaisesRegex(ValueError, "clock"):
            self.score()

    def test_missing_and_tampered_capture_are_distinct(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            self.assertEqual(run(path / "missing")["status"], "missing_depth_archive")
            (path / "capture.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "unverified"):
                run(path)
