"""The four matched arms start with the same history and empty trading ledgers."""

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
from research.tests.test_opportunity_kraken_grid_replay import bar

UP = bar(high=10020, close=10020)
RISING = [bar()] * 167 + [UP]
GAP = [0] * 5


@unittest.skipUnless(shutil.which("c++"), "requires C++17")
class GridCombination(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.exe = engine.compile_engine(cls.root)
        cls.specs = {r["case_id"]: r for r in plan.cases()}

    def replay(
        self,
        candles,
        variant="combined",
        *,
        warmup=168,
        name="SOL-base-g100-s150",
        **changes,
    ):
        case = dict(self.specs["development-" + name], variant=variant, **changes)
        self.bars = {"SOL": np.asarray(candles, dtype=np.int64)}
        self.data = engine.encode(self.root, self.bars)
        rows, self.logs = engine.simulate(
            self.exe, self.data, ["SOL"], [case], self.root, warmup=warmup
        )
        self.fills = [line.split() for line in self.logs[0].read_text().splitlines()]
        result = audit(rows, self.bars, self.logs, warmup=warmup)
        self.assertEqual(result["fills"], len(self.fills))
        self.assertEqual(sum(rows[0]["tier_hours"]), len(candles) - warmup)
        return rows[0]

    def test_interaction_sizes_existing_inventory_then_allows_exit(self):
        # A second bid scales to two thirds before the fall becomes observable.
        # At hour two the bearish gate leaves the exits open and suppresses adds.
        path = RISING + [
            bar(9890, 10020, 10020, 10020),
            bar(9790, close=9790),
            bar(9500, 10400, opening=9850),
        ]
        row = self.replay(path)
        self.assertEqual(
            [(int(x[1]), x[3]) for x in self.fills],
            [(0, "B"), (1, "B"), (2, "S"), (2, "S")],
        )
        self.assertEqual(
            (row["buys"], row["cycles"], row["scaled_bids"], row["filtered_bids"]),
            (2, 2, 2, 1),
        )
        for fill, usd in zip(self.fills[:2], (750, 500), strict=True):
            self.assertAlmostEqual((int(fill[7]) + int(fill[8])) / 10000, usd, places=3)
        for bad, reason in [
            ("trend", "reserved bid quantity"),
            ("reference", "reserved bid quantity"),
        ]:
            with self.assertRaisesRegex(ValueError, reason):
                audit([dict(row, variant=bad)], self.bars, self.logs, warmup=168)
        self.bars["SOL"][0] = 0
        with self.assertRaisesRegex(ValueError, "unconfirmed trend"):
            audit([row], self.bars, self.logs, warmup=168)
        self.assertEqual(self.replay(path, "inventory")["buys"], 3)
        self.assertEqual(self.replay(path, "trend")["buys"], 2)
        self.assertEqual(self.replay(path, "reference")["buys"], 3)

    def test_entry_is_causal_and_drawdown_includes_initial_cash(self):
        row = self.replay(RISING + [bar(9000, close=9000)])
        self.assertEqual([x[1] for x in self.fills], ["0"] * 3)
        self.assertEqual(row["scaled_bids"], 0)
        self.assertAlmostEqual(row["cash_usd"], 250, places=3)
        self.assertLess(row["daily"][0], 2500)
        self.assertAlmostEqual(
            row["max_drawdown_pct"], 100 * (1 - row["daily"][0] / 2500)
        )
        self.assertEqual(row["tier_hours"][0], 1)
        self.assertEqual(row["oldest_hours"], 0)
        row = self.replay([bar()] * 168 + [bar(9000, 10500, close=10500)])
        self.assertEqual(row["fills"], 0)
        self.assertEqual(row["filtered_bids"], 3)

    def test_gap_invalidates_history_until_168_new_closes(self):
        path = [bar()] * 166 + [GAP, bar()] + [bar(9880, 10020, 10020, 10020)] * 168
        row = self.replay(path)
        self.assertEqual([int(x[1]) for x in self.fills], [167])
        self.assertEqual(row["stale_hours"], 0)
        self.assertEqual(row["tier_hours"][0], 168)
        # A missing immediately preceding close blocks even ungated quotes.
        for arm in ("reference", "inventory", "trend", "combined"):
            self.assertEqual(
                self.replay([bar()] * 167 + [GAP, bar(9500)], arm)["quotes"], 0
            )

    def test_history_does_not_seed_orders_fees_volume_or_anchor(self):
        # This prefix would cause many round trips if treated as live candles.
        busy = [bar(9500, 10500, 10000, 10000)] * 167 + [UP]
        path = [bar(9500, 10020, 10020, 10020), bar(high=10400)] + [bar()] * 721
        for arm in ("reference", "inventory", "trend", "combined"):
            with self.subTest(arm=arm):
                row = self.replay(busy + path, arm)
                self.assertEqual(row["cycles"], 3)
                self.assertEqual(row["tier_hours"][1], 718)
                self.assertEqual(row["end_volume_usd"], 0)
                self.assertEqual({x[9] for x in self.fills}, {"1"})
                self.assertEqual(row["days_two_fills"], 1)
                self.assertEqual(row["daily"], [row["daily"][0]] * 31)
                self.assertEqual(row, self.replay(RISING + path, arm))

    def test_controls_partial_days_and_first_trading_hour(self):
        path = (
            RISING
            + [bar(9800, 10020, 10020, 10020)]
            + [bar()] * 23
            + [bar(9000, close=9000)]
        )
        held = self.replay(path, "reference", name="SOL-base-hold")
        self.assertEqual(len(held["daily"]), 2)
        self.assertLess(held["daily"][1], held["daily"][0])
        self.assertEqual(self.fills[0][1], "0")
        self.assertEqual(int(self.fills[0][5]), 10020 * 9985 // 10000)
        self.assertEqual(held["oldest_hours"], 24)
        with self.assertRaisesRegex(ValueError, "daily equity"):
            audit(
                [dict(held, daily=[2500, held["daily"][1]])],
                self.bars,
                self.logs,
                warmup=168,
            )
        with self.assertRaisesRegex(ValueError, "incomplete account path"):
            score([dict(held, end_exclusive_utc="2022-01-03")])
        cash = self.replay(path, "reference", name="cash")
        self.assertEqual(cash["daily"], [2500, 2500])
        self.assertEqual(cash["fills"], 0)

    def test_full_day_score_and_relative_pool_fragments(self):
        row = self.replay(
            [bar()] * 168
            + [bar(9890, volume=3), bar(9890, volume=3), bar(9890, 10200)]
            + [bar()] * 21,
            "pool",
        )
        self.assertEqual(row["pool_sells"], 1)
        self.assertEqual([p.split(":")[-1] for p in self.fills[-1][13:]], ["0", "1"])
        row["end_exclusive_utc"] = "2022-01-02"
        score([row])
        self.assertEqual(audit([row], self.bars, self.logs, warmup=168)["accounts"], 1)

    def test_combination_still_waits_for_history_when_not_preseeded(self):
        row = self.replay(RISING + [bar(9890, close=9890)], warmup=0)
        self.assertEqual(row["buys"], 1)
        self.assertEqual(self.fills[0][1], "168")
        self.assertEqual(len(row["daily"]), 8)

    def test_invalid_warmup_and_no_tradable_hours(self):
        row = self.replay(RISING + [bar()])
        for invalid in (1, 167, 169, -1, True, 168.0):
            with self.subTest(warmup=invalid):
                with self.assertRaisesRegex(ValueError, "warmup"):
                    engine.simulate(
                        self.exe, self.data, ["SOL"], [row], self.root, warmup=invalid
                    )
                with self.assertRaisesRegex(ValueError, "warmup"):
                    audit([row], self.bars, self.logs, warmup=invalid)
        with self.assertRaisesRegex(ValueError, "trading hour"):
            self.replay(RISING)
        with self.assertRaisesRegex(ValueError, "trading hour"):
            audit([row], self.bars, self.logs, warmup=168)
