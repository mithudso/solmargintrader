"""Cross-check displayed criteria against real forward rules with offline inputs."""

import unittest
from datetime import UTC, datetime

import numpy as np

from research.opportunities import kraken_passive as sim
from research.opportunities import kraken_walk as walk
from research.opportunities import kraken_walk_rules as rules
from research.opportunities.kraken_monitor_passive import passive


def signals():
    # Close, 24h return, return volatility, mean, width, previous z, mean change.
    return np.array([[1000.0, 0.0, 0.02, 1010, 10, -2, 0]] * 3)


def wallet():
    # $375 at the stated close.
    position = sim.Position(sim.k.LOTS * 3 // 8, opened=0, entry=1000, target=1010)
    return sim.Account(positions={(0, 0): position})


class PassiveGuides(unittest.TestCase):
    def test_real_roster_including_strict_and_reject_unknown_variants(self):
        covered = [
            rule
            for rule, _ in walk.roster().values()
            if rule != "cash" and not rule.startswith("turnover:")
        ]
        self.assertEqual((len(covered), len(set(covered))), (112, 57))
        for rule in set(covered):
            with self.subTest(rule=rule):
                guide = passive(rule)
                self.assertEqual(
                    set(guide), {"title", "summary", "selection", "entry", "exit"}
                )
                self.assertTrue(2 <= len(guide["title"].split()) <= 6)
                self.assertTrue(
                    all(s and ":" not in s and ";" not in s for s in guide.values())
                )
                for coin in sim.k.COINS:
                    self.assertIn(coin, guide["selection"])
        for invalid in (
            "calendar:29",
            "calendar:1",
            "unwind:hold",
            "volatile:urgent",
            "passive:unknown",
            "strict/passive:urgent",
            "turnover:fade",
        ):
            with self.assertRaises(KeyError):
                passive(invalid)

    def test_weakest_and_entry_exit_thresholds(self):
        rows = signals()
        rows[:, 1] = [0.1, -0.01, -0.01]
        rule = sim.Policy("urgent")
        guide = passive("passive:urgent")
        self.assertIn("lowest 24-hour", guide["selection"])
        self.assertIn("midnight and noon", guide["entry"])
        self.assertEqual(rule.orders(sim.Account(), 4, rows), [])
        (order,) = rule.orders(sim.Account(), 12, rows)
        self.assertEqual((order.asset, order.limit), (1, 998.5))
        self.assertIn("more than 4 hours", guide["exit"])
        self.assertIsNotNone(rule.orders(wallet(), 4, rows)[0].limit)
        self.assertIsNone(rule.orders(wallet(), 8, rows)[0].limit)
        self.assertIn("2% below", guide["exit"])
        rows[0, 0] = 980
        self.assertIsNone(rule.orders(wallet(), 4, rows)[0].limit)

    def test_band_recovery_and_exit_are_strict_at_boundaries(self):
        rows = signals()
        rows[:, 0] = [990, 1000, 1010]
        rule = sim.Policy("fade")
        guide = passive("passive:fade")
        self.assertIn("strictly between", guide["entry"])
        self.assertEqual([o.asset for o in rule.orders(sim.Account(), 0, rows)], [1])
        self.assertIn("six bars ago", passive("passive:veto")["entry"])
        rows[1, 6] = -1
        self.assertEqual(sim.Policy("veto").orders(sim.Account(), 0, rows), [])
        self.assertIn("more than 76 hours", guide["exit"])
        rows[0, 3] = 995
        self.assertEqual(rule.orders(wallet(), 76, rows)[0].limit, 1010)
        self.assertIsNone(rule.orders(wallet(), 80, rows)[0].limit)

    def test_inventory_quote_sizes_and_direction_filter(self):
        rows = signals()
        rows[:, 1] = [0, -0.01, 0.01]
        guide = passive("passive:momentum")
        self.assertIn("positive 24-hour", guide["selection"])
        self.assertIn("$250 less $1 for each $3 held", guide["entry"])
        ask, bid = sim.Policy("momentum").orders(wallet(), 0, rows)
        self.assertEqual((ask.asset, bid.asset), (0, 2))
        self.assertEqual((ask.limit, bid.limit), (1006, 994))
        self.assertAlmostEqual(ask.lots * 1000 / sim.k.LOTS, 125)
        self.assertAlmostEqual(bid.lots * bid.limit / sim.k.LOTS, 250, places=4)
        self.assertIn("negative 24-hour", passive("passive:contrarian")["selection"])
        contrary = sim.Policy("contrarian").orders(wallet(), 0, rows)
        self.assertEqual([o.asset for o in contrary if o.buy], [1])

    def test_grid_reprices_spacing_but_preserves_original_sale_target(self):
        rows = signals()
        for name, spacing in (
            ("grid", 0.045),
            ("fixed_grid", 0.01),
            ("reset_grid", 0.03),
        ):
            policy = sim.Policy(name)
            guide = passive("passive:" + name)
            self.assertIn("three levels", guide["entry"])
            self.assertIn("original base step", guide["exit"])
            orders = policy.orders(wallet(), 0, rows)
            self.assertEqual(orders[0].limit, 1010)
            self.assertEqual(
                orders[1].limit, sim.tick(1000 / (1 + spacing) ** 2, 0, True)
            )
            self.assertEqual("Widen" in guide["entry"], name == "grid")
            lower = rows.copy()
            lower[0, 0] = 900
            self.assertEqual(policy.orders(wallet(), 4, lower)[0].limit, 1010)
            self.assertEqual(policy.resets, 0 if name == "fixed_grid" else 1)

    def test_filter_only_blocks_bids_and_calendar_has_no_unwind_pause(self):
        def batch(name, day, hour, median):
            at = int(datetime(2026, 1, day, hour, tzinfo=UTC).timestamp())
            rows = signals()
            rows[:, 2] = [0.01, median, 0.03]
            inputs = rules.Inputs(at, rows, rows, np.empty((0, 3)), {})
            return rules.orders(name, {}, wallet(), at, inputs, rows[:, 0])

        self.assertIn("2% in at least two", passive("volatile:grid")["selection"])
        self.assertFalse(any(o.buy for o in batch("volatile:grid", 2, 0, 0.0199)))
        self.assertTrue(any(o.buy for o in batch("volatile:grid", 2, 0, 0.02)))
        self.assertIn(
            "skip the first eight", passive("unwind:volatile_grid")["selection"]
        )
        self.assertEqual(batch("unwind:volatile_grid", 15, 4, 0.02), [])
        self.assertTrue(batch("calendar:15", 15, 4, 0.02))
        for day in range(1, 29):
            rule = f"calendar:{day:02d}"
            self.assertIn(f"8 a.m. UTC on day {day} ", passive(rule)["exit"])
            (sale,) = batch(rule, day, 8, 0.02)
            self.assertFalse(sale.buy)
            self.assertIsNone(sale.limit)
