"""Calendar, chronology, benchmark and resampling checks for intraday variance."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import risk_replication as risk


class VarianceReplicationTests(unittest.TestCase):
    def setUp(self):
        self.days = pd.date_range("2022", periods=3, tz="UTC")
        self.bars = pd.DataFrame(
            100.0,
            index=pd.date_range("2022", periods=288 * 3, freq="5min", tz="UTC"),
            columns=["open", "high", "low", "close", "volume"],
        )

    def test_no_midnight_gap_and_same_source_for_both_resolutions(self):
        frame = self.bars.copy()
        frame.loc[frame.index[0], ["high", "close"]] = 110.0
        frame.loc[frame.index[288] :, ["high", "low", "open", "close"]] = 50.0
        actual = risk.measure(frame, self.days)
        self.assertAlmostEqual(actual.rv5.iloc[0], 2 * np.log(1.1) ** 2)
        self.assertEqual(actual.rv15.tolist(), [0.0] * 3)
        self.assertEqual(actual.rv5.iloc[1], 0.0)

    def test_relaxed_series_only_allows_unchanged_interior_flat_bars(self):
        frame = self.bars.copy()
        frame.loc[frame.index[[4, 288, 590]], "volume"] = 0
        frame.loc[frame.index[590], ["open", "high", "low", "close"]] = 101
        obs = risk.measure(frame, self.days)
        self.assertFalse(obs.rv5.notna().any())
        self.assertFalse(obs.rv15.notna().any())
        self.assertEqual(obs.flat_ok.notna().tolist(), [True, False, False])

    def test_duplicate_malformed_and_reordered_bars_are_refused(self):
        f = self.bars
        for bad in [
            pd.concat([f, f.iloc[:1]]),
            f[::-1],
            f.assign(low=102),
            f.assign(volume=-1),
            f.assign(open=np.inf),
        ]:
            with self.assertRaises(ValueError):
                risk.measure(bad, self.days)

    def test_mixed_clocks_preserve_submillisecond_offset_and_quarantine_date(self):
        f = self.bars.copy()
        timestamps = [int(t.timestamp()) * 1000 for t in f.index]
        timestamps[0] = timestamps[0] * 1000 + 1
        f = risk._bars(f.assign(ts=timestamps))
        measured = risk.measure(f.drop(f.index[400]), self.days)
        self.assertEqual(measured.off_grid.tolist(), [True, False, False])
        self.assertEqual(measured.flat_ok.notna().tolist(), [False, False, True])
        with self.assertRaisesRegex(ValueError, "repeated"):
            risk._bars(pd.DataFrame({"ts": [timestamps[1], timestamps[1] * 1000]}))

    def test_day_label_cannot_change_same_day_forecast(self):
        dates = pd.date_range("2020", periods=151, tz="UTC")
        close = pd.Series(np.exp(np.sin(np.arange(151) / 4)), index=dates)
        rv = pd.DataFrame(0.01, index=dates[100:], columns=["rv5", "rv15", "flat_ok"])
        original = risk.contrasts(close, rv)
        changed = close.copy()
        changed.iloc[-2:] *= 100
        replay = risk.contrasts(changed, rv)
        pd.testing.assert_frame_equal(original.iloc[:-1], replay.iloc[:-1])
        self.assertNotEqual(original.primary.iloc[-1], replay.primary.iloc[-1])
        self.assertEqual(original.extra_day_lag.iloc[-1], replay.extra_day_lag.iloc[-1])
        # Score sign and hand-computed previous seven-day benchmark.
        p = risk.forecasts(close.iloc[:-1]).ewma.iloc[-1]
        self.assertAlmostEqual(
            original.vs_week_realized.iloc[-1],
            np.log(p / 0.01) + 0.01 / p - 1,
        )
        rv.loc[rv.index[-8], "rv5"] = np.nan
        self.assertTrue(np.isnan(risk.contrasts(close, rv).vs_week_realized.iloc[-1]))

    def test_resampling_preserves_missing_dates_and_joint_shocks(self):
        panel = pd.DataFrame(
            {"x": np.sin(np.arange(500) / 3)},
            index=pd.date_range("2021", periods=500, tz="UTC"),
        )
        panel.iloc[20] = np.nan
        panel["y"] = -panel.x
        with patch.object(risk, "DRAWS", 99):
            out = risk.bands(panel, 7)
            self.assertEqual(out, risk.bands(panel, 7))
            np.testing.assert_allclose(out["x"], -np.array(out["y"])[::-1])
            self.assertAlmostEqual(np.mean(out["x"]), panel.x.mean())
            with self.assertRaisesRegex(ValueError, "all UTC dates"):
                risk.bands(panel.dropna(), 7)
            with self.assertRaisesRegex(ValueError, "invalid contrast"):
                risk.bands(panel.assign(y=np.nan), 7)

    def test_original_btc_replication_and_complete_inventory(self):
        actual = json.loads(risk.SOURCE.read_bytes())
        self.assertEqual(list(actual), risk.inventory())
        self.assertEqual(len(actual), 324)
        self.assertTrue(all(len(digest) == 64 for digest in actual.values()))
        results = json.loads(
            risk.SOURCE.with_name("risk_replication.json").read_bytes()
        )
        original = json.loads(
            risk.SOURCE.with_name("frontier_realized.json").read_bytes()
        )
        row = results["contrasts"]["BTC/2022-25/primary"]
        self.assertEqual(row["matched"], original["days"])
        self.assertAlmostEqual(row["mean"], original["paired"]["30"][0], places=7)
        self.assertEqual(len(results["contrasts"]), 40)
        self.assertTrue(
            results["contrasts"]["ZEC/2022-25/primary"]["sparse_below_95pct"]
        )
