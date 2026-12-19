"""Synthetic cross-checks of the independent maker-grid variant auditor."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from research.opportunities import kraken_grid_engine as engine
from research.opportunities import kraken_grid_plan as plan
from research.opportunities.kraken_grid_audit import audit
from research.opportunities.kraken_grid_replay import score


def candle(low=10000, high=10000, volume=100000):
    return [10000, high, low, 10000, volume * 10**8]


@unittest.skipUnless(shutil.which("c++"), "requires C++17")
class GridVariantAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.exe = engine.compile_engine(cls.root)
        cls.case = next(
            r for r in plan.cases() if r["case_id"] == "development-SOL-base-g100-s150"
        )

    def simulate(self, variant, bars, **overrides):
        path = bars + [candle()] * (-len(bars) % 24)
        spec = {
            **self.case,
            "variant": variant,
            "end_exclusive_utc": (
                date(2022, 1, 1) + timedelta(days=len(path) // 24)
            ).isoformat(),
            **overrides,
        }
        self.bars = {
            c: np.asarray(path, dtype=np.int64) for c in spec["assets"].split("+")
        }
        inputs = engine.encode(self.root, self.bars)
        rows, self.logs = engine.simulate(
            self.exe, inputs, list(self.bars), [spec], self.root
        )
        score(rows)
        self.row = rows[0]
        self.assertGreater(self.row["fills"], 0)
        result = self.check()
        self.assertEqual(result["fills"], self.row["fills"])

    def check(self, **changes):
        return audit([{**self.row, **changes}], self.bars, self.logs)

    def test_scale_depends_on_occupied_slots_before_hour(self):
        self.simulate("inventory", [candle(), candle(9890), candle(9600)])
        self.assertEqual(self.row["buys"], 3)
        with self.assertRaisesRegex(ValueError, "reserved bid quantity"):
            self.check(variant="reference")

    def test_trend_requires_contiguous_closes_through_prior_hour(self):
        self.simulate(
            "trend",
            [candle()] * 167 + [[10000, 10020, 10000, 10020, 10**12], candle(9890)],
        )
        self.bars["SOL"][0, :] = 0
        with self.assertRaisesRegex(ValueError, "unconfirmed trend"):
            self.check()

    def test_dynamic_spacing_reconstructed_from_prior_returns(self):
        history = [[x, x, x, x, 10**12] for x in [10000, 10200] * 12 + [10000]]
        self.simulate("volatility", history + [candle(9700)])
        self.bars["SOL"][:25, :4] = 10000
        with self.assertRaisesRegex(ValueError, "spacing differs"):
            self.check()

    def test_released_slots_cannot_reuse_dust_cash_or_swap_fifo(self):
        self.simulate(
            "pool",
            [
                candle(),
                candle(9890, volume=3),
                candle(9890, volume=3),
                candle(9890, 10200),
            ],
        )
        self.assertEqual(self.row["cycles"], 2)
        lines = [line.split() for line in self.logs[0].read_text().splitlines()]
        original = lines[1][10:12]
        lines[1][10:12] = lines[0][10:12]
        self.replace_log(lines)
        with self.assertRaisesRegex(ValueError, "reserved bid quantity"):
            self.check()
        lines[1][10:12] = original
        lines[-1][13:] = lines[-1][13:][::-1]
        self.replace_log(lines)
        with self.assertRaisesRegex(ValueError, "FIFO"):
            self.check()

    def replace_log(self, lines):
        self.logs[0].write_text("".join(" ".join(fields) + "\n" for fields in lines))

    def test_transfer_without_further_fills_keeps_cost_and_no_turnover(self):
        self.simulate("pool", [candle(), candle(9890, volume=3)])
        self.assertEqual(self.row["pool_open_lots"], 1)
        self.assertEqual(self.row["pool_cost_usd"], self.row["open_cost_usd"])
        self.assertEqual(self.row["fills"], 1)
        with self.assertRaisesRegex(ValueError, "residual inventory"):
            self.check(pool_cost_usd=0)

    def test_reserve_and_two_market_controls_are_independently_funded(self):
        self.simulate("cash", [candle(), candle(9500)], reserve_usd=2000)
        with self.assertRaisesRegex(ValueError, "reserved bid quantity"):
            self.check(reserve_usd=1500)
        # At LINK's tick size this path quotes $0.10. Allow all six bids to fit
        # under the shared per-market participation limit.
        self.simulate(
            "specialist", [candle(), candle(9500, volume=10_000_000)], assets="BCH+LINK"
        )
        self.assertEqual(self.row["buys"], 6)
        self.assertGreaterEqual(self.row["cash_usd"], 250)
