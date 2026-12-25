"""Parallel forward tests use disposable paper ledgers and synthetic Jupiter quotes."""

import json
import tempfile
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from eth_perps import bars, console, gum, monitor, rotation, venues
from eth_perps import monitor_study as study
from eth_perps.test_gum import row as gum_row
from eth_perps.test_market import START
from eth_perps.test_monitor import KEY, SPEC, YOLO, classic, command, jlp, result
from eth_perps.test_ranking import fixture
from eth_perps.test_study import example
from eth_perps.test_study import result as daily_result

CLASSIC = YOLO["market"]
BETA = venues._spec("GUM", "ETH", address="B" * 32)


def beta(seconds=1, price=2000):
    at = START + seconds
    listing = dict(gum_row(at=at, price=price), symbol="ETH")
    quote = gum._parse("ETH", [listing], (0.125, at), at, listed=True)
    return dict(quote, **venues._identity(BETA))


def intraday(snap, interval=60):
    test = result(snap)
    bar = (snap["at"] // interval - 1) * interval
    test.update(interval=interval, rows=[test["rows"][0]._replace(time=bar)])
    base = test["details"][0]
    base.update(entry="Trend", side="long")
    test["details"].extend(
        [
            dict(base, id="momentum", net=-1, side="short"),
            dict(base, id="inactive", active=False, net=100),
        ]
    )
    return test


def comparisons():
    return {
        name: {
            "trades": 5,
            "wins": 3,
            "net": 10 if name == "shape" else 5 if name == "adaptive" else 1,
            "scale": 0.5 if name == "vol_exits" else 1,
            "source": "shape+btc" if name == "adaptive" else name,
            "passes": name != "shape",
        }
        for name in console.VARIANTS
    }


class ForwardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "paper.db"
        rotation.initialize(self.path)
        self.clock = self.enterContext(patch("time.time", return_value=START))
        self.enterContext(
            patch.object(
                venues,
                "quote",
                side_effect=AssertionError("use the shared quote batch"),
            )
        )
        self.enterContext(
            patch.object(venues, "quotes", side_effect=AssertionError("no network"))
        )
        self.restart()
        self.status(command("auto", enabled=False))
        self.board.catalog = {CLASSIC: YOLO}
        self.board.quotes = {CLASSIC: classic(1)}
        self.board.tests = {CLASSIC: intraday(classic(1))}

    def restart(self):
        self.db = console.connect(self.path, True)
        self.addCleanup(self.db.close)
        with self.db:
            console.setup(self.db, monitor.MONITOR_VERSION)
        self.board = monitor.Board(None)
        self.board.generation = monitor.control(self.db)[1]
        self.board.awaiting_quotes = False

    def status(self, request=None):
        return console.request(request or {"action": "status"}, path=self.path)

    def publish(self, seconds, *quotes):
        self.board.quotes.update({snap["market"]: snap for snap in quotes})
        self.clock.return_value = START + seconds
        self.board.publish(self.db, START + seconds, self.board.generation)
        view = self.status()
        return {
            (m["market"], d["id"]): d for m in view["markets"] for d in m["details"]
        }

    def compare(self):
        return self.status(
            {"action": "variants", "market": CLASSIC, "strategy": "trend"}
        )

    def test_matched_baseline_is_new_and_live_signal_is_unchanged(self):
        self.publish(1)
        live = {"action": "signal", "market": CLASSIC, "strategy": "trend"}
        before = self.status(live)
        with self.assertRaises(console.Refusal):
            self.compare()
        self.publish(16, classic(16, 2006))
        self.board.tests[CLASSIC]["variants"] = {"trend": comparisons()}
        self.publish(17, classic(17))
        comparison = self.compare()
        self.assertEqual(comparison["at"], START + 17)
        rows = {v["id"]: v for v in comparison["variants"]}
        self.assertEqual(tuple(rows), console.VARIANTS)
        self.assertEqual(rows["original"]["paper_trades"], 0)
        self.assertIsNotNone(rows["original"]["open_net"])
        self.assertIsNone(rows["shape"]["open_net"])
        self.assertFalse(rows["shape"]["eligible"])
        self.assertEqual([k for k, v in rows.items() if v["selected"]], ["adaptive"])
        self.assertEqual(self.status(live)["planId"], before["planId"])
        self.assertNotIn("planId", json.dumps(comparison))
        self.assertLess(len(json.dumps(comparison)), 4096)
        self.assertNotIn("shape+btc", json.dumps(self.status()))
        self.assertEqual(self.status()["markets"][0]["details"][0]["paper_trades"], 1)
        for invalid in (
            dict(live, strategy="shape|trend"),
            dict(live, action="variants", confirm=True),
            dict(live, action="variants", strategy="unknown"),
        ):
            with self.assertRaises(console.Refusal):
                self.status(invalid)

    def test_scaled_exit_pinned_and_paper_pick_follows_settled_results(self):
        self.board.tests[CLASSIC]["variants"] = {"trend": comparisons()}
        self.publish(1)
        self.db.close()
        self.restart()
        self.board.catalog = {CLASSIC: YOLO}
        changed = comparisons()
        changed["vol_exits"]["scale"] = 1.5
        changed["adaptive"]["source"] = "consensus"
        self.board.tests[CLASSIC] = dict(
            intraday(classic(2)), variants={"trend": changed}
        )
        self.publish(2, classic(2))
        rows = {v["id"]: v for v in self.compare()["variants"]}
        self.assertIn("TP 0.1%", rows["vol_exits"]["exit"])
        self.assertIn("shape+btc", rows["adaptive"]["exit"])
        self.assertEqual(rows["adaptive"]["source"], "consensus")
        for seconds in (16, 17):
            self.publish(seconds, classic(seconds, 2003))
            rows = {v["id"]: v for v in self.compare()["variants"]}
            self.assertEqual(rows["vol_exits"]["paper_trades"], 1)
            self.assertGreater(rows["vol_exits"]["paper_net"], 0)
            self.assertEqual(rows["original"]["paper_trades"], 0)
            self.assertIsNotNone(rows["original"]["open_net"])
            self.assertTrue(rows["vol_exits"]["selected"])
        self.assertIsNone(self.status()["position"])
        self.assertFalse(self.status()["auto"])
        self.clock.return_value = START + 30
        stale = self.compare()
        self.assertFalse(
            any(
                r["eligible"] or r["selected"] or r["open_net"] is not None
                for r in stale["variants"]
            )
        )

    def test_variant_snapshot_rollback_is_retried_without_duplicating_fills(self):
        import sqlite3

        self.board.tests[CLASSIC]["variants"] = {"trend": comparisons()}
        self.db.execute("""CREATE TEMP TRIGGER reject BEFORE UPDATE ON monitor
            BEGIN SELECT RAISE(ABORT, 'snapshot unavailable'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.publish(1)
        self.assertFalse(self.db.execute("SELECT 1 FROM paper_replays").fetchone())
        self.assertFalse(self.db.execute("SELECT 1 FROM forward_tests").fetchone())
        self.db.execute("DROP TRIGGER reject")
        self.publish(2, classic(2))
        self.assertEqual(len(self.compare()["variants"]), 7)
        self.publish(17, classic(17, 2006))
        self.publish(18, classic(18, 2006))
        self.assertEqual(sum(v["paper_trades"] for v in self.compare()["variants"]), 6)

    def test_shared_btc_tape_and_missing_peer_do_not_change_original(self):
        rows = [
            bars.Bar(START + i * 60, 2000 + i, 2002 + i, 1999 + i, 2001 + i, 0)
            for i in range(64)
        ]
        peer = Future()
        peer.set_result((rows, 60))
        missing = Future()
        missing.set_exception(ValueError("no BTC data"))
        with (
            patch.object(venues, "history", return_value=(rows, 60)),
            patch.object(venues, "quote", return_value=classic()),
        ):
            with_peer = study.intraday(YOLO, peer)
            without = study.intraday(YOLO, missing)
        self.assertEqual(with_peer["details"], without["details"])
        self.assertFalse(with_peer["btc_missing"])
        self.assertTrue(without["btc_missing"])
        retry = Future()
        retry.set_result(without)
        self.board._finish(CLASSIC, retry, START)
        self.assertEqual(self.board.due[CLASSIC], START + 30)
        self.assertTrue(with_peer["variants"]["1m.trend.long"]["btc"]["passes"])
        self.assertFalse(without["variants"]["1m.trend.long"]["btc"]["passes"])

    def test_one_bitcoin_read_per_venue_and_refresh(self):
        btc = venues._spec("1000x", "BTC", address="B" * 32, feed=1)
        rows = [
            bars.Bar(START + i * 60, 2000 + i, 2002 + i, 1999 + i, 2001 + i, 0)
            for i in range(64)
        ]
        with (
            ThreadPoolExecutor(1) as pool,
            patch.object(venues, "history", return_value=(rows, 60)) as read,
            patch.object(
                venues,
                "quote",
                side_effect=lambda spec: dict(classic(), **venues._identity(spec)),
            ),
        ):
            b = monitor.Board(pool)
            b.catalog = {CLASSIC: YOLO, btc["market"]: btc}
            b.due = {"catalog": START + 100, "quotes": START + 100}
            b.generation = monitor.control(self.db)[1]
            b.update(self.db)
            for key in b.catalog:
                self.assertEqual(len(b.jobs[key].result(timeout=10)["variants"]), 8)
            self.assertEqual(read.call_count, 2)
            b._catalog({CLASSIC: YOLO, btc["market"]: dict(btc, feed=9)})
            self.assertIn(CLASSIC, b.rerun)

    def test_same_ticker_and_rules_run_independently_even_with_auto_paused(self):
        key = BETA["market"]
        self.board.catalog[key] = BETA
        self.board.tests[key] = intraday(beta(), 3600)
        rows = self.publish(1, beta())
        self.assertIn("Forward", self.status()["progress"])
        for venue in (CLASSIC, key):
            for name in ("trend", "momentum"):
                self.assertLess(rows[venue, name]["open_net"], 0)
            self.assertNotIn("open_net", rows[venue, "inactive"])
        rows = self.publish(20, classic(20), beta(20, 2130))
        for name, side in (("trend", "long"), ("momentum", "short")):
            self.assertIn("open_net", rows[CLASSIC, name])
            held = venues.open_position(BETA, side, beta())
            expected = venues.mark(BETA, held, beta(20, 2130))["net_usd"]
            self.assertEqual(rows[key, name]["paper_trades"], 1)
            self.assertAlmostEqual(rows[key, name]["paper_net"], expected)
            self.assertNotIn("open_net", rows[key, name])
        view = self.status()
        self.assertFalse(view["auto"])
        self.assertIsNone(view["position"])
        self.assertEqual((view["trades"], view["net_usd"]), (0, 0))

    def test_manual_position_does_not_block_independent_paper_entries(self):
        self.board.tests.clear()
        self.publish(1)
        self.status(command("trade", market=CLASSIC, side="short"))
        with patch.object(venues, "quote", return_value=classic(1)):
            monitor.transact(
                self.db, self.board.catalog, self.board.quotes, {}, allow_auto=False
            )
        held = self.status()["position"]
        self.assertEqual(held["strategy"], "Manual")
        self.board.tests[CLASSIC] = intraday(classic(2))
        rows = self.publish(2, classic(2))
        for name in ("trend", "momentum"):
            self.assertIn("open_net", rows[CLASSIC, name])
        self.assertEqual(self.status()["position"], held)

    def test_classic_liquidation_during_hold_then_target_without_duplicate_fill(self):
        self.publish(1)
        rows = self.publish(15, classic(15, 2006))
        self.assertEqual(rows[CLASSIC, "momentum"]["paper_net"], -10)
        self.assertGreater(rows[CLASSIC, "trend"]["open_net"], 0)
        rows = self.publish(16, classic(16, 2006))
        self.assertGreater(rows[CLASSIC, "trend"]["paper_net"], 0)
        repeated = self.publish(17, classic(17))
        for name in ("trend", "momentum"):
            self.assertEqual(repeated[CLASSIC, name]["paper_trades"], 1)
            self.assertNotIn("open_net", repeated[CLASSIC, name])

    def test_restart_keeps_entry_and_never_reuses_exit_candle(self):
        self.publish(1)
        self.db.close()
        self.restart()
        self.board.catalog = {CLASSIC: YOLO}
        self.board.tests = {CLASSIC: intraday(classic(62))}
        rows = self.publish(62, classic(62, 2006))
        self.assertGreater(rows[CLASSIC, "trend"]["paper_net"], 0)
        self.db.close()
        self.restart()
        self.board.catalog = {CLASSIC: YOLO}
        self.board.tests = {CLASSIC: intraday(classic(63))}
        rows = self.publish(63, classic(63))
        self.assertNotIn("open_net", rows[CLASSIC, "trend"])
        self.assertEqual(rows[CLASSIC, "trend"]["paper_trades"], 1)
        self.board.tests[CLASSIC] = intraday(classic(121))
        rows = self.publish(121, classic(121))
        self.assertIn("open_net", rows[CLASSIC, "trend"])
        self.assertEqual(rows[CLASSIC, "trend"]["paper_trades"], 1)

    def test_stale_wrong_listing_and_pre_decision_quotes_cannot_fill(self):
        self.board.tests[CLASSIC]["tested_at"] = START + 2
        for seconds, snap in (
            (2, classic(1)),
            (2, classic(2)),
            (14, classic(2)),
            (15, dict(classic(15), address="C" * 32)),
            (16, dict(classic(16), feed=3)),
            (17, dict(classic(17), tradable=False)),
            (61, classic(61)),
        ):
            with self.subTest(seconds=seconds):
                rows = self.publish(seconds, snap)
                self.assertNotIn("open_net", rows[CLASSIC, "trend"])

    def test_closed_listing_can_mark_but_replacement_cannot_close_old_holding(self):
        self.publish(1)
        self.board.catalog[CLASSIC] = dict(YOLO, tradable=False, status="closed")
        rows = self.publish(20, dict(classic(20, 2006), feed=3))
        self.assertEqual(rows[CLASSIC, "trend"].get("paper_trades", 0), 0)
        rows = self.publish(21, dict(classic(21, 2006), tradable=False))
        self.assertGreater(rows[CLASSIC, "trend"]["paper_net"], 0)
        self.assertNotIn("open_net", rows[CLASSIC, "trend"])

    def test_daily_exit_uses_original_rules_after_reselection(self):
        _, bars_in, _, snap = fixture("ETH")
        price = snap["price"]
        self.board.catalog = {KEY: SPEC}
        self.board.quotes = {KEY: jlp(1, price)}
        signal = dict(example("signal"), alias=None, current=1, since=bars_in[-1].time)
        fixed = dict(example("fixed"), alias=None, current=1, since=bars_in[-1].time)
        fixed["best"]["on_flat"] = False
        data = dict(
            daily_result(signal, fixed), schedule=study.schedule(self.board.quotes[KEY])
        )
        with (
            patch.object(study.suite, "history", return_value={"ETH": bars_in}),
            patch.object(study.selection, "_studies", return_value={"ETH": data}),
        ):
            self.board.tests = study.daily(False)
        self.board.tests[KEY]["variants"] = {
            "signal": comparisons(),
            "fixed": comparisons(),
        }
        initial = self.publish(1)
        for name in ("signal", "fixed"):
            self.assertIn("open_net", initial[KEY, name])

        # Today's target has recovered after an intervening flat day. The
        # newly ranked plans invert the exit policy, but existing trades keep it.
        later = 2 * bars.DAY
        last = bars_in[-1]
        bars_in.extend(last._replace(time=last.time + n * bars.DAY) for n in [1, 2])
        for record in (signal, fixed):
            record["since"] = bars_in[-1].time
            record["best"]["on_flat"] = not record["best"]["on_flat"]
        self.board.tests[KEY]["tested_at"] = START + later
        rows = self.publish(later + 1, jlp(later + 1, price))
        self.assertEqual(rows[KEY, "signal"]["paper_trades"], 1)
        self.assertNotIn("open_net", rows[KEY, "signal"])
        saved = dict(self.db.execute("SELECT strategy,closed FROM forward_tests"))
        self.assertEqual(saved["adaptive|signal"], 1)
        self.assertEqual(saved["adaptive|fixed"], 0)
        self.assertIn("open_net", rows[KEY, "fixed"])
        rows = self.publish(later + 4, jlp(later + 4, price * 0.98))
        self.assertLess(rows[KEY, "fixed"]["paper_net"], 0)

    def test_portfolio_history_is_not_used_as_a_forward_fill(self):
        state = rotation._load(self.db)
        previous = {"paper_trades": 4, "paper_net": 3.5}
        state["forward"] = {CLASSIC: {"trend": previous}}
        with self.db:
            self.db.execute("UPDATE portfolio SET data=?", (rotation._json(state),))
        first = self.publish(1)[CLASSIC, "trend"]
        self.assertEqual(first["portfolio"], previous)
        self.assertNotIn("paper_trades", first)
        last = self.publish(17, classic(17, 2006))[CLASSIC, "trend"]
        self.assertEqual(last["paper_trades"], 1)
        self.assertEqual(last["portfolio"], previous)
        self.assertEqual(rotation._load(self.db)["forward"], state["forward"])

    def test_frozen_exits_continue_during_test_outage_and_feed_change(self):
        self.publish(1)
        self.board.tests.clear()
        self.publish(18, classic(18, 2006))
        self.board.catalog[CLASSIC] = dict(YOLO, feed=3)
        snap = dict(classic(19), feed=3)
        self.board.tests[CLASSIC] = intraday(snap)
        second = self.publish(19, snap)[CLASSIC, "trend"]
        self.assertIn("open_net", second)
        self.assertNotIn("paper_net", second)
        self.board.catalog[CLASSIC] = YOLO
        self.board.tests[CLASSIC] = intraday(classic(20))
        original = self.publish(20, classic(20))[CLASSIC, "trend"]
        self.assertGreater(original["paper_net"], 0)
        self.assertNotIn("open_net", original)
        self.assertEqual(
            sorted(r[0] for r in self.db.execute("SELECT reason FROM forward_exits")),
            ["liquidation", "target"],
        )

    def test_atomic_publish_cannot_double_count_when_retried(self):
        import sqlite3

        self.publish(1)
        self.db.execute("""CREATE TEMP TRIGGER reject BEFORE UPDATE ON monitor
            BEGIN SELECT RAISE(ABORT, 'snapshot unavailable'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.publish(16, classic(16, 2006))
        self.assertFalse(self.db.execute("SELECT 1 FROM forward_exits").fetchone())
        self.db.execute("DROP TRIGGER reject")
        for _ in range(2):
            settled = self.publish(16, classic(16, 2006))
            self.assertEqual(settled[CLASSIC, "trend"]["paper_trades"], 1)
            self.assertEqual(
                self.db.execute("SELECT COUNT(*) FROM forward_exits").fetchone()[0], 2
            )
