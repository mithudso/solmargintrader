"""Synthetic venue only. Never use the installed policy, market network or a real key."""

from __future__ import annotations

import copy
import io
import json
import tempfile
import time
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from oracle import strategy_agent as agent
from oracle import strategy_execution as execution
from oracle import strategy_lab as lab
from oracle import strategy_sources as sources
from oracle.gum_orders import GumAmbiguous, GumError, b58encode
from oracle.install_strategy_agent import archive, spec
from oracle.perps_api import BOOK, PerpsOrders, _book
from oracle.tests.test_perps_api import Market


def quote(now, price=500):
    return {
        "mark": price,
        "fee": 3.5,
        "observed_fee": 3.5,
        "step": 0.01,
        "tick": 0.01,
        "min_qty": 0.01,
        "minimum": 5,
        "maintenance": 0.05,
        "spread": 0.0001,
        "impact": 0.0001,
        "funding": 0.1,
        "funding_at": now,
        "stamp": now,
        "delay": 4,
        "bar": now // 3600 * 3600,
        "turn": 1,
    }


def record(now, mode="hold", name="turn"):
    rule = lab.rules("BNB", name, 0.02, 0.04, 6 * 3600, mode)
    return {
        "rule": rule,
        "name": name,
        "key": lab.digest(rule),
        "at": now,
        "since": now - 31 * lab.DAY,
        "bar": now // 3600 * 3600,
        "interval": 3600,
        "reason": "eligible",
        "signal": 1,
        "score": 1,
        "outcome": "promote",
        "quote": quote(now),
        "market": "GUM:BNB",
        "entry_now": True,
        "add_now": True,
        "training_net": 20,
        "training_n": 42,
        "paper": {"normal": [28, 14], "stress": [28, 9]},
    }


def outcomes(now, net=1, adds=0):
    start = now // lab.DAY * lab.DAY - 28 * lab.DAY
    trades = [[t, t + 600, net, "target", adds] for t in range(start, start + 28 * lab.DAY, lab.DAY)]
    return {"normal": trades, "stress": copy.deepcopy(trades)}


