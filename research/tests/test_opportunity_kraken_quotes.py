"""Offline checks for Tardis Kraken aliasing, timing, size and fees."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from research.opportunities import kraken_quotes as k


class KrakenQuotes(unittest.TestCase):
    def setUp(self):
        self.key, (_, self.day) = next(k.inventory())
        self.start = self.day.value // 1000
        times = [self.start + i * k.quotes.SECOND for i in [5, 6, 36, 37, 45, 46]]
        self.q = pd.DataFrame(
            {
                "exchange": "kraken",
                "symbol": "SOL/USD",
                "timestamp": times,
                "local_timestamp": times,
                "ask_price": [120, 100, 105, 201, 101, 101],
                "bid_price": [119, 99, 104, 200, 100, 100],
                "ask_amount": 0.1,
                "bid_amount": 0.1,
            }
        )

    def test_source_disk_pin_and_symbol(self):
        with (
            tempfile.TemporaryDirectory() as td,
            patch.object(k.quotes, "CACHE", Path(td)),
        ):
            path = Path(td, "tardis", self.key)
            path.parent.mkdir(parents=True)
            self.q.to_csv(path, index=False)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(len(k.tape(self.key, digest, "SOL", self.start)), 6)
            with self.assertRaisesRegex(ValueError, "revised archive"):
                k.tape(self.key, "other", "SOL", self.start)
            for updates in (
                {"exchange": "coinbase"},
                {"symbol": "SOL-USD"},
                {"symbol": "ZEC/USD"},
                {"local_timestamp": self.q.local_timestamp[::-1].to_numpy()},
                {"local_timestamp": self.start - 1},
                {"local_timestamp": self.start + 86400 * k.quotes.SECOND},
            ):
                self.q.assign(**updates).to_csv(path, index=False)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                with self.assertRaisesRegex(ValueError, "invalid Kraken"):
                    k.tape(self.key, digest, "SOL", self.start)

    def test_delay_and_size_use_native_ask_then_bid(self):
        runs = k.daily(self.q, self.day)
        self.assertEqual(runs[0].ask.iloc[0], 120)
        self.assertEqual(runs[1].ask.iloc[0], 100)
        self.assertEqual(runs[1].bid.iloc[0], 104)
        self.assertTrue(pd.isna(runs[5].ask.iloc[0]))
        cases = dict(k.cases({delay: [frame] for delay, frame in runs.items()}))
        row = cases["delay_1/units/0.1"]
        self.assertEqual(row["slots"], 2160)
        self.assertEqual(row["paired"], 1)
        self.assertEqual(row["unresolved"], 1)
        self.assertEqual(row["continuous_pairs"], 0)
        net = (1.04 * 0.992 / 1.008 - 1) * 10000
        self.assertAlmostEqual(row["paired_mean_bp"][0], net, places=5)
        self.assertAlmostEqual(
            row["adverse_per_slot_bp"][0], (net - 10000) / 2160, places=5
        )
        self.assertEqual(cases["delay_1/units/1"]["entries"], 0)
        self.assertIsNone(cases["delay_1/units/1"]["paired_mean_bp"][0])

    def test_future_exchange_or_receipt_time_disqualifies_quote(self):
        for field in ("timestamp", "local_timestamp"):
            sample = self.q.copy()
            sample.loc[0, field] += 1
            self.assertTrue(pd.isna(k.daily(sample, self.day)[1].mid.iloc[0]))

    def test_explicit_resume_and_pinned_inventory(self):
        pins = dict.fromkeys(dict(k.inventory()))
        self.assertEqual(len(pins), 72)
        pins[self.key] = "old"
        with patch.object(k.quotes, "acquire", return_value="old") as fetch:
            self.assertEqual(k.acquire(pins), pins)
            fetch.assert_called_once_with(self.key)
            self.assertTrue(all(k.acquire(pins, resume=True).values()))
            self.assertEqual(fetch.call_count, 73)
        with (
            patch.object(k.quotes, "acquire", return_value="changed"),
            self.assertRaisesRegex(ValueError, "changed Kraken archive"),
        ):
            k.acquire(pins, resume=True)
        with self.assertRaisesRegex(ValueError, "inventory"):
            k.report({})
        with self.assertRaisesRegex(ValueError, "no SOL quotes"):
            k.report(dict.fromkeys(pins))

    def test_published_coverage_counts_only_verified_days(self):
        saved = json.loads(k.OUTPUT.read_bytes())
        pins = saved["sha256"]
        self.assertEqual(set(pins), set(dict(k.inventory())))
        self.assertEqual(saved["complete"], all(pins.values()))
        self.assertEqual(saved["scored_days"], sum(bool(x) for x in pins.values()))
        for asset, market in saved["markets"].items():
            observed = [
                str(day.date())
                for key, (symbol, day) in k.inventory()
                if symbol == asset and pins[key]
            ]
            self.assertEqual(market["dates"], observed)
            row = market["cases"]["delay_1/units/0.1"]
            self.assertEqual(row["slots"], 2160 * len(observed))
            self.assertEqual(row["paired"] + row["unresolved"], row["entries"])
