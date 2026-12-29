"""Restart-safe rotation on synthetic data. No real chart, funds or network."""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from eth_perps import gum, market, rotation
from eth_perps.test_market import START
from eth_perps.test_ranking import fixture


def tick(snap, seconds, ratio=1):
    return dict(snap, at=START + seconds, price=snap["price"] * ratio, samples=[])


def panel(seconds=0):
    rows, quotes, readings = {}, {}, {}
    for ticker, side, distance in (
        ("ETH", "long", 2),
        ("BTC", "short", 1),
        ("SOL", "long", 0.5),
    ):
        symbol, history, signal, snap = fixture(ticker, side, distance)
        rows[symbol] = history
        readings[symbol] = signal
        quotes[symbol] = tick(snap, seconds)
    for symbol in gum.SYMBOLS:
        _, history, signal, snap = fixture(symbol)
        rows[symbol] = history
        quotes[symbol] = tick(snap, seconds)
        readings[symbol] = dict(
            signal, side=None, qualified=False, reason="No fresh breakout"
        )
    return rows, quotes, readings


class RotationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "paper.db"
        rotation.initialize(self.path)
        self.clock = self.enterContext(
            patch.object(rotation.time, "time", return_value=START)
        )
        self.panel = self.enterContext(
            patch.object(rotation, "_panel", return_value=panel())
        )
        self.quote = self.enterContext(
            patch.object(
                market, "snapshot", side_effect=AssertionError("unexpected read")
            )
        )

    def entry(self):
        state = rotation.poll(self.path)
        self.assertEqual(state["position"]["symbol"], "ETH")
        self.assertEqual(state["position"]["collateral_usd"], 10)
        self.assertEqual(state["position"]["size_usd"], 100)
        self.assertEqual(state["position"]["leverage"], 10)
        for flag in ("live_enabled", "research_passed", "simulation_passed"):
            self.assertFalse(state[flag])
        self.assertEqual(state, rotation.status(self.path))
        return state

    def mark(self, symbol, seconds, ratio):
        self.clock.return_value = START + seconds
        self.quote.side_effect = None
        self.quote.return_value = tick(panel()[1][symbol], seconds, ratio)
        self.panel.return_value = panel(seconds)
        return rotation.poll(self.path)

    def test_locked_strategy_bracket_survives_restart_before_rescan(self):
        from eth_perps import selection, signals, study
        from eth_perps.test_study import example, result

        _, quotes, readings = self.panel.return_value
        # A single profitable close is sufficient even if stress loses money.
        row = example(profit=1.25)
        row["best"].update(
            entry=study.ENTRIES[0], evidence=signals._summary([(1.25, -0.8)])
        )
        row["best"]["history"].update(n=1, stress=-0.8)
        readings["ETH"].update(selection.signal(result(row), quotes["ETH"]))
        state = self.entry()
        self.assertEqual(state["position"]["plan"]["id"], "core.example")
        self.assertEqual(state["position"]["plan"]["entry"], study.ENTRIES[0])
        self.assertEqual(rotation.status(self.path)["position"]["plan"]["stop"], 0.015)
        output = io.StringIO()
        with redirect_stdout(output):
            rotation.report(state)
        self.assertIn("1/1", output.getvalue())
        self.assertIn("historical net $+1.25", output.getvalue())
        self.assertNotIn("training net", output.getvalue())
        state = self.mark("ETH", 5, 0.98)
        self.assertEqual(state["last_exit"]["reason"], "stop")
        self.assertEqual(state["position"]["symbol"], "BTC")

    def test_holds_one_position_then_reranks_others_and_never_reuses_signal(self):
        self.entry()
        self.assertEqual(self.mark("ETH", 5, 1)["trades"], 0)
        self.panel.assert_called_once()
        self.quote.assert_called_once_with("ETH")
        state = self.mark("ETH", 10, 0.96)
        self.assertEqual(state["last_exit"]["reason"], "stop")
        self.assertEqual(state["position"]["symbol"], "BTC")
        self.assertEqual(state["position"]["side"], "short")
        self.assertLess(state["net_usd"], 0)
        self.assertEqual(state["trades"], 1)
        self.assertEqual(state["scan"]["at"], START + 10)
        state = self.mark("BTC", 15, 0.70)
        self.assertEqual(state["last_exit"]["reason"], "target")
        self.assertEqual(state["position"]["symbol"], "SOL")
        state = self.mark("SOL", 20, 0.83)
        self.assertEqual(state["last_exit"]["reason"], "liquidation")
        self.assertEqual(state["trades"], 3)
        self.assertEqual(state["phase"], "waiting")
        self.assertEqual(self.panel.call_count, 4)
        self.assertGreater(state["drawdown_usd"], 10)
        with closing(sqlite3.connect(self.path)) as db:
            kinds = [r[0] for r in db.execute("SELECT kind FROM events ORDER BY id")]
        self.assertEqual(kinds, ["review", "entry", "exit"] * 3 + ["review"])

    def test_failed_rescan_cannot_undo_exit_or_reopen_stale_leader(self):
        self.entry()
        self.panel.side_effect = ValueError("missing market")
        state = self.mark("ETH", 1, 0.95)
        self.assertEqual(state["trades"], 1)
        self.assertIsNone(state["position"])
        self.assertIsNone(state["scan"])
        self.assertTrue(state["error"])
        self.panel.side_effect = None
        self.clock.return_value = START + 61
        self.panel.return_value = panel(61)
        state = rotation.poll(self.path)
        self.assertEqual(state["position"]["symbol"], "BTC")
        self.assertEqual(state["trades"], 1)
        self.assertIsNone(state["error"])

    def test_missing_gum_feed_keeps_other_rows_visible_but_blocks_entry(self):
        self.panel.return_value[1].pop("JUP")
        state = rotation.poll(self.path)
        self.assertIsNone(state["position"])
        self.assertEqual(state["scan"]["missing"], ["JUP"])
        self.assertEqual(len(state["scan"]["candidates"]), 8)
        self.assertEqual(state["next_scan"], START + rotation.RETRY)
        self.assertIn("JUP", state["error"])
        self.clock.return_value = START + rotation.RETRY
        self.panel.return_value = panel(rotation.RETRY)
        self.entry()

    def test_gum_short_stops_then_enters_jlp_on_new_review(self):
        _, rows, signal, snap = fixture("ZEC", "short", 3)
        self.panel.return_value[0]["ZEC"] = rows
        self.panel.return_value[1]["ZEC"] = snap
        self.panel.return_value[2]["ZEC"] = signal
        p = rotation.poll(self.path)["position"]
        self.assertEqual((p["symbol"], p["side"]), ("ZEC", "short"))
        self.assertLessEqual(p["size_usd"], 100)
        self.assertLessEqual(p["collateral_usd"], 10)
        self.assertEqual(rotation.status(self.path)["position"], p)
        self.panel.return_value = panel(5)
        self.clock.return_value = START + 5
        with patch.object(gum, "snapshot", return_value=tick(snap, 5, 1.04)) as read:
            done = rotation.poll(self.path)
        read.assert_called_once_with("ZEC")
        self.assertEqual(done["last_exit"]["reason"], "stop")
        self.assertEqual(done["trades"], 1)
        self.assertEqual(done["position"]["symbol"], "ETH")
        self.assertFalse(done["live_enabled"])

    def test_gum_funding_outage_does_not_block_stall_exit(self):
        _, rows, signal, snap = fixture("JUP", "long", 3)
        histories, quotes, readings = self.panel.return_value
        histories["JUP"], quotes["JUP"], readings["JUP"] = rows, snap, signal
        self.assertEqual(rotation.poll(self.path)["position"]["symbol"], "JUP")
        self.clock.return_value = START + rotation.DAY
        gap = dict(tick(snap, rotation.DAY), funding_bps=None)
        # JUP stalls while the JLP breakouts continue into the next review.
        for symbol, history in histories.items():
            last = history[-1]
            day = last.time + rotation.DAY
            price = last.close
            close = price if symbol in gum.SYMBOLS else price + (price - last.open)
            history.append(
                rotation.bars.Bar(
                    day, price, max(price, close), min(price, close), close, 20
                )
            )
            quotes[symbol] = tick(quotes[symbol], rotation.DAY, close / price)
            readings[symbol]["time"] = day
        quotes.pop("JUP")
        readings.pop("JUP")
        with (
            patch.object(gum, "snapshot", return_value=gap),
            patch.object(rotation.bars, "history", return_value=rows),
            patch.object(
                rotation.signals, "evaluate", return_value={"stall_side": "long"}
            ) as evaluate,
        ):
            state = rotation.poll(self.path)
        self.assertEqual(evaluate.call_args.kwargs["funding_bps"], snap["funding_bps"])
        self.assertEqual(state["last_exit"]["reason"], "stall")
        self.assertTrue(state["last_exit"]["funding_missing"])
        self.assertEqual(state["scan"]["missing"], ["JUP"])
        self.assertTrue(any(row["eligible"] for row in state["scan"]["candidates"]))
        self.assertIsNone(state["position"])

    def test_upgrade_preserves_held_jlp_and_existing_events(self):
        self.entry()
        with closing(sqlite3.connect(self.path)) as db, db:
            state = json.loads(db.execute("SELECT data FROM portfolio").fetchone()[0])
            state.update(version="1.8.0", trades=2, net_usd=-1.25)
            db.execute("UPDATE portfolio SET data=?", (json.dumps(state),))
        new = self.mark("ETH", 5, 1)
        self.assertEqual(new["version"], rotation.VERSION)
        self.assertEqual(new["position"]["opened"], START)
        self.assertEqual(new["used"], state["used"])
        self.assertEqual((new["trades"], new["net_usd"]), (2, -1.25))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 2)

    def test_daily_entry_upgrade_preserves_the_open_trade_and_reserved_signal(self):
        self.entry()
        with closing(sqlite3.connect(self.path)) as db, db:
            state = json.loads(db.execute("SELECT data FROM portfolio").fetchone()[0])
            state.update(version="2.3.0", trades=4, net_usd=7.25)
            db.execute("UPDATE portfolio SET data=?", (json.dumps(state),))
            restored = rotation._load(db)
        self.assertEqual(restored["version"], rotation.VERSION)
        self.assertIsNone(restored["scan"])
        for field in ("position", "used", "trades", "net_usd", "last_exit"):
            self.assertEqual(restored[field], state[field])

    def test_upgrade_flat_discards_old_decision_and_rechecks_immediately(self):
        # An exit on a previous day must not exclude today's best market.
        old = START - rotation.DAY
        scan = {"at": START, "reason": "No strategy passed", "candidates": []}
        with closing(sqlite3.connect(self.path)) as db, db:
            state = json.loads(db.execute("SELECT data FROM portfolio").fetchone()[0])
            state.update(
                version="2.0.0",
                scan=scan,
                checked=START,
                next_scan=START + rotation.RESCAN,
                used={"ETH": old - rotation.DAY},
                last_exit={
                    "symbol": "ETH",
                    "side": "long",
                    "reason": "target",
                    "net_usd": 5,
                    "at": old,
                    "recorded_at": old,
                    "observed_us": old * 1_000_000,
                },
                trades=1,
                net_usd=5,
            )
            db.execute("UPDATE portfolio SET data=?", (json.dumps(state),))
            rotation._event(db, START, "review", scan)
        preview = rotation.status(self.path)
        self.assertIsNone(preview["scan"])
        output = io.StringIO()
        with redirect_stdout(output):
            rotation.report(preview)
        self.assertNotIn(scan["reason"], output.getvalue())
        self.assertIn("awaiting a fresh review", output.getvalue())
        with closing(sqlite3.connect(self.path)) as db:
            before = json.loads(db.execute("SELECT data FROM portfolio").fetchone()[0])
        self.assertEqual(before, state)
        current = self.entry()
        self.panel.assert_called_once()
        self.assertEqual(current["last_exit"], state["last_exit"])
        self.assertEqual((current["trades"], current["net_usd"]), (1, 5))
        with closing(sqlite3.connect(self.path)) as db:
            saved = json.loads(db.execute("SELECT data FROM portfolio").fetchone()[0])
            events = db.execute("SELECT kind,data FROM events ORDER BY id").fetchall()
        self.assertEqual(saved["version"], rotation.VERSION)
        self.assertEqual(saved["scan"]["selected"], "ETH")
        self.assertEqual([kind for kind, _ in events], ["review", "review", "entry"])
        self.assertEqual(json.loads(events[0][1]), scan)

    def test_upgrade_held_2_0_plan_preserves_original_stop_until_exit(self):
        self.entry()
        with closing(sqlite3.connect(self.path)) as db, db:
            state = json.loads(db.execute("SELECT data FROM portfolio").fetchone()[0])
            state["version"] = "2.0.0"
            plan = {
                "id": "core.example",
                "entry": "First alignment with at least 3 of 4 votes",
                "side": "long",
                "training_net": 21,
                "breakout": False,
                "stop": 0.015,
                "target": 0.03,
                "days": 3,
                "on_flat": True,
            }
            state["position"]["plan"] = plan
            db.execute("UPDATE portfolio SET data=?", (json.dumps(state),))
        held = self.mark("ETH", 5, 1)
        self.panel.assert_called_once()
        self.assertIsNone(held["scan"])
        self.assertEqual(held["used"], state["used"])
        self.assertEqual(held["next_stall"], state["next_stall"])
        self.assertEqual(rotation.status(self.path)["position"]["plan"], plan)
        after = self.mark("ETH", 10, 0.98)
        self.assertEqual(after["last_exit"]["plan"], plan)
        self.assertEqual(after["last_exit"]["reason"], "stop")
        self.assertEqual(after["position"]["symbol"], "BTC")
        self.assertEqual(after["trades"], 1)
        self.assertFalse(after["live_enabled"])

    def test_flat_after_exit_without_another_qualifier(self):
        self.entry()
        review = panel(5)
        for s in ("BTC", "SOL"):
            review[2][s].update(qualified=False, reason="weak history")
        self.panel.side_effect = [review]
        state = self.mark("ETH", 5, 0.96)
        self.assertIsNone(state["position"])
        self.assertIsNone(state["scan"]["selected"])
        self.assertEqual(state["next_scan"], START + 5 + rotation.RESCAN)
        rotation.poll(self.path)
        self.assertEqual(self.panel.call_count, 2)

    def test_mismatched_or_missing_quote_cannot_replace_or_exit(self):
        original = self.entry()["position"]
        self.quote.side_effect = ValueError("no price")
        self.assertEqual(rotation.poll(self.path)["position"], original)
        state = self.mark("BTC", 2, 0.5)
        self.assertEqual(state["position"], original)
        self.assertIsNotNone(state["error"])
        self.panel.assert_called_once()

    def test_stall_exit_and_new_bar(self):
        self.entry()
        sec = rotation.DAY
        self.panel.side_effect = ValueError("no panel")
        with (
            patch.object(rotation.bars, "history", return_value=[]),
            patch.object(rotation, "_evaluate", return_value={"stall_side": "long"}),
        ):
            state = self.mark("ETH", sec, 1)
        self.assertEqual(state["last_exit"]["reason"], "stall")
        self.assertEqual(state["phase"], "waiting")

    def test_restart_cannot_reset_or_replay_entry(self):
        self.entry()
        with self.assertRaises(FileExistsError):
            rotation.initialize(self.path)
        self.clock.return_value = START - 1
        with self.assertRaises(ValueError):
            rotation.poll(self.path)
        self.assertEqual(rotation.status(self.path)["position"]["symbol"], "ETH")

    def test_quote_predating_exit_cannot_be_reused(self):
        self.entry()
        self.panel.side_effect = [panel(1)]
        state = self.mark("ETH", 5, 0.96)
        self.assertIsNone(state["position"])
        self.assertIsNotNone(state["error"])

    def test_comparison_must_follow_exit_even_within_same_second(self):
        state = self.entry()
        subsecond = (START + 5) * 1_000_000
        state.update(
            last_exit={
                "symbol": "ETH",
                "recorded_at": START + 5,
                "observed_us": subsecond + 900_000,
            }
        )
        review = panel(5)
        for symbol, snap in review[1].items():
            if symbol in gum.SYMBOLS:
                snap["at"] = START + 6  # GUM only timestamps marks to the second.
            else:
                snap["samples"] = [[subsecond + 950_000, snap["price"]]]
        self.assertEqual(rotation.compare(state, review, START + 6)["selected"], "BTC")
        with (
            patch.dict(review[1]["ZEC"], at=START + 5),
            self.assertRaisesRegex(ValueError, "predates"),
        ):
            rotation.compare(state, review, START + 6)
        review[1]["BTC"]["samples"][0][0] = subsecond + 100_000
        with self.assertRaisesRegex(ValueError, "predates"):
            rotation.compare(state, review, START + 6)
