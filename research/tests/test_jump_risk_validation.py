"""Causal frozen gates, coverage and paired return semantics."""

import gzip
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import pandas as pd

from research.jump_reversal import risk_validation as rv


def model():
    size = len(rv.FEATURES)
    coef = np.zeros((size, 3))
    coef[0, 1] = 0.1
    coef[0, 2] = -1.0
    return {
        "feature_names": rv.FEATURES,
        "targets": ["mark_bp", "bust", "net"],
        "mean": [0.0] * size,
        "scale": [1.0] * size,
        "center": [0, 0.2, -8],
        "coefficients": coef.tolist(),
        "offset": [0.0] * size,
        "risk_cutoff": 0.2,
    }


def inputs():
    x = pd.DataFrame({k: [0.0, 0.0, 0.0, 0.0] for k in rv.FEATURES})
    x["bp"] = [0.0, 1.0, -5.0, np.nan]
    for k in rv.RULES:
        if k != "all":
            x[k] = [0.0, 1.0, 2.0, np.nan]
    return x


def cutoffs():
    return {k: {"q80": -8 if k == "forecast" else 1.0} for k in rv.RULES}


def scored():
    x = inputs()
    rv.apply_frozen(x, model(), cutoffs())
    x["symbol"] = ["BTC", "BTC", "ZEC", "ZEC"]
    x["net"] = [-10.0, -100.0, 30.0, 100.0]
    x["mark_bp"] = [-1.0, 1.0, 5.0, 10.0]
    x["bust"] = [0, 1, 0, 0]
    x["touch_even"] = [False, False, True, True]
    x["seconds_to_bust"] = [np.nan, 5.0, np.nan, np.nan]
    x["hour"] = range(4)
    for k in (*rv.STRESS, "mae_bp", "mfe_bp"):
        x[k] = x.net
    return x


