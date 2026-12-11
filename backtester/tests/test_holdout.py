"""Tests for chronological splits, the spend-once sealed holdout and one-bit feedback."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path

import numpy as np

from backtester.core.holdout import (
    HoldoutError,
    HoldoutSpent,
    LadderFeedback,
    SealedHoldout,
    chronological_splits,
)

DESC = {"asset": "ZEC", "interval": "1h", "start": "2026-10-01", "end": "2026-11-01"}


class TestSplits(unittest.TestCase):
    def test_splits_are_ordered_disjoint_and_cover_the_usable_range(self) -> None:
        s = chronological_splits(1000, gap=10)
        d, v, h = s["discovery"], s["validation"], s["holdout"]
        self.assertEqual(d[0], 0)
        self.assertEqual(v[0], d[1] + 10)       # the purge gap sits between splits
        self.assertEqual(h[0], v[1] + 10)
        self.assertEqual(h[1], 1000 - 0)        # the last split ends at the series end
        self.assertEqual(sum(b - a for a, b in s.values()), 1000 - 20)

    def test_fractions_are_respected_without_a_gap(self) -> None:
        s = chronological_splits(1000)
        self.assertEqual([b - a for a, b in s.values()], [600, 200, 200])

    def test_bad_arguments_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            chronological_splits(1000, fractions=(0.5, 0.2, 0.2))
        with self.assertRaises(ValueError):
            chronological_splits(5, gap=3)
        with self.assertRaises(ValueError):
            chronological_splits(100, gap=-1)


class SealedCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "holdout"
        self.data = np.random.default_rng(0).normal(0, 0.01, 300)
        self.h = SealedHoldout.seal(self.dir, self.data, description=DESC)

    @staticmethod
    def mean_sharpe(data: np.ndarray, candidates: list[str]) -> dict:
        return {c: float(data.mean() / data.std(ddof=1)) for c in candidates}


class TestSealedHoldout(SealedCase):
    def test_it_can_be_spent_once_and_only_once(self) -> None:
        rec = self.h.spend(["trial-a", "trial-b"], self.mean_sharpe)
        self.assertEqual(sorted(rec["result"]), ["trial-a", "trial-b"])
        with self.assertRaises(HoldoutSpent):
            self.h.spend(["trial-a"], self.mean_sharpe)

    def test_a_crash_during_evaluation_still_spends_it(self) -> None:
        def boom(data: np.ndarray, candidates: list[str]) -> dict:
            raise RuntimeError("evaluation crashed")

        with self.assertRaises(RuntimeError):
            self.h.spend(["trial-a"], boom)
        self.assertTrue(self.h.spent)
        with self.assertRaises(HoldoutSpent):
            self.h.spend(["trial-a"], self.mean_sharpe)
        with self.assertRaises(HoldoutError):     # no result was ever written
            self.h.read_result()

    def test_too_many_or_duplicate_candidates_are_refused_before_spending(self) -> None:
        with self.assertRaises(HoldoutError):
            self.h.spend(["a", "b", "c", "d"], self.mean_sharpe)
        with self.assertRaises(HoldoutError):
            self.h.spend(["a", "a"], self.mean_sharpe)
        with self.assertRaises(HoldoutError):
            self.h.spend([], self.mean_sharpe)
        self.assertFalse(self.h.spent)

    def test_the_data_cannot_be_swapped_after_sealing(self) -> None:
        path = self.dir / "holdout.npy"
        os.chmod(path, 0o600)
        np.save(path, self.data + 1.0)
        with self.assertRaises(HoldoutError):
            self.h.spend(["a"], self.mean_sharpe)
        self.assertFalse(self.h.spent)

    def test_status_shows_no_data_and_no_result(self) -> None:
        st = self.h.status()
        self.assertEqual(st["n_obs"], 300)
        self.assertFalse(st["spent"])
        self.assertNotIn("result", st)
        self.assertNotIn("data", st)

    def test_the_result_is_readable_after_spending(self) -> None:
        self.h.spend(["a"], self.mean_sharpe)
        self.assertEqual(self.h.read_result()["receipt"]["candidates"], ["a"])
        self.assertTrue(self.h.status()["result_written"])

    def test_sealing_over_an_existing_holdout_is_refused(self) -> None:
        with self.assertRaises(HoldoutError):
            SealedHoldout.seal(self.dir, self.data, description=DESC)

    def test_the_stored_data_is_read_only(self) -> None:
        mode = stat.S_IMODE(os.stat(self.dir / "holdout.npy").st_mode)
        self.assertEqual(mode & 0o222, 0)

    def test_bad_seal_inputs_are_refused(self) -> None:
        other = Path(self.tmp.name) / "x"
        with self.assertRaises(HoldoutError):
            SealedHoldout.seal(other, [1.0, float("nan")], description=DESC)
        with self.assertRaises(HoldoutError):
            SealedHoldout.seal(other, [1.0, 2.0], description={})

    def test_reopening_sees_the_spent_state(self) -> None:
        self.h.spend(["a"], self.mean_sharpe)
        self.assertTrue(SealedHoldout.open(self.dir).spent)
        with self.assertRaises(HoldoutError):
            SealedHoldout.open(Path(self.tmp.name) / "missing")


class TestLadderFeedback(unittest.TestCase):
    def test_it_returns_only_whether_the_best_was_beaten_by_the_margin(self) -> None:
        f = LadderFeedback(eta=0.1)
        self.assertTrue(f.submit(1.0))        # first score always improves on -inf
        self.assertFalse(f.submit(1.05))      # better, but not by more than eta
        self.assertTrue(f.submit(1.2))
        self.assertFalse(f.submit(0.5))
        self.assertEqual(f.submissions, 4)

    def test_the_best_is_not_part_of_the_public_interface(self) -> None:
        f = LadderFeedback(eta=0.0)
        public = [a for a in dir(f) if not a.startswith("_")]
        self.assertEqual(sorted(public), ["submissions", "submit"])

    def test_bad_values_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            LadderFeedback(eta=-1)
        with self.assertRaises(ValueError):
            LadderFeedback(eta=0.1).submit(float("nan"))


if __name__ == "__main__":
    unittest.main()
