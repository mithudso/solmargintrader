"""Synthetic events exercise the Kraken parser without implying observed trades."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import book_tests as book
from research.opportunities import kraken_book as study
from research.tests.test_opportunity_book_tests import tape


def events(days=21):
    return [dict(row, market=study.MARKET) for row in tape(days)]


def replay(rows):
    return study._replay((json.dumps(r).encode() for r in rows), hashlib.sha256())


class KrakenBookTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(book, "DAY", 200_000))

    def score(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tape.jsonl"
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            result = study.run(path)
            self.assertEqual(
                result["sha256"], hashlib.sha256(path.read_bytes()).hexdigest()
            )
            json.dumps(result, allow_nan=False)
            return result

    def test_training_delays_and_complete_days(self):
        rows = events()
        for row in rows:
            if row["receipt_ms"] >= 7 * book.DAY and "latency_ms" in row:
                row["latency_ms"] = 9000
        result = self.score(rows)
        self.assertEqual(result["status"], "multiweek_pilot")
        self.assertEqual(result["market"], "Kraken ZEC-USD")
        self.assertEqual(result["fee_bp_per_side"], 80)
        self.assertEqual(result["slippage_bp_per_side"], 2)
        self.assertEqual(result["train_matched"], 35)
        self.assertEqual(result["events"]["train_order_delays"], 35)
        self.assertEqual(result["events"]["test_trades"], 70)
        self.assertAlmostEqual(result["train_median_depth_10bp_zec"], 0.43)
        self.assertAlmostEqual(result["mean_depth_zec"]["ask10"], 0.2)
        self.assertEqual(result["test_matched"], 70)
        self.assertEqual(result["paired_diagnostics"]["blocks"], 14)
        self.assertEqual(result["delays_ms"]["p99"], 1400)
        self.assertEqual(len(result["simulated_longs"]["flow"]), 9)
        rows[-20]["kind"] = "gap"
        result = self.score(rows)
        self.assertEqual(result["status"], "insufficient_coverage")
        self.assertEqual(result["complete_days"], 13)
        self.assertEqual(result["unresolved_labels"], 1)
        self.assertNotIn("paired_diagnostics", result)

    def test_fee_survives_depth_walk_and_missing_exits(self):
        w = book.Window(0, 100, [], [], "")
        study._observe(w, 1000, 999, 100, {99: 1}, {101: 1}, {"fixed": 1000})
        self.assertFalse(w.fills)
        study._observe(
            w, 1200, 1100, 100, {99: 1}, {101: 0.05, 102: 0.05}, {"fixed": 1000}
        )
        study._observe(w, 31000, 31000, 100, {99: 1}, {101: 1}, {"fixed": 1000})
        orphan = book.Window(0, 100, [], [], "")
        orphan.fills["fixed", "ask"] = [101] * 3
        out = study._stress([w, orphan], [True, True], {"fixed": 1000})
        expected = (99 / 101.5 * 0.992 * 0.9998 / (1.008 * 1.0002) - 1) * 1e4
        self.assertAlmostEqual(out["fixed/0.1"]["mean_completed_bp"], expected)
        self.assertAlmostEqual(
            out["fixed/0.1"]["adverse_bp_per_decision"], (expected - 10000) / 2
        )
        self.assertEqual(out["fixed/1.0"]["unresolved"], 2)

    def test_invalid_sources_and_unlabelled_events_refused(self):
        for i, changes in [
            (3, {"market": book.MARKET}),
            (2, {"venue_ms": 2001}),
            (1, {"side": "unknown"}),
            (2, {"cause": "unknown"}),
            (2, {"latency_source": "feed"}),
            (4, {"cause": "add"}),
            (2, {"receipt_ms": 500, "venue_ms": 490}),
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                rows = events(1)
                rows[i].update(changes)
                replay(rows)

    def test_post_signal_changes_and_gap_reset(self):
        rows = events(1)
        first = replay(rows)[4][0]
        rows[10]["price"] = 100.009
        second = replay(rows)[4][0]
        self.assertEqual(first.features, second.features)
        self.assertNotEqual(first.actual, second.actual)
        del rows[11]
        _, _, counts, _, train, _ = replay(rows)
        self.assertIsNone(train[0].actual)
        self.assertIsNotNone(train[1].actual)
        self.assertGreater(counts["ignored_until_snapshot"], 0)

    def test_missing_activity_cannot_identify_flow(self):
        rows = events()
        for r in rows:
            if r["kind"] == "trade":
                r["kind"] = "heartbeat"
            r.pop("latency_ms", None)
        result = self.score(rows)
        self.assertEqual(result["status"], "unidentified_flow")
        self.assertEqual(result["delays_ms"], {"fixed": 1000})
