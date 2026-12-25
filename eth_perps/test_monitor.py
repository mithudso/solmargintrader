"""Paper monitor integration against a disposable ledger and synthetic marks."""

import json
import runpy
import tempfile
import unittest
from concurrent.futures import Future
from math import nextafter
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from eth_perps import bars, console, monitor, rotation, venues
from eth_perps import monitor_study as study
from eth_perps import study as daily_study
from eth_perps.test_market import START, quote
from eth_perps.test_ranking import fixture
from eth_perps.test_study import example
from eth_perps.test_study import result as daily_result

SPEC = venues._spec("JLP", "ETH")
KEY = SPEC["market"]
YOLO = venues._spec("1000x", "ETH", address="A" * 32, feed=2)


def classic(seconds=0, price=2000):
    return dict(
        venues._identity(YOLO),
        tradable=True,
        price=price,
        at=START + seconds,
        samples=[],
        min_margin=5000000,
        room={"long": 10000000000, "short": 10000000000},
        terms={
            "close_fee_ppm": 100,
            "max_win_multiple": 30,
            "fee_brackets": [[None, 30000]],
            "max_hold_s": 86400,
            "buffer_bps": 2,
        },
    )


def jlp(seconds=0, price=2000):
    return dict(quote(seconds, price), **venues._identity(SPEC), tradable=True)


