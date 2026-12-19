"""Read-only monitoring contracts against the real offline paper writers."""

import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_grid_paper as paper
from research.opportunities import kraken_monitor_data as monitor
from research.opportunities import kraken_walk as walk
from research.tests.test_opportunity_kraken_grid_paper import H, T, observe
from research.tests.test_opportunity_kraken_walk import sample


class MonitorSnapshot(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.walk = self.root / "kraken-forward"
        self.grid = self.root / "kraken-grid-paper"
        self.paper = self.grid / "paper.json"
        self.study = self.grid / "study.json"

    def start_walk(self):
        self.walk.mkdir()
        db = sqlite3.connect(self.walk / walk.DATABASE)
        self.addCleanup(db.close)
        walk.initialize(db, walk.manifest())
        return db

    def grid_step(self, hours=-1):
        with patch.object(
            paper, "_observe", return_value=(observe(hours), T + hours * H + 17)
        ):
            return paper.run(self.grid, "init" if hours == -1 else "step")

    def test_missing_sources_and_startup_do_not_generate_fills(self):
        self.assertEqual(
            {r["state"] for r in monitor.snapshot(self.root, T).values()},
            {"unavailable"},
        )
        self.assertFalse(list(self.root.iterdir()))
        self.start_walk()
        self.grid_step()
        panels = monitor.snapshot(self.root, T - H + 20)
        self.assertEqual(panels["walk"]["state"], "waiting")
        grid = panels["grid"]
        self.assertEqual(
            (grid["state"], grid["hours"], grid["required"]), ("waiting", 0, 2160)
        )
        self.assertEqual((grid["start"], grid["next"]), (T, T + H))
        self.assertEqual(len(grid["rows"]), 29)
        self.assertFalse(grid["activity"])
        self.assertTrue(
            all(
                not r["history"]
                and not r["fills"]
                and r["net"] == 0
                and r["nav"] == 2500
                for r in grid["rows"]
            )
        )
        self.assertEqual(monitor.snapshot(self.root, T)["grid"]["state"], "stale")

    def test_current_and_decision_marks_are_aligned_and_read_only(self):
        db = self.start_walk()
        first = walk.step(db, sample(T))
        initial = monitor.snapshot(self.root, T + 1)["walk"]
        self.assertTrue(all(len(r["history"]) == 1 for r in initial["rows"]))
        snap = sample(T + 45, False)
        snap["trades"]["BTC"] = [[T + 1, 98, 1, "s", 6]]
        latest = walk.step(db, snap)
        path = self.walk / walk.DATABASE
        original = path.read_bytes()
        with patch.object(sqlite3, "connect", wraps=sqlite3.connect) as opened:
            current = monitor.snapshot(self.root, T + 56)["walk"]
        self.assertTrue(opened.call_args.args[0].endswith("?mode=ro"))
        self.assertTrue(opened.call_args.kwargs["uri"])
        self.assertEqual(path.read_bytes(), original)
        rows = {r["id"]: r for r in current["rows"]}
        self.assertEqual(
            (current["state"], len(rows), current["decisions"]), ("ok", 136, 1)
        )
        self.assertEqual(
            current["activity"], [[T, sum(r["fills"] for r in rows.values())]]
        )
        self.assertEqual(rows["passive:inventory"]["maker"], 1)
        self.assertIn("BTC", rows["passive:inventory"]["coin"])
        self.assertIsNone(rows["app/catch_up"]["tier"])
        self.assertEqual(rows["app/catch_up"]["family"], "turnover")
        self.assertEqual(rows["strict/passive:inventory"]["profile"], "strict")
        for name, row in rows.items():
            self.assertEqual(
                row["history"],
                [
                    [T, first["accounts"][name]["net"]],
                    [T + 45, latest["accounts"][name]["net"]],
                ],
            )
        self.assertEqual(
            monitor.snapshot(self.root, T + 45 + walk.MAX_GAP + 1)["walk"]["state"],
            "stale",
        )

    def test_paused_walk_redacts_errors_and_resumes_without_inventing_prices(self):
        db = self.start_walk()
        walk.step(db, sample(T))
        walk.interrupt(db, T + 40, "private diagnostic")
        paused = monitor.snapshot(self.root, T + 42)["walk"]
        self.assertEqual(paused["state"], "error")
        self.assertNotIn("private diagnostic", json.dumps(paused))
        self.assertEqual(len(paused["rows"]), 136)
        walk.step(db, sample(T + 30 * H, False))
        after = monitor.snapshot(self.root, T + 30 * H + 1)["walk"]
        self.assertEqual((after["state"], after["gaps"]), ("warning", 1))
        self.assertEqual(len(after["activity"]), 24)
        self.assertEqual(sum(n for _, n in after["activity"]), 0)
        self.assertEqual([t for t, _ in after["rows"][0]["history"]], [T, T + 30 * H])

    def test_malformed_or_wrong_study_cannot_hide_other_source(self):
        db = self.start_walk()
        walk.step(db, sample(T))
        self.grid_step()
        self.grid_step(0)
        state = paper._load(self.paper)
        before = self.paper.read_bytes()
        self.paper.write_bytes(before + b"bad")
        self.assertEqual(monitor.snapshot(self.root, T + 30)["grid"]["state"], "error")
        for field, value in (
            ("mode", "live"),
            ("protocol_sha256", "other"),
            ("accounts", []),
            ("hours", 2),
        ):
            self.paper.write_bytes(
                paper._sealed({**state, "report": {**state["report"], field: value}})
            )
            both = monitor.snapshot(self.root, T + 30)
            self.assertEqual(both["grid"]["state"], "error")
            self.assertEqual(both["walk"]["state"], "ok")
        self.paper.write_bytes(before)
        db.execute("UPDATE walk SET status=?", (b"invalid",))
        db.commit()
        both = monitor.snapshot(self.root, T + 30)
        self.assertEqual(both["walk"]["state"], "error")
        self.assertEqual(both["grid"]["state"], "waiting")

    def test_study_code_and_roster_mismatch_are_rejected(self):
        db = self.start_walk()
        status = walk.step(db, sample(T))
        status["accounts"].pop("cash")
        db.execute("UPDATE walk SET status=?", (walk.pack(status),))
        db.commit()
        self.assertEqual(monitor.snapshot(self.root, T)["walk"]["state"], "error")
        self.grid_step()
        study = paper._load(self.study)
        data = paper._load(self.paper)
        study["sources"]["kraken_grid_kernel.cpp"] = "0" * 64
        self.study.write_bytes(paper._sealed(study))
        data["report"]["protocol_sha256"] = paper._sha(study)
        self.paper.write_bytes(paper._sealed(data))
        self.assertEqual(
            monitor.snapshot(self.root, T - H + 20)["grid"]["state"], "error"
        )

    @unittest.skipUnless(shutil.which("c++"), "requires C++17")
    def test_grid_daily_and_partial_marks_tiers_and_actual_hourly_fills(self):
        self.grid_step()
        report = self.grid_step(25)
        panel = monitor.snapshot(self.root, T + 25 * H + 60)["grid"]
        self.assertEqual((panel["state"], panel["next"]), ("ok", T + 26 * H))
        rows = {r["id"]: r for r in panel["rows"]}
        self.assertEqual(len(rows), 29)
        for r in report["accounts"]:
            actual = rows[r["case_id"]]
            self.assertEqual(
                actual["history"],
                [
                    [T + 24 * H, r["daily"][0] - 2500],
                    [T + 25 * H, r["daily"][1] - 2500],
                ],
            )
            self.assertEqual(actual["tier"], r["peak_tier"])
            self.assertEqual(actual["volume"], r["end_volume_usd"])
            self.assertEqual(actual["maker"], r["fills"])
            self.assertEqual(actual["taker"], 0)
        self.assertGreater(report["audit"]["fills"], 0)
        offsets = [int(line.split()[1]) for line in report["fill_log"].splitlines()]
        self.assertEqual(
            panel["activity"], [[T + i * H, offsets.count(i)] for i in range(1, 25)]
        )
        state = paper._load(self.paper)
        state["report"]["fill_log"] = ""
        self.paper.write_bytes(paper._sealed(state))
        self.assertEqual(
            monitor.snapshot(self.root, T + 25 * H + 60)["grid"]["state"], "error"
        )

    def test_terminal_study_stops_aging_and_gaps_prevent_completion(self):
        self.grid_step()
        data = paper._load(self.paper)
        end = T + 2160 * H
        data["until"] = end
        report = data["report"]
        report.update(
            hours=2160,
            updated_utc=paper.utc(end + 20),
            observed_until_utc=paper.utc(end),
            status="complete",
        )
        for tape in data["tape"].values():
            tape.extend([tape[-1]] * 2161)
        for row in report["accounts"]:
            row.update(daily=[2500] * 90, end_volume_usd=0)
        self.paper.write_bytes(paper._sealed(data))
        panel = monitor.snapshot(self.root, end + 100 * H)["grid"]
        self.assertEqual(
            (panel["state"], panel["stale_after"], panel["next"]),
            ("complete", None, None),
        )
        data["tape"]["LTC"][-1] = paper.GAP
        report["missing"]["LTC"] = 1
        report["status"] = "inconclusive"
        self.paper.write_bytes(paper._sealed(data))
        panel = monitor.snapshot(self.root, end + 100 * H)["grid"]
        self.assertEqual((panel["state"], panel["gaps"]), ("warning", 1))
