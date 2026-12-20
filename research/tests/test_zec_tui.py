"""Real Textual keyboard/mouse, background lifecycle and layout regressions."""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from textual.widgets import DataTable, Input, Select, Sparkline, Static, TextArea

from research.tests.test_zec_tui_model import original
from research.zec_tui import ConfigEditor, OracleWinnersApp, ShapeGuide, StrategyPicker
from research.zec_tui_chart import MarketChart
from research.zec_tui_metrics import IndicatorSession
from research.zec_tui_model import WorkingSet
from research.zec_tui_source import DataSession


class Client:
    def fetch(self, step, start, end):
        return {
            t: {
                "ts": t,
                "open": 100,
                "high": 102,
                "low": 99,
                "close": 100.5 + (t // step % 10) / 100,
                "volume": 10,
            }
            for t in range(start, end, step)
        }


class FixtureStream:
    def __init__(self, clock):
        self.clock = clock
        self.alive = False
        self.version = 0
        self.refreshes = 0
        self.price, self.high, self.low, self.volume = 100.6, 101.0, 100.0, 1.0
        self.connected = True

    def start(self):
        self.alive = True

    def update(self, price):
        self.price = price
        self.high = max(self.high, price)
        self.low = min(self.low, price)
        self.volume += 2
        self.version += 1

    def snapshot(self, interval):
        from research.zec_live import STEPS

        now = self.clock()
        return {
            "bar": {
                "ts": int(now // STEPS[interval]) * STEPS[interval],
                "open": 100.2,
                "high": self.high,
                "low": self.low,
                "close": self.price,
                "volume": self.volume,
            },
            "observed_at": now,
            "event_at": now,
            "connected": self.connected,
            "partial": True,
            "gap": False,
            "started_at": now - 1,
            "version": self.version,
            "reason": None if self.connected else "stream_disconnected",
        }

    def refresh(self):
        self.refreshes += 1

    def close(self, timeout=0.3):
        self.alive = False


class Interface(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.now = [100_005.0]
        self.settings = Path(self.directory.name) / "view.json"
        self.state = WorkingSet(
            [
                original(candidate="alpha"),
                original(candidate="beta"),
                original("5m", "five-minute"),
            ]
        )

    def app(self, loader=None, **kwargs):
        return OracleWinnersApp(
            self.state,
            settings_path=self.settings,
            data_loader=loader or DataSession(Client(), clock=lambda: self.now[0]),
            quote_loader=lambda r, c: {
                "quote": {"price": 100.5, "observed_at": self.now[0] - 1},
                "error": None,
            },
            signal_loader=lambda request, cancelled: {"assets": {}},
            clock=lambda: self.now[0],
            **kwargs,
        )

    async def ready(self, app, pilot):
        deadline = time.monotonic() + 5
        while app.current_frame is None:
            self.assertLess(time.monotonic(), deadline)
            await pilot.pause(0.04)
        await pilot.pause(0.05)

    async def indicators_ready(self, app, pilot, predicate=lambda frame: True):
        deadline = time.monotonic() + 5
        while app.indicator_frame is None or not predicate(app.indicator_frame):
            self.assertLess(time.monotonic(), deadline)
            await pilot.pause(0.04)
        await pilot.pause(0.05)

    async def test_streaming_numbers_change_without_barclose_or_strategy_recalculation(
        self,
    ):
        stream = FixtureStream(lambda: self.now[0])
        self.state.refresh = 300
        source = DataSession(Client(), clock=lambda: self.now[0])
        calls = []

        def loader(request, cancelled):
            calls.append(request)
            return source(request, cancelled)

        app = self.app(loader, stream=stream)
        async with app.run_test(size=(150, 52)) as pilot:
            await self.ready(app, pilot)
            await self.indicators_ready(app, pilot, lambda frame: frame["live"])
            before = {x["name"]: x["value"] for x in app.indicator_frame["indicators"]}
            swings = app.query_one("#swings", Static)
            closed = str(swings.content)
            self.assertIn("Coinbase ZEC/USD · 1m closes · 3 bp", closed)
            self.assertIn("Low $100.50000", closed)
            self.assertIn("Confirmed 01-02 03:45", closed)
            self.assertIn("Up leg · Forming high $100.55000", closed)
            frozen_rows = json.loads(json.dumps(app.current_frame["rows"]))
            stream.update(104)
            await self.indicators_ready(
                app,
                pilot,
                lambda frame: frame["live"] and frame["chart"][-1] == 104,
            )
            after = {x["name"]: x["value"] for x in app.indicator_frame["indicators"]}
            self.assertNotEqual(before["RSI 14"], after["RSI 14"])
            self.assertEqual(str(swings.content), closed)
            self.assertNotEqual(before["Balance of power"], after["Balance of power"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(app.current_frame["rows"], frozen_rows)
            self.assertIn(
                "LIVE", str(app.query_one("#indicator-clock", Static).content)
            )
            self.assertIn(
                "partial", str(app.query_one("#indicator-clock", Static).content)
            )
            chart = app.query_one("#price-chart", MarketChart)
            clock = app.query_one("#chart-clock", Static)
            self.assertIn(
                f"{len(chart.data) - 1} completed + 1 partial", str(clock.content)
            )
            self.assertIn("Forming starts", str(clock.content))
            self.assertEqual(
                chart.frame["times"][0],
                app.current_frame["details"]["chart_start"] + 60,
            )
            self.assertIn("96 plotted points", str(clock.tooltip))
            table = app.query_one("#indicators", DataTable)
            self.assertEqual(str(table.get_row("RSI 14")[1]), f"{after['RSI 14']:,.5f}")
        self.assertFalse(app.indicator_worker.alive)
        self.assertFalse(stream.alive)

    async def test_indicator_enter_and_mouse_click_toggle_actual_chart_series(self):
        stream = FixtureStream(lambda: self.now[0])
        app = self.app(stream=stream)
        async with app.run_test(size=(150, 52)) as pilot:
            await self.ready(app, pilot)
            await self.indicators_ready(app, pilot)
            table = app.query_one("#indicators", DataTable)
            names = [x["name"] for x in app.indicator_frame["indicators"]]
            table.focus()
            table.move_cursor(row=names.index("RSI 14"))
            await pilot.press("enter")
            chart = app.query_one("#price-chart", MarketChart)
            self.assertEqual(chart.selected_indicator, "RSI 14")
            self.assertEqual(
                chart.frame["series"]["RSI 14"][-1],
                next(
                    x["value"]
                    for x in app.indicator_frame["indicators"]
                    if x["name"] == "RSI 14"
                ),
            )
            await pilot.press("enter")
            self.assertIsNone(chart.selected_indicator)
            await pilot.click("#indicators", offset=(5, 2))
            self.assertIsNotNone(app.selected_indicator)
            self.assertEqual(chart.selected_indicator, app.selected_indicator)
            await pilot.click("#indicators", offset=(5, 2))
            self.assertIsNone(app.selected_indicator)

    async def test_refresh_now_button_forces_candles_quote_stream_and_indicators(self):
        stream = FixtureStream(lambda: self.now[0])
        self.state.refresh = 300

        class CountingClient(Client):
            calls = 0

            def fetch(self, *args):
                self.calls += 1
                return super().fetch(*args)

        client = CountingClient()
        app = self.app(DataSession(client, clock=lambda: self.now[0]), stream=stream)
        async with app.run_test(size=(150, 52)) as pilot:
            await self.ready(app, pilot)
            await self.indicators_ready(app, pilot)
            before, quote_generation = client.calls, app.quote_worker.generation
            context = app.indicator_context()
            await pilot.click("#refresh-now")
            deadline = time.monotonic() + 5
            while client.calls == before or app.data_worker.busy:
                self.assertLess(time.monotonic(), deadline)
                await pilot.pause(0.04)
            await self.indicators_ready(app, pilot)
            self.assertGreater(client.calls, before)
            self.assertGreater(app.quote_worker.generation, quote_generation)
            self.assertEqual(stream.refreshes, 1)
            self.assertNotEqual(app.indicator_context(), context)
            self.assertEqual(app.indicator_frame["context"], app.indicator_context())

    async def test_repeated_refresh_during_busy_bootstrap_coalesces_one_successor(self):
        entered, release = threading.Event(), threading.Event()
        source = DataSession(Client(), clock=lambda: self.now[0])
        calls, cancellation = [], []

        def blocked(request, cancelled):
            calls.append(request.get("force"))
            if len(calls) == 1:
                entered.set()
                if not release.wait(3):
                    raise TimeoutError("test release did not arrive")
                cancellation.append(cancelled())
            return source(request, cancelled)

        self.addCleanup(release.set)
        stream = FixtureStream(lambda: self.now[0])
        app = self.app(blocked, stream=stream)
        async with app.run_test(size=(150, 52)) as pilot:
            await pilot.pause(0.05)
            self.assertTrue(entered.is_set())
            await pilot.click("#refresh-now")
            for _ in range(4):
                app.action_refresh_now()
            self.assertEqual(calls, [False])
            release.set()
            deadline = time.monotonic() + 5
            while len(calls) < 2 or app.data_worker.busy:
                self.assertLess(time.monotonic(), deadline)
                await pilot.pause(0.04)
            self.assertEqual(calls, [False, True])
            self.assertEqual(cancellation, [False])
            self.assertEqual(stream.refreshes, 5)
            await self.indicators_ready(app, pilot)

    async def test_ten_minute_two_bar_check_retains_one_day_qualification(self):
        self.state.interval = "10m"
        app = self.app()
        async with app.run_test(size=(150, 52)) as pilot:
            await self.ready(app, pilot)
            await self.indicators_ready(app, pilot)
            text = str(app.query_one("#two-bar", Static).content)
            explanation = str(app.query_one("#two-bar", Static).tooltip)
            self.assertIn("UU", text)
            self.assertIn("19/24 = 79.2%", text)
            self.assertIn("NOT LIVE ODDS", text)
            self.assertIn("ONE CAPTURED DAY", explanation)
            self.assertIn("not live probability", explanation)

    async def test_disconnected_stream_falls_back_and_expired_check_is_labelled(self):
        stream = FixtureStream(lambda: self.now[0])
        self.state.refresh = 300
        hold = [False]
        source = DataSession(Client(), clock=lambda: self.now[0])

        def loader(request, cancelled):
            while hold[0] and not cancelled():
                time.sleep(0.005)
            return source(request, cancelled)

        app = self.app(loader, stream=stream)
        async with app.run_test(size=(150, 52)) as pilot:
            await self.ready(app, pilot)
            await self.indicators_ready(app, pilot, lambda frame: frame["live"])
            stream.connected = False
            stream.version += 1
            await self.indicators_ready(app, pilot, lambda frame: not frame["live"])
            self.assertIn(
                "stream_disconnected",
                str(app.query_one("#indicator-clock", Static).content),
            )
            hold[0] = True
            self.now[0] += 120
            app.paint()
            self.assertIn("stale", str(app.query_one("#swings", Static).content))
            self.assertNotIn("Confirmed", str(app.query_one("#swings", Static).content))
            await self.indicators_ready(app, pilot, lambda frame: frame.get("stale"))
            self.assertIn(
                "STALE / EXPIRED", str(app.query_one("#two-bar", Static).content)
            )

    async def test_slow_refresh_fetches_new_completed_bar_and_resumes_live_values(self):
        self.state.refresh = 300
        stream = FixtureStream(lambda: self.now[0])

        class CountingClient(Client):
            calls = 0

            def fetch(self, *args):
                self.calls += 1
                return super().fetch(*args)

        client = CountingClient()
        app = self.app(DataSession(client, clock=lambda: self.now[0]), stream=stream)
        async with app.run_test(size=(150, 52)) as pilot:
            await self.ready(app, pilot)
            await self.indicators_ready(app, pilot, lambda frame: frame["live"])
            old_end, calls = app.current_frame["end"], client.calls
            self.assertLessEqual(app.data_refresh_delay(), 60)
            self.now[0] = old_end + 64
            stream.update(104)
            deadline = time.monotonic() + 5
            while app.current_frame.get("end") == old_end or app.data_worker.busy:
                self.assertLess(time.monotonic(), deadline)
                await pilot.pause(0.04)
            await self.indicators_ready(
                app, pilot, lambda frame: frame["live"] and frame["end"] == old_end + 60
            )
            self.assertGreater(client.calls, calls)
            self.assertIn(old_end, app.current_frame["market_rows"])
            self.assertEqual(
                app.current_frame["market_rows"][old_end]["close"],
                100.5 + (old_end // 60 % 10) / 100,
            )
            self.assertEqual(app.indicator_frame["chart"][-1], 104)
            self.assertEqual(self.state.refresh, 300)

    async def test_window_change_cancels_old_indicator_history_before_it_can_paint(
        self,
    ):
        entered, cancelled_seen = threading.Event(), threading.Event()
        metrics = IndicatorSession(clock=lambda: self.now[0])

        def slow(request, cancelled):
            if request["interval"] == "1m" and not entered.is_set():
                entered.set()
                while not cancelled():
                    time.sleep(0.005)
                cancelled_seen.set()
            return metrics(request, cancelled)

        stream = FixtureStream(lambda: self.now[0])
        app = self.app(stream=stream, indicator_loader=slow)
        async with app.run_test(size=(150, 52)) as pilot:
            await self.ready(app, pilot)
            deadline = time.monotonic() + 5
            while not entered.is_set():
                self.assertLess(time.monotonic(), deadline)
                await pilot.pause(0.04)
            app.query_one("#timeframe", Select).value = "5m"
            await self.indicators_ready(
                app, pilot, lambda frame: frame["interval"] == "5m"
            )
            self.assertTrue(cancelled_seen.is_set())
            self.assertEqual(app.indicator_frame["context"], app.indicator_context())
            self.assertEqual(
                app.query_one("#price-chart", MarketChart).frame["interval"], "5m"
            )

    async def test_initial_view_has_shape_numeric_right_panel_and_focused_rows(self):
        app = self.app()
        async with app.run_test(size=(140, 44)) as pilot:
            await self.ready(app, pilot)
            self.assertEqual(app.query_one("#watchlist", DataTable).row_count, 2)
            indicators = app.query_one("#indicators", DataTable)
            self.assertGreater(indicators.row_count, 15)
            self.assertIn("Balance of power", str(indicators.get_row_at(0)[0]))
            self.assertIn(
                "observed 48-bar range", str(app.query_one("#shape", Static).content)
            )
            self.assertGreater(
                app.query_one("#right").region.x, app.query_one("#left").region.x
            )
            self.assertTrue(app.query_one("#choose-strategies").region.width > 0)
        self.assertFalse(app.data_worker.alive)
        self.assertFalse(app.quote_worker.alive)

    async def test_time_window_dropdown_changes_rows_and_horizon(self):
        app = self.app()
        async with app.run_test(size=(130, 44)) as pilot:
            await self.ready(app, pilot)
            await pilot.click("#timeframe")
            await pilot.press("down", "enter")
            await pilot.pause(0.15)
            await self.ready(app, pilot)
            self.assertEqual(self.state.interval, "5m")
            self.assertEqual(app.query_one("#watchlist", DataTable).row_count, 1)
            self.assertEqual(app.current_frame["rows"][0]["horizon_seconds"], 300)
            self.assertEqual(self.state.refresh, 10)

    async def test_shape_guide_opens_by_button_updates_and_clears_on_failure(self):
        app = self.app()
        async with app.run_test(size=(140, 44)) as pilot:
            await self.ready(app, pilot)
            before = [dict(r) for r in app.current_frame["rows"]]
            await pilot.click("#show-shape-guide")
            await pilot.pause(0.1)
            self.assertIsInstance(app.screen, ShapeGuide)
            content = str(app.screen.query_one("#shape-guide-body", Static).content)
            self.assertIn("ACTUAL OBSERVED CLOSES", content)
            self.assertIn("WHAT TO WATCH NEXT", content)
            app.current_frame["details"]["shape"]["shape"] = "compression"
            app.paint()
            self.assertIn(
                "Narrowing range",
                str(app.screen.query_one("#shape-guide-body", Static).content),
            )
            self.assertEqual(app.current_frame["rows"], before)
            app.current_frame = {"interval": "1m", "rows": [], "error": "source_failed"}
            app.paint()
            content = str(app.screen.query_one("#shape-guide-body", Static).content)
            self.assertIn("Shape unavailable", content)
            self.assertNotIn("ACTUAL OBSERVED CLOSES", content)
            await pilot.press("escape")
            self.assertNotIsInstance(app.screen, ShapeGuide)

    async def test_shape_guide_accepts_updates_during_mount_and_after_unmount(self):
        app = self.app()
        async with app.run_test(size=(140, 44)) as pilot:
            await self.ready(app, pilot)
            guide = ShapeGuide(None, "1m")
            guide.update_details(app.current_frame["details"], "5m")
            self.assertEqual(guide.interval, "5m")
            app.push_screen(guide)
            await pilot.pause(0.1)
            self.assertIs(app.screen, guide)
            self.assertIn(
                "ACTUAL OBSERVED CLOSES",
                str(guide.query_one("#shape-guide-body", Static).content),
            )
            await pilot.press("escape")
            await pilot.pause(0.1)
            self.assertIsNot(app.screen, guide)
            self.assertIsNone(guide._body)
            guide.update_details(None, "10m")
            self.assertEqual(guide.interval, "10m")

    async def test_shape_help_keyboard_and_scroll_are_usable_in_small_terminal(self):
        app = self.app()
        async with app.run_test(size=(80, 28)) as pilot:
            await self.ready(app, pilot)
            await pilot.press("h")
            await pilot.pause(0.1)
            self.assertIsInstance(app.screen, ShapeGuide)
            scroll = app.screen.query_one("#shape-guide-scroll")
            self.assertTrue(scroll.has_focus)
            self.assertGreater(scroll.max_scroll_y, 0)
            await pilot.press("end")
            await pilot.pause(0.1)
            self.assertGreater(scroll.scroll_y, 0)
            button = app.screen.query_one("#close-shape-guide")
            self.assertGreater(button.region.width, 0)
            self.assertLessEqual(button.region.bottom, 28)
            await pilot.click("#close-shape-guide")
            await pilot.pause(0.1)
            self.assertNotIsInstance(app.screen, ShapeGuide)

    async def test_picker_search_clear_and_keyboard_toggle_preserve_other_windows(self):
        app = self.app()
        async with app.run_test(size=(130, 44)) as pilot:
            await self.ready(app, pilot)
            await pilot.click("#choose-strategies")
            await pilot.pause(0.1)
            self.assertIsInstance(app.screen, StrategyPicker)
            app.screen.query_one("#strategy-search", Input).value = "beta"
            await pilot.pause(0.1)
            self.assertEqual(
                app.screen.query_one("#strategy-options", DataTable).row_count, 1
            )
            await pilot.click("#clear-visible")
            await pilot.click("#apply-selection")
            await pilot.pause(0.1)
            self.assertIn("5m:five-minute:baseline", self.state.selected)
            self.assertIn("1m:alpha:baseline", self.state.selected)
            self.assertNotIn("1m:beta:baseline", self.state.selected)
            await self.ready(app, pilot)
            self.assertEqual(app.query_one("#watchlist", DataTable).row_count, 1)
            await pilot.click("#choose-strategies")
            await pilot.pause(0.1)
            options = app.screen.query_one("#strategy-options", DataTable)
            options.focus()
            options.move_cursor(row=1)
            await pilot.press("space")
            await pilot.click("#apply-selection")
            self.assertIn("1m:beta:baseline", self.state.selected)

    async def test_editor_validates_and_marks_variant_without_inherited_return(self):
        app = self.app()
        async with app.run_test(size=(130, 44)) as pilot:
            await self.ready(app, pilot)
            identity = app.focused_key
            await pilot.click("#edit-focused")
            await pilot.pause(0.1)
            self.assertIsInstance(app.screen, ConfigEditor)
            editor = app.screen.query_one("#config-json", TextArea)
            editor.load_text("{invalid")
            await pilot.click("#apply-config")
            self.assertIsInstance(app.screen, ConfigEditor)
            self.assertFalse(self.state.overrides)
            cfg = self.state.editor_config(identity)
            cfg["members"][0]["params"]["period"] = 5
            editor.load_text(json.dumps(cfg))
            await pilot.pause(
                0.3
            )  # Let the previous invalid-click button effect finish.
            await pilot.click("#apply-config")
            await pilot.pause(0.1)
            await self.ready(app, pilot)
            row = self.state.effective(identity)
            self.assertTrue(row["edited"])
            self.assertEqual(row["historical"], {})
            self.assertIn(
                "UNTESTED", str(app.query_one("#focus-detail", Static).content)
            )
            table = app.query_one("#watchlist", DataTable)
            self.assertEqual(table.get_row(identity)[3], "—")
            await pilot.click("#reset-focused")
            self.assertFalse(self.state.overrides)

    async def test_refresh_controls_and_private_save_keep_window_identity(self):
        app = self.app()
        async with app.run_test(size=(130, 44)) as pilot:
            await self.ready(app, pilot)
            await pilot.click("#faster")
            self.assertEqual(self.state.refresh, 9)
            await pilot.click("#slower")
            self.assertEqual(self.state.refresh, 10)
            app.query_one("#refresh-seconds", Input).value = "2"
            await pilot.click("#apply-refresh")
            self.assertEqual(self.state.refresh, 2)
            self.assertEqual(self.state.interval, "1m")
            await pilot.click("#save-view")
            loaded = WorkingSet(list(self.state.originals.values()))
            loaded.load(self.settings)
            self.assertEqual(loaded.refresh, 2)

    async def test_unfocused_three_digit_refresh_fits_visible_narrow_input(self):
        # A saved float initializes as "300.0"; applying it formats as "300".
        # Check actual cropped render strips in both unfocused states.
        self.state.refresh = 300.0
        app = self.app()
        async with app.run_test(size=(90, 40)) as pilot:
            await self.ready(app, pilot)
            field = app.query_one("#refresh-seconds", Input)
            self.assertFalse(field.has_focus)
            visible = (
                field.render_line(0).crop(0, field.scrollable_content_region.width).text
            )
            self.assertIn("300.0", visible)
            field.focus()
            field.value = "300"
            await pilot.click("#apply-refresh")
            await pilot.pause(0.1)
            self.assertFalse(field.has_focus)
            visible = (
                field.render_line(0).crop(0, field.scrollable_content_region.width).text
            )
            self.assertIn("300", visible)
            self.assertEqual(self.state.refresh, 300)

    async def test_modal_escape_and_navigation_stay_responsive_during_slow_loader(self):
        started = threading.Event()

        def slow(request, cancelled):
            started.set()
            while not cancelled():
                time.sleep(0.01)
            return {}

        app = self.app(slow)
        async with app.run_test(size=(130, 44)) as pilot:
            await pilot.pause(0.1)
            self.assertTrue(started.is_set())
            await pilot.click("#choose-strategies")
            await pilot.press("escape")
            await pilot.click("#slower")
            self.assertEqual(self.state.refresh, 11)
        self.assertFalse(app.data_worker.alive)
        self.assertFalse(app.quote_worker.alive)

    async def test_fast_refresh_does_not_discard_each_completed_slow_result(self):
        source = DataSession(Client(), clock=lambda: self.now[0])

        def slow(request, cancelled):
            time.sleep(0.12)
            return source(request, cancelled)

        self.state.refresh = 0.2
        app = self.app(slow)
        async with app.run_test(size=(130, 44)) as pilot:
            await self.ready(app, pilot)
            self.assertIsNotNone(app.current_frame["details"])
            await pilot.pause(0.6)
            self.assertGreater(app.data_worker.generation, 1)
            self.assertIsNotNone(app.current_frame)

    async def test_queued_poll_after_child_detach_before_app_unmount_is_inert(self):
        app = self.app()
        async with app.run_test(size=(130, 44)) as pilot:
            await self.ready(app, pilot)
            app._poll_timer.pause()
            # Textual 8.2.8 _shutdown marks the pump stopped before awaiting
            # child closure, and only then dispatches the app's Unmount event.
            app._running = False
            await app.screen.remove_children()
            self.assertFalse(app._display_stopping)
            self.assertFalse(app.query("#market"))
            app.poll_workers()  # Reproduce an already queued timer callback.
            app.paint()  # Other already queued rendering must also be inert.
            app.request_data(clear=True)
            self.assertTrue(app._display_stopping)
        self.assertFalse(app.data_worker.alive)
        self.assertFalse(app.quote_worker.alive)

    async def test_public_exit_stops_display_before_child_unmount(self):
        app = self.app()
        async with app.run_test(size=(130, 44)) as pilot:
            await self.ready(app, pilot)
            market = app.query_one("#market", Static)
            app.exit()
            self.assertTrue(app._display_stopping)
            # is_attached becomes false as soon as App.exit sets its flag,
            # even though the child still has its DOM parent at this point.
            self.assertIs(market.parent, app.screen)
            app.poll_workers()
        self.assertFalse(app.data_worker.alive)
        self.assertFalse(app.quote_worker.alive)

    async def test_worker_failure_clears_all_previous_indicator_and_chart_labels(self):
        source = DataSession(Client(), clock=lambda: self.now[0])
        fail = [False]

        def loader(request, cancelled):
            if fail[0]:
                raise ValueError("private source text")
            return source(request, cancelled)

        app = self.app(loader)
        async with app.run_test(size=(130, 44)) as pilot:
            await self.ready(app, pilot)
            self.assertGreater(app.query_one("#indicators", DataTable).row_count, 0)
            fail[0] = True
            app.action_refresh_now()
            deadline = time.monotonic() + 5
            while not app.current_frame.get("error"):
                self.assertLess(time.monotonic(), deadline)
                await pilot.pause(0.05)
            self.assertEqual(app.query_one("#indicators", DataTable).row_count, 0)
            self.assertIn(
                "unavailable", str(app.query_one("#indicator-clock", Static).content)
            )
            self.assertIn(
                "unavailable", str(app.query_one("#chart-clock", Static).content)
            )
            self.assertFalse(app.query_one("#price-chart", Sparkline).data)
            self.assertIn("unavailable", str(app.query_one("#swings", Static).content))

    async def test_indicator_cursor_survives_live_painting(self):
        app = self.app()
        async with app.run_test(size=(130, 40)) as pilot:
            await self.ready(app, pilot)
            table = app.query_one("#indicators", DataTable)
            table.focus()
            table.move_cursor(row=18)
            await pilot.pause(0.6)
            self.assertEqual(table.cursor_row, 18)

    async def test_narrow_terminal_and_chart_window_remain_usable(self):
        app = self.app()
        async with app.run_test(size=(80, 28)) as pilot:
            await self.ready(app, pilot)
            self.assertTrue(app.has_class("compact"))
            self.assertGreater(app.query_one("#choose-strategies").region.width, 0)
            app.query_one("#lookback", Select).value = 48
            await pilot.pause(0.1)
            await self.ready(app, pilot)
            self.assertEqual(len(app.current_frame["details"]["chart"]), 48)
            await pilot.click("#choose-strategies")
            await pilot.press("escape")


if __name__ == "__main__":
    unittest.main()
