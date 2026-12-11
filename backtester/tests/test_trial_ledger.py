"""Tests for the trial ledger: counting, deduplication, pooling and tamper evidence."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from backtester.core.deflated_sharpe import DeflatedSharpeError, expected_max_sharpe
from backtester.core.trial_ledger import (
    LedgerError,
    TrialLedger,
    config_hash,
    returns_hash,
    sharpe_moments,
)

WINDOW = {"asset": "SOL", "interval": "1h", "start": "2025-01-01", "end": "2025-06-01"}
COST = {"fee_bps": 6, "slippage_bps": 2}


def make_returns(seed: int, n: int = 500, drift: float = 0.0) -> np.ndarray:
    return np.random.default_rng(seed).normal(drift, 0.01, n)


class LedgerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "study.jsonl"
        self.ticks = iter(f"2026-11-30T00:00:{i:02d}.000000Z" for i in range(60))
        self.ledger = TrialLedger.open(self.path, "study-a", clock=lambda: next(self.ticks))

    def rec(self, cfg: dict, seed: int, **kw):
        return self.ledger.record(cfg, data_window=WINDOW, cost_scenario=COST,
                                  returns=make_returns(seed), **kw)


class TestRecording(LedgerCase):
    def test_a_repeat_of_the_same_trial_is_not_a_new_trial(self) -> None:
        first, new1 = self.rec({"fast": 5}, 1)
        again, new2 = self.rec({"fast": 5}, 99)       # another seed, same configuration
        self.assertTrue(new1)
        self.assertFalse(new2)
        self.assertEqual(first.trial_id, again.trial_id)
        self.assertEqual(self.ledger.raw_trials, 1)

    def test_another_window_or_cost_is_a_new_trial(self) -> None:
        self.rec({"fast": 5}, 1)
        _, new = self.ledger.record({"fast": 5}, data_window={**WINDOW, "end": "2025-07-01"},
                                    cost_scenario=COST, returns=make_returns(1))
        _, new_cost = self.ledger.record({"fast": 5}, data_window=WINDOW,
                                         cost_scenario={"fee_bps": 25}, returns=make_returns(1))
        self.assertTrue(new and new_cost)
        self.assertEqual(self.ledger.raw_trials, 3)

    def test_key_order_in_a_config_does_not_change_its_identity(self) -> None:
        self.assertEqual(config_hash({"a": 1, "b": 2}), config_hash({"b": 2, "a": 1}))

    def test_sharpe_and_moments_come_from_the_returns(self) -> None:
        rec, _ = self.rec({"x": 1}, 3, evidence_level="in-sample")
        m = sharpe_moments(make_returns(3))
        self.assertAlmostEqual(rec.sharpe, m["sharpe"])
        self.assertEqual(rec.n_obs, 500)
        self.assertEqual(rec.returns_hash, returns_hash(make_returns(3)))

    def test_bad_inputs_are_refused(self) -> None:
        with self.assertRaises(LedgerError):
            self.ledger.record({"x": 1}, data_window=WINDOW, cost_scenario=COST,
                               returns=[0.01, float("nan"), 0.02])
        with self.assertRaises(LedgerError):
            self.ledger.record({"x": 1}, data_window=WINDOW, cost_scenario=COST, returns=[0.01] * 10)
        with self.assertRaises(LedgerError):      # both forms at once
            self.ledger.record({"x": 1}, data_window=WINDOW, cost_scenario=COST,
                               returns=make_returns(1), sharpe=0.1, n_obs=100)
        with self.assertRaises(LedgerError):
            self.ledger.record({"x": 1}, data_window={}, cost_scenario=COST, returns=make_returns(1))
        with self.assertRaises(LedgerError):
            self.ledger.record({"x": 1}, data_window=WINDOW, cost_scenario=COST,
                               returns=make_returns(1), evidence_level="great")
        with self.assertRaises(LedgerError):
            self.ledger.record({"x": float("nan")}, data_window=WINDOW, cost_scenario=COST,
                               returns=make_returns(1))


class TestCounting(LedgerCase):
    def test_identical_return_streams_collapse_in_the_effective_count_only(self) -> None:
        r = make_returns(5)
        self.ledger.record({"name": "zscore"}, data_window=WINDOW, cost_scenario=COST, returns=r)
        self.ledger.record({"name": "bb_reversion"}, data_window=WINDOW, cost_scenario=COST, returns=r)
        self.rec({"name": "other"}, 6)
        self.assertEqual(self.ledger.raw_trials, 3)
        self.assertEqual(self.ledger.effective_trials(), 2.0)

    def test_a_sweep_adds_its_whole_size(self) -> None:
        self.rec({"a": 1}, 1)
        self.ledger.record_sweep({"grid": "fast x slow"}, n_configs=6048, sharpe_mean=0.0,
                                 sharpe_variance=0.0004, n_obs=500, data_window=WINDOW,
                                 cost_scenario=COST)
        self.assertEqual(self.ledger.raw_trials, 6049)
        self.assertEqual(self.ledger.effective_trials(), 6049.0)

    def test_pooled_variance_equals_the_variance_of_all_the_sharpes(self) -> None:
        rows = [make_returns(s, drift=0.0002 * s) for s in range(10)]
        for i, r in enumerate(rows):
            self.ledger.record({"i": i}, data_window=WINDOW, cost_scenario=COST, returns=r)
        direct = np.array([sharpe_moments(r)["sharpe"] for r in rows])
        _, var, n = self.ledger.trial_sharpe_stats()
        self.assertEqual(n, 10)
        self.assertAlmostEqual(var, float(np.var(direct, ddof=1)))

    def test_pooling_a_sweep_summary_matches_pooling_its_rows(self) -> None:
        sharpes = np.random.default_rng(0).normal(0.01, 0.05, 40)
        tmp2 = Path(self.tmp.name) / "rows.jsonl"
        rows = TrialLedger.open(tmp2, "study-b")
        for i, s in enumerate(sharpes):
            rows.record({"i": i}, data_window=WINDOW, cost_scenario=COST, sharpe=float(s), n_obs=500)
        lumped = TrialLedger.open(Path(self.tmp.name) / "sweep.jsonl", "study-b")
        lumped.record_sweep({"g": 1}, n_configs=40, sharpe_mean=float(sharpes.mean()),
                            sharpe_variance=float(sharpes.var(ddof=1)), n_obs=500,
                            data_window=WINDOW, cost_scenario=COST)
        a, b = rows.trial_sharpe_stats(), lumped.trial_sharpe_stats()
        self.assertAlmostEqual(a[1], b[1])
        self.assertAlmostEqual(a[0], b[0])

    def test_deflate_uses_the_ledger_count_and_variance(self) -> None:
        for i in range(30):
            self.rec({"i": i}, 100 + i)
        _, var, _ = self.ledger.trial_sharpe_stats()
        res = self.ledger.deflate(0.2, 500)
        self.assertEqual(res.n_trials, 30.0)
        self.assertAlmostEqual(res.benchmark_sharpe, expected_max_sharpe(30, var))

    def test_deflate_needs_two_trials(self) -> None:
        self.rec({"i": 0}, 1)
        with self.assertRaises(LedgerError):
            self.ledger.deflate(0.1, 500)

    def test_deflate_refuses_when_every_trial_is_one_stream(self) -> None:
        r = make_returns(8)
        for i in range(3):
            self.ledger.record({"i": i}, data_window=WINDOW, cost_scenario=COST, returns=r)
        with self.assertRaises(DeflatedSharpeError):
            self.ledger.deflate(0.1, 500)

    def test_a_bigger_search_deflates_the_same_sharpe_harder(self) -> None:
        small = TrialLedger.open(Path(self.tmp.name) / "s.jsonl", "s")
        large = TrialLedger.open(Path(self.tmp.name) / "l.jsonl", "l")
        for ledger, n in ((small, 10), (large, 400)):
            for i in range(n):
                ledger.record({"i": i}, data_window=WINDOW, cost_scenario=COST,
                              sharpe=float(np.random.default_rng(i).normal(0, 0.05)), n_obs=500)
        self.assertGreater(small.deflate(0.15, 500).deflated_sharpe,
                           large.deflate(0.15, 500).deflated_sharpe)


class TestIntegrity(LedgerCase):
    def test_a_clean_ledger_verifies(self) -> None:
        for i in range(5):
            self.rec({"i": i}, i)
        self.assertEqual(self.ledger.verify(), [])

    def test_editing_a_recorded_sharpe_is_detected(self) -> None:
        for i in range(4):
            self.rec({"i": i}, i)
        lines = self.path.read_text().splitlines()
        entry = json.loads(lines[2])
        entry["body"]["sharpe"] = 9.9
        lines[2] = json.dumps(entry, sort_keys=True, separators=(",", ":"))
        self.path.write_text("\n".join(lines) + "\n")
        self.assertTrue(any("edited" in p or "hash" in p for p in self.ledger.verify()))

    def test_dropping_a_line_is_detected(self) -> None:
        for i in range(4):
            self.rec({"i": i}, i)
        lines = self.path.read_text().splitlines()
        del lines[2]
        self.path.write_text("\n".join(lines) + "\n")
        self.assertTrue(self.ledger.verify())

    def test_a_truncated_final_line_is_detected(self) -> None:
        self.rec({"i": 0}, 1)
        self.path.write_bytes(self.path.read_bytes().rstrip(b"\n"))
        self.assertTrue(self.ledger.verify())

    def test_reopening_restores_state_and_dedupe(self) -> None:
        self.rec({"i": 0}, 1)
        reopened = TrialLedger.open(self.path, "study-a")
        self.assertEqual(reopened.raw_trials, 1)
        _, new = reopened.record({"i": 0}, data_window=WINDOW, cost_scenario=COST,
                                 returns=make_returns(1))
        self.assertFalse(new)

    def test_one_ledger_per_study(self) -> None:
        with self.assertRaises(LedgerError):
            TrialLedger.open(self.path, "another-study")

    def test_two_writers_see_each_others_entries(self) -> None:
        other = TrialLedger.open(self.path, "study-a")
        self.rec({"i": 0}, 1)
        other.record({"i": 1}, data_window=WINDOW, cost_scenario=COST, returns=make_returns(2))
        self.ledger.refresh()
        self.assertEqual(self.ledger.raw_trials, 2)
        self.assertEqual(self.ledger.verify(), [])

    def test_a_tampered_file_refuses_to_open(self) -> None:
        self.rec({"i": 0}, 1)
        lines = self.path.read_text().splitlines()
        entry = json.loads(lines[-1])
        entry["body"]["note"] = "edited"
        lines[-1] = json.dumps(entry, sort_keys=True, separators=(",", ":"))
        self.path.write_text("\n".join(lines) + "\n")
        with self.assertRaises(LedgerError):
            TrialLedger.open(self.path, "study-a")


class TestReviewRegressions(LedgerCase):
    def test_dropping_the_newest_entries_is_caught_against_the_recorded_head(self) -> None:
        for i in range(4):
            self.rec({"i": i}, i)
        head, entries = self.ledger.head_hash, self.ledger.n_entries
        lines = self.path.read_text().splitlines()
        self.path.write_text("\n".join(lines[:-2]) + "\n")
        self.assertEqual(self.ledger.verify(), [])                 # the file alone cannot tell
        problems = self.ledger.verify(expected_head=head, expected_entries=entries)
        self.assertEqual(len(problems), 2)

    def test_a_crash_mid_append_can_be_repaired_explicitly_and_is_logged(self) -> None:
        self.rec({"i": 0}, 1)
        good = self.path.read_bytes()
        with self.path.open("ab") as f:
            f.write(b'{"seq": 3, "pr')
        with self.assertRaises(LedgerError):
            TrialLedger.open(self.path, "study-a")
        self.assertEqual(TrialLedger.repair_truncated(self.path), len(b'{"seq": 3, "pr'))
        self.assertEqual(self.path.read_bytes(), good)
        self.assertTrue(self.path.with_name(self.path.name + ".repair.log").exists())
        self.assertEqual(TrialLedger.open(self.path, "study-a").raw_trials, 1)

    def test_repair_leaves_a_clean_ledger_alone(self) -> None:
        self.rec({"i": 0}, 1)
        before = self.path.read_bytes()
        self.assertEqual(TrialLedger.repair_truncated(self.path), 0)
        self.assertEqual(self.path.read_bytes(), before)

    def test_summary_carries_the_head_to_store(self) -> None:
        self.rec({"i": 0}, 1)
        s = self.ledger.summary()
        self.assertEqual(s["head_hash"], self.ledger.head_hash)
        self.assertEqual(s["n_entries"], 2)


class TestUnscored(LedgerCase):
    def test_an_unscored_trial_counts_toward_n_but_not_toward_the_sharpe_pool(self) -> None:
        for i in range(5):
            self.rec({"i": i}, i)
        before = self.ledger.trial_sharpe_stats()
        for i in range(3):
            self.ledger.record_unscored({"u": i}, data_window=WINDOW, cost_scenario=COST)
        after = self.ledger.trial_sharpe_stats()
        self.assertEqual(self.ledger.raw_trials, 8)
        self.assertEqual(self.ledger.effective_trials(), 8.0)
        self.assertEqual(before, after)                       # mean, variance and scored count
        self.assertEqual(self.ledger.deflate(0.1, 500).n_trials, 8.0)
        self.assertEqual(self.ledger.summary()["unscored"], 3)

    def test_an_unscored_repeat_is_not_counted_twice(self) -> None:
        _, new = self.ledger.record_unscored({"u": 1}, data_window=WINDOW, cost_scenario=COST)
        _, again = self.ledger.record_unscored({"u": 1}, data_window=WINDOW, cost_scenario=COST)
        self.assertTrue(new)
        self.assertFalse(again)
        self.assertEqual(self.ledger.raw_trials, 1)

    def test_it_cannot_be_deflated_on_its_own_and_the_chain_still_verifies(self) -> None:
        rec, _ = self.ledger.record_unscored({"u": 1}, data_window=WINDOW, cost_scenario=COST)
        with self.assertRaises(LedgerError):
            self.ledger.deflate_record(rec.trial_id)
        self.assertEqual(self.ledger.verify(), [])
        self.assertEqual(TrialLedger.open(self.path, "study-a").raw_trials, 1)


class TestSummary(LedgerCase):
    def test_summary_reports_the_counts_and_evidence_split(self) -> None:
        self.rec({"i": 0}, 1)
        self.rec({"i": 1}, 2, evidence_level="out-of-sample")
        s = self.ledger.summary()
        self.assertEqual(s["raw_trials"], 2)
        self.assertEqual(s["by_evidence_level"]["out-of-sample"], 1)
        self.assertIn("trial_sharpe_variance", s)


if __name__ == "__main__":
    unittest.main()
