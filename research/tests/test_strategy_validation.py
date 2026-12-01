"""Regression tests for the recorded quote and decision validation workflow."""
from __future__ import annotations

import concurrent.futures
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from backtester.core.history_store import import_history
from research.validation import inbox, journal, replay, targets

FEE_PROOF = b"Test venue posted taker fee, 10 bps"
SHA = "a" * 64


def contract(**overrides):
    return {
        "study": "fixture",
        "candidate": "spot-experiment-01",
        "strategy_sha256": SHA,
        "market": "COIN-USD",
        "venue": "example",
        "quote_source": "venue-feed",
        "reference_source": "public-quote-feed",
        "signal_source": "clocked-signal-feed",
        "historical_publication_delay_ms": None,
        "history_snapshot_sha256": None,
        "data_grade": "synthetic",
        "start_ms": 1000,
        "end_ms": 2000,
        "opening_cash": "1000",
        "fee_bps": "10",
        "fee_source_sha256": journal.sha256(FEE_PROOF),
        "fee_effective_ms": 900,
        "fee_expiry_ms": 2001,
        "price_tick": "0.01",
        "size_step": "0.1",
        "cash_step": "0.01",
        "min_notional": "10",
        "max_participation": "0.5",
        "clock_uncertainty_ms": 1,
        "max_quote_age_ms": 50,
        "max_quote_gap_ms": 1000,
        "max_reference_age_ms": 50,
        "max_basis_bps": "5",
        "max_spread_bps": "200",
        "max_signal_age_ms": 300,
        "min_delay_ms": 10,
        "base_impact_bps": "0",
        "stress_delay_ms": 20,
        "stress_impact_bps": "100",
        "stress_fee_bps": "100",
        "min_round_trips": 1,
    } | overrides


def quote(ts, bid=99, ask=100, **overrides):
    return {
        "kind": "quote",
        "id": f"quote-{ts}",
        "market": "COIN-USD",
        "venue": "example",
        "source": "venue-feed",
        "event_ms": ts,
        "seen_ms": ts,
        "capture_sha256": SHA,
        "bid": str(bid),
        "ask": str(ask),
        "bid_qty": "100",
        "ask_qty": "100",
        "reference_mid": str((Decimal(bid) + Decimal(ask)) / 2),
        "reference_ms": ts,
        "reference_seen_ms": ts,
        "reference_source": "public-quote-feed",
        "fee_bps": "10",
        "fee_seen_ms": 950,
    } | overrides


def target(ts, value=1, **overrides):
    return {
        "kind": "target",
        "id": f"target-{ts}",
        "market": "COIN-USD",
        "venue": "example",
        "source": "clocked-signal-feed",
        "event_ms": ts,
        "seen_ms": ts,
        "capture_sha256": SHA,
        "strategy_sha256": SHA,
        "target": value,
    } | overrides


