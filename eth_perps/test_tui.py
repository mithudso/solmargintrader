"""Exercise the paper terminal with no daemon, database, network, or exchange."""

import asyncio
import unittest
from copy import deepcopy
from importlib.util import find_spec
from threading import Event, current_thread
from uuid import UUID

if find_spec("textual") is not None:
    from eth_perps.tui import Confirm, MonitorApp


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


class FakeMonitor:
    def __init__(self):
        self.state = sample()
        self.calls = []
        self.error = None

    @property
    def writes(self):
        return [row for row in self.calls if row["action"] != "status"]

    def __call__(self, params):
        self.calls.append(params)
        if self.error:
            raise self.error
        action = params["action"]
        if action == "auto":
            self.state["auto"] = params["enabled"]
        elif action == "refresh":
            self.state["refreshing"] = True
        elif action in ("trade", "close"):
            self.state["pending"] = True
        result = deepcopy(self.state)
        result["message"] = "" if action == "status" else "Accepted"
        return result


@unittest.skipUnless(find_spec("textual"), "Optional Textual dependency unavailable")
class PaperTerminalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.api = FakeMonitor()
        self.app = MonitorApp(self.api)

    def label(self, selector):
        return str(self.app.query_one("#" + selector).content)

    async def ready(self, pilot):
        await pilot.pause()
        await self.app.workers.wait_for_complete()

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
            self.api.error = ValueError("Order unavailable")
            await pilot.press("y")
            await self.ready(pilot)
            self.assertIn("Order unavailable", self.label("notice"))
            self.assertTrue(self.app.query_one("#long").disabled)
            self.api.error = None
            await pilot.press("r")
            await self.ready(pilot)
            self.assertFalse(self.app.query_one("#long").disabled)
            self.assertEqual(len(self.api.writes), 1)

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
