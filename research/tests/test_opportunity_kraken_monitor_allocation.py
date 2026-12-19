"""Keep the monitor's turnover explanations aligned with actual walk decisions."""

import unittest
from dataclasses import replace

import numpy as np

from research.opportunities import kraken_monitor_allocation as guides
from research.opportunities import kraken_walk as walk
from research.opportunities import kraken_walk_rules as rules
from research.tests.test_opportunity_kraken_walk_rules import (
    BAR,
    START,
    candles,
    decide,
)


def inputs(prices, at=START):
    rows = candles(at)
    for coin, price in zip(rules.k.COINS, prices, strict=True):
        rows[coin][-2][1] = price
    return rules.prepare(rows, at)


class AllocationGuides(unittest.TestCase):
    def test_exact_walk_inventory_and_app_twins(self):
        names = [
            rule.removeprefix("turnover:")
            for rule, _ in walk.roster().values()
            if rule.startswith("turnover:")
        ]
        self.assertEqual((len(names), len(set(names))), (23, 17))
        self.assertEqual(set(names), set(guides._GUIDES))
        self.assertEqual(rules.k.COINS, ("BTC", "ETH", "SOL"))
        for name in names:
            guide = guides.allocation(name)
            self.assertEqual(
                set(guide), {"title", "summary", "selection", "entry", "exit"}
            )
            self.assertTrue(
                all(v.strip() and not {":", ";"} & set(v) for v in guide.values())
            )
            self.assertTrue(2 <= len(guide["title"].split()) <= 6)
            guide.clear()
            self.assertTrue(guides.allocation(name))
        with self.assertRaises(KeyError):
            guides.allocation("turnover:basket")

    def test_equal_dollar_hold_and_trend_equality(self):
        prices = inputs([100, 200, 50])
        np.testing.assert_allclose(prices.targets["basket"], [0.98 / 3] * 3)
        self.assertIn("98%", guides.allocation("basket")["entry"])
        self.assertIn("drift", guides.allocation("basket")["exit"])
        self.assertEqual(prices.targets["trend"].sum(), 0)
        self.assertIn("at or below", guides.allocation("trend")["exit"])
        self.assertEqual(inputs([101, 100, 100]).targets["trend"][0], 0.95)

    def test_rank_even_without_a_positive_or_negative_candidate(self):
        for rule, same in (("chase", 95), ("fade", 105)):
            at_slot = inputs([same] * 3)
            between = inputs([same] * 3, START + BAR)
            for name, weight in ((rule, 0.1), ("small_" + rule, 0.02)):
                guide = guides.allocation(name)
                self.assertIn(f"{weight:.0%}", guide["entry"])
                self.assertIn("Ties favor BTC", guide["selection"])
                np.testing.assert_allclose(at_slot.targets[name], [weight, 0, 0])
                self.assertEqual(between.targets[name].sum(), 0)

    def test_selloff_requires_all_three_losses_then_stages_one_coin(self):
        self.assertFalse(inputs([96, 95, 91]).targets["flush"].any())
        signal = inputs([96, 94, 91])
        self.assertEqual(signal.targets["flush"][2], 0.5)
        state = {}
        for hour, sixths in (
            (0, 1),
            (8, 2),
            (16, 3),
            (72, 2),
            (80, 1),
            (88, 0),
            (96, 0),
        ):
            decide(
                replace(signal, boundary=START + hour * 3600),
                "turnover:staircase",
                state,
            )
            self.assertAlmostEqual(state["weights"][2], sixths / 6)
        guide = guides.allocation("staircase")
        self.assertIn("88 hours", guide["exit"])
        self.assertIn("once per UTC calendar month", guide["entry"])

    def test_relay_retains_eligible_incumbent_until_lead_exceeds_band(self):
        monday = START - 6 * BAR
        for price, expected in ((117.9, 1), (118.1, 2)):
            state = {"asset": 1}
            decide(inputs([103, 110, price], monday), "turnover:relay", state)
            self.assertEqual(state["asset"], expected)
        self.assertIn(
            "more than 8 percentage points", guides.allocation("relay")["exit"]
        )

    def test_breadth_keeps_unused_thirds_and_only_band_skips_small_gap(self):
        signal = inputs([100, 101, 99])
        for rule in ("breadth", "band"):
            np.testing.assert_allclose(signal.targets[rule], [0, 0.475 / 3, 0])
        # $25 on a $2,500 account exceeds $10 but falls below a 6% adjustment.
        signal = replace(
            signal,
            targets={rule: np.array([0, 0.01, 0]) for rule in ("breadth", "band")},
        )
        self.assertEqual(len(decide(signal, "turnover:breadth")), 1)
        self.assertEqual(decide(signal, "turnover:band"), [])
        self.assertIn("$10", guides.allocation("breadth")["exit"])
        self.assertIn("6%", guides.allocation("band")["exit"])