class StrategyValidationTest(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.dir)
        self.db = self.root / "journal.sqlite"

    def freeze(self, *, mode="historical", now=990, **overrides):
        return journal.freeze(self.db, contract(**overrides), FEE_PROOF, mode=mode, clock=lambda: now)

    def test_round_trip_accounts_for_price_impact_fee_delay_and_spread(self):
        self.freeze()
        receipt = journal.ingest(self.db, [
            target(1010), quote(1011), quote(1031), target(1200, 0),
            quote(1250, 110, 111), quote(1990, 120, 121),
        ])
        result = journal.report(self.db, expected_head=receipt["head_sha256"])
        self.assertTrue(result["receipt_checked"])
        self.assertEqual(result["findings"], ["synthetic_inputs"])
        base, stress = (result["results"][key] for key in ("base", "stress"))
        self.assertEqual(base["net_return"], Decimal(".09692"))
        self.assertEqual(stress["net_return"], Decimal(".05684"))
        self.assertEqual(stress["fees_paid"], Decimal("20.58"))
        self.assertEqual(stress["completed_round_trips"], 1)
        self.assertEqual(stress["fills"][0]["quote_ms"], 1031)
        self.assertEqual(stress["fills"][0]["price"], Decimal(101))
        self.assertEqual(stress["fills"][1]["price"], Decimal("108.9"))
        self.assertGreater(stress["hold_return"], stress["net_return"])
        self.assertEqual(result["diagnostics"]["candidate.base.quote_before_order_arrival"], 1)

    def test_invalid_sources_and_clocks_defer_until_valid_quote(self):
        self.freeze()
        journal.ingest(self.db, [
            target(1000), quote(1015, reference_seen_ms=1016), quote(1020, fee_bps="11"),
            quote(1040, reference_mid="95"), quote(1060, ask_qty="1"), quote(1080),
            quote(1200, seen_ms=1251), quote(1990),
        ])
        diag = journal.report(self.db)["diagnostics"]
        self.assertEqual(diag["unavailable_reference"], 1)
        self.assertEqual(diag["fee_schedule_mismatch"], 1)
        self.assertEqual(diag["reference_divergence"], 1)
        self.assertEqual(diag["stale_quote"], 1)
        self.assertEqual(diag["candidate.stress.insufficient_displayed_depth"], 1)
        fills = journal.report(self.db)["results"]["stress"]["fills"]
        self.assertEqual([item["quote_ms"] for item in fills], [1080])

    def test_unfilled_and_unobserved_intervals_stay_in_evidence_status(self):
        self.freeze(data_grade="observed", max_quote_gap_ms=300)
        journal.ingest(self.db, [target(1000), quote(1050, ask_qty="1"), quote(1990, bid_qty="1")])
        result = journal.report(self.db)
        self.assertIn("quote_coverage_gap", result["findings"])
        self.assertIn("benchmark_unfilled", result["findings"])
        self.assertEqual(result["diagnostics"]["candidate.stress.signal_expired"], 1)
        self.assertEqual(result["status"], "needs_evidence")

    def test_hold_refreshes_an_expired_signal_before_the_next_shared_fill(self):
        self.freeze(max_signal_age_ms=100)
        journal.ingest(self.db, [target(1000), target(1120), quote(1150), quote(1990)])
        result = journal.report(self.db)["results"]
        for book in result.values():
            self.assertEqual(book["fills"][0]["target_id"], "target-1120")
            self.assertEqual(book["hold_fills"][0]["quote_ms"], book["fills"][0]["quote_ms"])
            self.assertEqual(book["excess_over_hold"], 0)

    def test_endpoint_with_too_little_depth_cannot_qualify(self):
        self.freeze(data_grade="observed")
        journal.ingest(self.db, [target(1010), quote(1031), quote(1990, 120, 121, bid_qty="1")])
        result = journal.report(self.db)
        self.assertIn("endpoint_inventory_exceeds_depth", result["findings"])
        self.assertEqual(result["status"], "needs_evidence")

    def test_losing_observed_replay_fails_frozen_screen_when_fully_covered(self):
        self.freeze(data_grade="observed")
        journal.ingest(self.db, [target(1010), quote(1031), target(1200, 0),
                                 quote(1250, 110, 111), quote(1990, 120, 121)])
        result = journal.report(self.db)
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["status"], "failed_stress_screen")

    def test_positive_observed_replay_can_only_be_eligible_for_statistical_review(self):
        self.freeze(data_grade="observed")
        journal.ingest(self.db, [target(1010), quote(1031), target(1200, 0),
                                 quote(1250, 110, 111), quote(1990, 90, 91)])
        result = journal.report(self.db)
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["status"], "eligible_for_statistical_review")

    def test_recovery_and_concurrent_duplicate_admission(self):
        self.freeze()
        first = target(1010)
        with self.assertRaisesRegex(replay.EvidenceError, "another native market"):
            journal.ingest(self.db, [first, quote(1050, market="WRONG-USD")])
        self.assertEqual(journal.report(self.db)["events"], 0)
        with concurrent.futures.ThreadPoolExecutor(2) as executor:
            attempts = list(executor.map(lambda _: journal.ingest(self.db, [first]), range(2)))
        self.assertEqual(sorted(item["admitted"] for item in attempts), [0, 1])
        self.assertEqual(attempts[0]["head_sha256"], attempts[1]["head_sha256"])
        with self.assertRaisesRegex(replay.EvidenceError, "previously admitted event changed"):
            journal.ingest(self.db, [first | {"target": 0}])
        self.assertEqual(journal.report(self.db)["events"], 1)

    def test_wrong_receipt_and_chain_tampering(self):
        self.freeze()
        receipt = journal.ingest(self.db, [target(1010), quote(1050)])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM event WHERE sequence = 2")
        with self.assertRaisesRegex(replay.EvidenceError, "independent receipt"):
            journal.report(self.db, expected_head=receipt["head_sha256"])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE event SET admitted_ms = 500")
        with self.assertRaisesRegex(replay.EvidenceError, "chain verification"):
            journal.report(self.db)

    def test_schedule_must_cover_the_holdout_and_proof_must_match(self):
        with self.assertRaisesRegex(replay.EvidenceError, "cover the entire"):
            self.freeze(fee_expiry_ms=2000)
        with self.assertRaisesRegex(replay.EvidenceError, "differ from the frozen SHA"):
            self.freeze(fee_source_sha256=SHA)
        self.freeze()
        with self.assertRaisesRegex(replay.EvidenceError, "another frozen trial"):
            self.freeze(stress_fee_bps="110")

    def test_paper_clock_prevents_retroactive_fill_and_hides_open_outcomes(self):
        self.freeze(mode="paper", data_grade="observed")
        journal.ingest(self.db, [target(1010)], clock=lambda: 1060)
        with self.assertRaisesRegex(replay.EvidenceError, "clock moved backward"):
            journal.ingest(self.db, [quote(1050)], clock=lambda: 1055)
        journal.ingest(self.db, [quote(1050)], clock=lambda: 1062)
        journal.ingest(self.db, [quote(1081)], clock=lambda: 1082)
        open_result = journal.report(self.db, clock=lambda: 1082)
        self.assertEqual(open_result["status"], "window_open")
        self.assertNotIn("results", open_result)
        journal.ingest(self.db, [quote(1990)], clock=lambda: 1991)
        closed = journal.report(self.db, clock=lambda: 2001)
        self.assertEqual(closed["results"]["stress"]["fills"][0]["quote_ms"], 1081)
        self.assertEqual(closed["results"]["stress"]["fills"][0]["decision_ms"], 1060)
        with self.assertRaisesRegex(replay.EvidenceError, "window closed"):
            journal.ingest(self.db, [target(1999, 0)], clock=lambda: 2001)

    def test_quote_arrival_is_conservative_about_source_clock_uncertainty(self):
        self.freeze(data_grade="observed", clock_uncertainty_ms=5)
        journal.ingest(self.db, [target(1010), quote(1030), quote(1035), quote(1990)])
        result = journal.report(self.db)
        self.assertEqual(result["results"]["base"]["fills"][0]["quote_ms"], 1030)
        self.assertEqual(result["results"]["stress"]["fills"][0]["quote_ms"], 1035)

    def test_later_available_reference_cannot_retroactively_qualify_the_quote(self):
        self.freeze(data_grade="observed")
        journal.ingest(self.db, [target(1010), quote(1040, reference_seen_ms=1041), quote(1050), quote(1990)])
        result = journal.report(self.db)
        self.assertEqual(result["diagnostics"]["unavailable_reference"], 1)
        self.assertEqual(result["results"]["stress"]["fills"][0]["quote_ms"], 1050)

    def test_paper_rejects_reconstituted_signals_and_late_freeze(self):
        with self.assertRaisesRegex(replay.EvidenceError, "prospective signal"):
            self.freeze(mode="paper", data_grade="observed", signal_source=replay.HISTORICAL_SIGNAL_SOURCE,
                        historical_publication_delay_ms=0, history_snapshot_sha256=SHA)
        with self.assertRaisesRegex(replay.EvidenceError, "paper trial must be frozen"):
            self.freeze(mode="paper", data_grade="observed", now=999)

    def test_ordered_inbox_resumes_after_gap_and_bad_batch_without_double_counting(self):
        self.freeze(mode="paper", data_grade="observed")
        captures = self.root / "inbox"
        captures.mkdir()
        second = captures / "000000002.jsonl"
        second.write_text("invalid\n")

        waiting = inbox.consume(self.db, captures, clock=lambda: 1010)
        self.assertEqual(waiting["next_batch"], 1)
        first_data = json.dumps(target(1010)) + "\n"
        first = captures / "000000001.jsonl"
        first.write_text(first_data)
        consumed = inbox.consume(self.db, captures, clock=lambda: 1010, max_batches=1)
        self.assertEqual(consumed["receipts"][0]["source_sha256"], journal.sha256(first_data))
        self.assertEqual(consumed["next_batch"], 2)
        with self.assertRaisesRegex(replay.EvidenceError, "invalid JSON"):
            inbox.consume(self.db, captures, clock=lambda: 1031)
        self.assertEqual(journal.next_batch(self.db), 2)
        second.write_text(json.dumps(quote(1031)) + "\n")
        resumed = inbox.consume(self.db, captures, clock=lambda: 1031)
        self.assertEqual(resumed["next_batch"], 3)
        again = inbox.consume(self.db, captures, clock=lambda: 1031)
        self.assertEqual(again["receipts"], [])
        receipt = resumed["receipts"][0]
        report = journal.report(self.db, clock=lambda: 2000, expected_head=receipt["head_sha256"])
        self.assertEqual(report["consumed_batches"], 2)
        self.assertEqual(report["events"], 2)

    def test_ordered_inbox_recovers_transient_sqlite_lock(self):
        self.freeze(mode="paper", data_grade="observed")
        captures = self.root / "inbox"
        captures.mkdir()
        (captures / "000000001.jsonl").write_text(json.dumps(target(1010)) + "\n")
        pauses = []
        locked = sqlite3.OperationalError("database is locked")
        locked.sqlite_errorcode = sqlite3.SQLITE_BUSY
        original = journal.ingest

        def next_attempt(*args, **kwargs):
            if not pauses:
                raise locked
            return original(*args, **kwargs)

        from unittest.mock import patch

        with patch.object(journal, "ingest", side_effect=next_attempt):
            result = inbox.consume(self.db, captures, clock=lambda: 1010, pause=pauses.append)
        self.assertEqual(pauses, [0.25])
        self.assertEqual(result["receipts"][0]["admitted"], 1)

    def test_registered_point_in_time_targets_are_stable_under_future_price_change(self):
        spec = {"strategy": "ma_crossover", "params": {"fast": 2, "slow": 3}}
        raw_cfg = contract(start_ms=300_000, end_ms=420_000, fee_expiry_ms=425_000,
                           strategy_sha256=targets.strategy_fingerprint(spec),
                           signal_source=replay.HISTORICAL_SIGNAL_SOURCE, historical_publication_delay_ms=0)
        archive = self.root / "history.sqlite"
        csv = self.root / "bars.csv"

        def snapshot(last):
            prices = [100, 102, 104, 106, 108, 110, last]
            csv.write_text("timestamp,open,high,low,close,volume\n" + "".join(
                f"{i * 60},{p},{p},{p},{p},1\n" for i, p in enumerate(prices)))
            return import_history(archive, csv, instrument=raw_cfg["market"], venue=raw_cfg["venue"],
                                  source="example candles", interval_seconds=60)

        initial = replay.Contract.parse(raw_cfg | {"history_snapshot_sha256": snapshot(112)})
        perturbed = replay.Contract.parse(raw_cfg | {"history_snapshot_sha256": snapshot(1)})
        first = list(targets.generate(initial, spec, archive, "1m"))
        second = list(targets.generate(perturbed, spec, archive, "1m"))
        self.assertEqual([item["event_ms"] for item in first], [300_000, 360_000, 420_000])
        self.assertEqual([item["target"] for item in first[:2]], [item["target"] for item in second[:2]])
        self.assertNotEqual(first[-1]["target"], second[-1]["target"])
        with self.assertRaisesRegex(replay.EvidenceError, "frozen bar snapshot"):
            replay.parse_event(second[0], initial)
        with self.assertRaisesRegex(replay.EvidenceError, "frozen publication delay"):
            replay.parse_event(first[0] | {"seen_ms": first[0]["seen_ms"] + 1}, initial)

    def test_cli_freeze_ingest_and_report_share_the_frozen_receipt(self):
        body = self.root / "contract.json"
        proof = self.root / "fee-proof.txt"
        events = self.root / "events.jsonl"
        body.write_text(json.dumps(contract()))
        proof.write_bytes(FEE_PROOF)
        events.write_text("\n".join(map(json.dumps, [target(1010), quote(1040), quote(1990)])) + "\n")

        def invoke(*args):
            cmd = [sys.executable, "-m", "research.validation", *args, "--db", str(self.db)]
            return json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)

        frozen = invoke("freeze", "--mode", "historical", "--contract", str(body), "--fee-evidence", str(proof))
        admitted = invoke("ingest", "--events", str(events))
        final = invoke("report", "--expect-head", admitted["head_sha256"])
        self.assertEqual(final["contract_sha256"], frozen["contract_sha256"])
        self.assertEqual(final["events"], 3)
        self.assertTrue(final["receipt_checked"])


if __name__ == "__main__":
    unittest.main()
