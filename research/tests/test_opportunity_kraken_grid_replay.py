"""Causal synthetic candles, execution constraints and accounting for the native replay."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from research.opportunities import kraken_grid_engine as engine
from research.opportunities import kraken_grid_plan as plan
from research.opportunities.kraken_grid_audit import audit
from research.opportunities.kraken_grid_replay import score


def bar(
    low: int = 10000,
    high: int = 10000,
    opening: int = 10000,
    close: int = 10000,
    volume: int = 100000,
) -> list[int]:
    return [opening, high, low, close, volume * 10**8]


@unittest.skipUnless(shutil.which("c++"), "replay requires a C++17 compiler")
class GridReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.dest = Path(folder.name)
        cls.exe = engine.compile_engine(cls.dest)
        cls.specs = {row["case_id"]: row for row in plan.cases()}

    def run_path(self, bars, model="base", setting="g100-s150"):
        case = self.specs[f"development-SOL-{model}-{setting}"]
        self.bars = {"SOL": np.asarray(bars, dtype=np.int64)}
        data = engine.encode(self.dest, self.bars)
        rows, self.logs = engine.simulate(self.exe, data, ["SOL"], [case], self.dest)
        self.fills = [line.split() for line in self.logs[0].read_text().splitlines()]
        return rows[0]

    def test_cross_touch_strict_boundary_and_empty_path(self):
        start = bar(10100, 10100, 10100, 10100)
        for low, opening, model, reject in [
            (9990, 10000, "base", 1),
            (10000, 10100, "optimistic", 0),
            (9995, 10100, "base", 0),
        ]:
            row = self.run_path([start, bar(low, 10100, opening, 10100)], model)
            self.assertEqual((row["fills"], row["rejections"]), (0, reject))
            self.assertEqual(row["daily"], [2500])

    def test_no_same_hour_child_or_rearmed_buy(self):
        row = self.run_path([bar(), bar(9890, 10200)])
        self.assertEqual((row["fills"], row["cycles"]), (1, 0))
        self.assertEqual(self.fills[0][5], "9900")
        row = self.run_path([bar(), bar(9890, 10200), bar(9890, 10200)])
        self.assertEqual([x[3] for x in self.fills], ["B", "S"])
        self.assertEqual(self.fills[1][5], "10049")
        self.assertEqual(row["cycles"], 1)
        self.assertAlmostEqual(row["cash_usd"] - 2500, row["realized_usd"])
        self.assertAlmostEqual(
            row["fees_usd"], sum(int(x[8]) for x in self.fills) / 10000
        )

    def test_shared_budget_and_original_leg_stress(self):
        self.run_path([bar(), bar(9500, volume=100)])
        self.assertEqual([(x[4], x[6]) for x in self.fills], [("0", "100000000")])
        row = self.run_path(
            [bar(), bar(9860), bar(high=10200), bar(high=10200)], "stress"
        )
        q = [int(x[6]) for x in self.fills]
        self.assertEqual(q[0], sum(q[1:]))
        self.assertEqual(len(q), 3)
        self.assertEqual(row["cycles"], 1)
        self.assertEqual(row["open_cost_usd"], 0)

    def test_pool_dust_and_split_volume(self):
        row = self.run_path(
            [bar(), bar(9890, volume=3), bar(9780, volume=3), bar(high=10200)]
        )
        self.assertEqual([x[3] for x in self.fills], ["B", "B", "S"])
        self.assertEqual(self.fills[-1][6], "6000000")
        self.assertEqual(row["cycles"], 2)
        self.run_path([bar(), bar(9890), bar(9780, 10200, volume=100)])
        self.assertEqual([int(x[6]) for x in self.fills[1:]], [50000000, 50000000])

    def test_gap_and_falling_market_preserve_inventory(self):
        gap = [0] * 5
        row = self.run_path(
            [
                bar(),
                bar(9500),
                gap,
                bar(9500, 11100),
                bar(4500, 10000, 10000, 5000),
                gap,
            ]
        )
        self.assertEqual((row["buys"], row["fills"], row["stale_hours"]), (3, 3, 2))
        self.assertEqual(row["stale_end"], 1)
        self.assertGreater(row["max_drawdown_pct"], 40)
        self.assertEqual(row["realized_usd"], 0)
        self.assertGreater(row["inventory_usd"], 0)
        self.assertLess(row["daily"][-1], 1500)

    def test_tier_frozen_in_hour_and_expires(self):
        row = self.run_path([bar(), bar(9500), bar(high=10400)] + [bar()] * 721)
        self.assertEqual(row["cycles"], 3)
        self.assertEqual({x[9] for x in self.fills}, {"1"})
        self.assertEqual(row["tier_hours"][1], 718)
        self.assertEqual(row["end_volume_usd"], 0)

    def test_hold_never_sells(self):
        row = self.run_path([bar(), bar(9900), bar(9900, 11000)], "base", "hold")
        self.assertGreater(row["buys"], 0)
        self.assertEqual(row["buys"], row["fills"])
        self.assertGreaterEqual(row["cash_usd"], 250)

    def test_hold_stops_at_subminimum_even_if_price_later_falls(self):
        # 22.4 SOL at $99.85 plus the fee leaves less than the cost of 0.05 SOL.
        row = self.run_path(
            [
                bar(),
                bar(9900, volume=2240),
                bar(4500, close=5000),
                bar(4500, high=5000, opening=5000, close=5000),
            ],
            "base",
            "hold",
        )
        self.assertEqual(row["buys"], 1)
        self.assertGreater(row["cash_usd"], 252.5)
        self.assertLess(row["cash_usd"], 255)

    def test_audit_of_scored_account_rejects_fee_corruption(self):
        row = self.run_path([bar(), bar(9890), bar(high=10200)] + [bar()] * 21)
        row["end_exclusive_utc"] = "2022-01-02"
        score([row])
        self.assertEqual(audit([row], self.bars, self.logs)["cycles"], 1)
        self.fills[0][8] = "0"
        self.logs[0].write_text("".join(" ".join(x) + "\n" for x in self.fills))
        with self.assertRaisesRegex(ValueError, "fee differs"):
            audit([row], self.bars, self.logs)
