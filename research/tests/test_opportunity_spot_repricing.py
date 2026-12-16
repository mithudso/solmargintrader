"""No network, account or forward data needed for these checks."""

import hashlib
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import spot_repricing as study


def frame(n=500):
    rng = np.random.default_rng(248)
    prices = 100 * np.exp(rng.normal(0.001, 0.04, n).cumsum())
    return pd.DataFrame(
        {
            "open": prices,
            "high": prices,
            "low": prices,
            "close": prices,
            "volume": 100,
        },
        index=pd.date_range("2021", periods=n, tz="UTC"),
    )


class SpotRepricing(unittest.TestCase):
    def test_reject_changed_source_or_receipts(self):
        data = frame()
        digest = hashlib.sha256(data.to_csv().encode()).hexdigest()
        prior = {"sha256": dict.fromkeys(study.ASSETS, digest), "pages": {"url": "old"}}
        with patch.object(study.spot_check, "fetch", return_value=data):
            with self.assertRaisesRegex(ValueError, "receipts"):
                study._reference(prior)
            data.iloc[-2, -1] = 55
            with self.assertRaisesRegex(ValueError, "normalized"):
                study._reference(prior)

    def test_dated_fee_charged_both_ways_after_entry_gap(self):
        data = frame(3)
        data.iloc[0, :4] = 1.0
        data.iloc[1:, :4] = 100.0
        data.loc[data.index[-1], ["high", "close"]] = 101.0
        target = {"trade": pd.Series([1.0, 1.0, 0.0], index=data.index)}
        prior = {"trade": 100 * (1.01 * 0.9973 / 1.0027 - 1)}
        scores, changes = study._score(data, target, prior)
        trade = scores["trade"]
        net_factor = 1.01 * 0.9908 / 1.0092
        self.assertAlmostEqual(trade["net_pct"]["92"], 100 * (net_factor - 1))
        self.assertAlmostEqual(changes["trade"].sum(), 1e4 * np.log(net_factor))
        sequential = 1.01 * (0.991 * 0.9998) / (1.009 * 1.0002)
        self.assertAlmostEqual(
            trade["net_pct_fee_on_slipped_fill"], 100 * (sequential - 1)
        )
        self.assertTrue(trade["positive_to_nonpositive"])
        self.assertAlmostEqual(trade["break_even_all_in_bp"], 1e4 / 201, delta=0.00006)
        self.assertEqual(trade["at_92bp"]["round_trips"], 1)
        with self.assertRaisesRegex(ValueError, "27 bp"):
            study._score(data, target, {"trade": 0.0})
        with self.assertRaisesRegex(ValueError, "census"):
            study._score(data, target, {})

    def test_daily_schedules_include_warmup_and_ignore_future_prices(self):
        data = frame()
        prior = study._daily(data.iloc[:450], data.close.iloc[:450])
        data.iloc[450:, :4] *= 12
        full = study._daily(data, data.close)
        self.assertEqual(len(full), 18)
        self.assertNotIn("30/ewma", full)
        for key, target in prior.items():
            self.assertEqual(target.index[0], pd.Timestamp("2021-12-31", tz="UTC"))
            pd.testing.assert_series_equal(target, full[key].loc[target.index])
        pd.testing.assert_series_equal(
            full["vol_only"],
            (0.30 / np.sqrt(365 * study.forecasts(data.close).ewma))
            .clip(upper=1)
            .loc["2021-12-31":],
        )

    def test_hourly_break_retained_and_missing_sample_rejected(self):
        result = json.loads((study.RESULTS / "spot_repricing.json").read_text())
        with patch.object(study.spot_check, "samples", return_value=[]):
            samples = list(study._earlier())
            self.assertEqual(len(samples), 2)
            for asset, bars, record, digest in samples:
                key = f"{asset}/{record['first_open']}"
                self.assertEqual(digest, result["earlier_pilots"][key]["sha256"])
                self.assertEqual(len(bars), record["bars"])
                self.assertEqual(bars.index[-1].isoformat(), record["last_open"])
            with (
                patch.object(study, "spot", return_value=frame()),
                self.assertRaisesRegex(ValueError, "boundaries"),
            ):
                list(study._earlier())

    def test_stored_path_census_fee_stresses_and_thresholds(self):
        result = json.loads((study.RESULTS / "spot_repricing.json").read_text())
        prior = json.loads((study.RESULTS / "frontier_reference.json").read_text())
        self.assertEqual(result["daily_sha256"], prior["sha256"])
        self.assertEqual(result["fee_observation"]["taker_bp"], 90)
        self.assertEqual(result["fee_plus_slippage_per_side_bp"]["92"], [90, 2])
        for asset in study.ASSETS:
            paths = result["daily_2022_2025"][asset]
            expected = study._controls(asset, prior)
            self.assertEqual(set(paths), set(expected))
            for name, performance in expected.items():
                self.assertAlmostEqual(paths[name]["net_pct"]["27"], performance)
        rows = [
            row
            for group in result["daily_2022_2025"].values()
            for row in group.values()
        ]
        rows += [
            row
            for group in result["earlier_pilots"].values()
            for row in group["paths"].values()
        ]
        self.assertEqual(len(rows), 89)
        for row in rows:
            nets = row["net_pct"]
            self.assertEqual(set(nets), set(map(str, study.ASSUMPTIONS)))
            ordered = [nets[str(k)] for k in sorted(study.ASSUMPTIONS)]
            self.assertTrue(np.all(np.diff(ordered) <= 0))
            self.assertEqual(
                row["positive_to_nonpositive"], nets["27"] > 0 >= nets["92"]
            )
            for rate, net in nets.items():
                threshold = row["break_even_all_in_bp"] or 0
                self.assertEqual(net > 0, int(rate) < threshold)
        intervals = result["gate_92bp_paired_log_bp_day_60d_simultaneous"]
        self.assertEqual(len(intervals), 16)
        for estimate, lower, upper in intervals.values():
            self.assertLessEqual(lower, estimate)
            self.assertLessEqual(estimate, upper)
