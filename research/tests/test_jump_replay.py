"""Timing, censoring and price-to-collateral contracts for the offline lab."""

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from research.jump_reversal import replay, score
from research.jump_reversal.archive import records


def series():
    e = np.arange(0, 150000, 500, dtype=np.int64)
    p = 100 + np.arange(len(e)) % 2 * 0.001
    p[135:] += 0.05
    return e, e + 150, p


class JumpTests(unittest.TestCase):
    def test_first_move_clock_and_no_future_inputs(self):
        e, r, p = series()
        df, details = replay.build_events(e, r, p)
        self.assertEqual(details["crossings"], 1)
        a = df.iloc[0]
        self.assertEqual(a.decision, 70650)
        self.assertEqual(a.decision_at, 70000)
        self.assertEqual(a.entry_at, 73000)
        self.assertEqual(a.close_at, 90000)
        p[e >= 75000] -= 0.2
        changed, _ = replay.build_events(e, r, p)
        self.assertGreater(changed.net.iloc[0], a.net)
        pd.testing.assert_frame_equal(
            df[replay.FEATURES + ["scaled"]], changed[replay.FEATURES + ["scaled"]]
        )

    def test_decision_excludes_equal_receipt_and_scale_excludes_impulse(self):
        e, r, p = series()
        e0, _, p0 = series()
        r[141] = e[135] + 3150
        df, _ = replay.build_events(e, r, p)
        self.assertEqual(df.decision_at.iloc[0], e[140])
        self.assertAlmostEqual(df.local_rms.iloc[0], 0.1, places=5)
        p0[135:] += 0.1
        large, _ = replay.build_events(e0, r, p0)
        self.assertEqual(large.local_rms.iloc[0], df.local_rms.iloc[0])
        self.assertGreater(large.scaled.iloc[0], df.scaled.iloc[0])

    def test_exact_three_bp_both_directions(self):
        for move in [0.03, -0.03, 0.02999999, -0.02999999]:
            e, r, p = series()
            p[:] = 100.0
            p[135:] += move
            self.assertEqual(
                replay.build_events(e, r, p)[1]["crossings"], int(abs(move) >= 0.03)
            )

    def test_bust_precedes_recovery(self):
        self.assertEqual(replay.settle(np.array([0, -7, 400])), (-100.0, True))
        self.assertEqual(replay.settle(np.array([0, 400, -20])), (2825.0, False))
        self.assertAlmostEqual(replay.payoff(2.63243283588), 0, places=7)
        np.testing.assert_allclose(
            replay.payoff([-0.5, 0, 0.2, 5]), [-15, -10, -10, 16.70152891]
        )
        with self.assertRaises(ValueError):
            replay.settle(np.array([0, np.nan, 3]))

    def test_censor_and_cooldown(self):
        e, r, p = series()
        p[150:] -= 0.15
        self.assertEqual(replay.build_events(e, r, p)[1]["crossings"], 1)
        for boundary in (replay.SPLIT, replay.SUPPLEMENT):
            shift = boundary - 90000
            self.assertTrue(replay.build_events(e + shift, r + shift, p)[0].empty)
        keep = (e < 90000) | (e > 92500)
        self.assertTrue(replay.build_events(e[keep], r[keep], p[keep])[0].empty)
        with self.assertRaises(ValueError):
            replay.build_events(e[::-1], r, p)

    def test_archived_hours(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            base = root / "BTC" / "oracle" / "2026-12-20"
            base.mkdir(parents=True)
            for h in ["07", "08"]:
                with gzip.open(base / f"BTC-oracle-20261220T{h}.jsonl.gz", "wt") as f:
                    print(json.dumps({"h": h}), file=f)
            self.assertEqual(
                list(records(root, "BTC", "oracle", "20261220T07")), [{"h": "07"}]
            )
            self.assertEqual(list(records(root, "BTC", "absent", "20261220T07")), [])


class FitTests(unittest.TestCase):
    def test_corrupt_coverage_or_reports_raise(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "okx"
            root.mkdir()
            rows = root / "BTC.csv.gz"
            windows = root / "coverage.json"
            pd.DataFrame({"t": [500], "id": ["a"]}).to_csv(rows, index=False)
            windows.write_text('{"BTC":[[0,1000]]}')
            entry = {
                "coverage_sha256": hashlib.sha256(windows.read_bytes()).hexdigest(),
                "symbols": {
                    "BTC": {"sha256": hashlib.sha256(rows.read_bytes()).hexdigest()}
                },
            }
            (root / "manifest.json").write_text(json.dumps(entry))
            self.assertEqual(score.checked_reports(root, "BTC")[1], [[0, 1000]])
            for path in [windows, rows]:
                old = path.read_bytes()
                path.write_bytes(old + b" ")
                with self.assertRaisesRegex(ValueError, "Changed liquidation input"):
                    score.checked_reports(root, "BTC")
                path.write_bytes(old)

    def frame(self):
        rng = np.random.default_rng(100)
        data = pd.DataFrame(
            rng.normal(size=(150, len(replay.FEATURES))), columns=replay.FEATURES
        )
        data["period"] = ["train"] * 110 + ["later"] * 40
        data["mark_bp"] = rng.normal(size=150)
        data["net"] = rng.normal(size=150) - 20
        data["bust"] = (data.net < -21).astype(int)
        for key in (*score.CONTINUOUS, *score.FORCED):
            data[key] = rng.random(150)
        return data

    def test_later_labels_do_not_fit_forecasts(self):
        a = self.frame()
        b = a.copy()
        b.loc[b.period == "later", score.TARGETS] = 0
        self.assertEqual(score.predict(a), score.predict(b))
        self.assertEqual(score.train_gates(a), score.train_gates(b))
        for c in ["forecast", "pred_move", "pred_bust", "keep_forecast"]:
            pd.testing.assert_series_equal(a[c], b[c])
        self.assertTrue(a.pred_bust.between(0, 1).all())

    def test_missing_and_true_zero_are_different(self):
        data = self.frame()
        data["exhaustion"] = 0.0
        data.loc[111, "exhaustion"] = 0.1
        data.loc[112, "exhaustion"] = np.nan
        data["refill"] = np.nan
        data.loc[112, "cascade"] = 0.0
        data.loc[113, "cascade"] = np.nan
        score.train_gates(data)
        self.assertEqual(data.keep_exhaustion.sum(), 1)
        self.assertEqual(data.exhaustion.count(), 149)
        self.assertFalse(data.keep_cascade[112])
        self.assertFalse(data.keep_cascade[113])
        self.assertFalse(data.keep_refill.any())

    def test_empty_baseline_and_thin_sample(self):
        a = self.frame()
        a["hour"] = 0
        a["slow"] = a["longer"] = a["trend"] = a["net"]
        a["retraced"] = 0
        a["cascade"] = np.nan
        a.loc[44, "cascade"] = 1.0
        score.train_gates(a)
        small = score.evaluate(a, "cascade", "BTC", "later")
        self.assertEqual(small["eligible"], 1)
        self.assertEqual(small["delta"], 0.0)
        self.assertEqual(small["ci"], [None, None])
        empty = score.evaluate(a.iloc[0:0], "cascade", "BTC", "extra")
        self.assertIsNone(empty["net"])
        self.assertIsNone(empty["baseline"])
        self.assertEqual(empty["n"], 0)

    def test_block_pairing(self):
        data = pd.DataFrame(
            {"net": [-1.0, 2.0] * 20, "hour": np.repeat(np.arange(20), 2)}
        )
        avg, delta = score.intervals(data, data.net > 0)
        np.testing.assert_allclose(avg, [2, 2])
        np.testing.assert_allclose(delta, [1.5, 1.5])
