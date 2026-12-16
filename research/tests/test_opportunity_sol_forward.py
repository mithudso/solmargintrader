"""Synthetic Coinbase candles only. No real registration, orders or HTTP."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import pandas as pd

from research.opportunities import sol_forward as sol


class CoinbaseTrialTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name) / "state"
        self.origin = 19000 * sol.DAY
        self.market = [
            [self.origin + i * sol.DAY, 99, 102, 100.0, 100.5 + i % 4 / 10, 120.0]
            for i in range(850)
        ]
        self.clock = Mock()
        self.day(349)
        for module in (sol, sol.forward):
            self.enterContext(patch.object(module, "time", self.clock))
        self.http = self.enterContext(patch.object(sol, "_get", side_effect=self.get))

    def day(self, n):
        self.clock.time.return_value = self.origin + n * sol.DAY + 30

    def get(self, url):
        self.assertTrue(url.startswith(sol.URL))
        if url == sol.URL:
            return self.market[:350][::-1]
        params = parse_qs(urlparse(url).query)
        start = int(params["start"][0])
        end = int(params["end"][0])
        self.assertLessEqual(end - start, 240 * sol.DAY)
        return [row for row in self.market if start <= row[0] <= end][::-1]

    def test_daily_registration_and_manual_updates(self):
        protocol = sol.run("freeze", self.directory)
        self.assertEqual(protocol["source"]["rows"], 349)
        self.assertEqual(protocol["bars"], 365)
        self.assertEqual(protocol["first_open"], self.origin + 350 * sol.DAY)
        with self.assertRaises(FileExistsError):
            sol.run("freeze", self.directory)
        first = next(self.directory.glob("*.csv")).read_bytes()
        self.assertEqual(
            first.splitlines()[1],
            f"{self.origin},100.0,102.0,99.0,100.5,120.0".encode(),
        )
        self.day(353)
        progress = sol.run("refresh", self.directory)
        self.assertEqual(progress["recorded"], 3)
        self.assertNotIn("marked_at_close", progress)
        self.assertEqual(progress, sol.run("refresh", self.directory))
        self.assertTrue(
            all(p.read_bytes().startswith(first) for p in self.directory.glob("*.csv"))
        )
        with self.assertRaisesRegex(ValueError, "terminal close"):
            sol.run("final", self.directory)

    def test_late_catchup_clips_at_terminal_close_without_scoring(self):
        # Exercise the full registration window with a cheap fixture rule.
        def target(frame):
            return pd.DataFrame({sol.signals.STRATEGIES[14]: 1.0}, index=frame.index)

        with patch.object(sol.signals, "exposure", target):
            contract = sol.run("freeze", self.directory)
            self.day(830)
            refresh = sol.run("refresh", self.directory)
            self.assertEqual(refresh["status"], "ready")
            self.assertEqual(refresh["recorded"], 365)
            self.assertEqual(
                refresh["source"]["last_open"] + sol.DAY, contract["terminal_close"]
            )
            self.assertEqual(self.http.call_count, 4)
            with self.assertRaisesRegex(ValueError, "no terminal receipt"):
                sol.run("receipt", self.directory)
            result = sol.run("final", self.directory)
            self.assertEqual(sol.run("receipt", self.directory), result)
            with self.assertRaisesRegex(ValueError, "already recorded"):
                sol.run("final", self.directory)
            self.assertEqual(self.http.call_count, 4)

    def test_stale_revisions_and_overlap_never_replace_history(self):
        sol.run("freeze", self.directory)
        first = next(self.directory.glob("*.csv"))
        prior = first.read_bytes()
        self.day(360)
        self.market[50][-1] = 121.0
        with self.assertRaisesRegex(ValueError, "revised"):
            sol.run("refresh", self.directory)
        self.market[50][-1] = 120.0

        def conflict(url):
            rows = self.get(url)
            if rows[0][0] > self.market[240][0]:
                rows[-1] = [*rows[-1][:-1], 122.0]
            return rows

        self.http.side_effect = conflict
        with self.assertRaisesRegex(ValueError, "overlap"):
            sol.run("refresh", self.directory)
        self.http.side_effect = lambda url: self.get(url)[3:]
        with self.assertRaisesRegex(ValueError, "stale"):
            sol.run("refresh", self.directory)
        self.assertEqual([first], list(self.directory.glob("*.csv")))
        self.assertEqual(first.read_bytes(), prior)
        first.write_bytes(prior.replace(b"120.0", b"121.0", 1))
        with self.assertRaisesRegex(ValueError, "snapshot changed"):
            sol.run("refresh", self.directory)

    def test_reject_incomplete_or_invalid_seed(self):
        self.http.side_effect = None
        for bad in [
            [],
            self.market[:345],
            self.market[:350] + [self.market[0]],
            [*self.market[:350], [self.origin - 1, 99, 103, 100, 104, 1]],
            [
                *self.market[:350],
                [self.origin - sol.DAY, 99, 103, 100, 100, float("nan")],
            ],
        ]:
            self.http.return_value = bad
            with self.assertRaises(ValueError):
                sol.run("freeze", self.directory)
            self.assertFalse((self.directory / "paper.sqlite").exists())

    def test_storage_outside_git(self):
        self.directory.mkdir()
        (self.directory / ".git").mkdir()
        with self.assertRaisesRegex(ValueError, "outside git"):
            sol.run("freeze", self.directory / "nested")
        self.http.assert_not_called()