class StrategyTests(unittest.TestCase):
    def test_lead_is_prior_and_event_needs_two_publishers_actually_seen(self):
        bars = [[i * 3600, 10, 11, 8, 10] for i in range(9)]
        bars[-1][1:] = [9, 12, 8, 11]
        lead = {6 * 3600: 10, 7 * 3600: 11, 8 * 3600: 1}
        t = 9 * 3600
        events = [(t - 1, "x"), (t - 1, "x"), (t + 1, "y")]
        frame = lab.features(bars, lead, events)[t]
        self.assertEqual((1, 0), (frame["btc_lead"], frame["news"]))
        events.append((t - 1, "y"))
        self.assertEqual(1, lab.features(bars, lead, events)[t]["news"])
        bars.pop(4)
        self.assertNotIn(t, lab.features(bars, lead, events))

    def test_later_fills_costs_adverse_first_and_liquidation(self):
        t = 36000
        state = {}
        rec = record(t)
        lab.forward(state, rec, quote(t), t, False)
        self.assertNotIn("position", state)
        lab.forward(state, rec, quote(t + 600, 505), t + 600, False)
        pos = state["position"]
        self.assertGreater(pos["entry"], 505)
        self.assertGreater(pos["fees"], 0)
        self.assertLess(lab.mark(pos, quote(t, 505), False), 0)
        self.assertEqual(
            "stop", lab.advance(copy.deepcopy(pos), quote(t), t + 1200, False, low=490, high=550)[1]
        )
        self.assertEqual((-5, "liquidation"), lab.advance(pos, quote(t), t + 1200, True, low=400, high=550))
        self.assertGreater(pos["carry"], 0)
        self.assertEqual("gap", lab.forward(state, rec, quote(t), t + 3600, False)[3])

    def test_doubling_is_bounded_and_adding_changes_weighted_average(self):
        p = lab.paper_position(record(36000, "reverse_add")["rule"], 1, 36000)
        self.assertTrue(lab.increase(p, quote(36000), 5, False))
        self.assertFalse(lab.add_signal(p, quote(36000, 495)))
        self.assertFalse(lab.add_signal(p, dict(quote(39600, 495), turn=-1)))
        self.assertTrue(lab.add_signal(p, quote(39600, 495)))
        self.assertTrue(lab.increase(p, quote(39600, 495), 10, False))
        self.assertLess(p["entry"], 500)
        p["adds"] = 1
        self.assertFalse(lab.add_signal(p, quote(43200, 490)))
        self.assertEqual(5, lab.entry_amount(p["rule"], True))
        self.assertEqual(10, lab.entry_amount(p["rule"], False, 3))
        twice = record(36000, "double_after_loss")["rule"]
        self.assertEqual(5, lab.entry_amount(twice, True))
        self.assertEqual(10, lab.entry_amount(twice, True, reversal=True))

    def test_matched_forward_gate_not_selected_on_backtest(self):
        now = 100 * lab.DAY
        rec = record(now)
        self.assertEqual("eligible", lab.qualify(rec, outcomes(now), now, 13000)[0])
        self.assertEqual("collecting_forward", lab.qualify(dict(rec, since=now), outcomes(now), now, 1)[0])
        for edit in ("loss", "few", "overlap", "liquidation", "drawdown"):
            samples = outcomes(now)
            stress = samples["stress"]
            if edit == "loss":
                stress[-1][2] = -20
            if edit == "few":
                del stress[-6:]
            if edit == "overlap":
                stress[-2][1] = stress[-1][0] + 1
            if edit == "liquidation":
                stress[-4][3] = edit
            if edit == "drawdown":
                stress[-4][2] = -5
            self.assertNotEqual("eligible", lab.qualify(rec, samples, now, 1)[0])
        self.assertEqual("uncertain_edge", lab.qualify(rec, outcomes(now), now, 1, outcomes(now, 2))[0])
        addition = record(now, "reverse_add")
        self.assertEqual("unmatched_hold", lab.qualify(addition, outcomes(now), now, 1)[0])
        self.assertEqual(
            "too_few_adjustments",
            lab.qualify(addition, outcomes(now), now, 1, baseline=outcomes(now, 0.5))[0],
        )
        self.assertEqual(
            "eligible", lab.qualify(addition, outcomes(now, 1, 1), now, 1, baseline=outcomes(now, 0.5))[0]
        )

    def test_budgeted_reads_cannot_write(self):
        reads = sources.Reads(1, lambda *args: 7)
        self.assertEqual(7, reads("GET", "/health", "owner"))
        with self.assertRaisesRegex(GumError, "request_budget"):
            reads("GET", "/health", "owner")
        with self.assertRaisesRegex(GumError, "reads_only"):
            sources.Reads()("POST", "/order/create", "owner")

    def test_packaging_and_cadence(self):
        with zipfile.ZipFile(io.BytesIO(archive("/usr/bin/python3"))) as z:
            self.assertIn("oracle/strategy_agent.py", z.namelist())
            self.assertTrue(all(x.endswith(".py") for x in z.namelist()))
            self.assertNotIn(b"--arm", z.read("__main__.py"))
        self.assertEqual(
            [2, 12, 22, 32, 42, 52], [entry["Minute"] for entry in spec("review")["StartCalendarInterval"]]
        )
        self.assertNotIn("StartInterval", spec("review"))
        self.assertEqual(20, spec("guard")["StartInterval"])


class OwnerTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.base / "perps-api"
        self.home.mkdir(mode=0o700)
        self.key = Ed25519PrivateKey.generate()
        self.policy = {
            "owner": b58encode(self.key.public_key().public_bytes_raw()),
            "subaccount": 0,
            "account": "fake",
            "origin": "chrome-extension://" + "a" * 32 + "/",
            "reviewed_orders": True,
            "key_file": "absent",
        }
        self.market = Market()
        self.policy["account"] = self.market.account_rows[0]["pubkey"]
        self.market.account_rows[0]["subaccountId"] = 0
        policy = self.home / "policy.json"
        policy.write_text(json.dumps(self.policy))
        policy.chmod(0o600)
        _book(self.home / BOOK).close()
        (self.home / BOOK).chmod(0o600)
        self.db = self.enterContext(closing(execution.ledger(self.base, self.home, initialize=True)))
        self.now = int(time.time())
        self.rec = record(self.now, "reverse_add")
        self.reads = sources.Reads(500, self.market)
        self.enterContext(patch("oracle.strategy_execution.signal_current", return_value=True))

    def approve(self):
        execution.arm(self.db, self.policy, self.home)
        with self.db:
            execution.put(self.db, "selected", self.rec["key"])
            execution.put(self.db, "intent", lab.digest(self.rec))

    def submit(self, action="enter", reason="validated_edge"):
        execution.submit(
            self.db,
            self.policy,
            self.reads,
            action,
            reason,
            self.rec if action != "exit" else None,
            directory=self.base,
            home=self.home,
            signer=self.key.sign,
        )

    def fill(self, add=False, close=False):
        body = self.market.posts[-1]
        old = copy.deepcopy(self.market.positions)
        self.market.fill(body)
        if not close:
            self.market.account_rows[-1]["subaccountId"] = 0
            pos = self.market.positions[0]
            pos.update(pendingFundingPayable="0", collateral="4.98")
            if add:
                self.market.account_rows.pop()
                pos.update(
                    size=str(round(float(old[0]["size"]) + float(pos["size"]), 3)),
                    collateral="14.96",
                    avgEntryPrice="501",
                )
        execution.reconcile(self.db, self.policy, self.reads)

    def test_default_disabled_pauses_and_policy_changes(self):
        with self.assertRaisesRegex(GumError, "disarmed"):
            self.submit()
        self.approve()
        for switch in ("PAUSE", "KILL"):
            (self.base / switch).touch()
            with self.assertRaisesRegex(GumError, "disarmed"):
                self.submit()
            self.assertEqual(
                switch == "PAUSE", execution.enabled(self.db, self.policy, True, self.base, self.home)
            )
            (self.base / switch).unlink()
        with self.assertRaisesRegex(GumError, "outside_mandate"):
            execution.binding(dict(self.policy, subaccount=1))
        self.assertFalse(
            execution.enabled(self.db, dict(self.policy, owner="changed"), False, self.base, self.home)
        )
        self.assertEqual([], self.market.posts)

    def test_unmatched_position_and_stale_decision(self):
        self.approve()
        self.rec["quote"]["stamp"] -= 300
        self.approve()
        with self.assertRaises(GumError):
            self.submit()
        self.rec["quote"]["stamp"] = self.now
        self.approve()
        self.market.position(size="0.08")
        self.market.account_rows[-1].update(subaccountId=0, market="BNB")
        self.market.positions[0].update(symbol="BNB", avgEntryPrice="500")
        with self.assertRaisesRegex(GumError, "already_held"):
            self.submit()
        self.assertEqual([], self.market.posts)
        self.assertEqual(
            "noop", PerpsOrders(self.policy, "BNB", "5", call=self.market).plan("BNB", "buy")["action"]
        )

    def test_lost_reply_single_attempt_and_restart(self):
        self.approve()
        self.market.response_error = True
        with self.assertRaises(GumAmbiguous):
            self.submit()
        self.assertEqual(5000000, execution.spent(self.db))
        with closing(execution.ledger(self.base, self.home)) as db:
            with self.assertRaisesRegex(GumError, "unknown_outcome"):
                execution.reconcile(db, self.policy, self.reads)
            with self.assertRaises(GumError):
                execution.risk(db, 5, None)
        with self.assertRaises(GumError):
            self.submit()
        self.assertEqual(1, len(self.market.posts))
        self.assertNotIn("signature", execution.pending(self.db)["plan"])

    def test_one_add_full_exit_and_permanent_charge(self):
        self.approve()
        with self.assertRaisesRegex(GumError, "unknown_outcome"):
            self.submit()
        self.fill()
        active = execution.get(self.db, "active")
        self.assertEqual(5, active["paid"])
        # A new closed-bar reversal is below entry and inside the original stop.
        active["opened"] -= 7200
        with self.db:
            execution.put(self.db, "active", active)
        self.rec["quote"]["turn"] = -1
        self.approve()
        with self.assertRaises(GumError):
            self.submit("resize")
        self.rec["quote"]["turn"] = 1
        self.approve()
        self.market.market.update(markPrice=496)
        self.market.positions[0]["markPrice"] = "496"
        with self.assertRaisesRegex(GumError, "unknown_outcome"):
            self.submit("resize")
        self.fill(add=True)
        active = execution.get(self.db, "active")
        self.assertEqual((15, 1), (active["paid"], active["adds"]))
        with self.assertRaisesRegex(GumError, "add_forbidden"):
            self.submit("resize")
        (self.base / "PAUSE").touch()
        with self.assertRaisesRegex(GumError, "unknown_outcome"):
            self.submit("exit", "target")
        self.assertTrue(self.market.posts[-1]["reduceOnly"])
        self.market.balance.update(freeBalance="80", availableToTrade="80", tokenBalance=80000000)
        self.fill(close=True)
        self.assertIsNone(execution.get(self.db, "active"))
        self.assertEqual(15000000, execution.spent(self.db))
        self.assertEqual(-6000000, execution.get(self.db, "realized_micro"))

    def test_caps_realized_and_open_loss_no_recycling(self):
        for n in (0, -1, 11, True, 2.5):
            with self.assertRaisesRegex(GumError, "per_order"):
                execution.risk(self.db, n, None)
        with self.assertRaisesRegex(GumError, "loss_budget"):
            execution.risk(self.db, 5, None, 20000000)
        with self.db:
            execution.put(self.db, "realized_micro", -20000000)
        with self.assertRaisesRegex(GumError, "loss_budget"):
            execution.risk(self.db, 5, None)
        with self.db:
            execution.put(self.db, "realized_micro", 0)
            for i in range(10):
                self.db.execute("INSERT INTO orders VALUES(?,?,10000000,'{}','{}','{}')", (str(i), str(i)))
            execution.put(self.db, "reserved", [100000000, 10])
        with self.assertRaisesRegex(GumError, "cumulative"):
            execution.risk(self.db, 5, None)
        self.approve_missing()

    def approve_missing(self):
        (self.home / execution.ANCHOR).touch()
        other = self.base / "empty"
        other.mkdir(mode=0o700)
        with self.assertRaisesRegex(GumError, "missing_ledger"):
            execution.ledger(other, self.home, initialize=True)

    def test_freeze_then_promote_and_pause(self):
        rec = record(self.now)
        info = {"quotes": {"BNB": rec["quote"]}}
        self.assertIsNone(agent.study(self.db, [rec], info, self.now))
        self.assertEqual("collecting_forward", rec["reason"])
        s = {
            "normal": {},
            "stress": {},
            "outcomes": outcomes(self.now),
            "frozen": [20, 42],
            "since": self.now - 31 * lab.DAY,
        }
        with self.db:
            self.db.execute("UPDATE paper SET state=?", (sources.packed(s),))
        self.assertEqual("promote", agent.study(self.db, [rec], info, self.now)["outcome"])
        with self.db:
            execution.put(self.db, "performance", {rec["key"]: [-1, -1]})
        self.assertIsNone(agent.study(self.db, [rec], info, self.now))
        self.assertEqual("pause", rec["outcome"])

    def test_duplicate_slot_and_process_lock(self):
        with agent.exclusive(self.base), self.assertRaises(BlockingIOError), agent.exclusive(self.base):
            self.fail("overlap")
        slot = int(time.time()) // lab.STEP
        self.db.execute("INSERT INTO cycles VALUES(?,?,?,NULL)", (slot, self.now, "{}"))
        self.assertEqual("already_reviewed", agent.cycle(self.db, self.policy))

    def test_no_takeover_even_when_price_and_size_return_to_previous_values(self):
        self.approve()
        with self.assertRaisesRegex(GumError, "unknown_outcome"):
            self.submit()
        self.fill()
        foreign = dict(self.market.history[0], orderId="91", clientOrderId="81")
        self.market.history.append(foreign)
        with self.assertRaisesRegex(GumError, "foreign_fill"):
            self.submit("exit", "stop")
        self.assertEqual(1, len(self.market.posts))

    def test_confirmed_loss_stop_after_restart(self):
        with self.db:
            self.db.execute(
                "INSERT INTO orders VALUES('0','0',0,'{}','{}',?)",
                (json.dumps({"status": "filled", "net_micro": -20_000_000}),),
            )
            execution.put(self.db, "reserved", [0, 1])
            execution.put(self.db, "realized_micro", -20_000_000)
        with (
            closing(execution.ledger(self.base, self.home)) as db,
            self.assertRaisesRegex(GumError, "loss_budget"),
        ):
            execution.risk(db, 5, None)

    def test_order_plan_is_bound_to_stressed_evidence_and_next_observation(self):
        self.rec["paper"]["stress"] = [20, -1]
        self.approve()
        with self.assertRaisesRegex(GumError, "invalid_decision"):
            self.submit()
        self.rec["paper"]["stress"] = [20, 8]
        self.rec["entry_now"] = False
        self.approve()
        with self.assertRaisesRegex(GumError, "signal_lost"):
            self.submit()
        self.assertEqual([], self.market.posts)

    def test_monitor_pending_stops_new_risk(self):
        self.approve()
        with closing(_book(self.home / BOOK)) as db, db:
            db.execute("INSERT INTO attempts VALUES('1','test','BNB',1,'open','{}',null)")
        with self.assertRaisesRegex(GumError, "monitor_pending"):
            self.submit()
        self.assertEqual([], self.market.posts)

    def test_new_strategy_waits_for_next_quote_then_submits_synthetic_once(self):
        rec = record(self.now, name="btc_lead")
        info = {"quotes": {"BNB": rec["quote"]}, "inventory": {"positions": {}, "reserved": []}}
        s = {
            "normal": {"pending": {"at": self.now - 600, "sign": 1, "bar": rec["bar"]}},
            "stress": {},
            "outcomes": outcomes(self.now),
            "frozen": [20, 42],
            "since": self.now - 31 * lab.DAY,
        }
        with self.db:
            self.db.execute("INSERT INTO paper VALUES(?,?)", (rec["key"], sources.packed(s)))
        self.rec = agent.study(self.db, [rec], info, self.now)
        self.assertTrue(self.rec["entry_now"])
        self.approve()
        with self.assertRaisesRegex(GumError, "unknown_outcome"):
            self.submit()
        self.assertEqual(1, len(self.market.posts))
        self.assertEqual(5_000_000, self.market.posts[0]["collateralAmount"])
        self.assertFalse(self.market.posts[0]["reduceOnly"])

    def test_minute_stop_before_recovery_and_truncated_minutes(self):
        t = self.now - 600
        rec = record(t)
        p = lab.paper_position(rec["rule"], 1, t)
        lab.increase(p, quote(t), 5, False)
        q = dict(quote(self.now, 511), minutes=[[t + 120, 480, 515]])
        net = lab.forward({"position": p}, rec, q, self.now, False)
        self.assertEqual("stop", net[3])
        self.assertLess(net[2], 0)
        with patch.object(sources.gum, "_read", return_value=[]), self.assertRaises(ValueError):
            sources.minute_range("BNB", self.reads)

    def test_external_position_reviews_cannot_own_or_act(self):
        view = {
            "phase": "Holding",
            "Last confirmed position": "long from $1,000",
            "Last mark": "$980",
            "Mark time": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
            "Last account read": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        }
        info = {"monitors": {"JLP:BTC": view}, "btc_turn": 1, "gaps": []}
        agent.positions(info, [], None)
        self.assertAlmostEqual(-0.02, view["price_move"])
        self.assertTrue(view["confirmed_turn"])
        self.assertEqual("preserve monitor", view["action"])
        self.assertFalse(self.market.posts)
        view["Mark time"] = "2026-01-01 00:00:00 UTC"
        info["monitor_observed"] = self.now + 180
        agent.positions(info, [], None)
        self.assertEqual(["monitor_stale:JLP:BTC"], info["gaps"])

    def test_wallet_rows_are_read_only_and_incomplete_rows_are_unknown(self):
        rows = [["ANT\n13.13x Long", "$150/\n$147"], ["BTC\n8x Short", "$45,000/\n$45,450"]]
        view = agent.displayed_moves(rows)
        self.assertEqual("observe only", view["ANT"]["action"])
        self.assertAlmostEqual(-0.01, view["BTC"]["price_move"])
        self.assertIsNone(agent.displayed_moves([*rows, None]))
        self.assertIsNone(agent.displayed_moves(rows + rows))
        self.assertEqual({}, agent.displayed_moves([]))
        now = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
        watching = {
            "BTC": {
                "Mark time": now,
                "Last account read": now,
                "Last mark": "$45,450",
                "Last confirmed position": "short from $45,000",
            }
        }
        stale = agent.displayed_moves([["ETH\n8x Long", "$1,500/\n$1,551"]])
        self.assertEqual(view, agent.matching_table(watching, [stale, view]))
        self.assertIsNone(agent.matching_table(watching, [stale]))
        self.assertIsNone(agent.matching_table(watching, [view, {"BTC": view["BTC"]}]))
