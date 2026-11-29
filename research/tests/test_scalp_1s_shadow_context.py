"""The signal shadow by context: slope relation, shape class and the V's third."""

from __future__ import annotations

import unittest

import numpy as np

from research import scalp_1s_shadow_context as C


class Slopes(unittest.TestCase):
    def test_sign_of_the_trailing_slope(self) -> None:
        rise = 100 + np.arange(100) * 0.01
        self.assertEqual(C.slope_sign(rise, 50, 10), 1)
        self.assertEqual(C.slope_sign(rise[::-1].copy(), 50, 10), -1)
        self.assertEqual(C.slope_sign(np.full(100, 100.0), 50, 10), 0)
        self.assertEqual(C.slope_sign(rise, 5, 10), 0, "not enough bars")

    def test_only_bars_up_to_the_call(self) -> None:
        rise = 100 + np.arange(100) * 0.01
        later = rise.copy()
        later[51:] = 50
        self.assertEqual(C.slope_sign(rise, 50, 30), C.slope_sign(later, 50, 30))

    def test_relation_to_the_call(self) -> None:
        self.assertEqual(C.relation(1, 1), "with")
        self.assertEqual(C.relation(-1, 1), "against")
        self.assertEqual(C.relation(0, -1), "flat")
        self.assertEqual(C.relation(-1, -1), "with")


class Shapes(unittest.TestCase):
    def test_the_v_and_its_third(self) -> None:
        self.assertEqual(C.shape_class("v_rebound", 0.9, 1), "v_late")
        self.assertEqual(C.shape_class("v_rebound", 0.5, 1), "v_middle")
        self.assertEqual(C.shape_class("v_rebound", 0.2, 1), "v_early")
        self.assertEqual(
            C.shape_class("inverted_v", 0.1, -1),
            "v_late",
            "a down call's V is inverted, late at the bottom",
        )
        self.assertEqual(C.shape_class("inverted_v", 0.9, -1), "v_early")
        self.assertEqual(C.shape_class("inverted_v", 0.9, 1), "v_against")
        self.assertEqual(C.shape_class("v_rebound", 0.9, -1), "v_against")

    def test_other_shapes(self) -> None:
        self.assertEqual(C.shape_class("trend_up", 0.5, 1), "with")
        self.assertEqual(C.shape_class("bowl", 0.5, -1), "against")
        self.assertEqual(C.shape_class("cap", 0.5, -1), "with")
        for neutral in ("range", "compression", "unknown"):
            self.assertEqual(C.shape_class(neutral, 0.5, 1), "neutral")

    def test_conditions_are_named_once(self) -> None:
        names = [name for name, _ in C.CONDITIONS]
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