class FrozenRisk(unittest.TestCase):
    def test_nonfinite_signals_do_not_select(self):
        frame = inputs()
        frame.loc[0, ["cascade", "refill"]] = np.inf
        rv.apply_frozen(frame, model(), cutoffs())
        self.assertFalse(frame.keep_cascade[0])
        self.assertFalse(frame.keep_refill[0])

    @patch.object(
        rv.prepare, "load_events", return_value=(pd.DataFrame(), {"usable": 0})
    )
    def test_quiet_symbol_is_distinct_from_an_invalid_training_archive(self, _load):
        args = (Path("."), "BTC", "20240101T00", Path("."))
        self.assertEqual(rv.prepare.extract(args, allow_quiet=True)[1]["usable"], 0)
        with self.assertRaisesRegex(ValueError, "No eligible events"):
            rv.prepare.extract(args)

    def test_cutoffs_ties_missing_and_negative_ranks(self):
        x = scored()
        self.assertEqual(x.low_risk.tolist(), [True, False, True, False])
        self.assertEqual(x.keep_forecast.tolist(), [True, False, True, False])
        self.assertEqual(x.keep_scaled.tolist(), [False, True, True, False])
        self.assertEqual(x.keep_kraken.tolist(), [False, True, True, False])
        self.assertEqual(x.pred_bust[2], 0.0)
        self.assertTrue(np.isnan(x.pred_bust[3]))

    def test_outcomes_and_later_values_cannot_change_earlier_signals(self):
        a = scored()
        b = a.copy()
        b["net"] = 900
        b["bust"] = 1
        b.loc[3, rv.FEATURES] = 200
        rv.apply_frozen(b, model(), cutoffs())
        for k in [
            "pred_bust",
            "forecast",
            "low_risk",
            *["keep_" + s for s in rv.RULES],
        ]:
            pd.testing.assert_series_equal(a[k][:3], b[k][:3])

    def test_frozen_replay_detects_drift_and_feature_change(self):
        a = scored()
        rv.compare_history(a, model(), cutoffs())
        a.loc[1, "keep_scaled"] = False
        with self.assertRaisesRegex(ValueError, "drift"):
            rv.compare_history(a, model(), cutoffs())
        with self.assertRaisesRegex(ValueError, "model"):
            rv.apply_frozen(
                a, {**model(), "feature_names": rv.FEATURES[::-1]}, cutoffs()
            )

    def test_missing_risk_stays_outside_both_denominators(self):
        a = rv.summarize(scored(), "later", "pooled", "all")
        self.assertEqual([a[k] for k in ("n", "missing", "kept")], [3, 1, 2])
        self.assertEqual(a["net"], 10)
        self.assertAlmostEqual(a["per_signal"], 20 / 3)
        self.assertAlmostEqual(a["delta"], 100 / 3)
        self.assertEqual(a["rejected"], -100)
        self.assertEqual(a["random_matched_net"], (-55 + 30) / 2)
        self.assertEqual(a["selection_edge"], 22.5)
        self.assertEqual(a["ci"], [None, None])
        self.assertEqual(a["busted_before_exit"], 1)
        self.assertEqual(a["median_bust_sec"], 5.0)
        self.assertEqual(sum(b["n"] for b in a["calibration"]), 3)

    def test_no_signals_differs_from_all_rejected(self):
        frame = scored()
        frame["low_risk"] = False
        none = rv.summarize(frame.iloc[0:0], "later", "BTC", "refill")
        skipped = rv.summarize(frame, "later", "pooled", "all")
        self.assertIsNone(none["per_signal"])
        self.assertIsNone(skipped["net"])
        self.assertIsNone(skipped["random_matched_net"])
        self.assertEqual(skipped["per_signal"], 0.0)
        self.assertEqual(skipped["kept"], 0)
        json.dumps([none, skipped], allow_nan=False)

    def test_probability_endpoints_and_constant_delta_interval(self):
        f = pd.concat([scored().iloc[:1]] * 8, ignore_index=True)
        f["hour"] = range(8)
        f["pred_bust"] = [0.0, 0.1, 0.2, 0.3, 0.5, 0.6, 0.8, 1.0]
        f["low_risk"] = False
        row = rv.summarize(f, "later", "pooled", "all")
        self.assertEqual([b["n"] for b in row["calibration"]], [1, 1, 1, 1, 4])
        self.assertEqual(row["ci"], [10.0, 10.0])

    def test_exclusive_window_discards_warmup_and_crossing(self):
        bounds = rv.WINDOWS["later"]
        a, b = [pd.Timestamp(x).value // 1_000_000 for x in bounds]
        f = pd.DataFrame(
            {
                "at": [a - 1, a, b - 60001, b - 60000, b],
                "close_at": [a, a + 1000, b - 1000, b - 500, b + 50],
            }
        )
        self.assertEqual(rv.window(f, *bounds).index.tolist(), [1, 2])

    def test_hash_is_enforced(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample"
            p.write_bytes(b"valid")
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            rv.verify(p, digest)
            p.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "Changed input"):
                rv.verify(p, digest)

    @patch.object(rv, "FORWARD_START", "20240101T00")
    @patch.object(rv.prepare, "COINS", ("BTC",))
    @patch.object(rv, "STREAMS", ("oracle",))
    def test_snapshot_binds_exact_clock_and_shard_digests(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            b = root / "snapshot.zip"
            digest = hashlib.sha256()
            with ZipFile(b, "x") as z:
                for hour, day in [
                    ("20231231T23", "2023-12-31"),
                    ("20240101T00", "2024-01-01"),
                ]:
                    name = f"BTC/oracle/{day}/BTC-oracle-{hour}.jsonl.gz"
                    content = gzip.compress(b"sample\n", mtime=0)
                    z.writestr(name, content)
                    digest.update(
                        f"{hashlib.sha256(content).hexdigest()}  {name}\n".encode()
                    )
                z.writestr(
                    "receipt.json",
                    json.dumps(
                        {
                            "start": rv.FORWARD_START,
                            "until": "20240101T0002",
                            "end_hour": "20240101T00",
                            "shards": 2,
                            "rows": 2,
                            "sha256": digest.hexdigest(),
                        }
                    ),
                )
            self.assertEqual(
                rv.read_snapshot(b, root / "out", "20240101T0002")["shards"], 2
            )
            with self.assertRaisesRegex(ValueError, "cutoff"):
                rv.read_snapshot(b, root / "bad", "20240101T0003")
            with ZipFile(b, "a") as z:
                z.writestr("unexpected.txt", "bad")
            with self.assertRaisesRegex(ValueError, "integrity"):
                rv.read_snapshot(b, root / "extra", "20240101T0002")
