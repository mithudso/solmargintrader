import unittest

import numpy as np
import pandas as pd

from research.opportunities.duration_study import run
from research.opportunities.paired_study import bands, omit_best


class DurationStudy(unittest.TestCase):
    def test_removing_winners_keeps_losing_factors_and_recompounds(self):
        path = pd.DataFrame({"equity": [2.0, 1.0, 3.0, 3.3], "giveback": [0.0] * 4})
        self.assertAlmostEqual(omit_best(path), -45)
        self.assertAlmostEqual(omit_best(path.iloc[1:2]), 0)

    def test_common_block_draws_preserve_pairing(self):
        a = np.arange(200)
        lo, hi = bands(np.column_stack([a, -a]))
        np.testing.assert_allclose(lo, -hi[::-1])
        np.testing.assert_array_equal(bands(np.zeros((90, 2))), np.zeros((2, 2)))

    def test_baselines_costs_and_full_search_are_reported(self):
        panels = run()["histories"]
        self.assertEqual(len(panels), 6)
        for panel in panels:
            self.assertEqual(len(panel["rows"]), 24)
        sol = next(p for p in panels if p["asset"] == "SOL")
        base, timed = [
            r
            for r in sol["rows"]
            if r["one_way_bp"] == 27 and r["limit_days"] in (None, 12)
        ]
        self.assertAlmostEqual(base["net_pct"], 46.905379, places=5)
        self.assertAlmostEqual(timed["net_pct"], 56.440566, places=5)
        self.assertAlmostEqual(timed["max_drawdown_pct"], 14.9, places=2)