def result(snap, net=1):
    bar = bars.Bar((START // 60 - 1) * 60, 2000, 2000, 2000, 2000, 0)
    return {
        "tested_at": START,
        "rows": [bar],
        "interval": 60,
        "schedule": study.schedule(snap),
        "details": [
            {"id": "trend", "trades": 1, "net": net, "active": True, "side": "short"}
        ],
    }


def command(action, **fields):
    return dict(action=action, request_id=str(uuid4()), confirm=True, **fields)


class MonitorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "paper.db"
        rotation.initialize(self.path)
        self.clock = self.enterContext(patch("time.time", return_value=START))
        self.quote = self.enterContext(
            patch.object(venues, "quote", return_value=jlp())
        )
        self.db = console.connect(self.path, True)
        self.addCleanup(self.db.close)
        with self.db:
            console.setup(self.db, rotation.VERSION)
        self.board = monitor.Board(None)
        self.board.generation = 1
        self.board.catalog = {KEY: SPEC, YOLO["market"]: YOLO}
        self.board.quotes = {KEY: jlp(), YOLO["market"]: classic()}
        self.board.publish(self.db, START, 0)

    def get(self, params=None):
        return console.request(params or {"action": "status"}, path=self.path)

    def tick(self):
        return monitor.transact(
            self.db,
            self.board.catalog,
            self.board.quotes,
            self.board.tests,
            allow_auto=True,
        )

    def test_single_writer_and_persistent_pause(self):
        with (
            monitor.owner(self.path),
            self.assertRaises(BlockingIOError),
            monitor.owner(self.path),
        ):
            self.fail()
        self.get(command("auto", enabled=False))
        with self.db:
            console.setup(self.db, rotation.VERSION)
        self.assertFalse(self.get()["auto"])
        with self.assertRaises(ValueError):
            rotation.poll(self.path)

    def test_read_exact_classic_signal_with_no_paper_side_effects(self):
        key = YOLO["market"]
        test = self.board.tests[key] = result(classic(), net=-1)
        rule = test["details"][0]
        rule.update(id="1m.trend.short", entry="Trend")
        test["details"].append(dict(rule, id="leader", net=42))
        self.board.publish(self.db, START, 1)
        before = self.get()
        request = {"action": "signal", "market": key, "strategy": rule["id"]}
        signal = self.get(request)
        self.assertEqual(signal["id"], rule["id"])
        self.assertEqual(signal["entry"], "Trend")
        self.assertEqual(signal["feed"], 2)
        self.assertEqual(signal["address"], YOLO["address"])
        self.assertEqual(signal["terms"], classic()["terms"])
        self.assertTrue(signal["eligible"])
        self.assertNotIn("entryWait", signal)
        self.assertNotIn("entryClose", signal)
        self.assertNotIn("maxBasis", signal)
        self.assertEqual(signal["hold"], 300)
        self.assertEqual(signal["side"], "short")
        self.assertEqual(before, self.get())
        self.assertNotIn("live", rule)
        for override in (
            {"strategy": "missing"},
            {"market": KEY},
            {"price": 1},
            {"confirm": True},
            {"strategy": None},
            {"market": "ETH"},
        ):
            with self.assertRaises(console.Refusal):
                self.get({**request, **override})
        rule.update(net=100, active=False)
        self.board.publish(self.db, START, 1)
        self.assertFalse(self.get(request)["eligible"])
        self.assertEqual(self.get(request)["entryWait"], "signal")
        self.assertEqual(self.get(request)["planId"], signal["planId"])
        rule.update(side="long")
        self.board.publish(self.db, START, 1)
        self.assertNotEqual(self.get(request)["planId"], signal["planId"])
        test["details"].append(dict(rule))
        self.board.publish(self.db, START, 1)
        with self.assertRaises(console.Refusal):
            self.get(request)

    def test_signal_expires_on_bar_change_or_stale_quote(self):
        test = self.board.tests[YOLO["market"]] = result(classic())
        test["details"][0]["entry"] = "Trend"
        request = {"action": "signal", "market": YOLO["market"], "strategy": "trend"}
        self.board.publish(self.db, START, 1)
        self.assertTrue(self.get(request)["eligible"])
        self.clock.return_value = START + 11
        self.assertTrue(self.get(request)["eligible"])
        self.clock.return_value = START + 12
        with self.assertRaises(console.Refusal):
            self.get(request)
        self.assertFalse(monitor.fresh(YOLO, classic(), START + 12))
        self.clock.return_value = START + 13
        with self.assertRaises(console.Refusal):
            self.get(request)
        self.clock.return_value = START + 60
        self.board.quotes[YOLO["market"]] = classic(60)
        self.board.publish(self.db, START + 60, 1)
        with self.assertRaises(console.Refusal):
            self.get(request)

    def test_daily_signal_checks_entry_and_preserves_exits(self):
        _, rows, _, snap = fixture("ETH")
        tagged = dict(snap, **venues._identity(SPEC), tradable=True)
        record = dict(example("rotation.breakout"), alias=None, current=1)
        data = dict(daily_result(record), schedule=study.schedule(tagged))
        with (
            patch.object(study.suite, "history", return_value={"ETH": rows}),
            patch.object(study.selection, "_studies", return_value={"ETH": data}),
        ):
            self.board.tests = study.daily(False)
        self.board.quotes[KEY] = tagged
        self.board.publish(self.db, START, 1)
        request = {"action": "signal", "market": KEY, "strategy": record["id"]}
        signal = self.get(request)
        self.assertTrue(signal["eligible"])
        self.assertEqual(signal["entry"], record["best"]["entry"])
        self.assertEqual(
            (signal["hold"], signal["on_flat"], signal["current"]), (259200, True, 1)
        )
        for change, reason in (
            ({"price": rows[-2].high}, "breakout"),
            ({"price": tagged["price"] * 1.02}, "basis"),
            ({"price": tagged["price"] * 0.98}, "basis"),
            ({"long_borrow_bps": 100}, "terms"),
        ):
            self.board.quotes[KEY] = {**tagged, **change}
            self.board.publish(self.db, START, 1)
            self.assertFalse(self.get(request)["eligible"])
            self.assertEqual(self.get(request)["entryWait"], reason)
            self.assertEqual(self.get(request)["planId"], signal["planId"])
        record["best"]["days"] = 6
        self.board.publish(self.db, START, 1)
        self.assertNotEqual(self.get(request)["planId"], signal["planId"])

    def test_historical_wins_are_descriptive_and_do_not_select_the_paper_plan(self):
        _, rows, _, snap = fixture("ETH")
        tagged = dict(snap, **venues._identity(SPEC), tradable=True)
        records = [
            dict(example(name), alias=None, current=1)
            for name in ("core.one", "core.two", "core.legacy")
        ]
        # Two positive closes, a scratch and a loss. Ignore stress results.
        records[0]["best"]["history"] = daily_study._metrics(
            [(i, net, -1, "time") for i, net in enumerate((30, 0, -10, 5))]
        )
        records[1]["best"]["history"].update(n=30, wins=30, net=10)
        records[2]["best"]["history"]["net"] = 1
        data = dict(daily_result(*records), schedule=study.schedule(tagged))
        with (
            patch.object(study.suite, "history", return_value={"ETH": rows}),
            patch.object(study.selection, "_studies", return_value={"ETH": data}),
        ):
            self.board.tests = study.daily(False)
        self.board.quotes[KEY] = tagged
        self.board.publish(self.db, START, 1)
        row = next(r for r in self.get()["markets"] if r["market"] == KEY)
        first, second, legacy = row["details"]
        self.assertEqual((first["net"], first["trades"], first["wins"]), (25, 4, 2))
        self.assertAlmostEqual(first["score"], 0.15003899)
        self.assertGreater(second["score"], first["score"])
        self.assertIsNone(legacy["wins"])
        self.assertIsNone(legacy["score"])
        self.assertEqual(row["approved"], 3)
        self.assertEqual(row["strategy"], first["id"])
        self.assertTrue(all(d["live"]["eligible"] for d in row["details"]))

    def test_wilson_score_requires_real_closed_trade_counts(self):
        self.assertEqual(study._history(-1, 1, 0)["score"], 0)
        self.assertAlmostEqual(study._history(1, 1, 1)["score"], 0.20654931)
        self.assertGreater(study._history(1, 80, 60)["score"], 0.6)
        self.assertIsNone(study._history(0, 0, 0)["score"])
        for count in (True, -1, 1.5, 3, None):
            with self.subTest(count=count):
                history = study._history(1, 2, count)
                self.assertIsNone(history["wins"])
                self.assertIsNone(history["score"])

    def test_jup_daily_entry_wait_follows_the_selected_plan(self):
        spec = venues._spec("GUM", "JUP", address="A" * 32)
        key = spec["market"]
        _, rows, _, snap = fixture("JUP")
        tagged = dict(snap, **venues._identity(spec), tradable=True)
        name = "tv.moving_average_hamming"
        record = dict(example(name), alias=None, current=1)
        record["best"].update(
            entry="New direction alone", stop=0.03, target=0.253, days=24, on_flat=False
        )
        data = dict(daily_result(record), schedule=study.schedule(tagged))
        with (
            patch.object(study.suite, "history", return_value={"JUP": rows}),
            patch.object(study.selection, "_studies", return_value={"JUP": data}),
        ):
            self.board.tests = study.daily(False)
        self.board.catalog = {key: spec}
        request = {"action": "signal", "market": key, "strategy": name}
        close = rows[-1].close
        plan_id = None
        # Replay, ranking and the selected strategy include both endpoints.
        for edge in (close * 0.99, close * 1.01):
            outside = 0 if edge < close else 2 * close
            for price, eligible in (
                (nextafter(edge, close), True),
                (edge, True),
                (nextafter(edge, outside), False),
            ):
                self.board.quotes[key] = dict(tagged, price=price)
                self.board.publish(self.db, START, 1)
                signal = self.get(request)
                plan_id = plan_id or signal["planId"]
                self.assertEqual(signal["planId"], plan_id)
                self.assertEqual(signal["entryClose"], close)
                self.assertEqual(signal["maxBasis"], 0.01)
                self.assertIs(signal["eligible"], eligible)
                self.assertEqual(self.get()["markets"][0]["signal"] == "long", eligible)
                if eligible:
                    self.assertNotIn("entryWait", signal)
                else:
                    self.assertEqual(signal["entryWait"], "basis")
        self.board.tests[key]["details"][0]["active"] = False
        self.board.publish(self.db, START, 1)
        inactive = self.get(request)
        self.assertFalse(inactive["eligible"])
        self.assertEqual(inactive["entryWait"], "signal")
        self.assertEqual(inactive["planId"], plan_id)
        self.assertNotIn("entryClose", inactive)
        self.assertNotIn("maxBasis", inactive)

    def test_market_and_bar_wait_before_signal_checks(self):
        test = result(classic())
        test["details"][0].update(entry="Trend", active=False)
        for ready, snap in ((False, None), (True, classic())):
            row = {"tradable": ready, "market": YOLO["market"]}
            study.attach_plans(row, YOLO, test, snap, START + 60)
            plan = row["details"][0]["live"]
            self.assertFalse(plan["eligible"])
            self.assertEqual(plan["entryWait"], "bar" if ready else "market")

    def test_validate_before_writing_and_replay_duplicate(self):
        before = self.get()["events"]
        for req in (
            {"action": "auto", "enabled": False},
            command("auto", enabled=1),
            command("trade", market=KEY, side="long", price=2),
            command("trade", market=KEY, side="long", live=True),
            command("trade", market="GUM:ETH", side="long"),
            command("unknown"),
        ):
            with self.assertRaises(console.Refusal):
                self.get(req)
        refresh = command("refresh")
        first = self.get(refresh)
        self.assertTrue(first["refreshing"])
        replay = self.get(refresh)
        self.assertEqual(replay["message"], first["message"])
        self.assertEqual(replay["events"], first["events"])
        self.assertEqual(
            first["events"],
            [{"kind": "control", "message": first["message"], "at": START}, *before],
        )
        self.assertEqual(monitor.control(self.db)["requested"], 2)
        with self.assertRaises(console.Refusal):
            self.get(dict(refresh, action="auto", enabled=False))
        self.clock.return_value += console.HEARTBEAT + 1
        self.assertFalse(self.get()["online"])
        with self.assertRaises(console.Refusal):
            self.get(command("auto", enabled=True))

    def test_open_pause_restart_mark_close_and_idempotency(self):
        self.get(command("auto", enabled=False))
        order = command("trade", market=KEY, side="long")
        self.assertTrue(self.get(order)["pending"])
        with self.assertRaises(console.Refusal):
            self.get(command("trade", market=KEY, side="short"))
        self.tick()
        p = self.get()["position"]
        self.assertEqual(
            (p["market"], p["leverage"], p["collateral_usd"]), (KEY, 10, 10)
        )
        self.assertFalse(self.get(order)["pending"])
        with self.db:
            console.setup(self.db, rotation.VERSION)
        with self.assertRaises(console.Refusal):
            self.get(command("close", market=KEY, opened=START - 1))
        self.clock.return_value += 10
        self.quote.return_value = jlp(10, 2020)
        self.tick()
        self.assertGreater(self.get()["position"]["net_usd"], p["net_usd"])
        self.get(command("close", market=KEY, opened=START))
        self.assertTrue(self.tick())
        view = self.get(order)
        self.assertIsNone(view["position"])
        self.assertEqual(view["trades"], 1)
        self.assertTrue(
            any(
                e["kind"] == "exit" and "manual" in e["message"] for e in view["events"]
            )
        )
        self.assertFalse(view["auto"])

    def test_failure_or_expiry_never_retries_a_request(self):
        for expired in (False, True):
            self.get(command("trade", market=KEY, side="short"))
            self.quote.side_effect = ValueError("bad quote")
            if expired:
                self.clock.return_value += console.TTL + 1
            self.tick()
            self.assertFalse(self.get()["pending"])
            self.assertIsNone(self.get()["position"])
        self.assertEqual(self.quote.call_count, 1)

    def test_legacy_open_position_is_preserved_while_upgrading(self):
        state = rotation._load(self.db)
        p = rotation.market.open_position("short", quote())
        p["signal_bar"] = START - 86400
        state.update(
            version="2.1.0",
            position=p,
            used={"ETH": p["signal_bar"]},
            next_stall=START + 1,
        )
        with self.db:
            self.db.execute("UPDATE portfolio SET data=?", (json.dumps(state),))
        self.get(command("auto", enabled=False))
        with patch.object(rotation.market, "snapshot", return_value=quote()):
            self.tick()
        current = rotation.status(self.path)
        self.assertEqual(current["version"], rotation.VERSION)
        self.assertEqual(current["position"]["opened"], START)
        self.assertEqual(self.get()["position"]["market"], KEY)
        self.assertFalse(current["live_enabled"])

    def test_auto_rechecks_permission_at_commit(self):
        self.board.tests[KEY] = result(jlp())

        def pause(_):
            self.get(command("auto", enabled=False))
            return jlp()

        self.quote.side_effect = pause
        self.tick()
        self.assertFalse(self.get()["auto"])
        self.assertIsNone(self.get()["position"])
        self.tick()
        self.quote.assert_called_once()

    def test_pending_manual_order_preempts_auto_during_quote_read(self):
        self.board.tests[KEY] = result(jlp())
        order = command("trade", market=KEY, side="long")

        def queue_manual(_):
            self.assertTrue(self.get(order)["pending"])
            return jlp()

        self.quote.side_effect = queue_manual
        self.tick()
        self.assertIsNone(self.get()["position"])
        self.assertTrue(self.get()["pending"])
        self.quote.side_effect = None
        self.tick()
        reply = self.get(order)
        self.assertFalse(reply["pending"])
        self.assertEqual(reply["position"]["side"], "long")
        self.assertEqual(reply["position"]["strategy"], "Manual")
        self.assertEqual(sum(e["kind"] == "entry" for e in reply["events"]), 1)

    def test_auto_rechecks_bar_and_quote_expiry_at_commit(self):
        key = YOLO["market"]
        self.board.tests[key] = result(classic())
        original = monitor._open

        def delayed_open(*args):
            position = original(*args)
            self.clock.return_value += delay
            return position

        for second, delay in ((0, 12), (59, 1)):
            with self.subTest(second=second):
                self.clock.return_value = START + second
                self.quote.return_value = self.board.quotes[key] = classic(second)
                with patch.object(
                    monitor, "_open", side_effect=delayed_open
                ) as opening:
                    self.tick()
                    opening.assert_called_once()
                state = rotation._load(self.db)
                self.assertIsNone(state["position"])
                self.assertNotIn(key, state["used"])

    def test_queued_manual_trade_never_follows_replacement_listing(self):
        key = YOLO["market"]
        for change in ({"address": "B" * 32}, {"feed": 3}):
            with self.subTest(change=change):
                trade = command("trade", market=key, side="short")
                self.assertTrue(self.get(trade)["pending"])
                self.board._catalog({key: dict(YOLO, **change)})
                self.quote.return_value = dict(classic(), **change)
                self.tick()
                replay = self.get(trade)
                self.assertFalse(replay["pending"])
                self.assertIsNone(replay["position"])
                self.assertIn("No entry", replay["message"])
                with self.assertRaises(console.Refusal):
                    self.get(dict(trade, side="long"))
        self.quote.assert_not_called()

    def test_manual_trade_fetches_a_new_price_even_if_snapshot_has_aged(self):
        api = runpy.run_path(console.__file__)
        self.assertEqual(api["MAX_AGE"], rotation.market.MAX_AGE)
        self.clock.return_value = START + 12
        for age, expected in ((12, False), (0, True)):
            with self.subTest(age=age):
                api["request"](
                    command("trade", market=KEY, side="long"), path=self.path
                )
                self.quote.return_value = jlp(12 - age, 2010)
                self.tick()
                self.assertEqual(bool(self.get()["position"]), expected)

    def test_legacy_unbound_request_is_consumed_without_an_entry(self):
        order = command("trade", market=YOLO["market"], side="short")
        with self.db:
            self.db.execute(
                "INSERT INTO paper_actions VALUES (?, ?, ?, NULL)",
                (order["request_id"], START, json.dumps(order, sort_keys=True)),
            )
        self.tick()
        self.quote.assert_not_called()
        replay = self.get(order)
        self.assertFalse(replay["pending"])
        self.assertIsNone(replay["position"])
        self.assertIn("No entry", replay["message"])

    def test_best_active_net_hold_liquidation_and_shared_results(self):
        self.board.tests = {
            KEY: result(jlp(), 0.1),
            YOLO["market"]: result(classic(), 2),
        }
        self.board.publish(self.db, START, 1)
        self.quote.return_value = classic()
        self.tick()
        view = self.get()
        self.assertEqual(view["position"]["market"], YOLO["market"])
        self.assertEqual(view["position"]["leverage"], 500)
        self.assertEqual(
            view["markets"][0]["details"][0]["portfolio"]["open_net"],
            view["position"]["net_usd"],
        )
        self.get(command("auto", enabled=False))
        self.get(command("close", market=YOLO["market"], opened=START))
        self.clock.return_value += 8
        self.quote.return_value = classic(8, 2002.5)
        self.assertFalse(self.tick())
        self.assertIsNotNone(self.get()["position"])
        self.clock.return_value += 1
        self.quote.return_value = classic(9, 2010)
        self.assertTrue(self.tick())  # liquidation during mandatory hold
        view = self.get()
        self.assertEqual(view["trades"], 1)
        detail = view["markets"][0]["details"][0]
        self.assertEqual(detail["portfolio"]["paper_trades"], 1)
        self.assertEqual(detail["portfolio"]["paper_net"], -10)
        self.assertNotIn("paper_trades", detail)
        self.assertEqual(detail["net"], 2)
        self.assertNotIn("open_net", detail)

    def test_losing_and_stale_results_and_changed_terms_cannot_open(self):
        self.board.tests[KEY] = result(jlp(), -1)
        self.tick()
        self.board.tests[KEY] = result(jlp())
        self.board.quotes[KEY] = dict(jlp(), long_borrow_bps=3)
        self.tick()
        self.board.quotes[KEY] = jlp(-15)
        self.tick()
        self.quote.assert_not_called()
        self.assertIsNone(self.get()["position"])

    def test_manual_classic_close_uses_observed_time_and_requires_fresh_request(self):
        self.get(command("trade", market=YOLO["market"], side="long"))
        self.quote.return_value = classic()
        self.tick()
        close = command("close", market=YOLO["market"], opened=START)
        self.get(close)
        self.clock.return_value = START + 15
        self.quote.return_value = classic(14)
        self.assertFalse(self.tick())
        self.assertIsNotNone(self.get()["position"])
        self.assertFalse(self.get(close)["pending"])
        self.quote.return_value = classic(15)
        self.assertFalse(self.tick())
        self.get(command("close", market=YOLO["market"], opened=START))
        self.assertTrue(self.tick())
        self.assertEqual(rotation.status(self.path)["last_exit"]["reason"], "manual")
        self.assertEqual(self.get()["trades"], 1)

    def test_manual_close_rechecks_mark_at_commit_without_losing_protection(self):
        self.get(command("trade", market=KEY, side="long"))
        self.tick()
        original = monitor.advance

        def delayed_close(*args):
            reason = original(*args)
            self.clock.return_value += rotation.market.MAX_AGE
            return reason

        with patch.object(monitor, "advance", side_effect=delayed_close):
            close = command("close", market=KEY, opened=START)
            self.get(close)
            self.assertFalse(self.tick())
            reply = self.get(close)
            self.assertEqual(reply["message"], "No close. Fresh mark unavailable.")
            self.assertFalse(reply["pending"])
            self.assertEqual(reply["position"]["opened"], START)
            self.assertEqual(reply["trades"], 0)

            # An observed stop is independent of the manual request.
            self.quote.return_value = jlp(rotation.market.MAX_AGE, 1900)
            self.get(command("close", market=KEY, opened=START))
            self.assertTrue(self.tick())
            self.assertEqual(rotation.status(self.path)["last_exit"]["reason"], "stop")
            self.assertEqual(self.get()["trades"], 1)

    def test_daily_entry_preserves_tagged_market_and_original_target(self):
        _, rows, _, snap = fixture("ETH")
        tagged = dict(snap, **venues._identity(SPEC), tradable=True)
        record = dict(example("core.daily", profit=0.01), alias=None)
        data = dict(daily_result(record), schedule=study.schedule(tagged))
        with (
            patch.object(study.suite, "history", return_value={"ETH": rows}),
            patch.object(study.selection, "_studies", return_value={"ETH": data}),
        ):
            self.board.tests = study.daily(False)
        self.board.quotes[KEY] = tagged
        self.quote.return_value = tagged
        self.tick()
        held = rotation.status(self.path)["position"]
        self.assertEqual(held["spec"], SPEC)
        self.assertEqual(held["plan"]["id"], "core.daily")
        self.assertEqual(held["plan"]["historical_net"], 0.01)
        self.assertEqual(held["plan"]["target"], 0.03)
        self.board.tests.clear()
        self.board.catalog.clear()
        self.get(command("auto", enabled=False))
        self.clock.return_value += 1
        self.quote.return_value = jlp(1, held["entry"] * 1.04)
        with patch.object(
            rotation.market, "snapshot", side_effect=AssertionError("lost venue tag")
        ):
            self.assertTrue(self.tick())
        self.quote.assert_called_with(SPEC)
        closed = rotation.status(self.path)["last_exit"]
        self.assertEqual(closed["reason"], "target")
        self.assertEqual(closed["market"], KEY)
        self.assertGreater(closed["net_usd"], 0)

    def test_reject_mismatched_feed_or_market_and_expired_quotes(self):
        for price in (True, None, float("inf"), float("nan"), 0):
            self.assertFalse(monitor.fresh(YOLO, classic(price=price), START))
        for snap in (dict(classic(), feed=1), jlp(), classic(-15)):
            with self.subTest(snap=snap):
                self.get(command("trade", market=YOLO["market"], side="long"))
                self.quote.return_value = snap
                self.tick()
                self.assertIsNone(self.get()["position"])
                self.assertFalse(self.get()["pending"])
        self.assertEqual(self.quote.call_count, 3)
        row = bars.Bar(START, 2000, 2006, 1999, 2006, 0)
        self.assertEqual(
            study._replay(
                YOLO,
                dict(classic(), feed=1),
                [row._replace(time=START - 60), row],
                60,
                [1],
                "long",
            ),
            (0, 0, 0),
        )
        self.assertIsNone(
            study.candidate(result(classic()), classic(60), START + 60)[0]
        )

    def test_catalog_change_invalidates_old_feed_and_inflight_tests(self):
        key = YOLO["market"]
        b = self.board
        b.tests[key] = result(classic())
        b.tests[key]["details"][0]["entry"] = "Trend"
        other = dict(YOLO, address="B" * 32, feed=3)
        for mismatch in (dict(YOLO, address=other["address"]), dict(YOLO, feed=3)):
            self.assertFalse(monitor.fresh(mismatch, classic(), START))
        b.catalog[key] = other
        b.publish(self.db, START, 1)
        row = next(m for m in self.get()["markets"] if m["market"] == key)
        self.assertFalse(row["tradable"])
        self.assertIsNone(row["price"])
        self.assertNotIn("feed", row)
        self.assertFalse(row["details"][0]["live"]["eligible"])
        b.catalog[key] = YOLO
        b.jobs = {key: Future(), "quotes": Future()}
        b._catalog({KEY: SPEC, key: other})
        self.assertNotIn(key, b.tests)
        self.assertNotIn(key, b.quotes)
        self.assertIn(KEY, b.quotes)
        self.assertEqual(b.rerun, {key, "quotes"})
        self.assertTrue(
            monitor.fresh(other, dict(classic(), feed=3, address="B" * 32), START)
        )

    def test_closed_market_keeps_quotes_without_retrying_until_reopen(self):
        key = YOLO["market"]
        closed = dict(YOLO, status="closed", tradable=False)
        b = self.board
        b.tests[key] = result(classic())
        b.errors[key] = "ValueError"
        old = b.jobs[key] = Future()
        b.refresh(1)
        b._catalog({key: closed})
        b.due["catalog"] = START + 300
        old.set_result(result(classic()))
        with patch.object(b, "submit") as submit:
            b.update(self.db)
            submit.assert_called_once_with("quotes", venues.quotes, {key: closed})
            b.quotes[key] = dict(classic(), tradable=False)
            b.publish(self.db, START, 1)
            view = self.get()
            self.assertFalse(view["refreshing"])
            self.assertIn("1 closed", view["progress"])
            self.assertNotIn("retrying", view["progress"])
            row = view["markets"][0]
            self.assertEqual(row["price"], 2000)
            self.assertEqual(row["status"], "closed")
            self.assertFalse(row["tradable"])
            self.assertEqual(row["details"], [])
            b._catalog({key: YOLO})
            b.update(self.db)
            submit.assert_called_with(key, study.intraday, YOLO)

    def test_inactive_daily_contract_does_not_count_as_a_data_failure(self):
        b = self.board
        b.errors["daily"] = "ValueError"
        b.refresh(1)
        b._catalog({KEY: dict(SPEC, status="inactive", tradable=False)})
        b.due["catalog"] = START + 300
        with patch.object(b, "submit") as submit:
            b.update(self.db)
            submit.assert_called_once_with("quotes", venues.quotes, b.catalog)
        view = self.get()
        self.assertIn("1 inactive", view["progress"])
        self.assertNotIn("retrying", view["progress"])
        self.assertFalse(view["refreshing"])
        b._catalog({KEY: SPEC})
        with patch.object(b, "submit") as submit:
            b.update(self.db)
            submit.assert_called_with("daily", study.daily, True)

    def test_pending_lookup_excludes_completed_request_history(self):
        with self.db:
            self.db.executemany(
                "INSERT INTO paper_actions VALUES (?, ?, ?, ?)",
                ((str(i), START, "{}", "done") for i in range(1000)),
            )
        self.assertIsNone(monitor.pending(self.db))
        trade = command("trade", market=KEY, side="short")
        self.assertTrue(self.get(trade)["pending"])
        self.assertEqual(monitor.pending(self.db)["id"], trade["request_id"])
        self.tick()
        self.assertFalse(self.get(trade)["pending"])
        self.assertIsNone(monitor.pending(self.db))

    def test_refresh_all_keeps_held_marking_and_progress(self):
        self.get(command("trade", market=KEY, side="short"))
        self.tick()
        self.get(command("refresh"))

        class Pool:
            def __init__(self):
                self.tasks = {}

            def submit(self, fn, *args):
                self.tasks[fn] = Future()
                return self.tasks[fn]

        pool = Pool()
        b = monitor.Board(pool)
        b.update(self.db)
        pool.tasks[venues.catalog].set_result(self.board.catalog)
        b.update(self.db)
        self.assertTrue(self.get()["refreshing"])
        self.clock.return_value += 1
        self.quote.return_value = jlp(1, 1900)
        self.tick()
        self.assertEqual(self.get()["position"]["price"], 1900)
        pool.tasks[venues.quotes].set_result(self.board.quotes)
        pool.tasks[study.intraday].set_result(result(classic()))
        pool.tasks[study.daily].set_result({KEY: result(jlp())})
        b.update(self.db)
        view = self.get()
        self.assertFalse(view["refreshing"])
        self.assertEqual(len(view["markets"]), 2)
        self.assertTrue(all(r["tests"] for r in view["markets"]))
        # A response to a request made before the close may still arrive.
        # Keep the UI responsive but wait for a new batch before ranking.
        b.due["quotes"] = 0
        b.update(self.db)
        old = pool.tasks[venues.quotes]
        b.after_exit()
        old.set_result(self.board.quotes)
        self.assertFalse(b.update(self.db))
        self.assertIsNot(old, pool.tasks[venues.quotes])
        pool.tasks[venues.quotes].set_result(self.board.quotes)
        self.assertTrue(b.update(self.db))

    def test_refresh_does_not_reuse_catalog_or_quotes_requested_before_it(self):
        b = self.board
        b.awaiting_quotes = False
        b.due = {"daily": START + 60, "quotes": START + 60, YOLO["market"]: START + 60}
        old = b.jobs["catalog"] = Future()
        old.set_result(self.board.catalog)
        self.get(command("refresh"))
        pool = self.enterContext(patch.object(b, "pool"))
        pool.submit.side_effect = lambda *_: Future()
        self.assertFalse(b.update(self.db))
        self.assertIn("catalog", b.jobs)
        b.jobs["catalog"].set_result({KEY: SPEC})
        self.assertFalse(b.update(self.db))
        self.assertEqual(list(b.catalog), [KEY])
        b.jobs["daily"].set_result({KEY: result(jlp())})
        self.assertFalse(b.update(self.db))
        self.assertIn(KEY, b.tests)
        b.jobs["quotes"].set_result({KEY: jlp()})
        self.assertTrue(b.update(self.db))

    def test_encode_results_before_taking_the_paper_writer_lock(self):
        self.board.tests = {KEY: result(jlp())}
        encode = rotation._json
        transactions = []

        def checked(value):
            transactions.append(self.db.in_transaction)
            return encode(value)

        with patch.object(rotation, "_json", side_effect=checked):
            self.board.publish(self.db, START, 1)
        self.assertTrue(transactions)
        self.assertFalse(any(transactions))
        row = next(r for r in self.get()["markets"] if r["market"] == KEY)
        self.assertEqual(row["leader"], "trend")

    def test_intraday_signal_cannot_skip_a_missing_entry_bar(self):
        for step, spec, snap in ((60, YOLO, classic()), (3600, SPEC, jlp())):
            for gap in (0, 3600):
                with self.subTest(step=step, gap=gap):
                    rows = [
                        bars.Bar(
                            START + i * step + (gap if i >= 22 else 0),
                            2000,
                            2001,
                            1999,
                            2000,
                            0,
                        )
                        for i in range(47)
                    ]
                    # The next close fills the target without another breakout.
                    rows[21] = rows[21]._replace(high=2131, close=2003)
                    rows[22] = rows[22]._replace(high=2130, close=2130)
                    self.quote.return_value = snap
                    with patch.object(venues, "history", return_value=(rows, step)):
                        tested = study.intraday(spec)
                    breakout = next(
                        d
                        for d in tested["details"]
                        if d["id"].endswith("breakout.long")
                    )
                    self.assertEqual(breakout["trades"], 0 if gap else 1)
                    self.assertEqual(breakout["net"] > 0, not gap)
                    self.assertEqual(breakout["wins"], 0 if gap else 1)
                    if gap:
                        self.assertIsNone(breakout["score"])
                    else:
                        self.assertAlmostEqual(breakout["score"], 0.20654931)

    def test_intraday_next_open_and_closed_trades_only(self):
        rows = [bars.Bar(START + i * 60, 2000, 2001, 1999, 2000, 0) for i in range(30)]
        rows[-1] = rows[-1]._replace(high=2006, close=2006)
        net, n, wins = study._replay(YOLO, classic(), rows, 60, [29, 30], "long")
        self.assertEqual(n, 1)
        self.assertEqual(wins, 1)
        self.assertGreater(net, 0)
        with patch.object(venues, "history", return_value=(rows, 60)):
            self.quote.return_value = classic()
            tested = study.intraday(YOLO)
        self.assertEqual(len(tested["details"]), 8)
        self.assertTrue(any(r["active"] for r in tested["details"]))

    def test_intraday_gap_fills_before_later_extremes_for_both_sides(self):
        bar = bars.Bar(START, 2000, 2000, 2000, 2000, 0)
        for side, sign in (("long", 1), ("short", -1)):
            p = venues.open_position(YOLO, side, classic())
            for move in (6, -2.5, 0):
                with self.subTest(side=side, move=move):
                    price = 2000 + sign * move
                    rows = [
                        bar._replace(time=START - 60),
                        bar,
                        bars.Bar(START + 60, price, 2100, 1900, 2000, 0),
                    ]
                    # A neutral open leaves the intrabar order unknown.
                    expected = (
                        venues.mark(YOLO, p, classic(60, price))["net_usd"]
                        if move
                        else -10
                    )
                    self.assertEqual(
                        study._replay(YOLO, classic(), rows, 60, [1], side),
                        (expected, 1, int(expected > 0)),
                    )

    def test_legacy_classic_holding_keeps_its_shorter_venue_limit(self):
        key = YOLO["market"]
        snap = classic()
        snap["terms"]["max_hold_s"] = 60
        held = monitor._open(YOLO, snap, "short", START)
        held["rules"]["hold"] = 300  # Older ledgers stored the strategy default.
        state = rotation._load(self.db)
        state.update(position=held, used={key: held["signal_bar"]})
        with self.db:
            self.db.execute("UPDATE portfolio SET data=?", (json.dumps(state),))
            console.setup(self.db, monitor.MONITOR_VERSION)
        self.clock.return_value = START + 30
        self.quote.return_value = classic(30)
        self.assertFalse(self.tick())
        self.assertTrue(self.get()["position"]["exit"].endswith("1m"))
        self.clock.return_value = START + 60
        self.quote.return_value = classic(60)
        self.assertTrue(self.tick())
        self.assertEqual(rotation._load(self.db)["last_exit"]["reason"], "time")

    def test_classic_shorter_venue_limit_governs_replay_signal_and_restart(self):
        key = YOLO["market"]
        snap = classic()
        snap["terms"]["max_hold_s"] = 60
        bar = bars.Bar(START, 2000, 2000, 2000, 2000, 0)
        rows = [
            bar._replace(time=START - 60),
            bar,
            bar._replace(time=START + 60, low=1994, close=1994),
        ]
        self.assertEqual(
            study._replay(YOLO, snap, rows, 60, [1], "short"), (-0.5, 1, 0)
        )
        self.board.quotes[key] = self.quote.return_value = snap
        test = self.board.tests[key] = result(snap)
        test["details"][0].update(entry="Trend")
        self.board.publish(self.db, START, 1)
        signal = self.get({"action": "signal", "market": key, "strategy": "trend"})
        self.assertEqual(signal["hold"], 60)
        self.tick()
        with self.db:
            console.setup(self.db, monitor.MONITOR_VERSION)
        self.assertTrue(self.get()["position"]["exit"].endswith("1m"))
        self.clock.return_value += 60
        self.quote.return_value = classic(60)  # A later increase cannot extend it.
        self.assertTrue(self.tick())
        self.assertEqual(rotation._load(self.db)["last_exit"]["reason"], "time")
        # The 90s price cannot be inferred from the full second minute.
        snap["terms"]["max_hold_s"] = 90
        self.assertEqual(study._replay(YOLO, snap, rows, 60, [1], "short"), (0, 0, 0))
