"""Synthetic forward decisions and parity with the historical Kraken rules."""

from __future__ import annotations

import json
import unittest
from dataclasses import replace

import numpy as np
import pandas as pd

from research.opportunities import kraken_allowance as allowance
from research.opportunities import kraken_maker_study as study
from research.opportunities import kraken_passive as sim
from research.opportunities import kraken_turnover as k
from research.opportunities import kraken_walk_rules as rules

BAR = rules.BAR
START = int(pd.Timestamp("2026-12-15", tz="UTC").timestamp())
MARKS = np.array([100.0, 100.0, 100.0])


def candles(t=START, n=361):
    return {coin: [[t - i * BAR, 100.0] for i in range(n, 0, -1)] for coin in k.COINS}


def decide(inputs, name, state=None, account=None):
    return rules.orders(
        name,
        {} if state is None else state,
        account or sim.Account(),
        inputs.boundary,
        inputs,
        MARKS,
    )


class KrakenDecisions(unittest.TestCase):
    def test_complete_inventory_and_repeat_safe_state(self):
        names = set(rules.RULES)
        self.assertEqual(len(rules.RULES), 74)
        self.assertEqual(len(names), len(rules.RULES))
        self.assertEqual(
            {r.split(":")[1] for r in names if r.startswith("passive:")},
            set(study.RULES) | {"hold"},
        )
        self.assertEqual(
            {r.split(":")[1] for r in names if r.startswith("turnover:")},
            set(k.CANDIDATES + k.CONTROLS + allowance.RULES),
        )
        self.assertEqual(
            set(rules.ALLOWANCE), {f"turnover:{s}" for s in allowance.RULES}
        )
        self.assertTrue({f"calendar:{i:02d}" for i in range(1, 29)} <= names)
        self.assertTrue(
            {
                "volatile:fade",
                "volatile:grid",
                "unwind:volatile_grid",
                "unwind:volatile_fade",
            }
            <= names
        )
        inputs = rules.prepare(candles(), START)
        for rule in rules.RULES:
            state = {}
            decide(inputs, rule, state)
            saved = json.loads(json.dumps(state, allow_nan=False))
            self.assertEqual(state, saved)
            self.assertEqual(decide(inputs, rule, saved), [])
            self.assertEqual(state, saved)

    def test_missing_or_uncommitted_market_data_stops_decisions(self):
        for n in (0, 90, 360):
            with self.assertRaises(ValueError):
                rules.prepare(candles(n=n), START)
        for position, value in ((0, START), (0, START - BAR * 2), (1, 0), (1, np.nan)):
            data = candles()
            data["SOL"][-1][position] = value
            with self.assertRaises(ValueError):
                rules.prepare(data, START)
        inputs = rules.prepare(candles(), START)
        for rule, stamp, marks in [
            ("passive:unknown", START, MARKS),
            ("passive:grid", START + BAR, MARKS),
            ("turnover:trend", START, np.array([100, 0, 100])),
        ]:
            state = {}
            with self.assertRaises(ValueError):
                rules.orders(rule, state, sim.Account(), stamp, inputs, marks)
            self.assertEqual(state, {})
        with self.assertRaises(ValueError):
            decide(inputs, "passive:hold", {"last_boundary": START + BAR})

    def test_turnover_excludes_the_most_recent_close(self):
        data = candles()
        data["BTC"][-2][1] = 104.0
        data["ETH"][-2][1] = 92.0
        data["ETH"][-1][1] = 180.0
        inputs = rules.prepare(data, START)
        self.assertEqual(inputs.signals[1, 0], 180.0)
        self.assertEqual(decide(inputs, "turnover:chase")[0].asset, 0)
        self.assertEqual(decide(inputs, "turnover:fade")[0].asset, 1)
        self.assertEqual(decide(inputs, "passive:urgent")[0].asset, 0)
        self.assertEqual(decide(inputs, "turnover:small_fade")[0].lots, k.LOTS // 2)

    def test_account_state_is_forward_only(self):
        data = candles()
        # A past shelter trigger still appears in the replay window. It
        # cannot open a position in a newly started forward account.
        data["BTC"][-4][1] = 95.0
        data["ETH"][-4][1] = 105.0
        inputs = rules.prepare(data, START)
        self.assertEqual(decide(inputs, "turnover:shelter"), [])
        state = {}
        self.assertEqual(len(decide(inputs, "passive:hold", state)), 3)
        later = replace(inputs, boundary=START + BAR)
        self.assertEqual(decide(later, "passive:hold", state), [])
        state = {}
        self.assertEqual(len(decide(inputs, "turnover:basket", state)), 3)
        self.assertEqual(decide(later, "turnover:basket", state), [])
        state.pop("weights")
        self.assertEqual(
            len(
                decide(
                    replace(later, boundary=START + 2 * BAR), "turnover:basket", state
                )
            ),
            3,
        )

    def test_sell_first_and_exit_all_lots(self):
        account = sim.Account()
        account.positions[2, 0] = sim.Position(2 * k.LOTS)
        account.positions[1, 0] = sim.Position(k.LOTS)
        orders = decide(
            rules.prepare(candles(), START), "turnover:btc", account=account
        )
        self.assertEqual([o.buy for o in orders], [False, False, True])
        self.assertEqual([o.lots for o in orders[:2]], [2 * k.LOTS, k.LOTS])
        self.assertEqual([o.asset for o in orders], [2, 1, 0])
        self.assertTrue(all(o.limit is None for o in orders))

    def test_release_breaks_after_contraction_and_relay_waits_for_monday(self):
        first = START - 6 * BAR  # Monday, 00 UTC
        data = candles(first)
        for coin, close in zip(k.COINS, (102.0, 116.0, 99.0), strict=True):
            data[coin][-152][1] = 130.0
            data[coin][-2][1] = close
        inputs = rules.prepare(data, first)
        release, relay = {}, {}
        self.assertEqual(decide(inputs, "turnover:release", release)[0].asset, 1)
        self.assertEqual(decide(inputs, "turnover:relay", relay)[0].asset, 1)
        prices = inputs.prices.copy()
        prices[-1] = [102.0, 89.0, 130.0]
        later = replace(inputs, prices=prices, boundary=first + BAR)
        decide(later, "turnover:release", release)
        decide(later, "turnover:relay", relay)
        self.assertIsNone(release["asset"])
        self.assertEqual(relay["asset"], 1)
        monday = replace(later, boundary=first + 42 * BAR)
        decide(monday, "turnover:relay", relay)
        self.assertEqual(relay["asset"], 2)

    def test_monthly_repair_and_catch_up_are_single_entry_events(self):
        for name, last, bars in (
            ("repair", (89.0, 87.0, 86.0), 30),
            ("catch_up", (120.0, 94.0, 85.0), 60),
        ):
            data = candles()
            for coin, price in zip(k.COINS, last, strict=True):
                data[coin][-8][1] = 80.0
                data[coin][-2][1] = price
            inputs = rules.prepare(data, START)
            state = {}
            rule = "turnover:" + name
            self.assertEqual(decide(inputs, rule, state)[0].asset, 2)
            after_gap = replace(inputs, boundary=START + (bars + 1) * BAR)
            decide(after_gap, rule, state)
            self.assertEqual(state["weights"], [0.0, 0.0, 0.0])
            self.assertEqual(
                decide(
                    replace(after_gap, boundary=after_gap.boundary + BAR), rule, state
                ),
                [],
            )
            january = replace(inputs, boundary=START + 17 * 6 * BAR)
            self.assertEqual(decide(january, rule, state)[0].asset, 2)

    def test_volatile_buy_filter_keeps_sales_and_grid_centers(self):
        inputs = rules.prepare(candles(), START)
        account = sim.Account()
        account.positions[0, 0] = sim.Position(k.LOTS, 0, 98, 99)
        low = decide(inputs, "volatile:grid", account=account)
        self.assertEqual([order.buy for order in low], [False])
        high = inputs.signals.copy()
        high[:2, 2] = 0.02
        state = {}
        quotes = decide(replace(inputs, signals=high), "volatile:grid", state, account)
        self.assertTrue(any(order.buy for order in quotes))
        original = state["centers"]
        bumped = high.copy()
        bumped[:, 0] = 100.05
        restored = json.loads(json.dumps(state))
        decide(
            replace(inputs, boundary=START + BAR, signals=bumped),
            "volatile:grid",
            restored,
            account,
        )
        self.assertEqual(restored["centers"], original)
        self.assertEqual(restored["resets"], 0)

    def test_scheduled_liquidation_and_unwind_do_not_spend_dust(self):
        inputs = rules.prepare(candles(), START)
        account = sim.Account()
        account.positions[1, 0] = sim.Position(450000, 21, 99.0, 102.0)
        account.positions[1, 1] = sim.Position(150000, 22, 101.0, 105.0)
        account.positions[2, 0] = sim.Position(1, 22, 100.0, 105.0)
        for name in ("unwind:grid", "unwind:volatile_grid", "unwind:fade"):
            for elapsed in (0, BAR):
                self.assertEqual(
                    decide(
                        replace(inputs, boundary=START + elapsed), name, account=account
                    ),
                    [],
                )
        sell = replace(inputs, boundary=START + 2 * BAR)
        for name in ("calendar:15", "unwind:grid", "unwind:volatile_grid"):
            batch = decide(sell, name, account=account)
            self.assertEqual(batch, [sim.Order(1, 0, False, 600000, None)])
            self.assertEqual(account.holdings(2), 1)
            self.assertEqual(
                account.positions[1, 0], sim.Position(600000, 21, 99.5, 105.0)
            )
            self.assertEqual(account.volume.units, 0)
        self.assertTrue(
            all(o.limit for o in decide(sell, "calendar:16", account=account))
        )

    def test_monthly_interruption_masks_hidden_closes(self):
        t = START + 3 * BAR
        data = candles(t)
        for rows in data.values():
            rows[-3][1] = 180.0
            rows[-2][1] = 110.0
        inputs = rules.prepare(data, t)
        self.assertTrue(np.all(inputs.paused[:, 2] == 0))
        self.assertTrue(np.all(inputs.signals[:, 2] > 0))
        self.assertEqual(decide(inputs, "unwind:volatile_grid"), [])
        self.assertTrue(decide(inputs, "volatile:grid"))

    def test_turnover_matches_historical_plans_across_restarts(self):
        # Flat warm-up, then a volatile month boundary with both long and
        # short holding clocks, recurring entries and an evolving ranking.
        n, warm = 96, 361
        dates = pd.date_range("2026-11-27", periods=n + 1, freq="4h", tz="UTC")
        first = int(dates[0].timestamp())
        idx = pd.date_range(end=dates[-1], periods=warm + n + 1, freq="4h", tz="UTC")
        prices = np.full((warm + n + 1, 3), 100.0)
        rng = np.random.default_rng(28)
        prices[warm:] = 100 * np.exp(np.cumsum(rng.normal(0, 0.04, (n + 1, 3)), axis=0))
        prices[warm + 1] = [90.0, 88.0, 85.0]
        prices[warm + 2] = [93.0, 89.0, 87.0]
        full = pd.DataFrame(prices, index=idx, columns=k.COINS)
        expected = {name: k.plan(full, name) for name in k.CANDIDATES + k.CONTROLS}
        expected.update(
            allowance.targets(full, "2026-11-27", dates[-1].strftime("%Y-%m-%d %H:%M"))
        )
        expected.update({"small_" + r: expected[r] * 0.2 for r in ("chase", "fade")})
        self.assertTrue(expected["staircase"].any())
        state = {name: {} for name in expected}
        history = candles(first, warm)
        for i in range(n):
            now = first + i * BAR
            inputs = rules.prepare(history, now)
            for name, target in expected.items():
                decide(inputs, "turnover:" + name, state[name])
                np.testing.assert_allclose(
                    state[name]["weights"], target[warm + i], err_msg=f"{name} step {i}"
                )
            state = json.loads(json.dumps(state))
            for coin in k.COINS:
                history[coin].append([now, full.loc[dates[i], coin]])
