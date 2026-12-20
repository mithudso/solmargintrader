"""Exercise the background runner entirely offline, including actual SQL commits."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_passive as sim
from research.opportunities import kraken_turnover as k
from research.opportunities import kraken_walk as walk
from research.opportunities import kraken_walk_execution as ex

T = 1767225600  # 2026-01-01 00:00 UTC


def sample(at=T, history=True):
    bar = at // ex.BAR * ex.BAR
    snap = {
        "at": at,
        "received_at": at + 0.5,
        "cursors": {c: str(at) for c in k.COINS},
        "books": {
            c: {
                "bids": [[100.0, 2.0], [99.0, 30.0]],
                "asks": [[100.2, 50.0], [101.0, 30.0]],
            }
            for c in k.COINS
        },
        "trades": {c: [] for c in k.COINS},
        "gap": False,
    }
    if history:
        snap["closes"] = {
            c: [[bar - j * ex.BAR, 100.0] for j in range(361, 0, -1)] for c in k.COINS
        }
    return snap


class Execution(unittest.TestCase):
    def setUp(self):
        self.books = sample()["books"]
        self.marks = ex.midpoints(self.books)
        self.a = sim.Account()
        self.row = {"policy": {}}
        self.logs = []

    def post(self, *orders):
        ex.submit(self.a, self.row, orders, self.books, self.marks, T + 1, T, self.logs)

    def trade(self, price, qty=1, side="s", at=T + 2, strict=False):
        ex.match(
            self.a,
            self.row,
            [(at, 0, price, qty, side, 77)],
            self.marks,
            self.logs,
            strict,
        )

    def test_post_only_queue_ahead_and_trade_side(self):
        self.post(
            sim.Order(0, 0, True, k.LOTS, 100.2), sim.Order(0, 1, True, k.LOTS, 100.0)
        )
        self.assertEqual(self.a.counts["crossed"], 1)
        self.trade(99, 10, at=T + 1)
        self.trade(99, 10, side="b")
        self.trade(100, 1.5)
        self.assertEqual(self.a.holdings(0), 0)
        self.trade(100, 0.75)
        self.assertEqual(self.a.holdings(0), k.LOTS // 4)
        self.assertEqual(self.row["open"][0]["left"], 3 * k.LOTS // 4)
        self.trade(98, 1, at=T + ex.BAR)
        self.assertEqual(self.a.holdings(0), k.LOTS // 4)
        self.trade(99, 1)
        self.assertEqual(self.a.holdings(0), k.LOTS)
        self.assertEqual(self.row["open"], [])

    def test_print_budget_shared_by_slots_and_respects_price_priority(self):
        self.post(sim.Order(0, 0, True, k.LOTS, 99), sim.Order(0, 1, True, k.LOTS, 100))
        self.trade(98, 1.25)
        self.assertEqual(self.a.positions[0, 1].lots, k.LOTS)
        self.assertEqual(self.a.positions[0, 0].lots, k.LOTS // 4)
        self.assertEqual(self.a.volume.units, (100 + 99 * 0.25) * k.SCALE)

    def test_strict_threshold_and_lifetime_half_cap(self):
        self.post(sim.Order(0, 0, True, k.LOTS, 100))
        self.trade(99.8, strict=True)
        self.assertEqual(self.a.holdings(0), 0)
        for _ in range(3):
            self.trade(99.7, 0.3, strict=True)
        self.assertEqual(self.a.holdings(0), k.LOTS // 2)
        self.assertEqual(self.row["open"][0]["left"], k.LOTS // 2)

    def test_unknown_depth_requires_trade_through(self):
        self.post(sim.Order(0, 0, True, k.LOTS, 98))
        self.trade(98, 5)
        self.assertEqual(self.a.cash, 2500 * k.SCALE)
        self.trade(97, 5)
        self.assertEqual(self.a.holdings(0), k.LOTS)

    def test_deep_unneeded_ask_cannot_shrink_order(self):
        self.books["BTC"]["asks"] = [[20000.0, 1.0], [100000.0, 5.0]]
        self.post(sim.Order(0, 0, True, k.LOTS // 10, None))
        self.assertEqual(self.a.holdings(0), k.LOTS // 10)
        self.assertAlmostEqual(self.logs[-1]["price"], 20010)

    def test_market_partial_reuses_neither_size_nor_cash(self):
        self.books["BTC"]["asks"] = [[100.2, 1.0], [101.0, 0.5]]
        self.post(
            sim.Order(0, 0, True, k.LOTS, None), sim.Order(0, 1, True, k.LOTS, None)
        )
        self.assertEqual(self.a.holdings(0), 3 * k.LOTS // 2)
        self.assertEqual(self.logs[-1]["kind"], "unfilled")
        self.assertEqual(self.logs[-1]["left"], k.LOTS // 2)
        self.assertEqual(self.books["BTC"]["asks"][0][1], 1)

    def test_rolling_fee_tier_reprices_and_expires(self):
        order = sim.Order(0, 0, True, 15 * k.LOTS, None)
        sale = sim.Order(0, 0, False, order.lots, None)
        for at, o in [
            (T, order),
            (T + 1, sale),
            (T + 2, order),
            (T + 3, sale),
            (T + 720 * 3600 + 3, order),
        ]:
            ex.book_fill(
                self.a, self.row, o, at, o.lots, 100.0, self.marks, self.logs, {}
            )
            ex.save(self.row, self.a)
            self.a = ex.wallet(json.loads(walk.encode(self.row)))
        self.assertEqual([e["tier"] for e in self.logs], [1, 1, 2, 2, 1])
        self.assertEqual(self.logs[-1]["volume"], 0)

    def test_mark_cannot_evict_tier_credit_for_buffered_fill(self):
        self.a.volume.record(T / 3600, 2500 * k.SCALE)
        expires = T + 720 * 3600
        mark = ex.value(self.a, self.row, self.books, self.marks, expires + 2)
        self.assertEqual(mark["tier"], 1)
        self.assertEqual(self.a.volume.prior((expires - 1) / 3600), 2500)

    def test_app_straddle_and_renewal_keep_pro_volume_zero(self):
        self.row.update(app=True, used=9900 * k.SCALE, month="2026-01")
        order = sim.Order(0, 0, True, 5 * k.LOTS, None)
        for at in (T, T + 31 * 86400):
            ex.book_fill(
                self.a,
                self.row,
                order,
                at,
                order.lots,
                100.0,
                self.marks,
                self.logs,
                {},
            )
        self.assertEqual([e["fee"] for e in self.logs], [4 * k.SCALE, 0])
        self.assertEqual(self.a.volume.units, 0)
        self.assertEqual(self.row["used"], 500 * k.SCALE)
        self.assertEqual(ex.allowance(10000 * k.SCALE, 60 * k.SCALE), 2 * k.SCALE)


class Forward(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.db = self.connect()

    def connect(self):
        db = sqlite3.connect(self.root / walk.DATABASE)
        self.addCleanup(db.close)
        walk.initialize(db, walk.manifest())
        return db

    def test_two_polls_restart_and_no_replay(self):
        first = sample()
        first["trades"]["BTC"] = [[T, 90, 100, "s", 5]]
        start = walk.step(self.db, first)
        self.assertEqual(len(start["accounts"]), 136)
        self.assertEqual(start["accounts"]["cash"]["nav"], 2500)
        row = start["accounts"]["passive:inventory"]
        self.assertEqual((row["maker"], row["resting"]), (0, 3))
        second = sample(T + 45, False)
        second["trades"]["BTC"] = [[T + 1, 98, 1, "s", 6]]
        self.db.close()
        self.db = self.connect()
        out = walk.step(self.db, second)
        self.assertEqual(out["decisions"], 1)
        self.assertEqual(out["accounts"]["passive:inventory"]["maker"], 1)
        with self.assertRaises(ValueError):
            walk.step(self.db, second)
        self.assertEqual(walk.verify(self.db)["verified_accounts"], 136)
        self.assertEqual(walk.read(self.db)[0]["cursors"], second["cursors"])

    def test_cross_pair_trade_order_survives_restart_and_preserves_lots(self):
        walk.step(self.db, sample())
        snap = sample(T + 45, False)
        snap["through"] = T + 38
        snap["trades"]["SOL"] = [[T + 41, 97, 0.29, "s", 33]]
        walk.step(self.db, snap)
        self.db.close()
        self.db = self.connect()
        snap = sample(T + 90, False)
        snap["trades"]["BTC"] = [[T + 40, 96.0, 0.29, "s", 14]]
        walk.step(self.db, snap)
        fills = [
            json.loads(e[0])
            for e in self.db.execute(
                "SELECT detail FROM events WHERE account='passive:inventory' AND kind='fill' ORDER BY seq"
            )
        ]
        self.assertEqual(
            [(f["coin"], f["lots"]) for f in fills],
            [("BTC", 29000000), ("SOL", 29000000)],
        )
        self.assertEqual(walk.verify(self.db)["gaps"], 0)

    def test_error_cancels_unconfirmed_orders_and_retains_base(self):
        first = walk.step(self.db, sample())
        before = first["accounts"]["passive:hold"]["held"]
        stopped = walk.interrupt(self.db, T + 42, "bad data")
        self.assertTrue(stopped["suspended"])
        self.assertEqual(stopped["accounts"]["passive:inventory"]["resting"], 0)
        s = sample(T + 91, False)
        s["trades"]["BTC"] = [[T + 1, 90, 50, "s", 6]]
        result = walk.step(self.db, s)
        self.assertTrue(result["gap"])
        self.assertEqual(result["accounts"]["passive:hold"]["held"], before)
        self.assertEqual(result["accounts"]["passive:inventory"]["maker"], 0)
        self.assertEqual(walk.verify(self.db)["gaps"], 1)

    def test_sleep_skips_past_decisions_and_no_backfill(self):
        walk.step(self.db, sample())
        wake = sample(T + 3 * ex.BAR + 500, False)
        wake["trades"]["BTC"] = [[T + 2, 90, 60, "s", 10]]
        status = walk.step(self.db, wake)
        self.assertEqual((status["skipped"], status["decisions"]), (3, 1))
        self.assertEqual(status["accounts"]["passive:inventory"]["maker"], 0)
        self.assertEqual(status["next"], T + 4 * ex.BAR)

    def test_daily_window_only_after_observed_endpoints(self):
        start = walk.step(self.db, sample())
        self.assertIsNone(start["accounts"]["cash"]["delta_1d"])
        walk.step(self.db, sample(T + 86400 - 30, False))
        end = walk.step(self.db, sample(T + 86400))
        self.assertEqual(end["accounts"]["cash"]["delta_1d"], 0)
        self.assertIsNone(end["accounts"]["cash"]["delta_7d"])
        self.assertEqual(walk.verify(self.db)["decisions"], 2)

    def test_dashboard_uses_only_consecutive_priced_after_fee_days(self):
        def snapshot(day):
            # The last two days each gained $20. Removing either one still
            # looks positive, while removing both leaves an $18 loss.
            at = T + day * 86400
            nav = 2500 - min(day, 18) + max(0, day - 18) * 20
            account = {"nav": nav, "maker": day, "taker": 0, "unpriced": []}
            return {
                "at": at,
                "decision": at,
                "gaps": 0,
                "skipped": 0,
                "accounts": {
                    "pro": account,
                    "strict": {**account, "unpriced": ["BTC"] if day == 18 else []},
                    "app": {**account, "nav": 2500 + day * 0.0001},
                    "idle": {**account, "maker": 0},
                    "inactive": {**account, "maker": 9},
                    "inconsistent": {**account, "maker": 50 - day},
                    "offset": {**account, "maker": 20 - day, "taker": 2 * day},
                    "unknown": {**account, "unpriced": None if day == 9 else []},
                    "absent": {**account} if day != 4 else {},
                    "losing": {**account, "nav": 2500 - day},
                },
            }

        with self.db:
            for i in range(21):
                row = snapshot(i)
                self.db.execute(
                    "INSERT INTO observations(at,decision,tape,summary) VALUES(?,?,?,?)",
                    (row["at"], row["decision"], b"", walk.pack(row)),
                )

        def study(day=20, age=1, **overrides):
            status = {**snapshot(day), **overrides}
            with patch.object(
                walk.report.time, "time", return_value=status["at"] + age
            ):
                return walk.report.daily_evidence(self.root, status)

        report = study()
        self.assertEqual(report["pro"]["totals"], [22, 2, -18])
        self.assertEqual(report["pro"]["label"], "Winner dependent")
        self.assertEqual(report["app"]["label"], "Positive after exclusions")
        self.assertEqual(report["app"]["totals"], [0.002, 0.0019, 0.0018])
        self.assertEqual(report["pro"]["fills"], 20)
        self.assertEqual(report["idle"]["label"], "Wait")
        self.assertEqual(report["inactive"]["label"], "Wait")
        self.assertEqual(report["inactive"]["fills"], 0)
        self.assertNotIn("inconsistent", report)
        self.assertNotIn("offset", report)
        self.assertNotIn("unknown", report)
        self.assertNotIn("absent", report)
        self.assertEqual(report["losing"]["label"], "Nonpositive")
        # Activity after the most recent decision cannot qualify the window.
        current = snapshot(20)["accounts"]
        current["inactive"]["maker"] += 1
        self.assertEqual(study(accounts=current)["inactive"]["label"], "Wait")
        current["app"]["unpriced"] = ["BTC"]
        self.assertEqual(study(accounts=current)["app"]["label"], "Wait")
        current["app"]["unpriced"] = None
        self.assertNotIn("app", study(accounts=current))
        self.assertEqual(study(stale=True)["app"]["label"], "Wait")
        self.assertEqual(study(age=-1)["app"]["label"], "Wait")
        self.assertEqual(study(at=T + 21 * 86400)["app"]["label"], "Wait")
        self.assertEqual(report["strict"]["days"], 1)
        self.assertEqual(report["strict"]["totals"], [20, None, None])
        self.assertEqual(study(19)["app"]["label"], "Wait")
        self.assertEqual(study(suspended=True)["app"]["label"], "Wait")
        self.assertEqual(study(age=walk.MAX_GAP + 1)["app"]["label"], "Wait")
        self.assertEqual(study(skipped=1)["app"]["days"], 0)
        self.assertEqual(study(gaps=1)["app"]["days"], 0)
        with self.db:
            self.db.execute("UPDATE observations SET at=at+181 WHERE decision=?", (T,))
        self.assertEqual(study()["app"]["days"], 19)
        with self.db:
            self.db.execute(
                "DELETE FROM observations WHERE decision=?", (T + 17 * 86400,)
            )
        self.assertEqual(study()["pro"]["days"], 2)
        with self.db:
            self.db.execute(
                "UPDATE observations SET summary=? WHERE decision=?",
                (b"unreadable", T + 16 * 86400),
            )
        # The broken slot at day 17 stops decoding before the older damage.
        self.assertEqual(study()["pro"]["days"], 2)
        with self.db:
            self.db.execute(
                "UPDATE observations SET at=at+1 WHERE decision=?", (T + 19 * 86400,)
            )
        self.assertEqual(study()["pro"]["days"], 0)
        with self.db:
            self.db.execute("UPDATE observations SET summary=?", (b"unreadable",))
        self.assertEqual(study(), {})

    def test_atomic_failure_discards_entire_batch(self):
        with (
            patch.object(walk, "_commit", side_effect=RuntimeError("power loss")),
            self.assertRaises(RuntimeError),
        ):
            walk.step(self.db, sample())
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 0
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 0
        )
        self.assertFalse(walk.read(self.db)[0]["accounts"])
        with self.assertRaisesRegex(ValueError, "protocol changed"):
            walk.initialize(self.db, {"schema": 9})

    def test_corrupt_balance_is_detected(self):
        walk.step(self.db, sample())
        state, status = walk.read(self.db)
        state["accounts"]["cash"]["cash"] += 1
        with self.db:
            walk._commit(self.db, state, status)
        with self.assertRaisesRegex(ValueError, "checkpoint mismatch"):
            walk.verify(self.db)

    def test_lock_and_dashboard(self):
        with (
            walk.ownership(self.root),
            self.assertRaisesRegex(RuntimeError, "another paper"),
            walk.ownership(self.root),
        ):
            self.fail("duplicate lock admitted")
        status = walk.step(self.db, sample())
        walk.report.write(self.root, status)
        body = (self.root / "index.html").read_text()
        self.assertIn("calendar:15", body)
        self.assertIn("1d P&amp;L", body)
        self.assertIn("Wait</span> · 0d", body)
        self.assertIn("Pause refresh", body)
        self.assertIn("0 fills in window", body)
        self.assertIn('role="region"', body)
        self.assertIn("Without two best", body)
        self.assertEqual(walk.verify(self.db)["verified_accounts"], 136)
        self.assertNotIn("https://", body)
        bad = walk.interrupt(self.db, T + 50, "<script>untrusted</script>")
        self.assertNotIn("<script>untrusted", walk.report.html(bad))

    def test_failed_publish_preserves_previous_dashboard_and_removes_temp(self):
        status = walk.step(self.db, sample())
        walk.report.write(self.root, status)
        before = (self.root / "index.html").read_bytes()
        files = set(self.root.iterdir())
        with (
            patch.object(walk.report.os, "replace", side_effect=OSError()),
            self.assertRaises(OSError),
        ):
            walk.report.write(self.root, status)
        self.assertEqual(set(self.root.iterdir()), files)
        self.assertEqual((self.root / "index.html").read_bytes(), before)

    def test_report_has_no_positive_color_for_unpriced_or_stale_data(self):
        account = walk.step(self.db, sample())
        row = account["accounts"]["passive:inventory"]
        row.update(net=10, maker=2)
        status = {**account, "accounts": {"test": row}}
        evidence = {
            "test": {
                "days": 20,
                "totals": [10, 5, 1],
                "fills": 2,
                "label": "Positive after exclusions",
            }
        }
        with patch.object(walk.report.time, "time", return_value=T + 1):
            self.assertIn('class="gain"', walk.report.html(status, evidence))
            self.assertNotIn(
                'class="gain"',
                walk.report.html({**status, "suspended": True}, evidence),
            )
            self.assertNotIn(
                'class="gain"',
                walk.report.html({**status, "decision": T - 86400}, evidence),
            )
            row["maker"] = 0
            self.assertNotIn('class="gain"', walk.report.html(status, evidence))
            row["maker"] = 2
            row["unpriced"] = ["BTC"]
            self.assertNotIn('class="gain"', walk.report.html(status, evidence))
        row["unpriced"] = []
        with patch.object(walk.report.time, "time", return_value=T + 130):
            self.assertNotIn('class="gain"', walk.report.html(status, evidence))
            self.assertNotIn(
                "Positive after exclusions", walk.report.html(status, evidence)
            )

    def test_stale_and_crossed_quotes_fail_before_state_change(self):
        snap = sample()
        with self.assertRaises(ValueError):
            walk.step(self.db, snap, now=T + 15)
        snap["books"]["ETH"]["asks"][0][0] = 99
        with self.assertRaises(ValueError):
            walk.step(self.db, snap)
        self.assertEqual(walk.read(self.db)[0]["observations"], 0)
