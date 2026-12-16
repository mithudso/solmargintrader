"""Guard the public inputs, alignment and causal decisions."""

import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import frontier as f
from research.opportunities import market_archive as archive
from research.opportunities.frontier_realized import realized
from research.opportunities.frontier_replication import inventory


class OpportunityFrontier(unittest.TestCase):
    def test_inventory(self):
        keys = list(archive.keys())
        self.assertEqual(len(keys), 996)
        self.assertEqual(len(set(keys)), 996)
        self.assertEqual(sum("bookDepth" in k for k in keys), 732)

    def test_disjoint_archives(self):
        extra = list(inventory())
        self.assertEqual(len(set(extra)), 1544)
        self.assertFalse(set(extra) & set(archive.keys()))
        self.assertFalse(any("02-29" in k for k in extra))

    def test_digest(self):
        with (
            patch("pathlib.Path.read_bytes", return_value=b"revised"),
            self.assertRaisesRegex(ValueError, "revised input"),
        ):
            archive.read("key", "abc")

    def test_prefix(self):
        dates = pd.date_range("2021", periods=400, tz="UTC")
        rng = np.random.default_rng(3)
        c = np.exp(np.cumsum(rng.normal(0, 0.03, len(dates))))
        frame = pd.DataFrame(
            {
                "open": c,
                "close": c,
                "high": c * 1.01,
                "low": c * 0.99,
                "volume": rng.uniform(1, 2, len(c)),
            },
            index=dates,
        )
        prefix = frame.iloc[:320]
        pd.testing.assert_frame_equal(
            f.forecasts(frame.close).iloc[:320], f.forecasts(prefix.close)
        )
        full = f.targets(frame, frame.close)
        for name, x in f.targets(prefix, prefix.close).items():
            pd.testing.assert_series_equal(x, full[name].iloc[:320])
            self.assertTrue(x.between(0, 1).all())

    def test_snapshot_boundary(self):
        rows = [
            (t, w, d)
            for t, d in [
                ("2024-02-01 01:58:59", 1),
                ("2024-02-01 02:59:59", 2),
                ("2024-02-01 03:00:00", 4),
            ]
            for w in (-1, 1, -5, 5)
        ]
        snap = f.snapshot(
            pd.DataFrame(rows, columns=["timestamp", "percentage", "depth"])
        )
        self.assertEqual(len(snap), 1)
        self.assertEqual(snap.index[0], pd.Timestamp("2024-02-01 03:00", tz="UTC"))
        self.assertEqual(snap.iloc[0, 0], 2)

    def test_markouts_use_delayed_open_and_skip_interrupted_windows(self):
        dates = pd.date_range("2024", freq="5min", periods=80, tz="UTC")
        prices = pd.Series(100.0, index=dates)
        prices.iloc[2] = 101
        prices.iloc[25] = np.nan
        depth = pd.DataFrame(
            [[3, 1, 3, 1], [1, 3, 1, 3], [3, 1, 3, 1], [1, 3, 1, 3], [3, 1, 3, 1]],
            index=dates[::12][:5],
            columns=[-1, 1, -5, 5],
        )
        row = f.markouts(depth, prices)["1/5/5"]
        self.assertEqual(row["matched"], 4)
        self.assertEqual(row["high"], 2)
        self.assertAlmostEqual(row["high_mean_bp"], 50)
        self.assertLess(row["high_after_cost_bp"], 0)

    def test_realized_variance_requires_complete_positive_volume_days(self):
        times = pd.date_range("2022-01-01", periods=576, freq="5min", tz="UTC")
        data = pd.DataFrame(
            {
                "ts": [int(t.timestamp() * 1000) for t in times],
                "open": 100.0,
                "close": 100.0,
                "volume": 1.0,
            }
        )
        data.loc[0, "close"] = 101
        data.loc[300, "volume"] = 0
        result = realized(data)
        self.assertAlmostEqual(result.iloc[0], 2 * np.log(1.01) ** 2)
        self.assertTrue(pd.isna(result.iloc[1]))
        self.assertTrue(pd.isna(result.iloc[2]))

    def test_unpaired(self):
        with self.assertRaisesRegex(ValueError, "unpaired"):
            f.intervals({"first": [1, 2], "second": [3, np.nan]}, 1)
