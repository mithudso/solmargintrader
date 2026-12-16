"""Synthetic, local tests only. No real trial or holdout is opened."""

from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import forward


class ForwardTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "paper.sqlite"
        self.source = Path(folder.name) / "paper.csv"
        self.start = 1700000000
        self.step = 14400
        n = 107
        close = 100 + np.arange(n) * 0.3 + np.cos(np.arange(n))
        self.bars = pd.DataFrame(
            {
                "timestamp": self.start + self.step * np.arange(n),
                "open": close - 0.2,
                "high": close + 1,
                "low": close - 1,
                "close": close,
                "volume": 120.0,
            }
        )
        clock = patch.object(forward, "time")
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.feed(100)

    def feed(self, n):
        self.bars.iloc[:n].to_csv(self.source, index=False)
        self.clock.time.return_value = self.start + self.step * n + 12

    def freeze(self):
        return forward.freeze(self.db, self.source, strategy=15, bars=3)

    def test_receipt_only_after_full_observation(self):
        protocol = self.freeze()
        self.assertEqual(protocol["first_open"], self.start + 101 * self.step)
        self.assertEqual(protocol["terminal_close"], self.start + 104 * self.step)
        self.assertEqual(protocol["strategy"], forward.signals.STRATEGIES[14])
        with self.assertRaises(FileExistsError):
            self.freeze()
        with self.assertRaisesRegex(ValueError, "no terminal receipt"):
            forward.receipt(self.db)
        with patch.object(forward.replay, "replay", side_effect=AssertionError):
            for n in range(100, 105):
                self.feed(n)
                entry = forward.record(self.db, self.source)
                self.assertEqual(entry["recorded"], max(0, n - 101))
                self.assertEqual(
                    set(entry), {"recorded", "status", "required", "source"}
                )
                self.assertEqual(entry, forward.record(self.db, self.source))
                if n < 104:
                    with self.assertRaisesRegex(ValueError, "terminal close"):
                        forward.final(self.db, self.source)
        # Extra future bars must not alter the frozen boundary.
        self.feed(107)
        result = forward.final(self.db, self.source)
        self.assertEqual(result, forward.receipt(self.db))
        hold = result["marked_at_close"]["buy_hold"]
        expected = self.bars.close.iloc[103] / (self.bars.open.iloc[102] * 1.0027)
        self.assertAlmostEqual(hold["net_pct"], (expected - 1) * 100)
        self.assertAlmostEqual(hold["ending_weight"], 1)
        for fn in (forward.final, forward.record):
            with self.assertRaisesRegex(ValueError, "already recorded"):
                fn(self.db, self.source)

    def test_reject_changed_prior_data_and_unclosed_rows(self):
        self.freeze()
        self.feed(103)
        forward.record(self.db, self.source)
        for i in (2, 100, 102):
            self.bars.loc[i, "volume"] += 1
            self.feed(104)
            with self.assertRaisesRegex(ValueError, "rewritten"):
                forward.record(self.db, self.source)
            self.bars.loc[i, "volume"] -= 1
        self.feed(102)
        with self.assertRaisesRegex(ValueError, "truncated"):
            forward.record(self.db, self.source)
        self.feed(104)
        self.clock.time.return_value -= 13
        with self.assertRaisesRegex(ValueError, "closed bars"):
            forward.record(self.db, self.source)
        self.bars.drop(102).to_csv(self.source, index=False)
        with self.assertRaisesRegex(ValueError, "regular UTC"):
            forward.record(self.db, self.source)

    def test_unterminated_prefix_cannot_be_extended_in_place(self):
        old = self.source.read_bytes().rstrip()
        self.source.write_bytes(old)
        self.freeze()
        self.source.write_bytes(old + b"1\n")
        with self.assertRaisesRegex(ValueError, "rewritten"):
            forward.record(self.db, self.source)

    def test_protocol_or_implementation_drift(self):
        self.freeze()
        self.feed(104)
        with (
            patch.object(forward, "_runtime", return_value={}),
            self.assertRaisesRegex(ValueError, "frozen code"),
        ):
            forward.record(self.db, self.source)
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE journal SET digest='changed'")
        with self.assertRaisesRegex(ValueError, "registration"):
            forward.record(self.db, self.source)

    def test_batched_repainting_aborts_record_atomically(self):
        self.freeze()
        self.feed(104)

        def repaint(frame):
            return pd.DataFrame(
                {forward.signals.STRATEGIES[14]: float(len(frame) % 2)},
                index=frame.index,
            )

        with (
            patch.object(forward.signals, "exposure", repaint),
            self.assertRaisesRegex(ValueError, "prior decision"),
        ):
            forward.record(self.db, self.source)
        self.feed(102)
        self.assertEqual(forward.record(self.db, self.source)["recorded"], 1)

    def test_invalid_registration(self):
        for n, k in [(1, 15), (2, 0), (3, 18), (4, 24), (3, 26), (3, 4)]:
            with self.assertRaises(ValueError):
                forward.freeze(self.db, self.source, strategy=k, bars=n)
            self.assertFalse(self.db.exists())
        self.clock.time.return_value += self.step
        with self.assertRaisesRegex(ValueError, "latest closed"):
            self.freeze()
        self.feed(100)
        self.bars.loc[5, "timestamp"] += 1
        self.feed(100)
        with self.assertRaisesRegex(ValueError, "regular UTC"):
            self.freeze()

    def test_only_one_terminal_writer(self):
        self.freeze()
        self.feed(104)
        forward.record(self.db, self.source)

        def finish():
            try:
                return forward.final(self.db, self.source)["status"]
            except ValueError as exc:
                return str(exc)

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(finish) for _ in range(2)]
            outcomes = sorted(job.result() for job in jobs)
        self.assertEqual(outcomes, ["terminal", "terminal evaluation already recorded"])

    def test_cli_name_registration(self):
        args = [
            "forward",
            "freeze",
            str(self.db),
            str(self.source),
            "--strategy",
            forward.signals.STRATEGIES[14],
            "--bars",
            "3",
        ]
        output = io.StringIO()
        with patch.object(sys, "argv", args), contextlib.redirect_stdout(output):
            forward.main()
        self.assertEqual(json.loads(output.getvalue())["status"], "frozen")
