"""Synthetic sequential books, with no private data or forward trial access."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import book_tests as book


def tape(days=21):
    """One snapshot per slot. Solely exercise chronology and arithmetic."""
    for seq, t in enumerate(range(0, days * book.DAY, 1000)):
        slot, offset = divmod(t, book.STRIDE)
        e = {
            "market": book.MARKET,
            "seq": seq,
            "receipt_ms": t,
            "venue_ms": max(0, t - 3),
            "kind": "heartbeat",
        }
        if offset == 0:
            e.update(
                kind="snapshot",
                bids=[[100, 0.15]],
                asks=[[100.04 if slot % 3 else 100.01, 0.2]],
            )
        elif offset == 1000:
            e.update(kind="trade", side="sell" if slot % 3 else "buy", size=1.5)
        elif offset == 2000:
            e.update(
                kind="update",
                side="bid",
                price=100,
                size=0.2 + (slot % 4) * 0.05,
                cause="add",
                latency_ms=500 + 100 * (slot % 10),
                latency_source="order",
            )
        elif offset == 4000:
            e.update(
                kind="update",
                side="bid",
                price=100,
                size=0.18 + (slot % 4) * 0.05,
                cause="cancel",
            )
        elif offset == 10_000:
            e.update(kind="update", side="bid", price=100.005, size=0.15, cause="add")
        yield e


def replay(events):
    return book._replay((json.dumps(e).encode() for e in events), hashlib.sha256())


class SequentialBookTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(book, "DAY", 200_000))
        self.path = (
            Path(self.enterContext(tempfile.TemporaryDirectory())) / "book.jsonl"
        )

    def score(self, events, samples):
        with self.path.open("w") as output:
            for event in events:
                print(json.dumps(event), file=output)
        result = book.run(self.path, samples)
        json.dumps(result, allow_nan=False)
        return result

    def test_multiweek(self):
        samples = {}
        out = self.score(tape(), samples)
        self.assertEqual(out["status"], "multiweek_pilot")
        self.assertEqual((out["train_matched"], out["test_matched"]), (35, 70))
        self.assertEqual(len(samples["book"]), 14)
        self.assertAlmostEqual(
            sum(samples["book"]) / 14, out["mae_bp"]["static"] - out["mae_bp"]["flow"]
        )
        self.assertEqual(
            sum(r["n"] for r in out["by_session_spread_volatility"].values()), 70
        )
        self.assertEqual(
            {k.split("/")[-1] for k in out["by_session_spread_volatility"]},
            {"deep", "thin"},
        )
        self.assertAlmostEqual(out["train_median_depth_10bp_zec"], 0.43)
        self.assertEqual(out["delays_ms"]["p99"], 1400)
        self.assertGreater(out["mean_depth_zec"]["bid1"], 0)
        stress = out["simulated_longs"]
        self.assertEqual(len(stress), 36)
        for key in ("fixed", "p90", "p99"):
            self.assertLess(stress[f"flow/{key}/0.1"]["mean_completed_bp"], -50)
            self.assertEqual(stress[f"flow/{key}/1.0"]["completed"], 0)
            self.assertGreater(stress[f"flow/{key}/1.0"]["unresolved"], 0)
            self.assertLess(stress[f"flow/{key}/1.0"]["adverse_bp_per_decision"], 0)

    def test_future_book_changes_label_only(self):
        events = list(tape(days=1))[:40]
        first = replay(events)[4][0]
        events[10]["price"] = 100.008
        second = replay(events)[4][0]
        self.assertEqual(first.features, second.features)
        self.assertEqual(first.depths, second.depths)
        self.assertNotEqual(first.actual, second.actual)
        self.assertAlmostEqual(first.features[1], 0.03)
        self.assertEqual(first.features[2:], [1.5, 0])
        events[1]["side"] = "sell"
        self.assertAlmostEqual(replay(events)[4][0].features[3], 0.05)
        events[4]["cause"] = "fill"
        self.assertAlmostEqual(replay(events)[4][0].features[1], 0.05)

    def test_gap_missing_sequence_and_reset_break_outcome(self):
        for kind in ("gap", "missing_seq", "reset", "prints_only", "silence"):
            events = list(tape(days=1))[:40]
            if kind == "gap":
                events[15]["kind"] = "gap"
            elif kind == "missing_seq":
                del events[15]
            elif kind == "prints_only":
                for event in events[15:18]:
                    event.update(kind="trade", side="buy", size=1)
            elif kind == "reset":
                events[15].update(kind="snapshot", bids=[[99, 4]], asks=[[100, 1]])
            else:
                del events[15:18]
                for seq, e in enumerate(events):
                    e["seq"] = seq
            w = replay(events)[4][0]
            self.assertIsNone(w.actual)
            self.assertNotIn(("fixed", "bid"), w.fills)

    def test_partial_week_and_unmeasured_delays(self):
        samples = {"book": [999]}
        rows = list(tape(days=21))
        for e in rows:
            e.pop("latency_ms", None)
        rows[-20]["kind"] = "gap"
        out = self.score(rows, samples)
        self.assertEqual(out["status"], "insufficient_coverage")
        self.assertEqual(out["complete_days"], 13)
        self.assertEqual(out["unresolved_labels"], 1)
        self.assertEqual(out["delays_ms"], {"fixed": 1000})
        self.assertEqual(samples["book"], [])

    def test_cannot_relabel_feed_latency_or_backdate(self):
        for index, edits in (
            (0, {"market": "wrong"}),
            (0, {"asks": [[100, 0.1]]}),
            (0, {"bids": [[100, 1], [100, 2]]}),
            (1, {"side": None}),
            (2, {"venue_ms": 2001}),
            (3, {"venue_ms": 999}),
            (2, {"venue_ms": 0, "receipt_ms": 999}),
            (2, {"cause": "cancel"}),
            (2, {"cause": "unidentified"}),
            (2, {"latency_ms": float("nan")}),
            (2, {"latency_ms": 0}),
            (2, {"latency_source": "feed"}),
        ):
            with self.subTest(edits=edits):
                events = list(tape(days=1))[:40]
                events[index].update(edits)
                with self.assertRaises(ValueError):
                    replay(events)

    def test_walk_crosses_levels_with_no_maker_credit(self):
        levels = {101: 0.05, 102: 0.05}
        for buying, touch in ((True, 101), (False, 102)):
            small, medium, large = book._walk(levels, buying)
            self.assertEqual(small, touch)
            self.assertAlmostEqual(medium, 101.5)
            self.assertIsNone(large)
