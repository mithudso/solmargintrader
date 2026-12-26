"""Exercise the paper terminal with no daemon, database, network, or exchange."""

import asyncio
import os
import signal
import sys
import unittest
from copy import deepcopy
from importlib.util import find_spec
from subprocess import CalledProcessError
from threading import Event, current_thread
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID

from eth_perps.columns import LABELS, TableView, column_help, predicate

if find_spec("textual") is not None:
    from textual.widgets import Tooltip

    from eth_perps.tui import (
        UI_VERSION,
        Confirm,
        MonitorApp,
        _entry_status,
        _opportunities,
        open_review,
    )


def sample():
    market = {
        "market": "JLP:BTC",
        "symbol": "BTC",
        "venue": "JLP",
        "price": 12345,
        "at": 100000,
        "status": "Ready",
        "tradable": True,
        "leverage": 10,
        "tests": 2,
        "approved": 1,
        "leader": "Momentum",
        "net": 5.60,
        "signal": "short",
        "tested_at": 100000,
        "strategy": "Momentum",
        "details": [
            {
                "id": "Momentum",
                "net": 5.60,
                "trades": 6,
                "side": "short",
                "entry": "Price below EMA",
                "exit": "SL 3%",
                "active": True,
                "paper_trades": 3,
                "paper_net": 1.62,
                "open_net": 0.13,
            },
            {
                "id": "Breakout",
                "net": -1,
                "trades": 3,
                "side": "long",
                "entry": "Cross",
                "exit": "20m",
                "active": False,
            },
        ],
    }
    return {
        "mode": "paper",
        "version": "test",
        "now": 100000,
        "updated": 99000,
        "auto": True,
        "online": True,
        "refreshing": False,
        "progress": "Tests complete",
        "pending": False,
        "position": None,
        "trades": 1,
        "net_usd": 0.22,
        "drawdown_usd": 1.2,
        "markets": [
            market,
            dict(market, market="1000x:BTC", venue="1000x", leverage=500),
            dict(
                market,
                market="GUM:ANT",
                venue="GUM",
                symbol="ANT",
                price=None,
                tradable=False,
                at=None,
                status="Awaiting quote",
                details=[],
            ),
        ],
        "events": [{"at": 90000, "kind": "entry", "message": "BTC short [paper]"}],
        "message": "",
        "error": None,
    }


def opportunity_sample():
    state = sample()
    jlp, classic, _ = state["markets"]
    leader = jlp["details"][0]
    plan = {
        "eligible": True,
        "side": "short",
        "bar": 93600,
        "interval": 3600,
        "planId": "a" * 32,
    }
    leader.update(live=plan, wins=3, score=0.18)
    jlp["details"].append(
        dict(
            leader,
            id="Pivot",
            net=1.20,
            wins=5,
            score=0.43,
            entry="Reclaim pivot",
            exit="Exit on reversal",
        )
    )
    classic["details"] = [
        dict(
            leader,
            net=2,
            wins=5,
            score=0.43,
            live=dict(plan, bar=99900, interval=60, hold=300),
        ),
        dict(
            leader,
            id="Range",
            net=99,
            wins=6,
            score=0.61,
            live=dict(plan, eligible=False, entryWait="basis"),
        ),
    ]
    return state


def position(opened=97000):
    return {
        "market": "JLP:BTC",
        "strategy": "Breakout",
        "side": "long",
        "size_usd": 100,
        "collateral_usd": 10,
        "entry": 12340,
        "price": None,
        "net_usd": None,
        "leverage": 10,
        "opened": opened,
        "exit": "SL 3% / TP 25.3% / 24d",
    }


def comparison():
    return {
        "market": "JLP:BTC",
        "strategy": "Momentum",
        "online": True,
        "at": 100000,
        "variants": [
            {
                "id": key,
                "source": "shape+btc" if key == "adaptive" else key,
                "net": 11.75,
                "trades": 13,
                "wins": 9,
                "passes": key != "shape",
                "eligible": key not in ("shape", "btc"),
                "exit": "SL 1.5% / TP 3%" if key == "vol_exits" else "SL 3% / TP 6%",
                "paper_trades": 5,
                "paper_net": -2.2,
                "open_net": 0.21 if key == "adaptive" else None,
                "selected": key == "adaptive",
            }
            for key in (
                "original",
                "shape",
                "volatility",
                "btc",
                "consensus",
                "adaptive",
                "vol_exits",
            )
        ],
    }


class FakeMonitor:
    def __init__(self):
        self.state = sample()
        self.calls = []
        self.error = None
        self.write_error = None
        self.comparison = comparison()

    @property
    def writes(self):
        return [
            row for row in self.calls if row["action"] not in ("status", "variants")
        ]

    def __call__(self, params):
        self.calls.append(params)
        if self.error:
            raise self.error
        action = params["action"]
        if action == "variants":
            return deepcopy(self.comparison)
        if action != "status" and self.write_error:
            raise self.write_error
        if action == "auto":
            self.state["auto"] = params["enabled"]
        elif action == "refresh":
            self.state["refreshing"] = True
        elif action in ("trade", "close"):
            self.state["pending"] = True
        result = deepcopy(self.state)
        result["message"] = "" if action == "status" else "Accepted"
        return result


class ColumnTests(unittest.TestCase):
    def test_every_column_including_filter_only_fields_has_help(self):
        for page, labels in LABELS.items():
            for key, label in labels.items():
                with self.subTest(page=page, key=key):
                    self.assertGreater(len(column_help(page, key)), len(label))

    def test_numeric_conditions_use_raw_values_and_exclude_missing(self):
        for term in ("-0.004", "=-.004", "<0", "<= -0.004", ">=-.004", ">-1", "!=0"):
            with self.subTest(term=term):
                check = predicate("net", term)
                self.assertTrue(check({"net": -0.004}))
                for missing in (None, False, float("nan"), float("inf"), ""):
                    self.assertFalse(check({"net": missing}))
        self.assertFalse(predicate("net", "0")({"net": -0.004}))
        for term in (">=", "1x", "abc", "==2", "NaN", "9" * 400):
            with self.subTest(invalid=term), self.assertRaises(ValueError):
                predicate("trades", term)

    def test_fields_and_general_search_combine_without_mutating_source(self):
        source = sample()["markets"]
        source[2]["signal"] = None
        original = deepcopy(source)
        view = TableView(filters={"signal": "NoNE", "market": "gum:a", "tests": "2"})
        self.assertEqual(view.rows(source, "Quote"), [source[2]])
        self.assertEqual(view.rows(source, "Ready"), [])
        view.filters = {"leader": "MOM", "approved": "=1", "status": "rEADY"}
        view.toggle("net")
        self.assertEqual(view.rows(source, ""), source[:2])
        self.assertEqual(view.rows(source, "below EMA"), [])
        self.assertEqual(source, original)

    def test_strategy_fields_use_realized_defaults_and_missing_open_net(self):
        rows = sample()["markets"][0]["details"]
        view = TableView(
            filters={"paper_net": "0", "active": "No", "paper_trades": "=0"}
        )
        self.assertEqual(view.rows(rows, ""), [rows[1]])
        view.filters = {"entry": "ema", "active": "YES", "exit": "3%", "open_net": ">0"}
        self.assertEqual(view.rows(rows, ""), [rows[0]])
        self.assertFalse(predicate("open_net", "=0")(rows[1]))


