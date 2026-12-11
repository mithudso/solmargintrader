"""Observed spot collector contract, privacy and pair recovery tests."""
from __future__ import annotations

import base64
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from research.spot_cohort import feeds, pilot
from research.validation import journal, replay

START = 1_800_000_000_000
END = START + 3_600_000
RULES = {"product_id": "BTC-USD", "product_type": "SPOT", "status": "online",
         "price_increment": "0.01", "quote_increment": "0.01", "quote_min_size": "1",
         "base_increment": "0.00000001", "base_min_size": "0.00000001",
         **dict.fromkeys(("trading_disabled", "cancel_only", "limit_only", "post_only", "auction_mode", "is_disabled"), False)}


def capture(source, body, seen):
    return feeds.Capture(source, seen - 50, seen, feeds.encode(body))


class SpotCohortTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = START - 10_000
        self.book_time = START + 1000
        self.reference_time = self.book_time - 250
        self.fee = "0.009"
        self.mutate = {}
        self.candle_reads = 0

    def clock(self):
        return self.now

    def fee_reader(self):
        return capture(feeds.FEE, {"fee_tier": {"taker_fee_rate": self.fee}}, self.now - 650)

    def getter(self, url):
        if url == feeds.PRODUCT:
            return capture(url, RULES | self.mutate, self.now - 750)
        if url == feeds.TIME:
            return capture(url, {"epochMillis": str(self.now - 510)}, self.now - 500)
        if url == feeds.REFERENCE:
            return capture(url, {"microtimestamp": str(self.reference_time * 1000),
                                 "bids": [["99.99", "2"]], "asks": [["100.01", "1"]]}, self.now - 300)
        if url == feeds.BOOK:
            return capture(url, {"pricebook": {"product_id": "BTC-USD",
                                               "bids": [{"price": "99.99", "size": "2"}],
                                               "asks": [{"price": "100.01", "size": "3"}],
                                               "time": datetime.fromtimestamp(self.book_time / 1000, UTC).isoformat()}},
                           self.now - 100)
        self.candle_reads += 1
        q = parse_qs(urlsplit(url).query)
        starts = list(range(int(q["start"][0]), int(q["end"][0]), 3600))
        candles = [{"start": str(t), "open": "100", "close": "100.5" if i == len(starts) - 1 else "100",
                    "high": "101", "low": "99", "volume": "40"} for i, t in enumerate(starts)]
        return capture(url, {"candles": candles[::-1]}, self.now)

    def prepare(self):
        return pilot.prepare(self.home, START, END, self.getter, self.fee_reader, self.clock)

    def tick(self, elapsed=1600):
        self.now = START + elapsed
        return pilot.tick(self.home, self.getter, self.fee_reader, self.clock)

    def test_freeze_is_retriable_and_binds_fee_and_two_distinct_arms(self):
        one = self.prepare()
        self.now += 500
        two = self.prepare()
        self.assertEqual(one, two)
        baseline, gate = (one["contracts"][arm]["contract"] for arm in pilot.ARMS)
        self.assertEqual(baseline["fee_bps"], "90.000")
        self.assertNotEqual(baseline["strategy_sha256"], gate["strategy_sha256"])
        self.assertEqual(baseline["fee_source_sha256"], gate["fee_source_sha256"])
        with self.assertRaisesRegex(replay.EvidenceError, "another frozen runtime or window"):
            pilot.prepare(self.home, START, END + 3_600_000, self.getter, self.fee_reader, self.clock)

    def test_pair_uses_exact_input_and_cost_veto_with_no_future_bar(self):
        self.prepare()
        receipt = self.tick()
        rows = json.loads((self.home / "batches/000001.json").read_text())
        base, gate = (rows[x] for x in pilot.ARMS)
        self.assertEqual(base[0], gate[0])
        self.assertEqual([base[1]["target"], gate[1]["target"]], [1, 0])
        proof = json.loads((self.home / "samples" / f"{base[0]['capture_sha256']}.json").read_text())
        book = json.loads((self.home / "sources" / f"{proof['book']}.json").read_text())
        self.assertEqual(book["source"], feeds.BOOK)
        self.assertIn("pricebook", json.loads(base64.b64decode(book["body_base64"])))
        self.book_time += 400
        self.reference_time += 400
        self.tick(elapsed=2000)
        self.assertEqual(self.candle_reads, 1)
        self.assertEqual(len(json.loads((self.home / "batches/000002.json").read_text())["trend"]), 1)
        self.assertNotEqual(receipt["heads"]["trend"]["head_sha256"], receipt["heads"]["cost-gated-trend"]["head_sha256"])

    def test_interrupted_arm_write_resumes_with_same_batch_bytes(self):
        self.prepare()
        original = journal.ingest

        def interrupted(path, *args, **kwargs):
            if path.parent.name == "cost-gated-trend":
                raise OSError("simulated interruption")
            return original(path, *args, **kwargs)

        with patch.object(journal, "ingest", side_effect=interrupted), self.assertRaisesRegex(OSError, "interruption"):
            self.tick()
        path = self.home / "batches/000001.json"
        digest = journal.sha256(path.read_bytes())
        receipt = self.tick(elapsed=1700)
        self.assertEqual(receipt["batch_sha256"], digest)
        self.assertEqual(self.candle_reads, 1)
        self.assertEqual([row["events"] for row in receipt["heads"].values()], [2, 2])

    def test_material_pair_admission_skew_is_retained_and_disqualified(self):
        self.prepare()
        original = journal.ingest

        def interrupted(path, *args, **kwargs):
            if path.parent.name == "cost-gated-trend":
                raise OSError("simulated interruption")
            return original(path, *args, **kwargs)

        with patch.object(journal, "ingest", side_effect=interrupted), self.assertRaises(OSError):
            self.tick()
        receipt = self.tick(elapsed=2600)
        self.assertEqual(receipt["decision_skew_ms"], 1000)
        self.assertFalse(receipt["timing_comparable"])

    def test_quote_only_recovery_gates_a_stale_second_arm(self):
        self.prepare()
        self.tick()
        self.book_time = START + 5000
        self.reference_time = self.book_time - 250
        original = journal.ingest

        def interrupted(path, *args, **kwargs):
            if path.parent.name == "cost-gated-trend":
                raise OSError("simulated interruption")
            return original(path, *args, **kwargs)

        with patch.object(journal, "ingest", side_effect=interrupted), self.assertRaises(OSError):
            self.tick(elapsed=5600)
        receipt = self.tick(elapsed=10000)
        self.assertEqual(receipt["quote_skew_ms"], 4400)
        self.assertIsNone(receipt["timing"]["trend"]["quote_quality_fault"])
        self.assertEqual(receipt["timing"]["cost-gated-trend"]["quote_quality_fault"], "stale_quote")
        self.assertFalse(receipt["timing_comparable"])

    def test_next_eligible_quote_fills_trend_and_preserves_veto(self):
        self.prepare()
        self.tick()
        self.book_time = START + 5000
        self.reference_time = self.book_time - 250
        self.tick(elapsed=5600)
        baseline, veto = (journal.report(self.home / arm / "trial.sqlite", clock=lambda: END) for arm in pilot.ARMS)
        self.assertEqual(len(baseline["results"]["base"]["fills"]), 1)
        self.assertEqual(baseline["results"]["base"]["fills"][0]["quote_ms"], self.book_time)
        self.assertEqual(veto["results"]["base"]["fills"], [])

    def test_market_and_fee_changes_halt_without_reusing_quotes(self):
        self.prepare()
        self.fee = "0.011"
        with self.assertRaisesRegex(replay.EvidenceError, "fee changed"):
            self.tick()
        self.fee = "0.009"
        with self.assertRaisesRegex(replay.EvidenceError, "halted"):
            self.tick()
        self.assertEqual(journal.next_batch(self.home / "trend/trial.sqlite"), 1)

    def test_stale_independent_snapshot_stays_out_of_journal(self):
        self.prepare()
        self.reference_time = START - 10_000
        with self.assertRaisesRegex(replay.EvidenceError, "unavailable_reference"):
            self.tick()
        self.assertEqual(journal.next_batch(self.home / "trend/trial.sqlite"), 1)

    def test_bounded_history_paginates_and_reserves_holdout(self):
        at = START // 1000
        self.now = START + 1
        data = pilot.history(self.home, at, 14, self.getter)
        self.assertEqual(data["rows"], 336)
        self.assertEqual(len(data["captures"]), 2)
        self.assertEqual(data["start_epoch_seconds"], at - 336 * 3600)
        self.assertLess(data["validation_start"], data["holdout_start"])
        self.assertEqual(data["ohlcv_sha256"], journal.sha256((self.home / "btc-usd-hourly.csv").read_bytes()))

    def test_historical_duplicate_and_candle_precision_are_refused(self):
        def duplicate(url):
            base = self.getter(url)
            body = base.body_object()
            body["candles"].append(body["candles"][0])
            return capture(url, body, base.seen_ms)

        with self.assertRaisesRegex(replay.EvidenceError, "duplicate historic"):
            feeds.candle_capture(duplicate, START // 1000 - 3600, 2)
