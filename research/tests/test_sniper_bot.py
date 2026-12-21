"""Temporary ledgers and synthetic Kraken replies only. No network or operator settings."""

import base64
import hashlib
import hmac
import io
import json
import sqlite3
import unittest
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfoNotFoundError

from sniper_bot import __main__ as cli
from sniper_bot import engine
from sniper_bot.__main__ import adapter_for
from sniper_bot.calendar_risk import calendar_risk
from sniper_bot.engine import Blocked, Paper, Scope, journal, tick
from sniper_bot.kraken import Kraken, sign

BAR = 1_800_000_000
SCOPE = Scope("kraken", "SOL", 300)


def long(asset, step):
    return {
        "version": 2,
        "asset": asset,
        "step": step,
        "as_of": BAR // step * step,
        "status": "long",
        "weight": 0.5,
        "metrics": {"gap": 4},
    }


def cash(asset, step):
    return {**long(asset, step), "weight": 0, "status": "cash"}


def epoch(utc):
    return int(datetime.fromisoformat(utc).timestamp())


class RunnerTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.root.chmod(0o700)
        self.clock = Mock(return_value=BAR + 3)
        quote = patch.object(engine, "ticker", return_value=(D("99.9"), D(100)))
        self.ticker = quote.start()
        self.addCleanup(quote.stop)

    def run_once(self, scope=SCOPE, adapter=None, read=long, exit_only=False):
        return tick(
            self.root,
            scope,
            adapter or Paper(),
            read=read,
            clock=self.clock,
            exit_only=exit_only,
        )

    def test_paper_is_default_no_credentials_lock_and_repeat_bar(self):
        self.assertIsInstance(adapter_for(self.root, SCOPE), Paper)
        with journal(self.root, SCOPE) as (state, _):
            self.assertIsNone(state["pending"])
            with self.assertRaises(BlockingIOError), journal(self.root, SCOPE):
                pass
        self.assertEqual(self.run_once()["action"], "filled")
        self.assertEqual(self.run_once(read=None)["action"], "already-processed")
        self.ticker.assert_called_once()
        with journal(self.root, SCOPE) as (state, _):
            self.assertLess(D(state["qty"]), D(".05"))
            self.assertAlmostEqual(D(state["basis"]) - D(state["pnl"]), D(5))
        (self.root / "KILL").touch()
        sold = self.run_once(read=None, exit_only=True)
        self.assertEqual(D(sold["units"]), 0)
        self.assertLess(D(sold["realized_less_fees"]), D("-.08"))
        report = sold["paper_evidence"]
        self.assertEqual(report["status"], "wait")
        self.assertEqual(report["closed_round_trips"], 1)
        self.assertEqual(D(report["net_usd_after_fees"]), D(sold["realized_less_fees"]))
        self.assertIsNone(report["without_best_usd"])

    def test_failed_final_paper_admission_cannot_recover_as_a_fill(self):
        class ExpireBeforeAccept(Paper):
            def send(adapter, pending, live, admit):
                self.clock.return_value = BAR + 300
                super().send(pending, live, admit)

        with self.assertRaisesRegex(Blocked, "Expired decision"):
            self.run_once(adapter=ExpireBeforeAccept())
        with journal(self.root, SCOPE) as (state, _):
            self.assertIsNone(state["pending"])
        result = self.run_once(read=lambda *a: {**cash(*a), "as_of": BAR + 300})
        self.assertEqual(result["action"], "flat")
        self.assertEqual(result["realized_less_fees"], "0")
        self.assertEqual(result["paper_evidence"]["closed_round_trips"], 0)

    def test_unconfirmed_legacy_paper_intent_never_becomes_a_fill(self):
        with journal(self.root, SCOPE) as (state, record):
            state["binding"] = SCOPE.binding(Paper.account)
            state["bar"] = BAR
            state["day"] = BAR // engine.DAY
            state["pending"] = {
                "bar": BAR,
                "id": "before-admission-marker",
                "side": "buy",
                "size": "5",
                "plan": {"fill": ["0.04", "4", "0.0328"]},
            }
            record("intent")
        for exit_only in (False, True):
            with self.assertRaisesRegex(Blocked, "Unconfirmed paper intent"):
                self.run_once(read=None, exit_only=exit_only)
        with journal(self.root, SCOPE) as (after, _):
            self.assertEqual(after, state)
        self.ticker.assert_not_called()

    def test_interrupted_admitted_paper_intent_recovers_once(self):
        with (
            patch.object(engine, "settle", side_effect=InterruptedError),
            self.assertRaises(InterruptedError),
        ):
            self.run_once()
        with journal(self.root, SCOPE) as (state, _):
            self.assertIs(state["pending"]["paper_admitted"], True)
        recovered = self.run_once(read=None)
        self.assertEqual(recovered["action"], "reconciled-filled")
        self.assertEqual(recovered["settlement"]["id"], state["pending"]["id"])
        duplicate = self.run_once(read=None)
        self.assertEqual(duplicate["action"], "already-processed")
        self.assertEqual(duplicate["units"], recovered["units"])
        self.ticker.assert_called_once()

    def test_corrupt_checkpoint_cannot_restart_as_an_idle_ledger(self):
        for index, (event, changes) in enumerate(
            (
                ("intent", {"pending": {}}),
                ("intent", {"pending": None}),
                ("received", {"pending": False}),
                ("hold", {"loss": "-1"}),
                ("hold", {"qty": "1", "basis": "0"}),
                ("hold", {"bar": 123}),
                ("hold", {"pnl": "NaN"}),
                ("hold", {"binding": None}),
                ("unknown", {}),
            )
        ):
            with self.subTest(event=event, changes=changes):
                root = self.root / str(index)
                with journal(root, SCOPE) as (state, record):
                    state["binding"] = SCOPE.binding(Paper.account)
                    state.update(changes)
                    record(event)
                read = Mock(side_effect=AssertionError)
                with self.assertRaises(Blocked):
                    tick(root, SCOPE, Paper(), read=read, clock=self.clock)
                read.assert_not_called()
                self.ticker.assert_not_called()

    def test_day_older_than_the_last_decision_cannot_reset_live_loss_stop(self):
        scope = Scope("kraken", "SOL", 300, "live")
        adapter = Mock(account="synthetic")
        with journal(self.root, scope) as (state, record):
            state.update(
                binding=scope.binding(adapter.account),
                bar=BAR,
                day=BAR // engine.DAY - 1,
                loss="10",
            )
            record("hold")
        self.clock.return_value += 300
        with self.assertRaisesRegex(Blocked, "Invalid ledger checkpoint"):
            self.run_once(scope, adapter, read=None)
        adapter.reconcile.assert_not_called()
        adapter.send.assert_not_called()

    def test_reconciliation_uses_one_utc_day_for_the_bar_and_loss_reset(self):
        midnight = (BAR // engine.DAY + 1) * engine.DAY
        with journal(self.root, SCOPE) as (state, record):
            state.update(
                binding=SCOPE.binding(Paper.account),
                bar=BAR,
                day=BAR // engine.DAY,
                loss="10",
            )
            record("hold")
        self.clock.side_effect = [midnight, midnight - 1]
        with self.assertRaisesRegex(Blocked, "Clock moved backwards"):
            self.run_once(read=None)
        with journal(self.root, SCOPE) as (after, _):
            self.assertEqual(after, state)
        self.clock.side_effect = [midnight - 1, midnight, midnight + 1]
        self.run_once(read=lambda *a: {**cash(*a), "as_of": midnight})
        with journal(self.root, SCOPE) as (after, _):
            self.assertEqual(after["bar"], midnight)
            self.assertEqual(after["day"], midnight // engine.DAY)
            self.assertEqual(after["loss"], "0")
        self.ticker.assert_not_called()

    def test_changed_recoverable_paper_fill_or_missing_price_blocks_settlement(self):
        with (
            patch.object(engine, "settle", side_effect=InterruptedError),
            self.assertRaises(InterruptedError),
        ):
            self.run_once()
        with journal(self.root, SCOPE) as (saved, _):
            original = saved["pending"]["plan"]
            self.assertEqual(original["price"], "100")
        for field, reason in (
            ("units", "Inconsistent simulated fill"),
            ("fee", "Inconsistent simulated fill"),
            ("price", "Inconsistent simulated fill"),
            ("legacy", "Missing paper execution price"),
        ):
            with self.subTest(field=field):
                with journal(self.root, SCOPE) as (state, record):
                    plan = {**original, "fill": original["fill"].copy()}
                    if field == "units":
                        plan["fill"][0] = "1000000"
                    elif field == "fee":
                        plan["fill"][2] = "0.0001"
                    elif field == "price":
                        plan["price"] = "50"
                    else:
                        del plan["price"]
                    state["pending"]["plan"] = plan
                    record("intent")
                with (
                    patch.object(engine, "settle", side_effect=AssertionError),
                    self.assertRaisesRegex(Blocked, reason),
                ):
                    self.run_once(read=None)
                with journal(self.root, SCOPE) as (after, _):
                    self.assertEqual(after, state)
                self.ticker.assert_called_once()

    def test_paper_sale_recovery_uses_the_original_bid_even_when_fee_matches(self):
        self.run_once()
        with (
            patch.object(engine, "settle", side_effect=InterruptedError),
            self.assertRaises(InterruptedError),
        ):
            self.run_once(exit_only=True)
        with journal(self.root, SCOPE) as (state, record):
            plan = state["pending"]["plan"]
            self.assertEqual(plan["price"], "99.9")
            original = plan["fill"].copy()
            plan["fill"][1:] = ["50", "0.41"]
            record("intent")
        with self.assertRaisesRegex(Blocked, "Inconsistent simulated fill"):
            self.run_once(read=None)
        with journal(self.root, SCOPE) as (after, record):
            self.assertEqual(after, state)
            after["pending"]["plan"]["fill"] = original
            record("intent")
        self.ticker.side_effect = AssertionError
        self.clock.return_value += engine.DAY
        recovered = self.run_once(read=None)
        self.assertEqual(recovered["action"], "reconciled-filled")
        self.assertEqual(recovered["settlement"]["cash"], original[1])
        self.assertEqual(recovered["paper_evidence"]["closed_round_trips"], 1)
        self.assertEqual(self.ticker.call_count, 2)
        with journal(self.root, SCOPE) as (settled, _):
            self.assertEqual(settled["bar"], BAR)
            self.assertEqual(settled["day"], BAR // engine.DAY + 1)
            self.assertGreater(D(settled["loss"]), 0)

    def test_bar_expiring_during_cash_read_never_writes_a_hold(self):
        def late(*args):
            self.clock.return_value += 300
            return cash(*args)

        with self.assertRaisesRegex(Blocked, "Expired decision"):
            self.run_once(read=late)
        with journal(self.root, SCOPE) as (state, _):
            self.assertEqual(state["bar"], 0)
        self.ticker.assert_not_called()

    def test_short_live_flag_and_malformed_budget_are_usage_errors(self):
        for flags in (["--li"], ["--usd", "x"]):
            with (
                self.subTest(flags=flags),
                patch("sys.argv", ["sniper_bot", "--venue", "kraken", *flags]),
                patch("sys.stderr", new_callable=io.StringIO),
                patch.object(cli, "adapter_for") as adapter,
                patch.object(cli, "tick") as decision,
            ):
                with self.assertRaises(SystemExit) as stop:
                    cli.main()
                self.assertEqual(stop.exception.code, 2)
                adapter.assert_not_called()
                decision.assert_not_called()

    def test_paper_fill_evidence_reads_index_instead_of_skipped_bars(self):
        self.run_once(read=cash)
        db = sqlite3.connect(self.root / (SCOPE.name + ".sqlite"))
        db.execute("PRAGMA query_only = ON")
        seen = []
        db.set_trace_callback(seen.append)
        with patch.object(engine.sqlite3, "connect", return_value=db):
            evidence = engine._paper_evidence(self.root, SCOPE, "0")
        self.assertEqual(evidence["closed_round_trips"], 0)
        query = next(q for q in seen if "WHERE event='filled'" in q)
        with sqlite3.connect(self.root / (SCOPE.name + ".sqlite")) as db:
            plan = list(db.execute("EXPLAIN QUERY PLAN " + query))
        db.close()
        self.assertIn("INDEX", plan[0][-1])
        self.assertNotIn("TEMP B-TREE", str(plan))

    def test_known_coinbase_gap_stops_once_or_waits_for_next_paper_bar(self):
        from research.opportunities import sniper_market

        def gap(*args, **kwargs):
            return sniper_market._history("ETH", {}, 3600, BAR)

        for watch in (False, True):
            args = [
                "sniper_bot",
                "--venue",
                "kraken",
                "--asset",
                "ETH",
                "--step",
                "3600",
            ]
            with (
                self.subTest(watch=watch),
                patch("sys.argv", args + (["--watch"] if watch else [])),
                patch.object(cli.Path, "home", return_value=self.root),
                patch("research.opportunities.sniper.load_market", side_effect=gap),
                patch("sys.stderr", new_callable=io.StringIO) as err,
                patch.object(cli.time, "sleep", side_effect=KeyboardInterrupt) as sleep,
            ):
                if watch:
                    with self.assertRaises(KeyboardInterrupt):
                        cli.main()
                    sleep.assert_called_once()
                else:
                    self.assertEqual(cli.main(), 1)
                    sleep.assert_not_called()
                self.assertIn("ETH-USD", err.getvalue())
                self.assertIn("100 consecutive", err.getvalue())
                self.assertIn("UTC", err.getvalue())
                self.ticker.assert_not_called()

    def test_watch_never_retries_other_failures_or_exposes_third_party_messages(self):
        with (
            patch("sys.argv", ["sniper_bot", "--venue", "kraken", "--watch"]),
            patch.object(cli, "tick", side_effect=ValueError("external detail")) as run,
            patch("sys.stderr", new_callable=io.StringIO) as err,
            patch.object(cli.time, "sleep", side_effect=KeyboardInterrupt) as sleep,
        ):
            self.assertEqual(cli.main(), 1)
            self.assertNotIn("external detail", err.getvalue())
            run.assert_called_once()
            sleep.assert_not_called()

    def test_watch_never_continues_after_history_gap_in_non_paper_modes(self):
        for mode in ("--live", "--preview"):
            with (
                self.subTest(mode=mode),
                patch("sys.argv", ["sniper_bot", "--venue", "kraken", mode, "--watch"]),
                patch.object(cli, "adapter_for"),
                patch.object(
                    cli, "tick", side_effect=engine.WaitingForBars("history gap")
                ) as run,
                patch("sys.stderr", new_callable=io.StringIO),
                patch.object(cli.time, "sleep", side_effect=KeyboardInterrupt) as sleep,
            ):
                self.assertEqual(cli.main(), 1)
                run.assert_called_once()
                sleep.assert_not_called()

    def test_paper_exclusions_use_complete_cycles_and_both_fees(self):
        def signal(asset, step):
            return {**long(asset, step), "as_of": self.clock.return_value - 3}

        closed = None
        for i in range(31):
            self.clock.return_value = BAR + 3 + 300 * i
            self.ticker.return_value = (D(100), D(100))
            entry = self.run_once(read=signal)["paper_evidence"]
            self.assertTrue(entry["open_excluded"])
            self.assertEqual(entry["closed_round_trips"], min(i, 30))
            if closed:
                self.assertEqual(
                    entry["net_usd_after_fees"], closed["net_usd_after_fees"]
                )
            # Two large gains can make total net and ex-best both positive.
            # Removing both reveals the earlier losses even after warmup.
            if i >= 18:
                self.ticker.return_value = (D(200), D(200))
            closed = self.run_once(exit_only=True)["paper_evidence"]
            self.assertFalse(closed["open_excluded"])
            self.assertEqual(closed["closed_round_trips"], min(i + 1, 30))
            if i < 19:
                self.assertEqual(closed["status"], "wait")
            if i == 19:
                self.assertEqual(closed["status"], "winner_dependent")
                self.assertGreater(D(closed["without_best_usd"]), 0)
                self.assertLess(D(closed["without_two_best_usd"]), 0)
            if i == 20:
                self.assertEqual(closed["status"], "positive_after_exclusions")
        # The daily control never borrows an unrelated paper ledger.
        control = Scope("kraken", "SOL", 86400, control="btc200")
        self.assertEqual(
            self.run_once(control, read=cash)["paper_evidence"]["closed_round_trips"], 0
        )

    def test_incomplete_paper_history_cannot_claim_a_return(self):
        self.run_once()
        self.run_once(exit_only=True)
        with journal(self.root, SCOPE) as (_, record):
            record("filled")  # Duplicate settlement leaves a broken pair.
        result = self.run_once(read=None)
        self.assertEqual(result["action"], "already-processed")
        self.assertEqual(result["paper_evidence"], {"status": "unavailable"})

    def test_altered_sale_cannot_manufacture_paper_profit(self):
        self.run_once()
        self.run_once(exit_only=True)
        with sqlite3.connect(self.root / (SCOPE.name + ".sqlite")) as db:
            rowid, raw = db.execute(
                "SELECT rowid, state FROM events ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            for change in ({"cash": "50"}, {"cash": "50", "fee": "0.41"}):
                state = json.loads(raw)
                state["last"].update(change)
                db.execute(
                    "UPDATE events SET state = ? WHERE rowid = ?",
                    (json.dumps(state), rowid),
                )
                db.commit()
                self.assertEqual(
                    self.run_once(read=None)["paper_evidence"],
                    {"status": "unavailable"},
                )
        db.close()

    def test_repeated_pair_and_invalid_open_quantity_are_unavailable(self):
        self.run_once()
        with journal(self.root, SCOPE) as (state, _):
            state["qty"] = "999"
            self.assertEqual(
                engine._paper_evidence(self.root, SCOPE, state["qty"]),
                {"status": "unavailable"},
            )
        self.run_once(exit_only=True)
        with sqlite3.connect(self.root / (SCOPE.name + ".sqlite")) as db:
            db.execute(
                "INSERT INTO events SELECT * FROM events WHERE event='filled' ORDER BY rowid"
            )
        db.close()
        self.assertEqual(
            self.run_once(read=None)["paper_evidence"], {"status": "unavailable"}
        )

    def test_history_io_error_cannot_block_settlement(self):
        connect = sqlite3.connect

        def open_db(*args, **kwargs):
            if kwargs.get("uri"):
                raise OSError("read unavailable")
            return connect(*args, **kwargs)

        with patch.object(engine.sqlite3, "connect", side_effect=open_db):
            result = self.run_once()
            self.assertEqual(result["action"], "filled")
            self.assertEqual(result["paper_evidence"], {"status": "unavailable"})
        self.assertTrue(self.run_once(read=None)["paper_evidence"]["open_excluded"])

    def test_daily_control_does_not_borrow_cash_decision_or_funded_permissions(self):
        self.assertEqual(
            self.run_once(Scope("jupiter", "SOL", 86400), read=cash)["action"], "flat"
        )
        control = Scope("jupiter", "SOL", 86400, control="btc200")
        self.assertEqual(self.run_once(control, read=cash)["action"], "filled")
        for args in [
            ("kraken", "SOL", 86400, "live"),
            ("jupiter", "SOL", 300, "paper"),
        ]:
            with self.assertRaises(Blocked):
                Scope(*args, control="btc200")

    def test_trend_and_switch_controls_use_their_own_allocations(self):
        def current(*args):
            return {
                **cash(*args),
                "trend": True,
                "switch": True,
                "metrics": {"volatility": 60},
            }

        trend = self.run_once(
            Scope("jupiter", "SOL", 86400, control="trend"), read=current
        )
        switch = self.run_once(
            Scope("jupiter", "SOL", 86400, control="switch"), read=current
        )
        self.assertEqual(trend["signal"]["weight"], 0.5)
        self.assertEqual(switch["signal"]["weight"], 1)
        self.assertAlmostEqual(D(switch["units"]), 2 * D(trend["units"]))

    def test_calendar_scope_is_intraday_paper_only(self):
        for args in [
            ("kraken", "SOL", 300, "live"),
            ("jupiter", "SOL", 3600, "preview"),
            ("kraken", "SOL", 86400),
            ("kraken", "ZEC", 3600),
            ("jupiter", "BTC", 300),
        ]:
            with self.subTest(args=args), self.assertRaises(Blocked):
                Scope(*args, control="calendar")
        scope = Scope("kraken", "ETH", 300, control="calendar")
        self.assertIsInstance(adapter_for(self.root, scope), Paper)
        with self.assertRaisesRegex(Blocked, "Adapter mode"):
            self.run_once(scope, adapter=Mock())

    def test_calendar_morning_hours_follow_new_york_dst(self):
        for key, values in [
            ("SOL", (6261, 8475, 10022, 8354)),
            ("ETH", (4319, 6494, 7798, 6054)),
            ("BTC", (3391, 5518, 6594, 4873)),
        ]:
            # 10 AM on the weekdays before and after both DST changes.
            for at in (
                "2026-03-06T15:00Z",
                "2026-03-09T14:00Z",
                "2026-10-30T14:00Z",
                "2026-11-02T15:00Z",
            ):
                ten = epoch(at)
                with self.subTest(asset=key, at=at):
                    self.assertEqual(calendar_risk(key, ten - 3601)[0], 1)
                    self.assertEqual(calendar_risk(key, ten + 7200)[0], 1)
                    for i, amount in enumerate(values[1:]):
                        start = ten + (i - 1) * 3600
                        for stamp in (start, start + 3599):
                            self.assertEqual(
                                calendar_risk(key, stamp)[0], D(values[0]) / amount
                            )

    def decide_at(self, scope, utc, read=long):
        bar = epoch(utc)
        self.clock.return_value = bar + 3
        return self.run_once(scope, read=lambda *args: {**read(*args), "as_of": bar})

    def test_calendar_sizes_one_entry_after_base_filter_and_keeps_fees(self):
        scope = Scope("kraken", "SOL", 300, control="calendar")
        stamp = "2026-05-13T15:00Z"  # Wednesday at 11 AM ET
        base = self.decide_at(SCOPE, stamp)
        scaled = self.decide_at(scope, stamp)
        self.assertNotIn("calendar", base["signal"])
        self.assertEqual(scaled["strategy"], "calendar")
        self.assertEqual(scaled["signal"]["weight"], 0.5)
        context = scaled["signal"]["calendar"]
        self.assertAlmostEqual(context["stake"], 6261 / 8354)
        self.assertAlmostEqual(context["new_entry_weight"], 0.5 * 6261 / 8354)
        self.assertEqual(
            context["research_only"],
            [
                "Wednesday stronger",
                "SOL weekday 11 AM weaker",
                "13th stronger",
            ],
        )
        fill = scaled["settlement"]
        self.assertEqual(D(fill["fee"]), D(fill["cash"]) * D(".0082"))
        self.assertAlmostEqual(D(fill["cash"]) + D(fill["fee"]), D("3.747306"))
        self.assertEqual(self.run_once(scope, read=None)["signal"], scaled["signal"])
        held = self.decide_at(scope, "2026-05-13T16:00Z")
        self.assertEqual((held["action"], held["units"]), ("hold", scaled["units"]))
        self.assertEqual(self.ticker.call_count, 2)

    def test_calendar_keeps_emergency_exit_and_kill_switch(self):
        scope = Scope("kraken", "SOL", 300, control="calendar")
        self.decide_at(scope, "2026-12-19T04:55Z")
        (self.root / "KILL").touch()
        self.clock.return_value = epoch("2026-12-19T05:00Z")
        exited = self.run_once(scope, read=None, exit_only=True)
        self.assertEqual(exited["settlement"]["side"], "sell")
        with self.assertRaisesRegex(Blocked, "Entries stopped"):
            self.decide_at(scope, "2026-12-21T15:00Z")
        self.assertEqual(self.ticker.call_count, 2)

    def test_calendar_saturday_pauses_only_fresh_entries(self):
        scope = Scope("jupiter", "SOL", 300, control="calendar")
        opened = self.decide_at(scope, "2026-12-19T04:55Z")  # Friday 23:55
        held = self.decide_at(scope, "2026-12-19T05:00Z")
        self.assertEqual(held["signal"]["calendar"]["stake"], 0)
        self.assertEqual((held["action"], held["units"]), ("hold", opened["units"]))
        closed = self.decide_at(scope, "2026-12-19T05:05Z", cash)
        self.assertEqual(closed["settlement"]["side"], "sell")
        self.assertEqual(closed["paper_evidence"]["closed_round_trips"], 1)
        blocked = self.decide_at(scope, "2026-12-20T04:55Z")
        self.assertEqual(blocked["action"], "flat")
        self.assertEqual(blocked["signal"]["status"], "long")
        self.assertEqual(blocked["signal"]["calendar"]["new_entry_weight"], 0)
        self.assertEqual(self.ticker.call_count, 2)
        self.assertEqual(self.decide_at(scope, "2026-12-20T05:00Z")["action"], "filled")

    def test_calendar_uses_utc_month_and_never_promotes_a_cash_signal(self):
        scope = Scope("kraken", "BTC", 3600, control="calendar")
        result = self.decide_at(scope, "2026-10-01T00:00Z", cash)
        context = result["signal"]["calendar"]
        self.assertEqual(context["at_et"], "2026-09-30T20:00:00-04:00")
        self.assertEqual(context["month_utc"], 10)
        self.assertEqual(
            context["research_only"], ["Wednesday stronger", "October strong (UTC)"]
        )
        self.assertEqual(result["action"], "flat")
        self.ticker.assert_not_called()
        self.clock.return_value += 3600
        with self.assertRaisesRegex(Blocked, "stale"):
            self.run_once(scope, read=lambda *args: result["signal"])
        self.ticker.assert_not_called()

    def test_calendar_missing_zone_does_not_allow_entry_or_obstruct_exit(self):
        scope = Scope("kraken", "ETH", 3600, control="calendar")
        self.decide_at(scope, "2026-06-01T00:00Z")
        with patch(
            "sniper_bot.calendar_risk.ZoneInfo", side_effect=ZoneInfoNotFoundError
        ):
            closed = self.decide_at(scope, "2026-06-01T01:00Z", cash)
            self.assertEqual(closed["settlement"]["side"], "sell")
            self.assertEqual(
                self.decide_at(scope, "2026-06-01T02:00Z")["action"], "flat"
            )

    def test_mode_budget_scope_and_missing_prices(self):
        for args in [
            ("kraken", "SOL", 300, "live", D(11)),
            ("jupiter", "ETH", 300),
            ("kraken", "SOL", 5),
            ("kraken", "SOL", 86400, "LIVE"),
        ]:
            with self.assertRaises(Blocked):
                Scope(*args)
        with self.assertRaises(Blocked):
            self.run_once(Scope("jupiter", "SOL", 300, "live"))
        for patch_ in [
            {"as_of": BAR - 300},
            {"asset": "BTC"},
            {"weight": 0},
            {"status": "sell"},
        ]:
            with self.assertRaises(Blocked):
                self.run_once(read=lambda *a, patch_=patch_: {**long(*a), **patch_})
        self.ticker.side_effect = Blocked("offline")
        with self.assertRaises(Blocked):
            self.run_once()
        with journal(self.root, SCOPE) as (state, _):
            self.assertIsNone(state["pending"])

    def test_entry_loss_stop_and_interruption_after_approval(self):
        with journal(self.root, SCOPE) as (state, record):
            state.update(
                loss="10", day=BAR // 86400, binding=SCOPE.binding(Paper.account)
            )
            record("hold")
        with self.assertRaisesRegex(Blocked, "Entries stopped"):
            self.run_once()
        self.ticker.assert_not_called()
        adapter = Mock(account="synthetic")
        adapter.plan.side_effect = lambda *_: (self.root / "KILL").touch()
        with self.assertRaisesRegex(Blocked, "Entries stopped"):
            self.run_once(Scope("kraken", "SOL", 300, "preview"), adapter)
        adapter.send.assert_not_called()

    def approval(self, scope, account, expires=BAR + 900):
        path = self.root / "live-kraken.toml"
        path.write_text(
            f'mode="live"\nasset="SOL"\nstep={scope.step}\nvenue="kraken"\n'
            f'strategy="sniper-v2"\naccount="{account}"\norder_usd="10"\n'
            f"valid_until={expires}\nresearch_approved=true\n"
        )
        path.chmod(0o600)
        return path

    def test_live_needs_matching_private_approval(self):
        live = Scope("kraken", "SOL", 300, "live")
        adapter = Mock(account="synthetic")
        with self.assertRaises(FileNotFoundError):
            self.run_once(live, adapter)
        with self.assertRaises(Blocked):
            self.approval(live, "different")
            self.run_once(live, adapter)
        with self.assertRaises(Blocked):
            self.approval(live, adapter.account, BAR)
            self.run_once(live, adapter)
        with self.assertRaises(Blocked):
            self.approval(live, adapter.account).chmod(0o644)
            self.run_once(live, adapter)
        adapter.send.assert_not_called()

    def test_unknown_never_resends_even_after_restart_and_recovers_partial_fill(self):
        live = Scope("kraken", "SOL", 300, "live")
        adapter = Mock(account="synthetic")
        adapter.plan.return_value = {}
        adapter.reconcile.return_value = None
        adapter.send.side_effect = TimeoutError()
        approval = self.approval(live, adapter.account)
        with self.assertRaises(TimeoutError):
            self.run_once(live, adapter)
        approval.unlink()
        self.clock.return_value += 300
        with self.assertRaisesRegex(Blocked, "Unresolved"):
            self.run_once(live, adapter, read=None)
        adapter.reconcile.return_value = ("0.02", "2", "0.01")
        got = self.run_once(live, adapter, read=None, exit_only=True)
        self.assertNotIn("paper_evidence", got)
        self.assertEqual(got["action"], "reconciled-filled")
        self.assertFalse(got["new_order"])
        self.assertTrue(got["exit_still_needed"])
        self.assertEqual(got["settlement"]["side"], "buy")
        self.assertEqual(got["units"], "0.02")
        self.assertEqual(got["realized_less_fees"], "-0.01")
        adapter.send.assert_called_once()
        with sqlite3.connect(self.root / (live.name + ".sqlite")) as db:
            events = db.execute("SELECT event FROM events").fetchall()
        db.close()
        self.assertEqual(events, [("intent",), ("filled",)])

    def kraken(self, mode="preview"):
        key = self.root / "kraken.toml"
        key.write_text('api_key="fixture"\nsecret="Zml4dHVyZQ=="\n')
        key.chmod(0o600)
        return Kraken(self.root, Scope("kraken", "SOL", 300, mode))

    def test_kraken_signed_form_and_nonce(self):
        adapter = self.kraken()
        with patch(
            "sniper_bot.kraken.request", return_value={"error": [], "result": {}}
        ) as req:
            adapter.call("BalanceEx")
            last = adapter.nonce
            adapter.call("TradeVolume", pair="SOLUSD")
        self.assertGreater(adapter.nonce, last)
        host, path, body, headers = req.call_args.args
        self.assertEqual((host, path), ("api.kraken.com", "/0/private/TradeVolume"))
        nonce = str(adapter.nonce).encode()
        self.assertEqual(body, b"nonce=" + nonce + b"&pair=SOLUSD")
        payload = path.encode() + hashlib.sha256(nonce + body).digest()
        expected = base64.b64encode(
            hmac.new(b"fixture", payload, "sha512").digest()
        ).decode()
        self.assertEqual(headers["API-Sign"], expected)
        self.assertNotEqual(sign("Zml4dHVyZQ==", path, last, body), expected)

    def test_kraken_preview_uses_exact_tick_fees_depth_and_validate_only(self):
        adapter = self.kraken()
        meta = {
            "altname": "SOLUSD",
            "base": "SOL",
            "quote": "ZUSD",
            "lot_multiplier": 1,
            "status": "online",
            "lot_decimals": 4,
            "tick_size": "0.01",
            "ordermin": "0.01",
            "costmin": "1",
        }
        replies = {
            "OpenOrders": {"open": {}},
            "AssetPairs": {"SOLUSD": meta},
            "BalanceEx": {"ZUSD": {"balance": "10", "hold_trade": "0"}},
            "TradeVolume": {"fees": {"SOLUSD": {"fee": "0.4"}}},
            "Depth": {
                "SOLUSD": {"bids": [["99.90", "2", BAR]], "asks": [["100", "1", BAR]]}
            },
            "AddOrder": {"descr": {"order": "validate"}},
        }
        adapter.call = Mock(side_effect=lambda route, **kw: replies[route])
        with (
            patch("sniper_bot.kraken.ticker", self.ticker),
            patch("sniper_bot.kraken.time.time", self.clock),
        ):
            self.assertEqual(
                self.run_once(adapter.scope, adapter)["action"], "validated"
            )
            order = adapter.call.call_args.kwargs
            self.assertEqual(order["validate"], "true")
            self.assertEqual(
                (order["timeinforce"], order["ordertype"], order["oflags"]),
                ("IOC", "limit", "fciq"),
            )
            self.assertEqual((order["volume"], order["price"]), ("0.0498", "100"))
            self.assertNotIn("leverage", order)
            replies["Depth"]["SOLUSD"]["asks"][0][1] = "0.001"
            with self.assertRaisesRegex(Blocked, "depth"):
                self.run_once(adapter.scope, adapter)
            replies["OpenOrders"]["open"]["other"] = {}
            with self.assertRaisesRegex(Blocked, "Outstanding"):
                self.run_once(adapter.scope, adapter)

    def test_kraken_live_submit_and_matching_partial_fill(self):
        adapter = self.kraken("live")
        order = {
            "plan": {"price": "100", "volume": ".04", "stamp": BAR},
            "id": "abc",
            "side": "buy",
        }
        row = {
            "status": "canceled",
            "cl_ord_id": "abc",
            "vol": ".04",
            "vol_exec": ".01",
            "cost": "1",
            "fee": ".004",
            "oflags": "fciq",
            "descr": {
                "pair": "SOLUSD",
                "type": "buy",
                "ordertype": "limit",
                "price": "100",
            },
        }
        adapter.call = Mock(return_value={"txid": ["tx"]})
        with patch("sniper_bot.kraken.time.time", self.clock):
            order["receipt"] = adapter.send(order, True, lambda: None)
        self.assertEqual(adapter.call.call_args.kwargs["validate"], "false")
        adapter.call.return_value = {"tx": row}
        self.assertEqual(adapter.reconcile(0, order), (D(".01"), D(1), D(".004")))
        del order["receipt"]
        adapter.call.return_value = {"closed": {"tx": row}}
        self.assertEqual(adapter.reconcile(0, order)[0], D(".01"))
        row["cl_ord_id"] = "foreign"
        with self.assertRaises(Blocked):
            adapter.reconcile(0, order)
