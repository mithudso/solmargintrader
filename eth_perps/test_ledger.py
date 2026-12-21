"""Offline acceptance checks using synthetic chart fills and public-feed fixtures."""

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from eth_perps import __main__ as observer
from eth_perps import ledger
from eth_perps.test_market import START, quote, sample


def alert(direction="short", seconds=0, *, close=False, **changes):
    stamp = datetime.fromtimestamp(START + seconds, UTC)
    fields = {
        "strategy": "ethusd-jupiter-perps-v1.7.0",
        "symbol": "KRAKEN:ETHUSD",
        "interval": "1D",
        "event": ("close_" if close else "open_") + direction,
        "id": direction.title() + (" bracket" if close else ""),
        "side": "buy" if (direction == "long") != close else "sell",
        "from": direction if close else "flat",
        "to": "flat" if close else direction,
        "timestamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "price": "2000.00",
    }
    return json.dumps({**fields, **changes})


class PaperLedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "paper.db"
        ledger.initialize(self.path, "test1234", START - 30)

    def test_no_entry_on_ambiguous_or_invalid_alert(self):
        for messages in (
            None,
            [],
            [alert("long"), alert("short")],
            [alert(seconds=-31)],
            [alert(seconds=1)],
            [alert(close=True)],
            [alert(id="Long")],
            [alert(side="buy")],
            [alert(strategy="ethusd-jupiter-spot-v1.6.2")],
            [alert(symbol="KRAKEN:BTCUSD")],
            [alert(interval="15")],
            [alert(timestamp="invalid")],
            [alert(price="NaN")],
            [alert(price="0")],
            [alert(extra="unexpected")],
            ['{"side":"sell",' + alert()[1:]],
            ["{"],
        ):
            with self.subTest(messages=messages):
                state = ledger.step(self.path, messages, quote(), START)
                self.assertEqual(state["phase"], "waiting")
                self.assertEqual(state["entries_used"], 0)
        state = ledger.step(self.path, [alert()], quote(121), START + 121)
        self.assertEqual(state["entries_used"], 0)

    def test_no_reinitialization_or_implicit_replacement(self):
        with self.assertRaises(FileExistsError):
            ledger.initialize(self.path, "test1234", START)
        missing = self.path.with_name("missing.db")
        with self.assertRaises(ValueError):
            observer.poll(missing)
        self.assertFalse(missing.exists())

    def test_observer_only_reads_dedicated_chart_and_handles_outages(self):
        with (
            patch.object(
                observer.browser,
                "read",
                side_effect=[
                    [alert()],
                    [alert(seconds=5, close=True)],
                    ValueError("offline"),
                ],
            ) as chart,
            patch.object(
                observer.market,
                "snapshot",
                side_effect=[quote(), ValueError("stale"), quote(10, 1990)],
            ),
            patch.object(observer.time, "time", return_value=START) as clock,
        ):
            self.assertEqual(observer.poll(self.path)["phase"], "open")
            chart.assert_called_once_with(
                "test1234", name=ledger.NAME, title=ledger.TITLE
            )
            clock.return_value = START + 5
            self.assertTrue(observer.poll(self.path)["pending_exit"])
            clock.return_value = START + 10
            done = observer.poll(self.path)
            self.assertFalse(done["chart_ok"])
            self.assertEqual(done["exit_reason"], "signal")
            self.assertFalse(done["live_enabled"])
            self.assertEqual(observer.poll(self.path), done)
            self.assertEqual(chart.call_count, 3)

    def test_no_entry_if_side_has_insufficient_liquidity(self):
        snap = quote()
        snap["short_liquidity_usd"] = 99.99
        state = ledger.step(self.path, [alert()], snap, START)
        self.assertEqual(state["phase"], "waiting")
        self.assertIsNone(state["last_probe"]["short"])
        self.assertIsNotNone(state["last_probe"]["long"])

    def test_entry_needs_current_oracle_near_signal_price(self):
        for snap in (None, quote(-1), quote(0, 2025), quote(0, 1975)):
            with self.subTest(snap=snap):
                state = ledger.step(self.path, [alert()], snap, START)
                self.assertIsNone(state["position"])
                self.assertEqual(state["entries_used"], 0)

    def test_cost_probes_never_grant_entry_or_execution_credit(self):
        first = ledger.step(self.path, [], quote(), START)
        self.assertFalse(ledger.needs_quote(first, [], START + 30))
        self.assertTrue(ledger.needs_quote(first, [alert()], START + 30))
        state = ledger.step(self.path, [], quote(1200), START + 1200)
        self.assertEqual(state["probes"], 2)
        self.assertEqual(state["entries_used"], 0)
        for side in ("long", "short"):
            costs = state["last_probe"][side]
            self.assertLess(costs["net_usd"], 0)
            self.assertLess(costs["stress_net_usd"], costs["net_usd"])
        for flag in ("research_passed", "simulation_passed", "live_enabled"):
            self.assertIs(state[flag], False)

    def test_one_entry_both_directions_share_limit_across_reopens(self):
        ledger.step(self.path, [alert()], quote(), START)
        with self.assertRaises(FileExistsError):
            ledger.initialize(self.path, "test1234", START + 1)
        state = ledger.status(self.path)
        self.assertEqual(state["phase"], "open")
        position = state["position"]
        self.assertEqual(position["side"], "short")
        self.assertEqual(position["collateral_usd"], 10)
        self.assertEqual(position["leverage"], 10)
        self.assertEqual(position["size_usd"], 100)
        messages = [alert(), alert("long", 3), alert("long", 4, close=True)]
        state = ledger.step(self.path, messages, quote(5), START + 5)
        self.assertEqual(state["phase"], "open")
        self.assertEqual(state["position"]["opened"], position["opened"])
        self.assertEqual(state["position"]["side"], "short")
        self.assertFalse(state["pending_exit"])
        close = alert(seconds=7, close=True)
        done = ledger.step(self.path, [close], quote(8, 1980), START + 8)
        self.assertEqual(done["exit_reason"], "signal")
        self.assertGreater(done["position"]["net_usd"], 0)
        for i, side in enumerate(("long", "short"), start=9):
            ledger.step(self.path, [alert(side, i)], quote(i), START + i)
        saved = ledger.status(self.path)
        self.assertEqual(saved["phase"], "closed")
        self.assertEqual(saved["entries_used"], 1)
        self.assertEqual(saved["position"], done["position"])
        self.assertIs(saved["research_passed"], False)
        self.assertIs(saved["simulation_passed"], False)

    def test_pending_exit_survives_missing_quote_then_missing_chart(self):
        ledger.step(self.path, [alert("long", interval="D")], quote(), START)
        close = alert("long", 5, close=True, id="Close position order")
        ledger.step(self.path, [close], None, START + 5)
        pending = ledger.status(self.path)
        self.assertTrue(pending["pending_exit"])
        self.assertEqual(pending["phase"], "open")
        done = ledger.step(self.path, None, quote(150), START + 150)
        self.assertEqual(done["phase"], "closed")
        self.assertEqual(done["exit_reason"], "signal")
        self.assertGreater(done["position"]["gap_s"], 0)

    def test_old_or_wrong_exit_cannot_close_current_short(self):
        ledger.step(self.path, [alert()], quote(), START)
        for seconds, message in (
            (1, alert(seconds=-1, close=True)),
            (5, alert(seconds=5, close=True, id="Long bracket")),
            (6, alert(seconds=6, close=True, id="Close Long")),
            (130, alert(seconds=7, close=True)),
        ):
            state = ledger.step(self.path, [message], quote(seconds), START + seconds)
            self.assertEqual(state["phase"], "open")
            self.assertFalse(state["pending_exit"])

    def test_first_subsecond_stop_survives_recovery(self):
        ledger.step(self.path, [alert()], quote(), START)
        # The overlapping quote before entry would have liquidated this short.
        snap = quote(1, 2000, sample(-0.1, 2250), sample(0.2, 2070), sample(0.4, 1990))
        done = ledger.step(self.path, None, snap, START + 1)
        self.assertEqual(done["exit_reason"], "stop")
        self.assertEqual(done["position"]["observed_us"], START * 1_000_000 + 200_000)
        self.assertLess(done["position"]["net_usd"], -3)

    def test_chart_outage_does_not_prevent_local_exits(self):
        for side, price, delay, reason in (
            ("short", 2070, 5, "stop"),
            ("long", 1930, 5, "stop"),
            ("short", 1490, 5, "target"),
            ("long", 2510, 5, "target"),
            ("short", 2000, 24 * 86400, "time"),
            ("long", 1790, 60, "liquidation"),
            ("short", 2210, 60, "liquidation"),
        ):
            with self.subTest(side=side, reason=reason):
                path = self.path.with_name(f"{side}-{reason}.db")
                ledger.initialize(path, "test1234", START - 30)
                ledger.step(path, [alert(side)], quote(), START)
                done = ledger.step(path, None, quote(delay, price), START + delay)
                self.assertEqual(done["phase"], "closed")
                self.assertEqual(done["exit_reason"], reason)
                self.assertEqual(
                    done["position"]["liquidated"], reason == "liquidation"
                )
