import unittest

import numpy as np

from research.scripts import target_1pct_day as study
from research.tests.test_target_1pct_day import frame


class CashTests(unittest.TestCase):
    def test_negative_target_sells_without_shorting(self):
        result = study.simulate(
            frame([100, 100, 100, 50]),
            300,
            1,
            study.VENUES["spot"],
            targets=[0, 1, -1, -1],
            cash_only=True,
            settle=True,
        )
        self.assertEqual(result["trades"], 1)
        self.assertEqual(result["equity"][2], result["equity"][3])
        self.assertLess(result["equity"][2], 1)

    def test_down_stop_from_flat_does_not_short(self):
        result = study.simulate(
            frame([100, 50, 20]),
            300,
            1,
            study.VENUES["spot"],
            stops=([200] * 3, [90] * 3),
            cash_only=True,
            settle=True,
        )
        np.testing.assert_array_equal(result["equity"], np.ones(3))
        self.assertEqual(result["trades"], 0)

    def test_settlement_charges_both_sides(self):
        result = study.simulate(
            frame([100, 100]),
            300,
            1,
            study.VENUES["spot"],
            targets=[0, 1],
            cash_only=True,
            settle=True,
        )
        self.assertAlmostEqual(
            result["equity"][-1], 0.9998 * 0.9975 / (1.0002 * 1.0025)
        )
        self.assertEqual(result["funding"], 0)
        self.assertEqual(result["liquidations"], 0)

    def test_reject_margin(self):
        for lev, venue in [(2, "spot"), (1, "gum")]:
            with self.assertRaises(ValueError):
                study.simulate(
                    frame([100, 100]), 300, lev, study.VENUES[venue], cash_only=True
                )
