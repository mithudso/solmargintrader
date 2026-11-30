"""Tests for the report card: six lines, a frozen pass rule, and a verdict that cannot cheat."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from backtester.core.report_card import (
    PassRule,
    ReportCardError,
    breakeven_cost_bps,
    build_report_card,
)
from backtester.core.trial_ledger import TrialLedger

WINDOW = {"start": "2025-01-01", "end": "2025-12-31", "assets": ["SOL"], "interval": "1h"}
COST = {"fee_bps": 6, "slippage_bps": 2}


def fixed_clock() -> str:
    return "2026-11-30T12:00:00Z"


class CardCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        rng = np.random.default_rng(21)
        n = 1500
        self.bench = rng.normal(0.0000, 0.01, n)
        self.strong = rng.normal(0.0030, 0.01, n)             # per-bar Sharpe about 0.3
        self.weak = rng.normal(0.0000, 0.01, n)
        self.gross = rng.normal(0.006, 0.01, 80)              # 80 trades, positive mean
        self.net_stress = self.gross - 0.0025

    def ledger(self, n: int = 25) -> TrialLedger:
        ledger = TrialLedger.open(Path(self.tmp.name) / "l.jsonl", "study")
        for i in range(n):
            ledger.record({"i": i}, data_window=WINDOW, cost_scenario=COST,
                          sharpe=float(np.random.default_rng(i).normal(0, 0.03)), n_obs=1500)
        return ledger

    def card(self, returns: np.ndarray, **kw):
        args = dict(
            strategy_id="s1", study="study", evidence_level="out-of-sample", window=WINDOW,
            cost_scenario="6 bps fee + 2 bps slippage per side", strategy_returns=returns,
            benchmark_returns=self.bench, trade_returns_gross=self.gross,
            trade_returns_net_stress=self.net_stress, ledger=self.ledger(), pbo=0.2,
            n_boot=300, seed=1, clock=fixed_clock,
        )
        args.update(kw)
        return build_report_card(**args)


class TestBreakeven(unittest.TestCase):
    def test_breakeven_is_the_mean_gross_trade_return_in_bps(self) -> None:
        self.assertAlmostEqual(breakeven_cost_bps([0.001, 0.003]), 20.0)

    def test_a_losing_gross_strategy_has_a_negative_breakeven(self) -> None:
        self.assertLess(breakeven_cost_bps([-0.001, 0.0005]), 0)

    def test_bad_input_is_refused(self) -> None:
        with self.assertRaises(ReportCardError):
            breakeven_cost_bps([])
        with self.assertRaises(ReportCardError):
            breakeven_cost_bps([0.01, float("nan")])


class TestVerdict(CardCase):
    def test_a_strong_complete_out_of_sample_card_passes(self) -> None:
        card = self.card(self.strong)
        v = card.evaluate()
        self.assertEqual(card.missing(), [])
        self.assertEqual(v["overall"], "pass", v)
        self.assertTrue(all(c["status"] == "pass" for c in v["criteria"].values()))

    def test_an_in_sample_card_can_only_describe(self) -> None:
        card = self.card(self.strong, evidence_level="in-sample")
        self.assertEqual(card.evaluate()["overall"], "describes_only")

    def test_a_weak_strategy_fails(self) -> None:
        card = self.card(self.weak, trade_returns_net_stress=self.gross - 0.02)
        v = card.evaluate()
        self.assertEqual(v["overall"], "fail")
        self.assertEqual(v["criteria"]["lower_bound_stress"]["status"], "fail")

    def test_too_few_trades_fails_the_exit_floor(self) -> None:
        card = self.card(self.strong, trade_returns_gross=self.gross[:10],
                         trade_returns_net_stress=self.net_stress[:10])
        self.assertEqual(card.evaluate()["criteria"]["exits"]["status"], "fail")

    def test_no_ledger_means_incomplete_never_pass(self) -> None:
        card = self.card(self.strong, ledger=None)
        v = card.evaluate()
        self.assertEqual(v["overall"], "incomplete")
        self.assertTrue(any(g.startswith("4 search") for g in v["missing"]))
        self.assertTrue(any(g.startswith("5 multiplicity") for g in v["missing"]))
        self.assertEqual(v["criteria"]["deflated_sharpe"]["status"], "unknown")

    def test_a_missing_pbo_is_unknown_not_pass(self) -> None:
        v = self.card(self.strong, pbo=None).evaluate()
        self.assertEqual(v["criteria"]["pbo"]["status"], "unknown")
        self.assertEqual(v["overall"], "incomplete")

    def test_a_high_pbo_fails(self) -> None:
        v = self.card(self.strong, pbo=0.7).evaluate()
        self.assertEqual(v["criteria"]["pbo"]["status"], "fail")
        self.assertEqual(v["overall"], "fail")

    def test_a_big_search_deflates_a_marginal_sharpe_below_the_bar(self) -> None:
        rng = np.random.default_rng(30)
        marginal = rng.normal(0.0006, 0.01, 1500)
        ledger = TrialLedger.open(Path(self.tmp.name) / "big.jsonl", "study")
        ledger.record_sweep({"grid": "x"}, n_configs=50000, sharpe_mean=0.0, sharpe_variance=0.0009,
                            n_obs=1500, data_window=WINDOW, cost_scenario=COST)
        v = self.card(marginal, ledger=ledger).evaluate()
        self.assertEqual(v["criteria"]["deflated_sharpe"]["status"], "fail")

    def test_the_optional_random_entry_rule_is_enforced_when_set(self) -> None:
        rng = np.random.default_rng(31)
        asset = rng.normal(0, 0.01, 1500)
        pos = np.where(rng.random(1500) < 0.5, 1.0, 0.0)
        rule = PassRule(max_random_entry_p=0.05)
        v = self.card(self.strong, positions=pos, asset_returns=asset, pass_rule=rule).evaluate()
        self.assertIn("random_entry", v["criteria"])
        self.assertEqual(v["criteria"]["random_entry"]["status"], "fail")   # random timing

    def test_the_sharpe_difference_rule_is_off_by_default_and_strict_when_on(self) -> None:
        v = self.card(self.strong).evaluate()
        self.assertNotIn("sharpe_vs_hold", v["criteria"])
        v2 = self.card(self.strong, pass_rule=PassRule(require_sharpe_difference_vs_hold=True)).evaluate()
        self.assertIn("sharpe_vs_hold", v2["criteria"])


class TestSixLines(CardCase):
    def test_an_llm_card_needs_its_model_and_cutoff(self) -> None:
        card = self.card(self.strong, model={"name": "gpt-x", "training_cutoff": 100, "test_start": 200})
        self.assertEqual(card.model["test_vs_cutoff"], "after_cutoff")
        self.assertEqual(card.missing(), [])

    def test_a_test_before_the_cutoff_is_flagged(self) -> None:
        card = self.card(self.strong, model={"name": "gpt-x", "training_cutoff": 300, "test_start": 200})
        self.assertEqual(card.model["test_vs_cutoff"], "overlaps_training")

    def test_an_unknown_cutoff_is_a_missing_line(self) -> None:
        card = self.card(self.strong, model={"name": "gpt-x", "training_cutoff": None, "test_start": 200})
        self.assertTrue(any(g.startswith("2 model") for g in card.missing()))

    def test_a_card_without_a_window_is_incomplete(self) -> None:
        card = self.card(self.strong, window={"interval": "1h"})
        self.assertTrue(any(g.startswith("1 window") for g in card.missing()))
        self.assertEqual(card.evaluate()["overall"], "incomplete")


class TestReviewRegressions(CardCase):
    def test_an_llm_test_that_overlaps_training_cannot_pass(self) -> None:
        card = self.card(self.strong, model={"name": "m", "training_cutoff": 300, "test_start": 200})
        v = card.evaluate()
        self.assertEqual(v["criteria"]["model_cutoff"]["status"], "fail")
        self.assertEqual(v["overall"], "fail")

    def test_the_overlap_can_be_allowed_only_by_an_explicit_rule(self) -> None:
        card = self.card(self.strong, model={"name": "m", "training_cutoff": 300, "test_start": 200},
                         pass_rule=PassRule(allow_training_overlap=True))
        self.assertEqual(card.evaluate()["criteria"]["model_cutoff"]["status"], "pass")

    def test_a_missing_dsr_says_why(self) -> None:
        empty = TrialLedger.open(Path(self.tmp.name) / "e.jsonl", "study")
        card = self.card(self.strong, ledger=empty)
        self.assertIn("dsr_unavailable", card.multiplicity)
        self.assertIn("counted trials", card.multiplicity["dsr_unavailable"])

    def test_the_card_records_the_ledger_head_to_store(self) -> None:
        card = self.card(self.strong)
        self.assertEqual(len(card.search["ledger_head_hash"]), 64)
        self.assertGreater(card.search["ledger_entries"], 1)


class TestOutput(CardCase):
    def test_the_dict_is_json_and_hashes_its_content(self) -> None:
        a = self.card(self.strong).to_dict()
        b = self.card(self.strong).to_dict()
        json.dumps(a, allow_nan=False)
        self.assertEqual(a["card_sha256"], b["card_sha256"])
        c = self.card(self.weak).to_dict()
        self.assertNotEqual(a["card_sha256"], c["card_sha256"])

    def test_the_markdown_names_the_breakeven_cost_and_the_verdict(self) -> None:
        md = self.card(self.strong).to_markdown()
        self.assertIn("Breakeven cost", md)
        self.assertIn("verdict **pass**", md)
        self.assertIn("not financial advice", md)

    def test_a_missing_line_is_listed_in_the_markdown(self) -> None:
        md = self.card(self.strong, ledger=None).to_markdown()
        self.assertIn("Missing reporting lines", md)

    def test_write_creates_the_file(self) -> None:
        out = self.card(self.strong).write(Path(self.tmp.name) / "cards" / "s1.json")
        self.assertEqual(json.loads(out.read_text())["strategy_id"], "s1")

    def test_the_pass_rule_is_frozen_into_the_card(self) -> None:
        d = self.card(self.strong, pass_rule=PassRule(min_exits=50)).to_dict()
        self.assertEqual(d["pass_rule"]["min_exits"], 50)

    def test_bad_arguments_are_refused(self) -> None:
        with self.assertRaises(ReportCardError):
            self.card(self.strong, evidence_level="great")
        with self.assertRaises(ReportCardError):
            self.card(self.strong[:-1])
        with self.assertRaises(ReportCardError):
            self.card(self.strong, trade_returns_gross=[])
        with self.assertRaises(ReportCardError):
            PassRule(min_dsr=1.5)
        with self.assertRaises(ReportCardError):
            self.card(self.strong, positions=np.ones(1500))      # positions need asset_returns


if __name__ == "__main__":
    unittest.main()
