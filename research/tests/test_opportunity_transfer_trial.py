"""Synthetic, local paper ledgers. No market, account or protected trial data."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from research.opportunities import transfer_trial as trial

CLOSE = trial.slots("replication").stop + trial.DAY


def example():
    rows = {name: [] for name in trial.contract()["inputs"]}
    for cohort in trial.COHORTS:
        for i, slot in enumerate(trial.slots(cohort)):
            choice = i % 3
            t = slot + 90_000
            rows[cohort + "-decisions.json"].append(
                {
                    "slot_ms": slot,
                    "decision_ms": t if choice else None,
                    "signal": "up" if choice else "none",
                    "forecast": [None, "up", "down"][choice],
                    "issued_ms": t - 20 if choice else None,
                }
            )
            for arm in ((), ("A", "veto"), ("A",))[choice]:
                gross = (3_000_000 if choice == 1 else -4_000_000) + i * 100
                fee = 1_000_000 + max(gross, 0) * 3 // 100
                keys = {
                    "slot_ms": slot,
                    "arm": arm,
                    "observed_ms": t + 45_400,
                    "receipt_sha256": trial.digest(f"{slot}{arm}".encode()),
                }
                rows[cohort + "-costs.json"].append(
                    {
                        **keys,
                        "fee": fee,
                        "chain": 1000,
                        "funding": 0,
                        "other": 300,
                    }
                )
                rows[cohort + "-net.json"].append(
                    {
                        **keys,
                        "side": "up",
                        "stake": trial.STAKE,
                        "leverage": 1000,
                        "submitted_ms": t + 20,
                        "opened_ms": t + 200,
                        "resolved_ms": t + 45_390,
                        "status": "settled",
                        "gross": gross,
                        "net": gross - fee - 1300,
                    }
                )
    return rows


def write(root, rows):
    index = {}
    for name, records in rows.items():
        raw = json.dumps(records).encode()
        (root / name).write_bytes(raw)
        index[name] = {
            "contract_sha256": trial.contract()["contract_sha256"],
            "sha256": trial.digest(raw),
            "observer_sha256": trial.digest(("observer" + name).encode()),
            "source_sha256": trial.digest(("archive" + name).encode()),
        }
    (root / "inventory.json").write_text(json.dumps(index))
    return index


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.rows = example()
        self.decisions, self.costs, self.net = list(self.rows.values())[:3]

    def test_no_access_before_both_cohorts_are_closed(self):
        self.assertLess(
            trial.slots("primary").stop + trial.DAY, trial.slots("replication").start
        )
        with (
            patch.object(trial.time, "time", return_value=(CLOSE - 1) / 1000),
            patch.object(trial, "_read_trial") as read,
            self.assertRaisesRegex(ValueError, "calendar still open"),
        ):
            trial.evaluate(None)
        read.assert_not_called()

    @patch.object(trial.time, "time", return_value=CLOSE / 1000)
    def test_independent_replication_required_and_no_automatic_promotion(self, clock):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            write(root, self.rows)
            out = trial.evaluate(root)
            self.assertTrue(out["replicated_paper_screen"])
            self.assertFalse(out["promotion"])
            self.assertNotIn("receipt_sha256", json.dumps(out))
            arm = out["cohorts"]["primary"]["arms"]["veto"]
            self.assertEqual(arm["counts"]["skipped"], 224)
            self.assertEqual(arm["counts"]["vetoed"], 224)
            self.assertEqual(arm["counts"]["settled"], 224)
            self.assertAlmostEqual(
                arm["net_pct_per_slot"] * 3, arm["net_pct_per_completion"]
            )
            self.assertAlmostEqual(
                arm["cost_pct_per_slot"]["fee"],
                sum(r["fee"] for r in self.costs if r["arm"] == "veto") / 672 / 100_000,
            )
            self.assertAlmostEqual(arm["median_submission_delay_ms"], 20)
            for row, charge in zip(
                self.rows["replication-net.json"],
                self.rows["replication-costs.json"],
                strict=True,
            ):
                if row["arm"] == "veto":
                    row["gross"] -= 4_000_000
                    charge["fee"] = 1_000_000
                    row["net"] = row["gross"] - 1_001_300
            write(root, self.rows)
            failed = trial.evaluate(root)
            self.assertFalse(failed["replicated_paper_screen"])
            self.assertEqual(failed["cohorts"]["primary"], out["cohorts"]["primary"])
            self.assertIn(
                "weak_lower_bound", failed["cohorts"]["replication"]["failed"]
            )

    def test_rejection_cost_liquidation_and_unresolved_bound(self):
        event = self.decisions[1]
        costs, net = self.costs[0], self.net[0]
        costs.update(funding=0, fee=0)
        net.update(gross=0, net=-1300, status="rejected", opened_ms=None)
        self.assertEqual(trial.reconcile(event, costs, net, set()), -1300)
        costs["fee"] = 1_000_000
        net.update(
            status="liquidated",
            gross=-9_000_000,
            net=-trial.STAKE - 1300,
            opened_ms=net["submitted_ms"],
        )
        self.assertEqual(trial.reconcile(event, costs, net, set()), -trial.STAKE - 1300)
        end = event["decision_ms"] + trial.DAY
        net.update(
            status="unresolved", gross=0, net=-1300, resolved_ms=None, observed_ms=end
        )
        costs.update(fee=0, observed_ms=end)
        self.assertEqual(trial.reconcile(event, costs, net, set()), -trial.STAKE - 1300)
        net["opened_ms"] = None
        self.assertEqual(trial.reconcile(event, costs, net, set()), -trial.STAKE - 1300)
        self.assertIn("unresolved", trial._score("primary", self.rows, set())["failed"])

    def test_no_missing_extra_duplicate_or_reused_receipts(self):
        for key in ("primary-decisions.json", "primary-costs.json", "primary-net.json"):
            records = self.rows[key]
            for bad in (
                records[1:],
                records + [records[0]],
                records[:1] + records[:-1],
            ):
                with self.assertRaises(ValueError):
                    trial._score("primary", self.rows | {key: bad}, set())
        seen = set()
        trial._score("primary", self.rows, seen)
        for key in ("replication-net.json", "replication-costs.json"):
            self.rows[key][0]["receipt_sha256"] = self.net[0]["receipt_sha256"]
        with self.assertRaises(ValueError):
            trial._score("replication", self.rows, seen)

    def test_stale_unavailable_or_disagreeing_forecast(self):
        decision = self.decisions[1]
        t = decision["decision_ms"]
        slot = decision["slot_ms"]
        for issued in (t - 30_000, t + 1, None, False):
            with self.assertRaises(ValueError):
                trial.permitted(decision | {"issued_ms": issued}, slot)
        for forecast, issued in ((None, None), ("flat", t), ("down", t)):
            self.assertEqual(
                trial.permitted(
                    decision | {"forecast": forecast, "issued_ms": issued}, slot
                ),
                ("A",),
            )
        self.decisions[1]["forecast"] = "down"
        with self.assertRaises(ValueError):
            trial._score("primary", self.rows, set())

    def test_submission_before_decision_or_at_expiry_is_invalid(self):
        event = self.decisions[1]
        for i, origin in enumerate(("decision_ms", "issued_ms")):
            net, costs = self.net[i], self.costs[i]
            expiry = event[origin] + 30_000
            net["submitted_ms"] = expiry - 1
            net["opened_ms"] = expiry
            self.assertEqual(trial.reconcile(event, costs, net, set()), net["net"])
            for bad in (event["decision_ms"] - 1, expiry):
                with self.assertRaises(ValueError):
                    trial.reconcile(event, costs, net | {"submitted_ms": bad}, set())

    def test_only_manual_close_requires_15_second_hold(self):
        event, costs, net = self.decisions[1], self.costs[0], self.net[0]
        net["resolved_ms"] = net["opened_ms"] + 15_000
        self.assertEqual(trial.reconcile(event, costs, net, set()), net["net"])
        net["resolved_ms"] -= 1
        with self.assertRaises(ValueError):
            trial.reconcile(event, costs, net, set())
        net["status"] = "force_close"
        self.assertEqual(trial.reconcile(event, costs, net, set()), net["net"])
        report = trial._score("primary", self.rows, set())
        self.assertEqual(report["arms"]["A"]["counts"]["force_close"], 1)
        costs["fee"] = 1_000_000
        net.update(status="liquidated", gross=-9_000_000, net=-10_001_300)
        self.assertEqual(trial.reconcile(event, costs, net, set()), -10_001_300)

    def test_open_must_be_confirmed_and_ordered_for_every_close(self):
        event, costs, net = self.decisions[1], self.costs[0], self.net[0]
        for bad in (None, net["submitted_ms"] - 1, net["resolved_ms"] + 1):
            with self.assertRaises(ValueError):
                trial.reconcile(event, costs, net | {"opened_ms": bad}, set())
        net.update(status="rejected", gross=0, net=-1300)
        costs.update(fee=0)
        with self.assertRaises(ValueError):
            trial.reconcile(event, costs, net, set())
        net.update(opened_ms=None, net=-1301)
        with self.assertRaises(ValueError):
            trial.reconcile(event, costs | {"fee": 1}, net, set())

    def test_current_terms_match_independent_document_pins(self):
        terms = trial.contract()["terms"]
        file = (
            Path(trial.__file__).parents[1] / "results" / "settlement_validation.json"
        )
        docs = json.loads(file.read_bytes())["docs"]
        self.assertEqual(docs["read"], terms["as_of"])
        for key in ("fees", "trading"):
            self.assertEqual(docs[key]["sha256"], terms[f"{key}_document_sha256"])

    def test_progressive_win_fee_integer_boundaries_and_cap(self):
        for gross, fee in (
            (-1, 1_000_000),
            (0, 1_000_000),
            (33, 1_000_000),
            (34, 1_000_001),
            (29_999_999, 1_899_999),
            (30_000_000, 1_900_000),
            (30_000_025, 1_900_001),
            (49_999_999, 2_699_999),
            (50_000_000, 2_700_000),
            (50_000_020, 2_700_001),
            (69_999_999, 3_699_999),
            (70_000_000, 3_700_000),
            (70_000_017, 3_700_001),
            (80_000_000, 4_300_000),
            (100_000_000, 5_500_000),
        ):
            self.assertEqual(trial.venue_fee(gross), fee)
        with self.assertRaises(ValueError):
            trial.venue_fee(100_000_001)

    def test_matching_net_cannot_hide_one_unit_fee_or_funding_error(self):
        event, costs, net = self.decisions[1], self.costs[0], self.net[0]
        for key in ("fee", "funding"):
            for delta in (-1, 1):
                with self.assertRaises(ValueError):
                    trial.reconcile(
                        event,
                        costs | {key: costs[key] + delta},
                        net | {"net": net["net"] - delta},
                        set(),
                    )
        net.update(status="liquidated", gross=-8_999_999, net=-10_001_300)
        with self.assertRaises(ValueError):
            trial.reconcile(event, costs | {"fee": 1_000_001}, net, set())

    def test_invalid_measurements_cannot_pass(self):
        event, costs, net = self.decisions[1], self.costs[0], self.net[0]
        for edit in (
            {"net": 1},
            {"side": "down"},
            {"stake": 1},
            {"leverage": 500},
            {"gross": True},
            {"resolved_ms": event["decision_ms"] - 1},
            {"status": "skipped"},
            {"receipt_sha256": "0" * 64},
        ):
            with self.assertRaises(ValueError):
                trial.reconcile(event, costs, net | edit, set())
        for edit in (
            {"funding": -200},
            {"chain": -1},
            {"fee": 1.0},
            {"other": False},
            {"observed_ms": net["resolved_ms"] - 1},
        ):
            with self.assertRaises(ValueError):
                trial.reconcile(event, costs | edit, net, set())

    def test_strict_manifest_and_ledger_validation(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            index = write(root, self.rows)
            key = "primary-costs.json"
            for change in (
                {"contract_sha256": "0" * 64},
                {"observer_sha256": index["replication-net.json"]["observer_sha256"]},
            ):
                (root / "inventory.json").write_text(
                    json.dumps(index | {key: index[key] | change})
                )
                with self.assertRaises(ValueError):
                    trial._read_trial(root)
            write(root, self.rows)
            (root / key).write_text("[]")
            with self.assertRaises(ValueError):
                trial._read_trial(root)
            self.costs[0].pop("chain")
            write(root, self.rows)
            with self.assertRaises(ValueError):
                trial._read_trial(root)
            with self.assertRaises(ValueError):
                json.loads('{"fee":1,"fee":2}', object_pairs_hook=trial.unique)
