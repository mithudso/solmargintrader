"""Synthetic market and ledger checks. No access to historical ZIPs or accounts."""

from __future__ import annotations

import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities import kraken_allowance as manual
from research.opportunities import kraken_turnover as k


class KrakenFees(unittest.TestCase):
    def test_volume_and_instant_asset_boundaries(self):
        for i, (threshold, _) in enumerate(k.KRAKEN):
            self.assertEqual(k.level(threshold, 2500), i + 1)
            if i:
                self.assertEqual(k.level(threshold - 0.0001, 2500), i)
        self.assertEqual(k.level(0, 19999), 1)
        self.assertEqual(k.level(0, 20000), 3)
        self.assertEqual(k.level(100000, 20000), 6)
        self.assertEqual(k.level(9000, 100000), 5)
        with self.assertRaises(ValueError):
            k.level(float("nan"), 0)

    def test_double_rounding_from_cli_cost_fixtures(self):
        cost, fee = k.book(12345, 63779.5, 20)
        self.assertEqual((fee, cost + fee), (158, 78894))
        cost, fee = k.book(10000, 64535.5, 20)
        self.assertEqual((fee, cost - fee), (129, 64407))

    def test_crossing_order_pays_old_tier_and_both_sides_expire(self):
        a = k.Account(slip=0)
        a.fill(0, 0, 100, 1250, 2500)
        a.fill(1, 0, 100, -1250, 2490, True)
        a.fill(2, 1, 100, 1200, 2480)
        self.assertEqual([t["bp"] for t in a.trades], [80, 80, 60])
        self.assertEqual(a.volume.prior(719), 3700)
        self.assertEqual(a.volume.prior(720), 2450)
        self.assertEqual(a.volume.prior(721), 1200)
        self.assertEqual(a.volume.prior(722), 0)
        self.assertEqual(a.cash, 12728000)

    def test_manual_cap_partial_renewal_and_no_pro_credit(self):
        a = k.Account(role="app", slip=0, months=np.array([1, 2]))
        a.billed[1] = 9700 * k.SCALE
        a.fill(0, 0, 100, 1000, 2500)
        a.fill(4, 0, 100, -1000, 2493, True)
        self.assertEqual([t["fee"] for t in a.trades], [7, 0])
        self.assertEqual(a.volume.units, 0)
        self.assertEqual(a.excess, 700 * k.SCALE)
        self.assertEqual(a.cash, 2493 * k.SCALE)

    def test_flat_fee_examples(self):
        # Eight $625 round trips use the waiver exactly. The next 82 compound.
        app = k.cadence(3, 0.25, "app")
        self.assertAlmostEqual(app["end"], 2500 * 0.995**82)
        self.assertAlmostEqual(app["fees"], 0.01 * (app["volume"] - 10000))
        taker = k.cadence(3, 0.25, "taker")
        self.assertEqual(taker["fills"], 180)
        self.assertAlmostEqual(taker["fees"], 369.7049)
        self.assertEqual(
            taker["first_day"], {"1": 1, "2": 1, "3": 3, "4": 8, "5": 15, "6": 30}
        )
        self.assertEqual(k.cadence(3, 0.25, "maker")["tier"], 6)
        self.assertEqual(k.cadence(3, 0.25, "taker", 90)["tier"], 5)
        self.assertLess(k.cadence(3, 0.25, "taker", 90)["volume"], taker["volume"])

    def test_budget_and_minimum(self):
        account = k.Account()
        account.fill(0, 2, 100, 4.99, 2500)
        self.assertFalse(account.trades)
        account.fill(1, 2, 100, 2500, 2500)
        self.assertGreaterEqual(account.cash, 0)
        self.assertLess(account.cash, 10)
        self.assertLess(account.volume.units, 2500 * k.SCALE)
        self.assertLess(k.level(account.volume.prior(1), 2500), 2)


class KrakenTiming(unittest.TestCase):
    def test_future_cannot_change_current_decision(self):
        index = pd.date_range("2024-09-01", "2025-03-01", freq="4h", tz="UTC")
        rng = np.random.default_rng(371)
        x = pd.DataFrame(
            100 * np.exp(np.cumsum(rng.normal(0, 0.012, (len(index), 3)), axis=0)),
            index=index,
            columns=k.COINS,
        )
        i = index.get_loc(pd.Timestamp("2025-02-03", tz="UTC"))
        perturbed = x.copy()
        perturbed.iloc[i - 1 :] = [1.0, 10000.0, 1.0]
        for n in k.CANDIDATES + k.CONTROLS:
            np.testing.assert_array_equal(
                k.plan(x, n)[: i + 1], k.plan(perturbed, n)[: i + 1], err_msg=n
            )
        before = manual.targets(x, "2025-01-01", "2025-03-01")
        after = manual.targets(perturbed, "2025-01-01", "2025-03-01")
        for n in before:
            np.testing.assert_array_equal(before[n][: i + 1], after[n][: i + 1])
        flat = x * 0 + 100
        flat.iloc[i - 2] = [101.0, 95.0, 105.0]
        flat.iloc[i - 1] = [120.0, 100.0, 50.0]
        np.testing.assert_array_equal(k.plan(flat, "chase")[i], [0, 0, 0.1])

    def test_no_execution_on_stale_prices_and_sale_at_end(self):
        prices = np.full((7, 3), 100.0)
        weights = np.zeros_like(prices)
        weights[1:, 0] = 0.5
        prices[1, 0] = np.nan
        stats, daily, fills = k.replay(prices, weights, "release")
        self.assertEqual([f["hour"] for f in fills], [8, 24])
        self.assertEqual([f["side"] for f in fills], ["buy", "sell"])
        self.assertAlmostEqual(np.exp(daily.sum()) * 2500, stats["end"])
        self.assertAlmostEqual(
            stats["end"] + stats["fees"] + stats["execution"], 2500, places=3
        )
        prices[-1, 1] = np.nan
        with self.assertRaises(ValueError):
            k.replay(prices, weights, "release")

    def test_saved_scope_and_ledger(self):
        report = json.loads(k.OUTPUT.read_bytes())
        self.assertEqual(
            set(report["exploratory"]["evaluation"]["app50"]), set(manual.RULES)
        )
        self.assertEqual(len(report["schedule"]), 17)
        self.assertEqual(report["selection"], "shelter")
        self.assertEqual(set(k.CANDIDATES), set(report["simultaneous_intervals"]))
        for row in report["scenarios"]["evaluation"].values():
            self.assertEqual(sum(row["tiers"].values()), row["fills"])
            self.assertAlmostEqual(
                row["end"],
                2500 + row["gross"] - row["fees"] - row["execution"],
                delta=0.000051 * row["fills"] + 0.000005,
            )


if __name__ == "__main__":
    unittest.main()
