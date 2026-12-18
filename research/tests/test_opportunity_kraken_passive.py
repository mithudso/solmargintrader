"""Offline causal, accounting, counterfactual and recovery checks for Kraken spot."""

from __future__ import annotations

import json
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from research.opportunities import kraken_maker_study as lab
from research.opportunities import kraken_passive as sim
from research.opportunities import kraken_turnover as k


def sample() -> lab.Tape:
    dates = pd.date_range("2025-01-01", periods=13, freq="4h", tz="UTC")
    bars = [np.tile([100.0, 103.0, 97.0, 100.0], (3, 1, 1)) for _ in dates]
    signals = np.tile([100.0, 0.01, 0.005, 101.0, 1.0, -2.5, 1.0], (len(dates), 3, 1))
    return lab.Tape(dates, bars, signals, np.zeros(len(dates), dtype=bool))


class Execution(unittest.TestCase):
    def setUp(self):
        self.order = sim.Order(0, 0, True, k.LOTS, 99.0)
        self.bars = np.array([[100.0, 101.0, 99.0, 100.0], [100.0, 102.0, 98.0, 98.0]])
        self.strict = sim.Assumptions()

    def test_post_only_and_strict_penetration_both_sides(self):
        for buy, price in [(True, 100.0), (True, 101.0), (False, 99.0), (False, 100.0)]:
            order = replace(self.order, buy=buy, limit=price)
            self.assertEqual(sim.match(order, self.bars, self.strict), "crossed")
        for buy, price in [(True, 99.0), (False, 101.0)]:
            order = replace(self.order, buy=buy, limit=price)
            self.assertEqual(
                sim.match(order, self.bars[:1], lab.CASES["shallow"]), "expired"
            )
            self.assertEqual(
                sim.match(order, self.bars, self.strict), (1, k.LOTS, price)
            )
            self.assertEqual(
                sim.match(order, self.bars, lab.CASES["partial"]),
                (1, k.LOTS // 2, price),
            )

    def test_missing_print_expires_order_without_looking_through_gap(self):
        self.assertEqual(
            sim.match(self.order, np.insert(self.bars, 1, np.nan, axis=0), self.strict),
            "missing",
        )
        a = sim.Account()
        a.execute([self.order], 0, self.bars[None], lab.CASES["no_queue"])
        self.assertEqual(
            (a.cash, a.volume.units, len(a.positions)), (k.START * k.SCALE, 0, 0)
        )

    def test_tick_minimum_and_free_cash(self):
        self.assertEqual(sim.tick(99.99, 0, True), 99.9)
        self.assertEqual(sim.tick(99.91, 0, False), 100.0)
        self.assertEqual(sim.tick(0.29, 1, True), 0.29)
        self.assertFalse(sim.eligible(2, sim.MIN_LOTS[2] - 1, 200.0))
        self.assertFalse(sim.eligible(2, sim.MIN_LOTS[2], 9.99))
        self.assertTrue(sim.eligible(2, sim.MIN_LOTS[2], 10.0))
        a = sim.Account()
        orders = [sim.Order(0, j, True, 625 * k.LOTS // 100, 100.0) for j in range(4)]
        accepted = a.funded(orders, np.array([101.0]), 5)
        self.assertEqual(len(accepted), 4)
        self.assertLess(accepted[-1].lots, orders[-1].lots)
        self.assertLessEqual(
            sum(sum(k.book(o.lots, 100.0, 40)) for o in accepted), a.cash
        )

    def test_no_recycling_or_overselling_in_one_batch(self):
        a = sim.Account(cash=0, positions={(0, 0): sim.Position(k.LOTS)})
        sell = sim.Order(0, 0, False, k.LOTS, 101.0)
        rows = a.execute([sell, sell, self.order], 0, self.bars[None], self.strict)
        self.assertEqual(len(rows), 1)
        self.assertEqual(a.holdings(0), 0)
        self.assertEqual(a.counts["unfunded_or_small"], 2)

    def test_rolling_tier_changes_only_after_a_fill(self):
        a = sim.Account()
        a.volume.record(0, 2499 * k.SCALE)
        a.execute([self.order], 4, self.bars[None], self.strict)
        sale = sim.Order(0, 0, False, k.LOTS, None)
        a.execute([sale], 8, self.bars[None], sim.Assumptions(slip=0))
        self.assertEqual(a.first_tier_hour, {1: 5, 2: 8})
        self.assertEqual(
            a.fees, k.book(k.LOTS, 99.0, 40)[1] + k.book(k.LOTS, 100.0, 60)[1]
        )
        self.assertEqual(
            a.repriced, k.book(k.LOTS, 99.0, 40)[1] + k.book(k.LOTS, 100.0, 30)[1]
        )
        self.assertEqual(a.volume.prior(720), 199.0)
        self.assertEqual(a.volume.prior(725), 100.0)
        self.assertEqual(a.volume.prior(728), 0.0)

    def test_partial_exit_and_reusing_residual_has_no_free_volume(self):
        qty = sim.MIN_LOTS[2]
        a = sim.Account(positions={(2, 0): sim.Position(qty, 0, 100.0)})
        bars = sample().prints[0]
        a.execute([sim.Order(2, 0, False, qty, None)], 4, bars, lab.CASES["ioc"])
        self.assertEqual(a.holdings(2), qty // 2)
        self.assertIn((2, -1), a.positions)
        prior = a.volume.units
        a.execute([sim.Order(2, 0, True, qty, 99.0)], 8, bars, self.strict)
        self.assertEqual(a.positions[2, 0].lots, qty + qty // 2)
        self.assertNotIn((2, -1), a.positions)
        self.assertEqual(a.volume.units - prior, k.book(qty, 99.0, 40)[0])

    def test_bad_scenarios(self):
        for kw in (
            {"slip": -1},
            {"fraction": 1.1},
            {"penetration": float("nan")},
            {"halt": "unknown"},
        ):
            with self.assertRaises(ValueError):
                sim.Assumptions(**kw)


class ResearchDesign(unittest.TestCase):
    def test_no_future_input_on_signal_bar(self):
        prices = pd.DataFrame(np.arange(180, dtype=float).reshape(60, 3) + 100)
        before = lab.features(prices)
        prices.loc[40:] *= 3
        after = lab.features(prices)
        np.testing.assert_allclose(before[:41], after[:41], equal_nan=True)
        self.assertFalse(np.array_equal(before[41], after[41]))
        for rule in lab.RULES:
            left = sim.Policy(rule).orders(sim.Account(), 0, before[40])
            right = sim.Policy(rule).orders(sim.Account(), 0, after[40])
            self.assertEqual(left, right)

    def test_first_entry_changes_only_after_the_quote_is_set(self):
        t = sample()
        logs = []
        lab.replay(t, "urgent", sim.Assumptions(), logs.append)
        self.assertEqual(logs[0]["hour"], 0)
        self.assertAlmostEqual(logs[0]["price"], 99.8)
        self.assertEqual(logs[1]["hour"], 4)
        t.prints[0][0, 0, 2] = 99.8
        replay = []
        lab.replay(t, "urgent", sim.Assumptions(), replay.append)
        self.assertEqual(replay[0]["hour"], 12)
        delayed = []
        lab.replay(sample(), "urgent", lab.CASES["late"], delayed.append)
        self.assertEqual(delayed[0]["hour"], 4)

    def test_urgency_switch_and_no_double_sale(self):
        t = sample()
        t.prints[1][0, 0, 1] = 100.0
        logs = []
        lab.replay(t, "urgent", sim.Assumptions(), logs.append)
        self.assertEqual([r["hour"] for r in logs[:3]], [0, 8, 12])
        self.assertFalse(logs[1]["maker"])
        self.assertEqual(logs[0]["lots"], logs[1]["lots"])

    def test_grid_reset_keeps_existing_lot_and_target(self):
        p = sim.Policy("grid")
        a = sim.Account()
        signals = sample().signals[0]
        original = p.orders(a, 0, signals)[0]
        a.execute([original], 0, sample().prints[0], sim.Assumptions())
        signals[0, 0] = 80.0
        orders = p.orders(a, 4, signals)
        self.assertEqual(p.resets, 1)
        self.assertEqual(a.holdings(0), original.lots)
        self.assertFalse(orders[0].buy)
        self.assertEqual(orders[0].limit, sim.tick(original.target, 0, False))
        self.assertLess(orders[1].limit, 80 / 1.01**2)

    def test_momentum_and_inventory_controls(self):
        a = sim.Account(positions={(0, 0): sim.Position(7 * k.LOTS)})
        sig = sample().signals[0]
        sig[0, 1] = -0.1

        def quotes(rule):
            return [o for o in sim.Policy(rule).orders(a, 0, sig) if o.asset == 0]

        self.assertLess(quotes("inventory")[0].lots, quotes("neutral")[0].lots)
        self.assertFalse(any(o.buy for o in quotes("momentum")))
        self.assertTrue(any(o.buy for o in quotes("contrarian")))
        self.assertGreater(quotes("inventory")[1].lots, quotes("neutral")[1].lots)

    def test_flat_window_never_generates_fade(self):
        sig = sample().signals[0]
        sig[:, 4] = 0
        self.assertEqual(sim.Policy("fade").orders(sim.Account(), 0, sig), [])

    def test_exploratory_filter_follows_decision_time_and_allows_exits(self):
        t = sample()
        t.signals[0, :2, 2] = 0.02
        fills = []
        lab.replay(t, "urgent", lab.CASES["late"], fills.append, volatile_entries=True)
        self.assertEqual(
            [(e["hour"], e["buy"]) for e in fills], [(4, True), (8, False)]
        )
        t.signals[0, 1, 2] = 0.0199
        stats, _ = lab.replay(t, "urgent", lab.CASES["late"], volatile_entries=True)
        self.assertEqual(stats["cash"], k.START)
        self.assertEqual(stats["attempted"], 0)

    def test_monthly_exit_does_not_invent_an_outage(self):
        t = sample()
        logs = []
        stats, _ = lab.replay(
            t, "hold", sim.Assumptions(slip=20), logs.append, flatten_day=1
        )
        self.assertEqual(stats["blocked"], 0)
        self.assertEqual([r["hour"] for r in logs], [0] * 3 + [8] * 3)
        self.assertTrue(all(not r["buy"] and r["price"] == 99.8 for r in logs[3:]))
        self.assertEqual(stats["terminal_inventory"], 0)
        with self.assertRaises(ValueError):
            lab.replay(t, "hold", sim.Assumptions(), flatten_day=29)

    def test_no_queue_is_cash_and_terminal_uses_only_the_open(self):
        t = sample()
        for rule in sim.PRIMARIES:
            stats, daily = lab.replay(t, rule, lab.CASES["no_queue"])
            np.testing.assert_equal(daily, np.full(3, k.START))
            self.assertEqual(stats["fees"], 0)
        old = lab.replay(t, "inventory", lab.CASES["strict"])[0]
        t.prints[-1][:, :, 1:] = 1e8
        self.assertEqual(old, lab.replay(t, "inventory", lab.CASES["strict"])[0])
        t.blocked[-1] = True
        with self.assertRaises(ValueError):
            lab.replay(t, "inventory", sim.Assumptions())


class Interruption(unittest.TestCase):
    def test_common_gap_after_three_partial_buys(self):
        tape = sample()
        tape.blocked[1:3] = True
        tape.prints[3][:] = 50
        tape.prints[4:] = [np.full((3, 1, 4), 50.0) for _ in tape.prints[4:]]
        tape.signals[4:, :, 0] = 50
        logs = []
        stats, _ = lab.replay(
            tape,
            "inventory",
            replace(lab.CASES["unwind"], fraction=0.5),
            logs.append,
            detailed=True,
        )
        self.assertEqual([e["hour"] for e in logs], [0] * 3 + [12] * 3)
        for buy, sale in zip(logs[:3], logs[3:], strict=True):
            self.assertEqual(buy["lots"], buy["requested"] // 2)
            self.assertEqual((buy["coin"], buy["lots"]), (sale["coin"], sale["lots"]))
            self.assertFalse(sale["maker"])
            self.assertEqual(sale["price"], 49.90)
        self.assertEqual(stats["blocked_with_inventory"], 2)
        self.assertEqual(stats["exposed_bar_pct"], 25)
        self.assertLess(stats["net"], -180)
        self.assertEqual(stats["dust"], 0)

    def test_unknown_state_never_releases_a_reservation(self):
        events = [("first", "a", 20), ("first", "a", 20), ("second", "a", 5)]

        def check(status="canceled", qty=25, actual=75, online=True, complete=True):
            return sim.reconcile(
                100,
                {"a": (-50, qty, status)},
                events,
                actual,
                online=online,
                history_complete=complete,
            )

        self.assertEqual(check(), 75)
        self.assertIsNone(check("partially_filled"))
        self.assertIsNone(check("filled"))
        self.assertIsNone(check("unknown"))
        self.assertIsNone(check(qty=20))
        self.assertIsNone(check(actual=100))
        self.assertIsNone(check(online=False))
        self.assertIsNone(check(complete=False))
        events.append(("first", "a", 19))
        self.assertIsNone(check())

    def test_recovery_more_than_fifty_fills(self):
        events = [(str(i), "a", 1) for i in range(60)]
        opts = {"online": True, "history_complete": True}
        orders = {"a": (60, 60, "filled")}
        self.assertIsNone(sim.reconcile(0, orders, events[-50:], 60, **opts))
        self.assertEqual(sim.reconcile(0, orders, events[::-1], 60, **opts), 60)

    def test_frozen_mark_and_reopening_loss(self):
        t = sample()
        t.blocked[1:3] = True
        t.prints[3][:, :, :] = 50.0
        logs = []
        result, _ = lab.replay(t, "urgent", lab.CASES["unwind"], logs.append)
        self.assertEqual(result["blocked_with_inventory"], 2)
        self.assertEqual(logs[1]["hour"], 12)
        self.assertAlmostEqual(logs[1]["price"], 49.90)
        self.assertFalse(logs[1]["maker"])
        t.prints[1][:, :, :] = 1e6
        self.assertEqual(result, lab.replay(t, "urgent", lab.CASES["unwind"])[0])


class Receipt(unittest.TestCase):
    def test_report_counts_come_from_the_saved_accounts(self):
        results = json.loads(lab.OUTPUT.read_text())
        paths = results["strict"]["evaluation"]
        controls = paths.keys() - set(sim.PRIMARIES) - {"hold"}
        self.assertEqual(len(controls), 14)
        self.assertEqual(len(paths), 20)
        self.assertEqual(len(results["uncertainty"]), len(paths) + len(sim.PRIMARIES))
        self.assertEqual(sum(r["maker"] + r["taker"] for r in paths.values()), 59418)
        total = sum(
            len(group)
            for section in (
                "strict",
                "stresses",
                "post_hoc_volatile_entries",
                "post_hoc_calendar",
            )
            for group in results[section].values()
        )
        self.assertEqual(total, 184)
        report = (
            Path(__file__).resolve().parents[2] / "docs" / "KRAKEN-PASSIVE.md"
        ).read_text()
        self.assertIn(f"{len(paths)} later baseline accounts", report)
        self.assertIn(f"{len(paths) - 1} active rules", report)
        self.assertIn(f"{total} simulations", report)
        self.assertTrue(
            all(
                max(r["cash"], r["same_fills_maker_cash"]) < k.START
                for r in paths.values()
            )
        )

    def test_saved_matrix_and_fee_reconciliation(self):
        results = json.loads(lab.OUTPUT.read_text())
        self.assertEqual(results["archive_sha256"], k.ARCHIVE_SHA)
        self.assertEqual(set(results["stresses"]), set(lab.CASES) - {"strict"})
        for window, rows in results["strict"].items():
            self.assertEqual(set(rows), set(lab.RULES) | {"hold"})
            for row in rows.values():
                self.assertAlmostEqual(
                    row["cash"], k.START + row["before_fees"] - row["fees"], places=4
                )
                self.assertEqual(
                    sum(row["paid_tiers"].values()), row["maker"] + row["taker"]
                )
                self.assertGreaterEqual(row["same_fills_maker_cash"], row["cash"])
                self.assertGreaterEqual(row["cash"], 0)
                if window == "evaluation":
                    self.assertAlmostEqual(
                        row["net"], sum(row["monthly_usd"]), places=4
                    )
                    self.assertEqual(sum(row["daily_tiers"].values()), 716)
        for rows in results["stresses"].values():
            self.assertEqual(set(rows), set(sim.PRIMARIES))
        exploratory = results["post_hoc_volatile_entries"]
        self.assertEqual(set(exploratory), {"discovery", *lab.CASES})
        for rows in exploratory.values():
            self.assertEqual(set(rows), {"fade", "grid"})
            for row in rows.values():
                self.assertAlmostEqual(
                    row["cash"], k.START + row["before_fees"] - row["fees"], places=4
                )

    def test_calendar_census_has_every_day_for_every_case(self):
        cases = json.loads(lab.OUTPUT.read_text())["post_hoc_calendar"]
        self.assertEqual(set(cases), {"discovery", "evaluation", "partial"})
        for rows in cases.values():
            self.assertEqual([row["day"] for row in rows], list(range(1, 29)))
            self.assertTrue(all(row["fees"] > 0 and row["cash"] >= 0 for row in rows))

    def test_partitions_cover_each_interval_and_include_exit_costs(self):
        rows = json.loads(lab.OUTPUT.read_text())["strict"]["evaluation"]
        for rule in sim.PRIMARIES:
            row = rows[rule]
            self.assertTrue(0 < row["exposed_bar_pct"] <= 100)
            self.assertEqual(set(row["maker_quantity"]), set(k.COINS))
            for qty in row["maker_quantity"].values():
                self.assertTrue(0 <= qty["filled_lots"] <= qty["offered_lots"])
            for part in row["net_by_bar"].values():
                self.assertEqual(sum(x["bars"] for x in part.values()), 716 * 6)
                self.assertAlmostEqual(
                    sum(x["usd"] for x in part.values()), row["net"], places=4
                )

    def test_joint_blocks_keep_paired_accounts_together(self):
        paths = {r: np.arange(40, dtype=float) for r in lab.RULES}
        bounds = lab.paired_uncertainty(paths)
        self.assertEqual(bounds["urgent minus immediate"], [0, 0, 0])
        self.assertEqual(bounds["grid"], [39, 39, 39])
