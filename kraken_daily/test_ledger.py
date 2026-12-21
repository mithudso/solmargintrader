"""Offline transition, freshness, ownership, restart and crash tests."""

import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import browser, ledger
from .__main__ import candidate, run_once
from .venue import Plan

START = 1797811200
LAYOUT = "Test1234"


def message(side="buy", stamp=START, **overrides):
    buy = side == "buy"
    msg = {
        "strategy": "ethusd-spot-once-v1.6.1",
        "symbol": "KRAKEN:ETHUSD",
        "interval": "1D",
        "event": "open_long" if buy else "close_long",
        "id": "Long" if buy else "Long bracket",
        "side": side,
        "from": "flat" if buy else "long",
        "to": "long" if buy else "flat",
        "timestamp": datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "price": "1500.01",
    }
    return json.dumps(msg | overrides)


class MockSpot:
    login = "test-login"
    filled_units = D(".005")
    submitted = None
    kill = None
    crash = False

    def identity(self, *, entry=False):
        return self.login

    def plan(self, side, signal, owned, *, baseline):
        assert (owned, baseline) == (
            (D(0), None) if side == "buy" else (D(".005"), D(2))
        )
        return Plan(
            side, signal, D(".006") if side == "buy" else owned, self.login, START, D(2)
        )

    def validate(self, plan, client):
        self.checked = plan, client
        if self.kill:
            self.kill.touch()

    def submit(self, plan, client):
        assert (plan, client) == self.checked and self.allowed()
        self.submitted.append(plan)
        if self.crash:
            raise TimeoutError("ambiguous")
        return "txid"

    def filled(self, txid, plan, client):
        return self.filled_units


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "spot.sqlite3"
        self.clock = self.enterContext(patch("time.time", return_value=START - 10))
        self.spot = MockSpot()
        self.spot.submitted = []
        ledger.arm(self.path, LAYOUT, self.spot)
        self.clock.return_value = START + 60

    def factory(self, allowed):
        self.spot.allowed = allowed
        return self.spot

    def event(self, raw):
        return ledger.process(self.path, LAYOUT, raw, factory=self.factory)

    def test_one_partial_entry_one_exit_across_concurrent_watchers(self):
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        self.assertEqual(self.event(message("sell")), "ignored")
        with ThreadPoolExecutor(4) as pool:
            result = list(pool.map(self.event, [message()] * 4))
        self.assertEqual(result.count("holding"), 1)
        self.assertEqual(ledger.status(self.path)["owned"], "0.005")
        self.assertEqual(self.event(message(stamp=START + 1)), "ignored")
        self.assertEqual(
            self.event(message("sell", START + 2, id="Close position order Long")),
            "closed",
        )
        self.assertEqual(self.event(message("sell", START + 3)), "ignored")
        self.assertEqual(self.event(message(stamp=START + 4)), "ignored")
        self.assertEqual([plan.side for plan in self.spot.submitted], ["buy", "sell"])
        with self.assertRaises(FileExistsError):
            ledger.arm(self.path, LAYOUT, self.spot)

    def test_wrong_or_expired_alerts(self):
        raw = message()
        for body in [
            raw.replace("{", '{"price":"12",'),
            "bad JSON",
            "{}",
            message(stamp=START - 100),
            message(stamp=START + 99),
            message(stamp=START - 10),
            message(price="NaN"),
            message(symbol="COINBASE:ETHUSD"),
            message(interval="1"),
            message(id="Counter long"),
            message(event="open_short", side="sell", to="short", id="Short"),
            message(event="close_short", **{"from": "short", "to": "flat"}),
            message(strategy="ethusd-daily-v1.6"),
            message(funds="999"),
        ]:
            self.assertIn(self.event(body), ("ignored", "disarmed"))
        ledger.process(self.path, "Other123", raw, factory=self.factory)
        self.assertFalse(self.spot.submitted)
        self.assertEqual(ledger.status(self.path)["state"], "ready")

    def test_no_auto_retry_after_unknown_submit(self):
        self.spot.crash = True
        self.assertEqual(self.event(message()), "reconcile")
        self.assertEqual(self.event(message()), "ignored")
        self.assertEqual(len(self.spot.submitted), 1)

    def test_kill_during_validation(self):
        self.spot.kill = self.path.parent / "KILL"
        self.assertEqual(self.event(message()), "blocked")
        self.assertFalse(self.spot.submitted)

    def test_changed_login(self):
        self.spot.login = "other"
        self.assertEqual(self.event(message()), "blocked")
        self.assertFalse(self.spot.submitted)

    def test_partial_exit_never_spends_existing_eth(self):
        self.event(message())
        self.spot.filled_units = D(".003")
        self.assertEqual(self.event(message("sell", START + 1)), "residual")
        self.assertEqual(ledger.status(self.path)["owned"], "0.002")
        self.assertEqual(self.event(message("sell", START + 2)), "ignored")

    def test_no_fill_consumes_attempt(self):
        self.spot.filled_units = D(0)
        self.assertEqual(self.event(message()), "unfilled")
        self.assertEqual(self.event(message(stamp=START + 1)), "ignored")

    def test_log_order_and_empty_state(self):
        self.assertIsNone(candidate([message(), message("sell")], START))
        with patch.object(
            browser, "read", return_value=[message(), message("sell", START + 1)]
        ) as read:
            self.assertEqual(
                run_once(self.path, LAYOUT, factory=self.factory), "ignored"
            )
            self.assertFalse(self.spot.submitted)
            read.return_value = [message()]
            self.assertEqual(
                run_once(self.path, LAYOUT, factory=self.factory), "holding"
            )
            self.assertEqual(
                run_once(self.path, LAYOUT, factory=self.factory), "ignored"
            )
            read.return_value = [message("sell", START + 2)]
            self.assertEqual(
                run_once(self.path, LAYOUT, factory=self.factory), "closed"
            )
            self.assertEqual(run_once(self.path.with_name("other"), LAYOUT), "disarmed")

    def test_browser_guard(self):
        with patch("subprocess.run") as call:
            with self.assertRaises(ValueError):
                browser.read('invalid"/layout')
            call.assert_not_called()
            call.return_value.stdout = "null"
            with self.assertRaises(ValueError):
                browser.read(LAYOUT)
            self.assertIn(browser.NAME, call.call_args.kwargs["input"])
