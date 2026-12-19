"""Synthetic checks for exploratory grid exposure diagnostics."""

from __future__ import annotations

import unittest

from research.opportunities.kraken_grid_exposure import _exposure, _portfolio


class GridExposure(unittest.TestCase):
    def setUp(self):
        self.grid = {
            "window": "evaluation",
            "model": "base",
            "initial_usd": "2500",
            "reserve_usd": "250",
            "assets": "BCH+LINK",
            "stale_end": "False",
            "strategy": "grid",
            "markout_bp": "-5",
            "markout_count": "3",
            "fills": "4",
            "underwater_hours": "60",
            "trapped_usd": "350",
            "equity_usd": "2510",
            "inventory_usd": "500",
        }
        self.hold = dict(
            self.grid, strategy="hold", equity_usd="2520", inventory_usd="2000"
        )

    def test_weighted_markout_and_discount_both_inventories(self):
        # The first grid beats hold only at 1%. At 5% its value drops below cash.
        second = dict(
            self.grid,
            markout_bp="3",
            markout_count="1",
            underwater_hours="20",
            trapped_usd="0",
            equity_usd="2640",
        )
        r = _exposure([(self.grid, self.hold), (second, self.hold)])
        self.assertEqual(r["fills"], 8)
        self.assertEqual(r["markout_count"], 4)
        self.assertEqual(r["markout_bp"], -3)
        self.assertEqual(r["median_underwater_hours"], 40)
        self.assertEqual(r["median_trapped_usd"], 175)
        self.assertEqual(r["beats_both_by_discount_pct"], {"0": 1, "1": 2, "5": 1})
        self.assertEqual(r["beats_both_at_all_discounts"], 1)

    def test_no_marks_and_cash_tie(self):
        r = _exposure(
            [
                (
                    dict(
                        self.grid,
                        markout_bp="",
                        markout_count="0",
                        fills="0",
                        equity_usd="2500",
                        inventory_usd="0",
                    ),
                    self.hold,
                )
            ]
        )
        self.assertIsNone(r["markout_bp"])
        self.assertEqual(
            r["beats_both_by_discount_pct"], dict.fromkeys(("0", "1", "5"), 0)
        )

    def test_reject_bad_controls(self):
        for bad in ({"reserve_usd": "500"}, {"stale_end": "True"}, {"model": "stress"}):
            with self.assertRaisesRegex(ValueError, "control"):
                _exposure([(self.grid, dict(self.hold, **bad))])

    def test_joint_buys_include_fees_and_distinct_coins(self):
        logs = [
            "1 BCH B 0 100 10 9000000 10000",
            "1 BCH B 1 100 10 1000000 10000",
            "2 BCH S 0 110 10 9500000 10000",
            "2 BCH B 2 100 10 5000000 10000",
            "2 LINK B 0 200 10 8000000 10000",
        ]
        row = dict(self.grid, cash_usd="1145", fees_usd="5", fills="5", buys="4")
        r = _portfolio(row, logs)
        self.assertEqual(r["buy_hours"], 2)
        self.assertEqual(r["joint_hours"], 1)
        self.assertEqual(r["max_coins"], 2)
        self.assertEqual(r["peak_joint_usd"], 1302)
        self.assertEqual(r["cash_above_reserve_usd"], 895)
        self.assertEqual(r["buys_first_above_reserve_usd"], -54)

    def test_intra_hour_reserve_and_missing_fill(self):
        with self.assertRaisesRegex(ValueError, "reserve breached"):
            _portfolio(
                self.grid, ["1 BCH B 0 100 10 22500000 1", "1 LINK S 1 200 100 1000 1"]
            )
        with self.assertRaisesRegex(ValueError, "unreconciled"):
            _portfolio(dict(self.grid, cash_usd="2500", fees_usd="0", buys="1"), [])


if __name__ == "__main__":
    unittest.main()
