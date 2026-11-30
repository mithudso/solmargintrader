"""Tests for the online false-discovery gate (e-LOND, LORD++) and its e-value builders."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from backtester.core.online_fdr import (
    FdrError,
    PromotionGate,
    basel_gamma,
    betting_e_value,
    lord_gamma,
    p_to_e,
)


class TestSpendingSequences(unittest.TestCase):
    def test_gammas_are_positive_and_sum_to_at_most_one(self) -> None:
        self.assertLessEqual(sum(lord_gamma(j) for j in range(1, 200001)), 1.0)
        self.assertLessEqual(sum(basel_gamma(j) for j in range(1, 200001)), 1.0)
        self.assertAlmostEqual(sum(basel_gamma(j) for j in range(1, 200001)), 1.0, places=4)
        self.assertTrue(all(lord_gamma(j) > 0 for j in range(2, 100)))

    def test_gamma_outside_the_sequence_is_zero(self) -> None:
        self.assertEqual(lord_gamma(0), 0.0)
        self.assertEqual(basel_gamma(-3), 0.0)


class TestEValues(unittest.TestCase):
    def test_p_to_e_is_a_valid_calibrator(self) -> None:
        self.assertAlmostEqual(p_to_e(0.01), 0.5 / math.sqrt(0.01))
        # E[e] = integral of kappa p^(kappa-1) over uniform p = 1.
        u = np.random.default_rng(1).random(400000)
        self.assertAlmostEqual(float(np.mean(0.5 * u ** -0.5)), 1.0, delta=0.05)

    def test_p_to_e_refuses_bad_input(self) -> None:
        for bad in (0.0, -0.1, 1.5, float("nan")):
            with self.assertRaises(FdrError):
                p_to_e(bad)
        with self.assertRaises(FdrError):
            p_to_e(0.5, kappa=1.5)

    def test_the_betting_e_value_is_the_product_of_the_bets(self) -> None:
        x = np.array([0.01, -0.02, 0.03])
        self.assertAlmostEqual(betting_e_value(x, 5.0, loss_bound=0.1),
                               (1 + 0.05) * (1 - 0.10) * (1 + 0.15))

    def test_under_a_zero_mean_null_the_e_value_averages_one(self) -> None:
        rng = np.random.default_rng(2)
        e = [betting_e_value(rng.uniform(-0.02, 0.02, 20), 20.0, loss_bound=0.04) for _ in range(20000)]
        self.assertAlmostEqual(float(np.mean(e)), 1.0, delta=0.03)

    def test_under_a_real_edge_it_grows(self) -> None:
        rng = np.random.default_rng(3)
        self.assertGreater(betting_e_value(rng.normal(0.002, 0.01, 1000), 20.0, loss_bound=0.04), 20)

    def test_under_a_losing_series_it_shrinks(self) -> None:
        rng = np.random.default_rng(4)
        self.assertLess(betting_e_value(rng.normal(-0.002, 0.01, 500), 20.0, loss_bound=0.04), 0.1)

    def test_a_violated_bound_or_oversized_bet_is_refused(self) -> None:
        with self.assertRaises(FdrError):
            betting_e_value([0.0, -0.5], 5.0, loss_bound=0.1)       # a bar beyond the bound
        with self.assertRaises(FdrError):
            betting_e_value([0.01], 20.0, loss_bound=0.1)           # lam * bound >= 1
        with self.assertRaises(FdrError):
            betting_e_value([], 1.0, loss_bound=0.1)
        with self.assertRaises(FdrError):
            betting_e_value([float("nan")], 1.0, loss_bound=0.1)


class TestReviewRegressions(unittest.TestCase):
    def test_overwhelming_evidence_is_a_capped_finite_e_value_not_an_overflow(self) -> None:
        e = betting_e_value(np.full(2000, 0.5), 1.5, loss_bound=0.5)
        self.assertTrue(math.isfinite(e))
        self.assertEqual(e, 1e300)

    def test_an_infinite_e_value_is_accepted_and_stored_capped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            g = PromotionGate.open(Path(tmp) / "g.json")
            d = g.submit("a", e_value=math.inf)
            self.assertTrue(d.promoted)
            self.assertEqual(d.statistic, 1e300)
            g.refresh()                                   # the file is still valid JSON

    def test_an_emptied_gate_file_is_corruption_not_a_fresh_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "g.json"
            g = PromotionGate.open(path)
            g.submit("a", e_value=1.0)
            g.submit("b", e_value=1.0)
            path.write_text("")                           # what a torn write used to leave
            with self.assertRaises(FdrError):
                PromotionGate.open(path)
            with self.assertRaises(FdrError):
                g.decisions()

    def test_a_stray_temp_file_does_not_change_the_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "g.json"
            g = PromotionGate.open(path)
            g.submit("a", e_value=1.0)
            (Path(tmp) / "g.json.tmp").write_text("{garbage")      # a crash before the rename
            self.assertEqual(len(PromotionGate.open(path).decisions()), 1)


class GateCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "gate.json"

    def gate(self, **kw) -> PromotionGate:
        return PromotionGate.open(self.path, clock=lambda: "2026-11-30T00:00:00Z", **kw)


class TestELond(GateCase):
    def test_the_first_threshold_is_alpha_times_gamma_one(self) -> None:
        g = self.gate(alpha=0.05)
        self.assertAlmostEqual(g.next_threshold(), 0.05 * 6 / math.pi**2)

    def test_a_promotion_raises_every_later_threshold(self) -> None:
        g = self.gate(alpha=0.05)
        d1 = g.submit("a", e_value=1000.0)
        self.assertTrue(d1.promoted)
        d2 = g.submit("b", e_value=1.0)
        self.assertFalse(d2.promoted)
        self.assertAlmostEqual(d2.alpha_t, 0.05 * basel_gamma(2) * 2)      # R = 1, so x2

    def test_a_weak_e_value_is_not_promoted(self) -> None:
        g = self.gate(alpha=0.05)
        self.assertFalse(g.submit("a", e_value=10.0).promoted)         # needs >= 1/(0.05*0.608) = 32.9
        self.assertTrue(PromotionGate.open(Path(self.tmp.name) / "g2.json").submit("a", e_value=33.0).promoted)

    def test_a_p_value_is_calibrated_to_a_weak_e_value(self) -> None:
        g = self.gate(alpha=0.05)
        d = g.submit("a", p_value=0.0001)                               # e = 0.5/0.01 = 50
        self.assertEqual(d.statistic_kind, "e")
        self.assertAlmostEqual(d.statistic, 50.0)
        self.assertTrue(d.promoted)

    def test_testing_the_same_candidate_twice_is_idempotent(self) -> None:
        g = self.gate()
        first = g.submit("a", e_value=2.0)
        again = g.submit("a", e_value=1e9)                              # cannot retry into a promotion
        self.assertEqual(first, again)
        self.assertEqual(g.status()["tests"], 1)

    def test_false_promotions_stay_under_alpha_with_pure_noise(self) -> None:
        rng = np.random.default_rng(5)
        any_promotion, runs = 0, 60
        for r in range(runs):
            g = PromotionGate.open(Path(self.tmp.name) / f"n{r}.json", alpha=0.05)
            for i in range(30):
                e = math.exp(rng.normal(0, 1) - 0.5)                    # mean-one lognormal e-value
                if g.submit(f"c{i}", e_value=e).promoted:
                    any_promotion += 1
                    break
        self.assertLessEqual(any_promotion / runs, 0.12)

    def test_fdr_holds_with_correlated_e_values_and_real_signals(self) -> None:
        # One shared market shock moves every e-value together: the dependence case.
        rng = np.random.default_rng(6)
        fdp, runs = [], 40
        for r in range(runs):
            g = PromotionGate.open(Path(self.tmp.name) / f"d{r}.json", alpha=0.1)
            shock = rng.normal()
            false = true = 0
            for i in range(25):
                real = rng.random() < 0.3
                z = 0.7 * shock + math.sqrt(1 - 0.49) * rng.normal()
                e = math.exp(2.0 * z - 2.0) if not real else math.exp(2.0 * z + 4.0)
                if g.submit(f"c{i}", e_value=e).promoted:
                    true, false = (true + 1, false) if real else (true, false + 1)
            if true + false:
                fdp.append(false / (true + false))
        self.assertLessEqual(float(np.mean(fdp)) if fdp else 0.0, 0.1)


class TestLord(GateCase):
    def test_it_refuses_to_run_without_the_independence_decision(self) -> None:
        with self.assertRaises(FdrError):
            PromotionGate.open(self.path, method="lord++")

    def test_it_takes_p_values_only(self) -> None:
        g = self.gate(method="lord++", assume_independent=True)
        with self.assertRaises(FdrError):
            g.submit("a", e_value=5.0)

    def test_first_threshold_is_gamma_one_times_w0(self) -> None:
        g = self.gate(method="lord++", assume_independent=True, alpha=0.05)
        self.assertAlmostEqual(g.next_threshold(), lord_gamma(1) * 0.025)

    def test_a_rejection_adds_the_documented_terms(self) -> None:
        g = self.gate(method="lord++", assume_independent=True, alpha=0.05)
        g.submit("a", p_value=0.0)
        expected = lord_gamma(2) * 0.025 + 0.025 * lord_gamma(1)        # first rejection at t=1
        self.assertAlmostEqual(g.next_threshold(), expected)

    def test_fdr_is_controlled_for_independent_p_values(self) -> None:
        rng = np.random.default_rng(7)
        fdp = []
        for r in range(50):
            g = PromotionGate.open(Path(self.tmp.name) / f"l{r}.json", alpha=0.1, method="lord++",
                                   assume_independent=True)
            false = true = 0
            for i in range(60):
                real = rng.random() < 0.3
                p = float(rng.beta(0.1, 1.0)) if real else float(rng.random())
                if g.submit(f"c{i}", p_value=p).promoted:
                    true, false = (true + 1, false) if real else (true, false + 1)
            if true + false:
                fdp.append(false / (true + false))
        self.assertLessEqual(float(np.mean(fdp)), 0.12)


class TestPersistence(GateCase):
    def test_reopening_keeps_the_sequence(self) -> None:
        g = self.gate(alpha=0.05)
        g.submit("a", e_value=1000.0)
        again = self.gate(alpha=0.05)
        self.assertEqual(again.status()["promoted"], ["a"])
        self.assertEqual(again.submit("b", e_value=1.0).t, 2)

    def test_changing_the_rule_of_a_running_sequence_is_refused(self) -> None:
        self.gate(alpha=0.05)
        with self.assertRaises(FdrError):
            PromotionGate.open(self.path, alpha=0.2)
        with self.assertRaises(FdrError):
            PromotionGate.open(self.path, alpha=0.05, method="lord++", assume_independent=True)

    def test_two_handles_share_one_sequence(self) -> None:
        a, b = self.gate(), self.gate()
        a.submit("x", e_value=1.0)
        d = b.submit("y", e_value=1.0)
        self.assertEqual(d.t, 2)
        self.assertEqual([x.candidate_id for x in a.decisions()], ["x", "y"])

    def test_the_status_states_its_scope(self) -> None:
        s = self.gate().status()
        self.assertIn("arbitrary dependence", s["guarantee"])
        self.assertIn("persistence", s["scope"])

    def test_bad_inputs_are_refused(self) -> None:
        g = self.gate()
        with self.assertRaises(FdrError):
            g.submit("a")
        with self.assertRaises(FdrError):
            g.submit("a", e_value=1.0, p_value=0.5)
        with self.assertRaises(FdrError):
            g.submit("", e_value=1.0)
        with self.assertRaises(FdrError):
            g.submit("a", e_value=-1.0)
        with self.assertRaises(FdrError):
            PromotionGate.open(Path(self.tmp.name) / "z.json", alpha=1.5)


if __name__ == "__main__":
    unittest.main()
