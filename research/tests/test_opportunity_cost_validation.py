"""Check VWAP, clocks, costs and exclusions without the private archive."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from research.opportunities import cost_validation as study
from research.opportunities.microstructure_study import NS


class CostValidationTests(unittest.TestCase):
    def setUp(self):
        self.times = np.arange(40, dtype=np.int64) * NS
        self.books = np.tile(
            [[[99.0, 0.3], [98.0, 1.0]], [[101.0, 0.05], [102.0, 1.0]]],
            (40, 1, 1, 1),
        )
        self.info = {
            "quote_samples": 40,
            "book_depth": 2,
            "start_ns": 0,
            "end_ns": 40 * NS,
            "gaps": [],
        }

    def test_vwap_requires_every_unit_including_exact_decimal_boundary(self):
        levels = np.array([[100.0, 0.01], [101.0, 0.09]])
        self.assertAlmostEqual(study._vwap(levels, 0.1), 100.9)
        levels[1, 1] -= 1e-8
        self.assertIsNone(study._vwap(levels, 0.1))

    def test_shortfall_adds_on_both_sides_and_sizes_walk_depth(self):
        self.books[1, :, :, 0] += 0.5
        self.books[30, :, :, 0] += 3
        self.books[31, :, :, 0] += 2
        scenarios = study.score(self.times, self.books, self.info)
        json.dumps(scenarios, allow_nan=False)
        self.assertEqual(len(scenarios), 9)
        row = scenarios["0.1zec_1s"]["bid_heavy"]
        self.assertEqual(row["completed"], 1)
        self.assertEqual(scenarios["0.1zec_1s"]["other"]["completed"], 0)
        self.assertAlmostEqual(row["buy"]["move_bp"]["mean"], 50)
        self.assertAlmostEqual(row["buy"]["walk_bp"]["mean"], 50)
        self.assertAlmostEqual(row["sell"]["move_bp"]["mean"], 10000 / 103)
        self.assertAlmostEqual(row["gross_bp"], 10000 * (101 / 102 - 1))
        self.assertAlmostEqual(
            scenarios["0.01zec_1s"]["all"]["buy"]["walk_bp"]["mean"], 0
        )
        for name in ("buy", "sell"):
            leg = row[name]
            self.assertAlmostEqual(
                leg["move_bp"]["mean"]
                + leg["half_spread_bp"]["mean"]
                + leg["walk_bp"]["mean"],
                leg["shortfall_bp"]["mean"],
            )
            self.assertEqual(leg["cross_bp"]["fraction_over_2bp"], 1)

    def test_decision_and_eligibility_precede_the_execution_quote(self):
        self.times[1] -= 1
        self.books[1, :, :, 0] += 10
        self.books[2, :, :, 1] = [[0.1, 1.0], [2.0, 1.0]]
        row = study.score(self.times, self.books, self.info)["0.1zec_1s"]["bid_heavy"]
        self.assertEqual(row["completed"], 1)
        self.assertEqual(row["timing"]["entry_elapsed_s"]["mean"], 2)
        self.assertAlmostEqual(row["gross_bp"], 10000 * (99 / 101 - 1))

    def test_quote_and_candle_fee_arithmetic_are_distinct(self):
        row = study._fee_row(1.01, 1.02, 90, 2, 1, 4)
        fee_net = 10000 * (1.01 * 0.991 / 1.009 - 1)
        self.assertAlmostEqual(row["book_net_bp"], fee_net)
        self.assertAlmostEqual(
            row["book_net_adverse_bp_per_slot"], (fee_net * 2 - 10000) / 4
        )
        self.assertAlmostEqual(
            row["book_extra_2bp_stress_net_bp"],
            10000 * (1.01 * 0.991 * 0.9998 / (1.009 * 1.0002) - 1),
        )
        self.assertAlmostEqual(
            row["mid_additive_2bp_net_bp"], 10000 * (1.02 * 0.9908 / 1.0092 - 1)
        )
        self.assertAlmostEqual(
            row["mid_sequential_2bp_net_bp"],
            10000 * (1.02 * 0.991 * 0.9998 / (1.009 * 1.0002) - 1),
        )
        self.assertLess(
            row["mid_additive_2bp_net_bp"], row["mid_sequential_2bp_net_bp"]
        )

    def test_declared_and_silent_gaps_prevent_round_trip(self):
        self.info["gaps"] = [(10 * NS, 11 * NS, "receipt")]
        row = study.score(self.times, self.books, self.info)["0.1zec_1s"]["all"]
        self.assertEqual(row["excluded"], {"unresolved_exit_gap": 1})
        self.assertEqual(row["adverse_bp_per_slot"], -10000)
        self.info.update(gaps=[], quote_samples=38)
        row = study.score(np.delete(self.times, [9, 10]), self.books[2:], self.info)[
            "0.1zec_1s"
        ]["all"]
        self.assertEqual(row["excluded"], {"unresolved_exit_gap": 1})

    def test_entry_rejection_stays_cash_while_unresolved_sell_is_bounded(self):
        self.books[1, 1, :, 1] = 0.001
        self.books[31, 0, :, 1] = 0.001
        row = study.score(self.times, self.books, self.info)["0.1zec_1s"]["all"]
        self.assertEqual(row["excluded"], {"insufficient_ask": 1})
        self.assertEqual(row["adverse_bp_per_slot"], 0)
        self.books[1, 1, :, 1] = 1.0
        row = study.score(self.times, self.books, self.info)["0.1zec_1s"]["all"]
        self.assertEqual(row["excluded"], {"unresolved_exit_depth": 1})
        self.assertEqual(row["adverse_bp_per_slot"], -10000)

    def test_crossed_book_and_tampered_capture_rejected(self):
        self.books[1, 1, 0, 0] = 99.0
        with self.assertRaisesRegex(ValueError, "crossed"):
            study.score(self.times, self.books, self.info)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "capture.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "unverified"):
                study.run(Path(d))

    def test_report_covers_every_cost_and_matches_pinned_baseline(self):
        # This check also runs in CI without access to the private tape.
        report = json.loads(study.REPORT.read_bytes())
        manifest = json.loads(study.MANIFEST.read_bytes())
        self.assertEqual(report["tape_sha256"], manifest["artifacts"]["tape.npz"])
        cases = report["scenarios"]
        self.assertEqual(
            set(cases),
            {
                f"{amount}zec_{delay}s"
                for amount in study.SIZES
                for delay in study.DELAYS
            },
        )
        for scenario in cases.values():
            row = scenario["all"]
            self.assertEqual(
                row["slots"], row["completed"] + sum(row["excluded"].values())
            )
            fees = row["net_by_fee_per_side_bp"]
            self.assertEqual(set(fees), {str(b) for b in study.FEES_BP})
            self.assertEqual(fees["0"]["book_net_bp"], row["gross_bp"])
            self.assertLess(fees["90"]["book_net_bp"], fees["25"]["book_net_bp"])
            for side in ("buy", "sell"):
                stats = row[side]
                self.assertAlmostEqual(
                    stats["cross_bp"]["mean"] + stats["move_bp"]["mean"],
                    stats["shortfall_bp"]["mean"],
                )
        reference = json.loads(
            study.REPORT.with_name("opportunity_followups.json").read_bytes()
        )
        for group, old in reference["microstructure"]["long_markouts"].items():
            new = cases["0.1zec_1s"][group]
            self.assertEqual(new["completed"], old["completed"])
            self.assertEqual(new["excluded"], old["excluded"])
            for fee, bp in old["net_bp_by_fee_per_side"].items():
                self.assertAlmostEqual(
                    new["net_by_fee_per_side_bp"][fee]["book_extra_2bp_stress_net_bp"],
                    bp,
                )
