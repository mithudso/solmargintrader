"""Synthetic hourly fixtures for six maker-only grid follow-up experiments."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from research.opportunities import kraken_grid_engine as engine
from research.opportunities import kraken_grid_plan as plan
from research.tests.test_opportunity_kraken_grid_replay import bar

GAP = [0] * 5


@unittest.skipUnless(shutil.which("c++"), "replay requires a C++17 compiler")
class GridVariants(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.dest = Path(folder.name)
        cls.exe = engine.compile_engine(cls.dest)
        cls.specs = {row["case_id"]: row for row in plan.cases()}

    def path(
        self,
        candles: list[list[int]],
        variant: str | None,
        *,
        reserve: int = 250,
        model: str = "base",
        setting: str = "g100-s150",
        assets: str = "SOL",
    ) -> dict:
        case = dict(
            self.specs[f"development-SOL-{model}-{setting}"],
            reserve_usd=reserve,
            assets=assets,
        )
        if variant is not None:
            case["variant"] = variant
        # Test two-asset accounts with identical prices in each market's tick units.
        bars = {}
        for coin in assets.split("+"):
            prices = np.array(candles, dtype=np.int64)
            prices[:, :4] *= engine.SCALES[coin] // 100
            bars[coin] = prices
        data = engine.encode(self.dest, bars)
        rows, logs = engine.simulate(self.exe, data, list(bars), [case], self.dest)
        self.fills = [line.split() for line in logs[0].read_text().splitlines()]
        result = rows[0]
        self.assertAlmostEqual(
            result["cash_usd"] + result["open_cost_usd"],
            result["initial_usd"] + result["realized_usd"],
        )
        return result

    def test_legacy_reference_paths_keep_identical_balances_and_log(self):
        candles = [bar(), bar(9890, volume=3), bar(9780, volume=3), bar(high=10200)]
        before = self.path(candles, None)
        fills = self.fills
        after = self.path(candles, "reference")
        self.assertEqual(before, {k: after[k] for k in before})
        self.assertEqual(fills, self.fills)
        self.assertEqual(after["pool_transfers"], 0)

    def test_inventory_sizes_are_frozen_before_matching(self):
        row = self.path([bar(), bar(9890), bar(9790), bar(9690)], "inventory")
        self.assertEqual(row["scaled_bids"], 3)
        self.assertEqual([int(x[4]) for x in self.fills], [0, 1, 2])
        for f, amount in zip(self.fills, (750, 500, 250), strict=True):
            self.assertAlmostEqual((int(f[7]) + int(f[8])) / 10000, amount, places=3)
        row = self.path([bar(), bar(9500)], "inventory")
        self.assertEqual(row["scaled_bids"], 0)
        self.assertAlmostEqual(row["cash_usd"], 250, places=3)

    def test_trend_strict_equality_warmup_gap_and_no_same_hour_signal(self):
        self.assertEqual(self.path([bar()] * 168 + [bar(9890)], "trend")["buys"], 0)
        up = bar(high=10020, close=10020)
        self.assertEqual(self.path([bar()] * 166 + [up, bar(9890)], "trend")["buys"], 0)
        self.assertEqual(
            self.path([bar()] * 168 + [GAP, up, bar(9890)], "trend")["buys"], 0
        )
        # The buying candle closes below the average. Only the next entry is blocked.
        row = self.path(
            [bar()] * 167 + [up, bar(9890, close=9890), bar(9500, 10200)], "trend"
        )
        self.assertEqual(
            [(f[1], f[3]) for f in self.fills], [("168", "B"), ("169", "S")]
        )
        self.assertGreater(row["filtered_bids"], 0)

    def test_volatility_needs_25_closes_and_excludes_quoting_candle(self):
        candles = (
            [bar()] * 25
            + [GAP]
            + [bar(9890)] * 25
            + [bar(low=9890, high=11500, close=11500)]
        )
        self.path(candles, "volatility")
        self.assertEqual([(f[1], f[5]) for f in self.fills], [("51", "9900")])

    def test_volatility_refreshes_bids_and_keeps_anchor_when_occupied(self):
        # The prior 5% jump implies 150 bp of spacing after rounding up.
        candles = [bar()] * 24 + [
            bar(high=10500, close=10500),
            bar(10300, 10500, 10500, 10500),
        ]
        self.path(candles, "volatility")
        self.assertEqual(self.fills[0][5], str(10500 * 10000 // 10150))
        # A 15% jump widens unoccupied bids to 300 bp around the original anchor.
        row = self.path(
            [bar()] * 25
            + [bar(9890, 11500, close=11500), bar(9000, 11500, 11500, 11500)],
            "volatility",
        )
        self.assertEqual(row["wider_hours"], 1)
        self.assertEqual(
            [int(f[5]) for f in self.fills],
            [9900, 10000**3 // 10300**2, 10000**4 // 10300**3],
        )

    def test_residual_rearm_keeps_cost_and_allocates_same_slot_fifo(self):
        row = self.path(
            [bar(), bar(9890, volume=3), bar(9890, volume=3), bar(9890, 10200)], "pool"
        )
        self.assertEqual(
            [(x[3], x[4]) for x in self.fills],
            [("B", "0"), ("B", "0"), ("B", "0"), ("S", "3")],
        )
        funds = 750 * 10000
        for buy in self.fills[:3]:
            units = (funds - 1) * 100 * 10**8 // (9900 * 10040)
            self.assertEqual(int(buy[10]), units)
            funds -= int(buy[7]) + int(buy[8])
        self.assertEqual([p.split(":")[-1] for p in self.fills[-1][13:]], ["1", "2"])
        self.assertEqual(
            (row["pool_transfers"], row["pool_sells"], row["pool_open_lots"]), (2, 1, 0)
        )
        self.assertEqual(row["cycles"], 2)
        self.assertGreater(row["pool_sale_usd"], 6)
        self.assertEqual(row["pool_cost_usd"], 0)

    def test_residuals_keep_highest_target_and_split_volume_budget(self):
        path = [
            bar(),
            bar(9890, volume=3),
            bar(9790, opening=9890, volume=3),
            bar(high=10040),
            bar(high=10200, volume=8),
        ]
        row = self.path(path, "pool")
        self.assertEqual(
            [(f[1], f[4]) for f in self.fills], [("1", "0"), ("2", "1"), ("4", "3")]
        )
        sold = self.fills[-1]
        self.assertEqual((sold[5], sold[6]), ("10049", "4000000"))
        self.assertEqual([p.split(":")[1] for p in sold[13:]], ["3000000", "1000000"])
        self.assertEqual(row["pool_open_lots"], 1)
        self.assertEqual(row["cycles"], 1)
        self.assertEqual(row["dust_cost_usd"], row["open_cost_usd"])

    def test_unsold_pool_preserves_anchor_basis_and_age_through_gap(self):
        path = [bar(), bar(9000, close=9000, volume=3), GAP] + [
            bar(8700, 9000, 9000, 9000)
        ] * 721
        row = self.path(path, "pool")
        self.assertEqual((row["buys"], row["cycles"], row["pool_transfers"]), (1, 0, 1))
        self.assertEqual(row["oldest_hours"], 722)
        self.assertEqual(row["pool_cost_usd"], row["trapped_usd"])
        self.assertAlmostEqual(row["inventory_usd"], 2.70)
        self.assertLess(row["daily"][-1], 2500)

    def test_cash_reserves_apply_to_grid_and_matched_hold(self):
        for reserve in (500, 1000, 1500, 2000):
            for setting in ("g100-s150", "hold"):
                row = self.path(
                    [bar(), bar(9500)], "cash", reserve=reserve, setting=setting
                )
                self.assertGreaterEqual(row["cash_usd"], reserve)
                self.assertAlmostEqual(row["cash_usd"], reserve, delta=0.001)
        with self.assertRaisesRegex(ValueError, "reserve"):
            self.path([bar()], "cash", reserve=-1)
        with self.assertRaisesRegex(ValueError, "variant"):
            self.path([bar()], "unknown")

    def test_specialist_pair_shares_cash_and_fee_tier(self):
        candles = [bar(), bar(9500), bar(high=10400), bar(9500)]
        row = self.path(candles, "specialist", assets="BCH+LINK")
        self.assertEqual(row["cycles"], 6)
        self.assertEqual(row["tier_hours"][:2], [3, 1])
        self.assertEqual({f[9] for f in self.fills if f[1] == "3"}, {"2"})
        for coin in ("BCH", "LINK"):
            debit = sum(
                int(f[7]) + int(f[8])
                for f in self.fills
                if f[1] == "1" and f[2] == coin
            )
            self.assertAlmostEqual(debit / 10000, 1125, places=3)