@unittest.skipUnless(find_spec("textual"), "Optional Textual dependency unavailable")
class PaperTerminalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.api = FakeMonitor()
        self.review = AsyncMock()
        self.app = MonitorApp(self.api, review=self.review)

    def label(self, selector):
        return str(self.app.query_one("#" + selector).content)

    async def ready(self, pilot):
        await pilot.pause()
        await self.app.workers.wait_for_complete()

    def delay_second_read(self):
        """Hold a snapshot captured before a user's later confirmation."""
        started, release = Event(), Event()

        def delayed(params):
            result = self.api(params)
            if len(self.api.calls) == 2:
                started.set()
                release.wait(timeout=5)
            return result

        self.app = MonitorApp(delayed, review=self.review)
        return started, release

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_compare_current_strategy_without_live_or_shared_account_controls(
        self, clock
    ):
        self.api.state = opportunity_sample()
        async with self.app.run_test(size=(80, 24)) as pilot:
            await self.ready(pilot)
            self.assertFalse(self.app.query_one("#compare").display)
            await pilot.press("t")
            await pilot.click("#compare")
            await self.ready(pilot)
            pane = self.app.screen
            self.assertEqual(
                self.api.calls[-1],
                {"action": "variants", "market": "JLP:BTC", "strategy": "Momentum"},
            )
            self.assertIn(
                "Paper pick Adaptive", str(pane.query_one("#compare-status").content)
            )
            self.assertEqual(pane.table.row_count, 7)
            self.assertEqual(pane.table.get_row_at(1)[1], "Filtered")
            self.assertEqual(pane.table.get_row_at(3)[1], "Waiting")
            await pilot.press("down", "down", "down", "down", "down")
            detail = str(pane.query_one("#compare-detail").content)
            for text in (
                "Adaptive",
                "Shape + BTC lead",
                "$+11.75",
                "13 trades",
                "9 wins",
                "$-2.20",
                "5 closed",
                "$+0.21 open",
            ):
                self.assertIn(text, detail)
            await pilot.press("v", "l", "a", "x", "y")
            self.assertIs(self.app.screen, pane)
            await pilot.press("down")
            self.assertIn(
                "SL 1.5% / TP 3%", str(pane.query_one("#compare-detail").content)
            )
            clock.return_value += 12
            await pilot.press("r")
            await self.ready(pilot)
            self.assertEqual(pane.table.get_row_at(0)[1], "Stale")
            self.assertEqual(str(pane.table.get_row_at(5)[4]), "—")
            self.assertNotIn(
                "Paper pick", str(pane.query_one("#compare-status").content)
            )
            self.api.comparison.update(at=clock.return_value, strategy="Breakout")
            await pilot.click("#compare-refresh")
            await self.ready(pilot)
            self.assertEqual(pane.table.row_count, 0)
            self.assertEqual(str(pane.query_one("#compare-detail").content), "")
            await pilot.click("#compare-back")
            await self.ready(pilot)
            self.assertEqual(self.app._current()["id"], "Momentum")
            self.assertEqual(self.api.writes, [])
            self.review.assert_not_awaited()

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_compare_opportunity_on_small_screen_handles_old_monitor(
        self, _clock
    ):
        self.api.state = opportunity_sample()
        async with self.app.run_test(size=(40, 18)) as pilot:
            await self.ready(pilot)
            await pilot.press("o")
            self.api.error = ValueError("Unknown paper action.")
            await pilot.press("c")
            await self.ready(pilot)
            self.assertEqual(
                self.api.calls[-1],
                {"action": "variants", "market": "1000x:BTC", "strategy": "Momentum"},
            )
            pane = self.app.screen
            self.assertEqual(pane.table.row_count, 0)
            self.assertIn(
                "monitor 2.6+", str(pane.query_one("#compare-status").content)
            )
            self.api.error = None
            self.api.comparison.update(market="1000x:BTC")
            await pilot.press("r")
            await self.ready(pilot)
            self.assertEqual(pane.table.row_count, 7)
            self.assertLessEqual(pane.query_one("#compare-back").region.bottom, 18)
            self.assertGreaterEqual(pane.table.size.height, 3)
            await pilot.press("escape")
            self.assertEqual(self.app._page, "opportunities")
            self.assertEqual(self.api.writes, [])
            self.review.assert_not_awaited()

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_compare_cancelled_read_cannot_replace_next_strategy(self, _clock):
        self.api.state = opportunity_sample()
        started, release = self.delay_second_read()
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            try:
                await pilot.press("t", "c")
                self.assertTrue(await asyncio.to_thread(started.wait, 1))
                await pilot.press("escape", "down", "c")
                self.api.comparison["strategy"] = "Pivot"
                self.assertIn(
                    "Pivot", str(self.app.screen.query_one("#compare-title").content)
                )
            finally:
                release.set()
            await self.ready(pilot)
            self.assertEqual(self.api.calls[-1]["strategy"], "Pivot")
            self.assertEqual(self.app.screen.table.row_count, 7)
            self.assertEqual(self.api.writes, [])
            self.review.assert_not_awaited()

    def test_signal_readiness_expires_at_quote_age_and_candle_rollover(self):
        for interval in (60, 3600, 86400):
            with self.subTest(interval=interval):
                bar = 86400
                close = bar + interval
                plan = {"eligible": True, "bar": bar, "interval": interval}
                self.assertIn("Signal eligible", _entry_status(plan, close, close + 11))
                for at, now in ((close, close + 12), (close + 1, close), (None, close)):
                    self.assertIn("fresh", _entry_status(plan, at, now))
                rollover = close + interval
                for at, now in ((close - 1, close), (rollover - 1, rollover)):
                    self.assertIn("closed candle", _entry_status(plan, at, now))
                plan.update(eligible=False, entryWait="basis", maxBasis=float("nan"))
                self.assertIn("entry range", _entry_status(plan, close, close))

    def test_opportunities_rank_active_profitable_patterns_without_a_score_gate(self):
        markets = opportunity_sample()["markets"]
        rows = markets[0]["details"]
        for key, change in (
            ("inactive", {"active": False}),
            ("no trades", {"trades": 0}),
            ("flat", {"net": 0}),
            ("loss", {"net": -10}),
            ("unknown", {"net": float("nan")}),
            ("unscored", {"wins": None, "score": None, "net": 20}),
            ("zero", {"wins": 0, "score": 0}),
            ("no plan", {"live": None}),
        ):
            rows.append(dict(rows[0], id=key, **change))
        actual = _opportunities(markets, True, 100000)
        self.assertEqual(
            [(r["market"], r["id"], r["state"]) for r in actual],
            [
                ("1000x:BTC", "Momentum", "Ready"),
                ("JLP:BTC", "Pivot", "Ready"),
                ("JLP:BTC", "Momentum", "Ready"),
                ("JLP:BTC", "zero", "Ready"),
                ("JLP:BTC", "unscored", "Ready"),
                ("1000x:BTC", "Range", "Waiting"),
                ("JLP:BTC", "no plan", "Stale"),
            ],
        )
        self.assertEqual(actual[3]["score_pct"], 0)
        self.assertIsNone(actual[4]["win_pct"])
        self.assertIsNone(actual[4]["score_pct"])
        self.assertIn("entry range", actual[5]["reason"])
        self.assertNotIn("state", rows[0])

    def test_opportunities_recheck_conditions_even_when_eligible_is_cached(self):
        market = opportunity_sample()["markets"][1]
        row = market["details"][0]
        market["details"] = [row]
        for updates, plan, now, online, expected, why in (
            ({}, {}, 100011, True, "Ready", "match"),
            ({}, {}, 100012, True, "Stale", "fresh"),
            ({"at": 100019}, {}, 100020, True, "Stale", "closed candle"),
            ({"price": None}, {}, 100000, True, "Stale", "fresh"),
            ({"tradable": False}, {}, 100000, True, "Waiting", "tradable"),
            ({}, {"side": "long"}, 100000, True, "Stale", "matching plan"),
            ({}, {"entryWait": "bar"}, 100000, True, "Stale", "closed candle"),
            ({}, {"entryWait": "terms"}, 100000, True, "Waiting", "venue terms"),
            ({}, {}, 100000, False, "Stale", "offline"),
        ):
            with self.subTest(updates=updates, plan=plan, now=now, online=online):
                item = dict(row, live=dict(row["live"], **plan))
                (match,) = _opportunities(
                    [dict(market, details=[item], **updates)], online, now
                )
                self.assertEqual(match["state"], expected)
                self.assertIn(why, match["reason"])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_opportunities_scan_across_filters_and_inspect_without_trading(
        self, _time
    ):
        self.api.state = opportunity_sample()
        async with self.app.run_test(size=(80, 24)) as pilot:
            await self.ready(pilot)
            await pilot.press("slash", "a", "n", "t", "enter")
            self.assertEqual(self.app._ids, ["GUM:ANT"])
            await pilot.click("#opportunities")
            self.assertEqual(self.app.table.row_count, 4)
            self.assertIn("Ready now 3 · Waiting 1 · Stale 0", self.label("live-state"))
            self.assertIn("43.0%", [str(cell) for cell in self.app.table.get_row_at(0)])
            self.assertTrue(self.app.query_one("#review").display)
            self.assertFalse(self.app.query_one("#review").disabled)
            self.assertFalse(self.app.query_one("#buttons").display)
            await pilot.press("down")
            for text in (
                "JLP:BTC",
                "Pivot",
                "SHORT",
                "Reclaim pivot",
                "Exit on reversal",
                "after costs $+1.20",
                "6 trades",
                "Wins 83.3%",
                "Wilson 95% lower bound 43.0%",
            ):
                self.assertIn(text, self.label("detail"))
            await pilot.press("v")
            self.assertIn("JLP:BTC · SHORT 10× · Pivot", self.app.screen.description)
            await pilot.press("escape", "a", "l", "s", "x", "u", "y")
            self.assertIs(self.app.screen, self.app.default_screen)
            self.assertEqual(self.app._page, "opportunities")
            await pilot.press("m")
            self.assertEqual(self.app._ids, ["GUM:ANT"])
            self.assertTrue(self.app.query_one("#buttons").display)
            await pilot.press("o", "down", "t")
            self.assertEqual(self.app._page, "tests")
            self.assertIn("JLP:BTC · Pivot", self.label("detail"))
            self.assertEqual(self.api.writes, [])
            self.review.assert_not_awaited()

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_opportunities_after_tests_and_log_use_the_new_rows(self, _time):
        self.api.state = opportunity_sample()
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            for key, page in (("t", "tests"), ("g", "events")):
                await pilot.press(key)
                self.assertEqual(self.app._page, page)
                self.assertTrue(self.app._current())
                self.assertNotIn("market", self.app._current())
                await pilot.press("o")
                self.assertEqual(self.app._page, "opportunities")
                self.assertEqual(self.app._market_row()["market"], "1000x:BTC")
                self.assertFalse(self.app.query_one("#review").disabled)
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_live_button_launches_exact_opening_across_venues(self, _time):
        self.api.state = opportunity_sample()
        self.api.state["position"] = position()
        async with self.app.run_test(size=(52, 20)) as pilot:
            await self.ready(pilot)
            await pilot.press("slash", "a", "n", "t", "enter", "o")
            button = self.app.query_one("#review")
            self.assertEqual(str(button.label), "V Start live trade")
            self.assertGreaterEqual(button.content_size.width, len(str(button.label)))
            counts = self.app.query_one("#live-state")
            self.assertIn("Stale 0", self.label("live-state"))
            self.assertLessEqual(
                len(self.label("live-state")), counts.content_size.width
            )
            self.assertTrue(await pilot.click("#review"))
            self.assertIn(
                "1000x:BTC · SHORT 500× · Momentum", self.app.screen.description
            )
            self.assertIn("real funds", self.app.screen.description)
            self.review.assert_not_awaited()
            self.assertTrue(await pilot.click("#accept"))
            await self.ready(pilot)
            self.review.assert_awaited_once_with(
                "1000x:BTC", "Momentum", "a" * 32, bar=99900, side="short"
            )
            self.review.reset_mock()
            await pilot.press("down", "v", "y")
            await self.ready(pilot)
            self.review.assert_awaited_once_with(
                "JLP:BTC", "Pivot", "a" * 32, bar=93600, side="short"
            )
            self.assertEqual(self.app._page, "opportunities")
            self.assertEqual(self.app._market, "GUM:ANT")
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_opportunity_review_requires_same_ready_opening(self, clock):
        self.api.state = opportunity_sample()
        classic = self.api.state["markets"][1]
        plan = classic["details"][0]["live"]
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            self.app._timer.pause()
            await pilot.press("o", "down", "down", "down")
            self.assertEqual(self.app._current()["state"], "Waiting")
            self.assertTrue(self.app.query_one("#review").disabled)
            await pilot.press("v")
            self.assertIs(self.app.screen, self.app.default_screen)
            await pilot.press("up", "up", "up", "v")
            self.assertIn("1000x:BTC", self.app.screen.description)
            clock.return_value = 100020
            classic["at"] = 100020
            plan["bar"] = 99960
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            self.assertFalse(self.app.query_one("#review").disabled)
            await pilot.press("v")
            plan.update(eligible=False, entryWait="basis")
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            self.assertTrue(self.app.query_one("#review").disabled)
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_opportunities_filter_refresh_and_expire_without_a_new_snapshot(
        self, clock
    ):
        self.api.state = opportunity_sample()
        async with self.app.run_test(size=(124, 36)) as pilot:
            await self.ready(pilot)
            self.app._timer.pause()
            await pilot.press("o", "f")
            await pilot.click("#filter-win_pct")
            await pilot.press(">", "8", "0", "enter")
            self.assertEqual(self.app.table.row_count, 3)
            self.assertIn("Win % >80", self.label("view-state"))
            self.api.state["markets"][0]["details"][-1].update(score=0.7)
            await pilot.press("r")
            await self.ready(pilot)
            self.assertEqual(self.app.table.cursor_row, 1)
            self.assertIn("1000x:BTC · Momentum", self.label("detail"))
            self.api.error = OSError()
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("Stale · Monitor offline", self.label("detail"))
            self.api.error = None
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("Ready ·", self.label("detail"))
            before = len(self.api.calls)
            clock.return_value = 100011.9
            self.app._draw_table()
            self.assertIsNotNone(self.app._expiry)
            clock.return_value = 100012
            await pilot.pause(0.25)
            self.assertIn("Stale · Waiting for a fresh", self.label("detail"))
            self.assertTrue(self.app.query_one("#review").disabled)
            await pilot.press("v")
            self.assertIs(self.app.screen, self.app.default_screen)
            self.assertIsNone(self.app._expiry)
            self.assertEqual(len(self.api.calls), before)
            self.assertIn("Ready now 0 · Waiting 0 · Stale 4", self.label("live-state"))
            await self.ready(pilot)
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_opportunities_empty_state_and_narrow_screen(self, _time):
        self.api.state["markets"] = self.api.state["markets"][2:]
        async with self.app.run_test(size=(52, 20)) as pilot:
            await self.ready(pilot)
            await pilot.press("o")
            self.assertIn("No active strategy", self.label("detail"))
            self.assertEqual(self.app.table.row_count, 0)
            self.assertIn(
                "Opportunities", str(self.app.query_one("#opportunities").label)
            )
            self.assertGreaterEqual(self.app.table.size.height, 3)
            self.assertLessEqual(self.app.query_one("#keys").region.bottom, 20)
            self.assertGreater(self.app.search.size.width, 5)
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_signal_can_be_active_while_waiting_for_the_entry_range(self, _time):
        row = self.api.state["markets"][0]["details"][0]
        row["live"] = {
            "planId": "a" * 32,
            "side": "short",
            "bar": 93600,
            "interval": 3600,
            "eligible": False,
            "entryWait": "basis",
            "entryClose": 0.19802,
            "maxBasis": 0.01,
        }
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("t")
            expected = "$0.1960398 to $0.2000002"
            self.assertIn(expected, self.label("detail"))
            self.assertIn("Waiting", self.label("detail"))
            self.assertFalse(self.app.query_one("#review").disabled)
            await pilot.press("v")
            self.assertIn(expected, self.app.screen.description)
            self.assertIn("At review open", self.app.screen.description)
            row["live"].update(eligible=True, entryWait=None)
            await pilot.press("escape", "r")
            await self.ready(pilot)
            self.assertIn("Signal eligible", self.label("detail"))
            self.assertNotIn(expected, self.label("detail"))
            self.api.state["online"] = False
            await pilot.press("r")
            await self.ready(pilot)
            self.assertNotIn("Signal eligible", self.label("detail"))
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_return_from_log_restores_strategy_only_on_its_market(self):
        rows = self.api.state["markets"][0]["details"]
        rows[1]["live"] = {"planId": "a" * 32, "side": "long"}
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("t", "down", "g", "t")
            self.assertIn("JLP:BTC · Breakout", self.label("detail"))
            await pilot.press("v")
            self.assertIn("Breakout", self.app.screen.description)
            await pilot.press("escape", "m", "down", "t")
            self.assertIn("1000x:BTC · Momentum", self.label("detail"))
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_small_screen_long_refresh_and_review_keep_actions_visible(
        self, _time
    ):
        self.api.state.update(
            position=position(),
            refreshing=True,
            progress="Running 1532 tests across 27 markets · waiting for fresh signals",
        )
        row = self.api.state["markets"][0]["details"][0]
        row["id"] = "tv.moving_average_hamming"
        row["live"] = {"planId": "a" * 32, "side": "short", "entryWait": "bar"}
        async with self.app.run_test(size=(52, 20)) as pilot:
            await self.ready(pilot)
            await pilot.press("t")
            for width, height in ((52, 20), (40, 18), (80, 24)):
                await pilot.resize_terminal(width, height)
                await pilot.pause()
                self.assertGreaterEqual(self.app.query_one("#top").region.y, 0)
                self.assertGreaterEqual(self.app.table.size.height, 3)
                self.assertLessEqual(self.app.query_one("#keys").region.bottom, height)
                self.assertLessEqual(self.app.query_one("#close").region.bottom, height)
                await pilot.press("v")
                self.assertIn("closed candle", self.app.screen.description)
                button = self.app.screen.query_one("#accept")
                self.assertLessEqual(button.region.bottom, height)
                self.assertLessEqual(button.region.right, width)
                await pilot.press("escape")
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_visible_help_follows_each_header_across_tables(self, _clock):
        self.api.state = opportunity_sample()
        self.app.TOOLTIP_DELAY = 0.02
        async with self.app.run_test(size=(124, 32), tooltips=True) as pilot:
            await self.ready(pilot)
            for keys, page in (
                ((), "markets"),
                (("t",), "tests"),
                (("c",), "comparison"),
                (("escape", "o"), "opportunities"),
                (("g",), "events"),
            ):
                if keys:
                    await pilot.press(*keys)
                table = self.app.screen.query_one(
                    "#comparison" if page == "comparison" else "#table"
                )
                tip = self.app.screen.query_one(Tooltip)
                x = table.cell_padding
                for column in table.ordered_columns:
                    with self.subTest(page=page, key=column.key.value):
                        await pilot.hover(table, offset=(x, 0))
                        await pilot.pause(0.05)
                        self.assertTrue(tip.display)
                        self.assertEqual(
                            str(tip.content), column_help(page, column.key.value)
                        )
                    x += column.get_render_width(table)
                if page == "comparison":
                    await pilot.hover(table, offset=(x, 0))
                    self.assertIsNone(table.tooltip)
                    self.assertFalse(tip.display)
            self.assertEqual(self.api.writes, [])
            self.review.assert_not_awaited()

    async def test_header_help_clears_off_header_and_survives_sort_and_refresh(self):
        async with self.app.run_test(size=(80, 24)) as pilot:
            await self.ready(pilot)
            table = self.app.table
            await pilot.hover(table, offset=(18, 0))
            self.assertIn("mark price in USD", table.tooltip)
            await pilot.hover(table, offset=(18, 1))
            self.assertIsNone(table.tooltip)
            await pilot.click(table, offset=(18, 0))
            self.assertIn("↓Mark", str(table.columns["price"].label))
            await pilot.hover(table, offset=(17, 0))
            self.api.state["markets"][0]["price"] = 500
            await pilot.press("r")
            await self.ready(pilot)
            self.assertEqual(table.tooltip, column_help("markets", "price"))
            await pilot.hover("#find")
            self.assertIsNone(table.tooltip)
            await pilot.hover(table, offset=(32, 0))
            self.assertIn("paper entry", table.tooltip)
            await pilot.press("t")
            self.assertIsNone(table.tooltip)
            await pilot.press("f")
            self.assertIn(
                "last tested candle", self.app.screen.query_one("#sort-active").tooltip
            )
            self.assertEqual(self.api.writes, [])

    async def test_header_sort_is_numeric_stable_and_tracks_selection_on_refresh(self):
        markets = self.api.state["markets"]
        markets[1]["price"] = 90
        async with self.app.run_test(size=(124, 32)) as pilot:
            await self.ready(pilot)
            self.assertIn(UI_VERSION, self.label("top"))
            await pilot.press("down")
            await pilot.click("#table", offset=(18, 0))
            self.assertEqual(self.app._ids, ["JLP:BTC", "1000x:BTC", "GUM:ANT"])
            self.assertIn("↓Mark", str(self.app.table.columns["price"].label))
            await pilot.click("#table", offset=(18, 0))
            self.assertEqual(self.app._ids, ["1000x:BTC", "JLP:BTC", "GUM:ANT"])
            self.assertIn("↑ Mark", self.label("view-state"))
            self.assertEqual(self.app.table.cursor_row, 0)
            markets[1]["price"] = 50000
            await pilot.press("r")
            await self.ready(pilot)
            self.assertEqual(self.app.table.cursor_row, 1)
            self.assertIn("1000x:BTC", self.label("detail"))
            await pilot.click("#table", offset=(2, 0))
            self.assertEqual(self.app._ids, ["GUM:ANT", "1000x:BTC", "JLP:BTC"])
            await pilot.press("l")
            self.assertIn("LONG 1000x:BTC", self.app.screen.description)
            await pilot.press("escape")
            self.assertEqual(self.api.writes, [])

    async def test_column_editor_keyboard_apply_cancel_empty_filter_and_reset(self):
        self.api.state["markets"][1]["price"] = 8
        async with self.app.run_test(size=(52, 20)) as pilot:
            await self.ready(pilot)
            await pilot.press(
                "f", "enter", "tab", "b", "t", "c", "tab", "tab", ">", "=", "enter"
            )
            self.assertIn(
                "Use a number", str(self.app.screen.query_one("#column-error").content)
            )
            self.assertEqual(self.app.table.row_count, 3)
            await pilot.press("1", "0", "enter")
            self.assertEqual(self.app._ids, ["JLP:BTC"])
            self.assertIn("1/3 rows · ↑ Market", self.label("view-state"))
            self.assertIn("Mark >=10", self.label("view-state"))
            await pilot.press("f", "enter", "escape")
            self.assertIn("↑ Market", self.label("view-state"))
            await pilot.press("slash", "g", "u", "m", "enter", "l")
            self.assertEqual(self.app.table.row_count, 0)
            self.assertTrue(self.app.query_one("#long").disabled)
            self.assertIn("No matching rows", self.label("detail"))
            await pilot.click("#columns")
            await pilot.click("#reset-view")
            self.assertEqual(self.app.search.value, "gum")
            self.assertEqual(self.app._ids, ["GUM:ANT"])
            self.assertEqual(self.label("view-state"), "1/3 rows")
            await pilot.press("escape")
            self.assertEqual(self.app._ids, ["JLP:BTC", "1000x:BTC", "GUM:ANT"])
            self.assertEqual(self.label("view-state"), "3/3 rows")
            self.assertEqual(self.app.search.value, "")
            self.assertEqual(self.api.writes, [])

    async def test_strategy_filters_keep_selected_live_review_and_stay_per_page(self):
        rows = self.api.state["markets"][0]["details"]
        rows[1]["live"] = {"planId": "a" * 32, "side": "long"}
        async with self.app.run_test(size=(80, 24)) as pilot:
            await self.ready(pilot)
            await pilot.press("t", "down")
            await pilot.click("#table", offset=(43, 0))
            self.assertEqual(self.app.table.cursor_row, 0)
            self.assertIn("↑ History", self.label("view-state"))
            self.assertIn("JLP:BTC · Breakout", self.label("live-state"))
            await pilot.press("f")
            await pilot.click("#sort-paper_net")
            await pilot.click("#filter-active")
            await pilot.press("n", "o", "enter")
            self.assertEqual(self.app._ids, ["Breakout"])
            self.assertIn("JLP:BTC · Breakout", self.label("live-state"))
            self.assertIn("↓ Paper net", self.label("view-state"))
            await pilot.press("m")
            self.assertEqual(self.app.table.row_count, 3)
            await pilot.press("t", "r")
            await self.ready(pilot)
            self.assertEqual(self.app._ids, ["Breakout"])
            await pilot.press("v")
            self.assertIn("Breakout", self.app.screen.description)
            await pilot.press("escape", "escape")
            self.assertEqual(self.app.table.row_count, 2)
            self.assertIn("Breakout", self.label("detail"))
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_log_utc_filter_and_header_sort_keep_selected_event(self):
        events = self.api.state["events"]
        events.insert(0, {"at": 180000, "kind": "exit", "message": "Closed"})
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("g")
            await pilot.click("#table", offset=(2, 0))
            self.assertEqual(self.app.table.cursor_row, 1)
            self.assertIn("Closed", self.label("detail"))
            await pilot.press("f")
            await pilot.click("#filter-at")
            await pilot.press(*"01-02 01:00", "enter")
            self.assertEqual(self.app.table.row_count, 1)
            self.assertIn("BTC short", self.label("detail"))
            await pilot.press("escape")
            await pilot.click("#table", offset=(18, 0))
            self.assertIn("↑ Event", self.label("view-state"))
            self.assertEqual(self.app.table.row_count, 2)

    async def test_start_live_auto_clicks_select_a_nonleader_require_consent_and_only_read(
        self,
    ):
        self.api.state["position"] = position()
        row = self.api.state["markets"][1]["details"][1]
        row["live"] = {
            "planId": "a" * 32,
            "side": "long",
            "eligible": False,
            "hold": 300,
        }
        async with self.app.run_test(size=(52, 20)) as pilot:
            await self.ready(pilot)
            button = self.app.query_one("#review")
            self.assertEqual(str(button.label), "V Choose strategy")
            self.assertTrue(button.display)
            self.assertGreaterEqual(button.content_size.width, len(str(button.label)))
            self.assertIn("paper auto", str(self.app.query_one("#auto").label))
            await pilot.press("down")
            self.assertIn("1000x:BTC · Choose a strategy", self.label("live-state"))
            self.assertTrue(await pilot.click("#review"))
            self.assertEqual(self.app._page, "tests")
            self.assertEqual(str(button.label), "V Start live trade")
            self.assertGreaterEqual(button.content_size.width, len(str(button.label)))
            self.assertIn("Choose a strategy", self.label("keys"))
            self.assertTrue(button.disabled)
            self.assertIn("No live plan", self.label("live-state"))
            self.review.assert_not_awaited()
            await pilot.click("#table", offset=(2, 2))
            self.assertIn("1000x:BTC · Breakout", self.label("live-state"))
            self.assertTrue(button.display)
            self.assertLessEqual(button.region.right, 52)
            self.assertFalse(button.disabled)
            await pilot.press("v")
            for phrase in (
                "1000x:BTC",
                "LONG 500×",
                "Breakout",
                "Cross",
                "20m",
                "real funds",
                "separate confirmation",
            ):
                self.assertIn(phrase, self.app.screen.description)
            await pilot.press("escape")
            self.review.assert_not_awaited()
            reads = len(self.api.calls)
            await pilot.click("#review")
            await pilot.press("y")
            await self.ready(pilot)
            self.assertGreater(len(self.api.calls), reads)
            self.review.assert_awaited_once_with("1000x:BTC", "Breakout", "a" * 32)
            self.assertIn("Chrome Beta", self.label("notice"))
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_nvda_market_with_openings_goes_straight_to_chrome(self, _time):
        self.api.state = opportunity_sample()
        market = self.api.state["markets"][0]
        market.update(market="GUM:NVDA", venue="GUM", symbol="NVDA")
        self.api.state["markets"] = [market]
        async with self.app.run_test(size=(52, 20)) as pilot:
            await self.ready(pilot)
            button = self.app.query_one("#review")
            self.assertEqual(str(button.label), "V Start live trade")
            self.assertTrue(await pilot.click("#review"))
            await self.ready(pilot)
            self.review.assert_awaited_once_with("GUM:NVDA")
            self.assertEqual(self.app._page, "markets")
            self.assertIs(self.app.screen, self.app.default_screen)
            # A stale quote during the final status read cancels the handoff.
            _time.return_value += 12
            await pilot.press("v")
            await self.ready(pilot)
            self.review.assert_awaited_once_with("GUM:NVDA")
            self.assertEqual(self.app._page, "markets")
            self.assertEqual(str(button.label), "V Choose strategy")
            self.assertEqual(self.api.writes, [])

    async def test_live_shortcut_chooses_strategy_before_confirmation(self):
        market = self.api.state["markets"][0]
        market["details"][0]["live"] = {"planId": "a" * 32, "side": "short"}
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("v")
            self.assertEqual(self.app._page, "tests")
            self.assertIs(self.app.screen, self.app.default_screen)
            self.assertIn("JLP:BTC · Momentum", self.label("live-state"))
            await pilot.press("v")
            self.assertIn("SHORT 10× · Momentum", self.app.screen.description)
            await pilot.press("escape", "slash", "z", "z", "enter", "v")
            self.assertTrue(self.app.query_one("#review").disabled)
            self.assertIn("No match", self.label("live-state"))
            self.assertIs(self.app.screen, self.app.default_screen)
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_no_live_plan_untradable_and_offline_explain_disabled_button(self):
        async with self.app.run_test(size=(52, 20)) as pilot:
            await self.ready(pilot)
            button = self.app.query_one("#review")
            self.assertTrue(button.disabled)
            self.assertIn("No live plans", self.label("live-state"))
            await pilot.press("down", "down")
            self.assertIn("Awaiting quote", self.label("live-state"))
            self.assertTrue(button.disabled)
            await pilot.click("#review")
            self.assertEqual(self.app._page, "markets")
            self.api.state["online"] = False
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("Monitor offline", self.label("live-state"))
            self.assertTrue(button.disabled)
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_ambiguous_ticker_cannot_redirect_to_jlp(self):
        market = self.api.state["markets"][0]
        market.update(venue="GUM", market="GUM:BTC")
        market["details"][0]["live"] = {"planId": "a" * 32, "side": "short"}
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            self.assertTrue(self.app.query_one("#review").disabled)
            self.assertIn("GUM:BTC routes to JLP", self.label("live-state"))
            await pilot.press("v")
            self.assertEqual(self.app._page, "markets")
            await pilot.press("t", "v")
            self.assertTrue(self.app.query_one("#review").disabled)
            self.assertIn("GUM:BTC routes to JLP", self.label("live-state"))
            self.assertIn("routes this ticker", self.label("notice"))
            self.review.assert_not_awaited()

    async def test_review_requires_matching_plan_on_recheck(self):
        row = self.api.state["markets"][0]["details"][0]
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("t", "v")
            self.assertTrue(self.app.query_one("#review").disabled)
            for plan in (
                {"planId": "invalid", "side": "short"},
                {"planId": "a" * 32, "side": "long"},
            ):
                row["live"] = plan
                await pilot.press("r")
                await self.ready(pilot)
                self.assertTrue(self.app.query_one("#review").disabled)
            row["live"] = {"planId": "a" * 32, "side": "short"}
            market = self.api.state["markets"][0]
            market["details"].append(deepcopy(row))
            await pilot.press("r")
            await self.ready(pilot)
            self.assertTrue(self.app.query_one("#review").disabled)
            market["details"].pop()
            market["tradable"] = False
            await pilot.press("r")
            await self.ready(pilot)
            self.assertTrue(self.app.query_one("#review").disabled)
            market["tradable"] = True
            await pilot.press("r")
            await self.ready(pilot)
            await pilot.press("v")
            row["live"]["planId"] = "b" * 32
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            await pilot.press("v")
            self.api.state["online"] = False
            await pilot.press("y")
            await self.ready(pilot)
            self.assertTrue(self.app.query_one("#review").disabled)
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_launch_failure_does_not_leak_details_or_retry(self):
        row = self.api.state["markets"][0]["details"][0]
        row["live"] = {"planId": "a" * 32, "side": "short"}
        self.review.side_effect = OSError("private details")
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("t", "v", "y")
            await self.ready(pilot)
            self.assertIn("Automation access", self.label("notice"))
            self.assertNotIn("private details", self.label("notice"))
            await pilot.press("r")
            await self.ready(pilot)
            self.review.assert_awaited_once_with("JLP:BTC", "Momentum", "a" * 32)
            self.assertFalse(self.app.query_one("#review").disabled)
            self.assertEqual(self.api.writes, [])

    async def test_review_url_is_one_encoded_argument_and_rejects_invalid_id(self):
        extension = "b" * 32
        plan = "e" * 32
        with (
            patch.dict(os.environ, JUPMONITOR_EXTENSION_ID=extension + "/other"),
            patch("asyncio.create_subprocess_exec") as launch,
        ):
            with self.assertRaises(ValueError):
                await open_review("JLP:BTC", "Momentum", plan)
            launch.assert_not_awaited()
            os.environ["JUPMONITOR_EXTENSION_ID"] = extension
            proc = launch.return_value
            proc.returncode = 0
            proc.communicate = AsyncMock(return_value=(None, b""))
            await open_review("JLP:BTC", "test&live=#", plan)
            binary, flag, script, url = launch.await_args.args
            self.assertEqual((binary, flag), ("/usr/bin/osascript", "-e"))
            self.assertIn("Google Chrome Beta", script)
            self.assertIn("make new tab", script)
            self.assertNotIn("JLP", script)
            self.assertEqual(
                url,
                f"chrome-extension://{extension}/src/ui/paper-monitor.html#market=JLP%3ABTC&strategy=test%26live%3D%23&planId={plan}",
            )
            await open_review("JLP:BTC", "Pivot", plan, bar=93600, side="short")
            self.assertTrue(
                launch.await_args.args[-1].endswith(
                    f"#market=JLP%3ABTC&strategy=Pivot&planId={plan}&opportunity=1&bar=93600&side=short"
                )
            )
            with self.assertRaises(ValueError):
                await open_review("JLP:BTC", "Pivot", plan, bar=93600)
            self.assertEqual(launch.await_count, 2)
            for venue in ("1000x", "GUM"):
                await open_review(venue + ":NVDA")
                self.assertTrue(
                    launch.await_args.args[-1].endswith(
                        f"#trade?coin=NVDA&venue={venue}"
                    )
                )
            with self.assertRaises(ValueError):
                await open_review("GUM:NVDA&coin=BTC")
            with self.assertRaises(ValueError):
                await open_review("GUM:NVDA", "Pivot")
            self.assertEqual(launch.await_count, 4)
            proc.returncode = 1
            proc.communicate.return_value = (None, b"denied")
            with self.assertRaises(CalledProcessError) as failure:
                await open_review("JLP:BTC", "Momentum", plan)
            self.assertEqual(failure.exception.returncode, 1)
            self.assertEqual(failure.exception.stderr, b"denied")

    async def test_timeout_escalates_and_reaps_stuck_launcher(self):
        with (
            patch.dict(os.environ, JUPMONITOR_EXTENSION_ID="a" * 32),
            patch("asyncio.create_subprocess_exec") as launch,
        ):
            proc = launch.return_value = Mock(returncode=None)
            proc.communicate = AsyncMock(side_effect=TimeoutError)
            proc.wait = AsyncMock(side_effect=[TimeoutError, -9])
            with self.assertRaises(TimeoutError):
                await open_review("JLP:BTC", "Momentum", "a" * 32)
            proc.terminate.assert_called_once()
            proc.kill.assert_called_once()
            self.assertEqual(proc.wait.await_count, 2)

    async def test_quit_reaps_slow_review_and_keeps_navigation_responsive(self):
        await self._quit_during_review(ignore_term=False)

    @unittest.skipUnless(os.name == "posix", "POSIX signal escalation")
    async def test_quit_waits_for_unresponsive_review_to_be_killed(self):
        await self._quit_during_review(ignore_term=True)

    async def _quit_during_review(self, *, ignore_term):
        self.api.state["markets"][0]["details"][0]["live"] = {
            "planId": "a" * 32,
            "side": "short",
        }
        self.app = MonitorApp(self.api)
        spawn = asyncio.create_subprocess_exec
        launched = asyncio.Event()
        proc = None

        async def slow_process(*args, **kwargs):
            nonlocal proc
            setup = (
                "signal.signal(signal.SIGTERM, signal.SIG_IGN);" if ignore_term else ""
            )
            proc = await spawn(
                sys.executable,
                "-I",
                "-B",
                "-c",
                f"import signal,sys,time; {setup} print('ready',file=sys.stderr,flush=True); time.sleep(30)",
                **kwargs,
            )
            self.assertEqual(
                await asyncio.wait_for(proc.stderr.readline(), 2), b"ready\n"
            )
            launched.set()
            return proc

        try:
            with (
                patch.dict(os.environ, JUPMONITOR_EXTENSION_ID="a" * 32),
                patch(
                    "asyncio.create_subprocess_exec", side_effect=slow_process
                ) as launch,
            ):
                async with self.app.run_test() as pilot:
                    await self.ready(pilot)
                    await pilot.press("t", "v", "y")
                    await asyncio.wait_for(launched.wait(), 2)
                    await pilot.press("v", "g")
                    self.assertIn("BTC short", self.label("detail"))
                    self.assertIn("Opening review", self.label("notice"))
                    await pilot.press("q")
                launch.assert_awaited_once()
                self.assertIsNotNone(proc.returncode)
                if ignore_term:
                    self.assertEqual(proc.returncode, -signal.SIGKILL)
                self.assertIsNone(self.app._busy)
                self.assertEqual(self.api.writes, [])
        finally:
            if proc and proc.returncode is None:
                proc.kill()
                await proc.wait()

    async def test_search_tests_event_log_and_market_identity_survive_updates(self):
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            self.assertEqual(self.app.table.row_count, 3)
            await pilot.press("slash", "a", "n", "t", "enter")
            self.assertIn("GUM:ANT", self.label("detail"))
            self.assertTrue(self.app.query_one("#long").disabled)
            await pilot.press("escape", "up", "enter")
            self.assertIn("1000x:BTC", self.label("detail"))
            self.assertIn("Price below EMA", self.label("detail"))
            self.assertIn("SL 3%", self.label("detail"))
            self.assertIn(
                "3 closed · $+1.62 realized · $+0.13 open", self.label("detail")
            )
            await pilot.press("slash", "l", "o", "n", "g", "enter")
            self.assertEqual(self.app.table.row_count, 1)
            self.assertIn("Breakout", self.label("detail"))
            self.assertIn("$-1.00", self.label("detail"))
            await pilot.click("#events")
            self.assertIn("BTC short [paper]", self.label("detail"))
            await pilot.press("m")
            self.api.state["markets"].insert(0, self.api.state["markets"].pop())
            self.api.state["markets"][-1]["price"] = 5555
            await pilot.press("r")
            await self.ready(pilot)
            self.assertEqual(self.app.table.cursor_row, 2)
            self.assertIn("$5,555.00", str(self.app.table.get_row_at(2)[1]))
            self.assertIn("1000x:BTC", self.label("detail"))
            self.assertEqual(self.api.writes, [])

    async def test_large_catalog_and_scrolled_log_follow_the_selected_event(self):
        state = self.api.state
        market = state["markets"][0]
        state["markets"] = [
            dict(market, market=f"GUM:COIN{i:03}", symbol=f"COIN{i:03}", venue="GUM")
            for i in range(250)
        ]
        state["events"] = [
            {
                "at": 90000,
                "kind": "entry",
                "message": f"Event {i} · " + "Price below EMA. " * 12,
            }
            for i in range(80)
        ]
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            self.assertEqual(self.app.table.row_count, 250)
            await pilot.press("slash", "2", "4", "9", "enter")
            self.assertIn("GUM:COIN249", self.label("detail"))
            await pilot.press("g", "down")
            self.assertEqual(self.app.table.row_count, 80)
            state["events"].insert(
                0, {"at": 91000, "kind": "exit", "message": "New event"}
            )
            await pilot.press("r")
            await self.ready(pilot)
            self.assertEqual(self.app.table.cursor_row, 2)
            self.assertIn(state["events"][2]["message"], self.label("detail"))

    async def test_clicks_and_keys_require_confirmation_and_fresh_ids(self):
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("a", "escape")
            await pilot.click("#long")
            await pilot.press("enter")
            self.assertEqual(self.api.writes, [])
            await pilot.press("a")
            self.assertIn("exits", self.app.screen.description)
            self.assertIn("Perps 10× · 1000x 500× · $10", self.app.screen.description)
            await pilot.click("#accept")
            await self.ready(pilot)
            self.assertIn("Auto OFF", self.label("top"))
            self.assertIn("Start paper auto", str(self.app.query_one("#auto").label))
            await pilot.press("a", "y")
            await pilot.click("#refresh")
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Updating tests", self.label("progress"))
            self.assertTrue(self.app.query_one("#refresh").disabled)
            await pilot.press("u", "y")
            self.assertEqual(
                [p["action"] for p in self.api.writes], ["auto", "auto", "refresh"]
            )
            self.assertEqual(
                [p.get("enabled") for p in self.api.writes], [False, True, None]
            )
            ids = {UUID(p["request_id"]) for p in self.api.writes}
            self.assertEqual(len(ids), 3)
            self.assertTrue(all(token.version == 4 for token in ids))
            self.assertTrue(all(p["confirm"] is True for p in self.api.writes))

    async def test_trade_pause_pending_and_close_on_missing_quote(self):
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("down", "s")
            self.assertIsInstance(self.app.screen, Confirm)
            self.assertIn("SHORT 1000x:BTC at 500×", self.app.screen.description)
            self.assertIn("$10 collateral", self.app.screen.description)
            await pilot.press("y", "l", "s", "x")
            await self.ready(pilot)
            self.assertIn("Trade pending", self.label("progress"))
            self.assertEqual(len(self.api.writes), 1)
            order = self.api.writes[0]
            self.assertEqual(
                (order["action"], order["market"], order["side"]),
                ("trade", "1000x:BTC", "short"),
            )
            self.assertTrue(order["confirm"])
            self.api.state.update(position=position(), pending=False)
            await pilot.press("r", "l", "g")
            await self.ready(pilot)
            self.assertIn("JLP:BTC LONG", self.label("holding"))
            self.assertFalse(self.app.query_one("#close").disabled)
            await pilot.click("#close")
            await pilot.press("y", "x")
            await self.ready(pilot)
            self.assertEqual(len(self.api.writes), 2)
            close = self.api.writes[1]
            self.assertEqual(
                (close["action"], close["market"], close["opened"]),
                ("close", "JLP:BTC", 97000),
            )
            self.assertTrue(self.app.query_one("#close").disabled)

    async def test_completed_paper_action_replaces_queued_notice_with_current_result(
        self,
    ):
        state = self.api.state
        state["events"].insert(
            0, {"at": state["now"], "kind": "result", "message": "Old fill"}
        )
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("l", "y")
            await self.ready(pilot)
            self.assertIn("Trade pending", self.label("progress"))
            state["pending"] = False
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("Log", self.label("notice"))
            self.assertNotIn("Old fill", self.label("notice"))
            await pilot.press("l", "y")
            await self.ready(pilot)
            state["pending"] = False
            state["events"].insert(
                0,
                {
                    "at": state["now"] + 1,
                    "kind": "result",
                    "message": "No entry. Price unavailable.",
                },
            )
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("No entry. Price unavailable.", self.label("notice"))
            self.assertEqual(len(self.api.writes), 2)

    async def test_offline_read_failures_and_recovery_never_retry_a_write(self):
        self.api.state["online"] = False
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            self.assertIn("OFFLINE", self.label("top"))
            await pilot.press("a", "u", "l", "y")
            self.assertEqual(self.api.writes, [])
            self.api.state["mode"] = "live"
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("Invalid paper", self.label("notice"))
            self.api.state.update(mode="paper", online=True)
            await pilot.press("r", "l")
            self.api.write_error = ValueError("Order unavailable")
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Order unavailable", self.label("notice"))
            self.assertTrue(self.app.query_one("#long").disabled)
            self.api.write_error = None
            await pilot.press("r")
            await self.ready(pilot)
            self.assertFalse(self.app.query_one("#long").disabled)
            self.assertEqual(len(self.api.writes), 1)

    async def test_paper_confirmation_rechecks_terms_and_rejects_failed_read(self):
        market = self.api.state["markets"][0]
        market["details"][0]["live"] = {"planId": "a" * 32, "side": "short"}
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("l")
            market["leverage"] = 25
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            await pilot.press("v")
            self.assertEqual(self.app._page, "markets")
            self.assertIn("requires 10×", self.label("live-state"))
            self.review.assert_not_awaited()
            await pilot.press("u")
            self.api.state.update(refreshing=True, position=position())
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            await pilot.press("x")
            self.api.state["position"]["side"] = "short"
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            await pilot.press("a")
            self.api.error = OSError("unavailable")
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("OFFLINE", self.label("top"))
            self.api.error = None
            await pilot.press("r")
            await self.ready(pilot)
            self.assertEqual(self.api.writes, [])

    async def test_classic_shorter_holds_remain_visible_as_paper_only(self):
        market = self.api.state["markets"][1]
        plan = {"planId": "a" * 32, "side": "short", "hold": 180}
        market["details"][0].update(live=plan, exit="3m")
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("down", "v")
            self.assertEqual(self.app._page, "markets")
            self.assertIn("Paper only", self.label("live-state"))
            await pilot.press("t", "v")
            self.assertIn("Exit   3m", self.label("detail"))
            self.assertIn("3 closed", self.label("detail"))
            self.assertTrue(self.app.query_one("#review").disabled)
            self.assertIs(self.app.screen, self.app.default_screen)
            plan["hold"] = 300
            market["terms"] = {"max_hold_s": 180}
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("Paper only", self.label("live-state"))
            self.assertTrue(self.app.query_one("#review").disabled)
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_confirmation_rejects_changed_contract_or_feed(self):
        market = self.api.state["markets"][1]
        market.update(address="A" * 32, feed=42)
        market["details"][0]["live"] = {
            "planId": "a" * 32,
            "side": "short",
            "hold": 300,
        }
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("down", "s")
            market["address"] = "B" * 32
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            await pilot.press("t", "v")
            market["feed"] = 43
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    @patch("eth_perps.tui.time", return_value=100000)
    async def test_review_needs_a_read_started_after_confirmation(self, now):
        started, release = self.delay_second_read()
        row = self.api.state["markets"][0]["details"][0]
        row["live"] = {
            "planId": "a" * 32,
            "side": "short",
            "bar": 93600,
            "interval": 3600,
            "eligible": True,
        }

        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("t", "r")
            try:
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                self.assertIn("Signal eligible", self.label("detail"))
                now.return_value += 12
                self.app.action_reload()
                self.assertIn("Waiting for a fresh monitor quote", self.label("detail"))
                await pilot.press("v")
                row["live"]["planId"] = "b" * 32
                await pilot.press("y")
                self.assertIn("Waiting for current", self.label("notice"))
            finally:
                release.set()
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            self.assertIn("Waiting for a fresh monitor quote", self.label("detail"))
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_duplicate_or_malformed_market_cannot_retarget_paper_entry(self):
        markets = self.api.state["markets"]
        markets.append(dict(markets[0], tradable=False, status="Stopped", leverage=25))
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("down", "down", "down")
            self.assertIn("Stopped", self.label("detail"))
            self.assertIn("Duplicate market", self.label("live-state"))
            for button in ("long", "short", "tests", "review"):
                self.assertTrue(self.app.query_one("#" + button).disabled)
            await pilot.press("t", "l", "s")
            self.assertIs(self.app.screen, self.app.default_screen)
            self.assertEqual(self.app._page, "markets")
            markets.pop()
            markets[0]["market"] = []
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("OFFLINE", self.label("top"))
            self.assertIn("Stopped", self.label("detail"))
            markets[0]["market"] = "JLP:BTC"
            await pilot.press("r")
            await self.ready(pilot)
            self.assertIn("ONLINE", self.label("top"))
            self.assertFalse(self.app.query_one("#long").disabled)
            self.assertEqual(self.api.writes, [])

    async def test_partial_result_keeps_last_snapshot_and_cancels_review(self):
        row = self.api.state["markets"][0]["details"][0]
        row["live"] = {"planId": "a" * 32, "side": "short"}
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("t", "v")
            trades = row.pop("trades")
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("OFFLINE", self.label("top"))
            self.assertIn("Incomplete", self.label("notice"))
            self.assertTrue(self.app.query_one("#review").disabled)
            self.assertEqual(self.app._current()["trades"], trades)
            row["trades"] = trades
            await pilot.press("r")
            await self.ready(pilot)
            self.assertFalse(self.app.query_one("#review").disabled)
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_slow_read_rechecks_position_and_does_not_freeze_navigation(self):
        started, release = Event(), Event()
        self.api.state["position"] = position()

        def blocked(params):
            if self.api.calls and not release.is_set():
                started.set()
                release.wait(timeout=3)
            return self.api(params)

        self.app = MonitorApp(blocked)
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("r", "g", "x", "y", "r")
            self.assertTrue(started.is_set())
            self.assertIn("BTC short", self.label("detail"))
            self.assertIn("Waiting", self.label("notice"))
            self.assertEqual(len(self.api.calls), 1)
            self.api.state["position"] = position(98000)
            release.set()
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            self.assertEqual(self.api.writes, [])

    async def test_escape_withdraws_queued_action_before_ledger_write(self):
        started, release = self.delay_second_read()
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            try:
                await pilot.press("l", "y")
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                self.assertIn("Esc", self.label("notice"))
                await pilot.press("escape")
                self.assertIn("Cancelled", self.label("notice"))
            finally:
                release.set()
            await self.ready(pilot)
            self.assertEqual(self.api.writes, [])
            self.assertFalse(self.app.query_one("#long").disabled)

    async def test_cancelled_confirmation_read_cannot_approve_a_new_review(self):
        started, release = self.delay_second_read()
        row = self.api.state["markets"][0]["details"][0]
        row["live"] = {"planId": "a" * 32, "side": "short"}

        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            try:
                await pilot.press("t", "v", "y")
                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                await pilot.press("escape", "v", "y")
                self.assertEqual(self.app._page, "tests")
                self.assertIn("Waiting", self.label("notice"))
                row["live"]["planId"] = "b" * 32
            finally:
                release.set()
            await self.ready(pilot)
            self.assertIn("Monitor changed", self.label("notice"))
            self.review.assert_not_awaited()
            self.assertEqual(self.api.writes, [])

    async def test_unchanged_refresh_preserves_labels_and_new_price_updates_table(self):
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            detail = self.app.query_one("#detail")
            with patch.object(detail, "update", wraps=detail.update) as update:
                self.app._draw()
                update.assert_not_called()
                self.api.state["markets"][0].update(price=12399, status="Waiting")
                await pilot.press("r")
                await self.ready(pilot)
                self.assertIn("$12,399.00", str(self.app.table.get_row_at(0)[1]))
                self.assertIn("Waiting", self.label("detail"))
                update.assert_called_once()

    async def test_refresh_timers_skip_screen_teardown(self):
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            await pilot.press("t")
            # Textual stops the app before pruning widgets and stopping timers.
            with (
                patch.object(MonitorApp, "is_running", False),
                patch.object(self.app, "_detail") as detail,
                patch.object(self.app, "_submit") as submit,
                patch.object(self.app, "_draw_table") as draw,
            ):
                self.app.action_reload()
                with patch.object(self.app, "_page", "opportunities"):
                    self.app._expire_matches()
                detail.assert_not_called()
                submit.assert_not_called()
                draw.assert_not_called()

    async def test_auto_poll_and_stop_join_worker(self):
        running, finish = Event(), Event()
        threads = set()

        def poll(params):
            threads.add(current_thread())
            if self.api.calls:
                running.set()
                finish.wait(timeout=3)
            return self.api(params)

        self.app = MonitorApp(poll)
        async with self.app.run_test() as pilot:
            await self.ready(pilot)
            self.assertTrue(await asyncio.to_thread(running.wait, 4))
            asyncio.get_running_loop().call_later(0.1, finish.set)
            await pilot.press("q")
        self.assertEqual(self.api.calls, [{"action": "status"}] * 2)
        self.assertEqual(len(threads), 1)
        self.assertFalse(any(thread.is_alive() for thread in threads))

    async def test_resize_keeps_controls_visible_and_market_selected(self):
        self.api.state["position"] = position()
        async with self.app.run_test(size=(132, 36)) as pilot:
            await self.ready(pilot)
            await pilot.press("down")
            for width, height in ((80, 24), (52, 20), (120, 32)):
                await pilot.resize_terminal(width, height)
                await pilot.pause()
                self.assertIn("1000x:BTC", self.label("detail"))
                self.assertGreaterEqual(self.app.table.size.height, 3)
                for button in self.app.query("#buttons Button"):
                    self.assertLessEqual(button.region.right, width)
                    self.assertLessEqual(button.region.bottom, height)
                    self.assertGreater(button.region.width, 6)
