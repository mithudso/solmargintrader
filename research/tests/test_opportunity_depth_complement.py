"""Coverage, timing and linear futures arithmetic for complementary dates."""

import hashlib
import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities import depth_complement as study


class DepthComplement(unittest.TestCase):
    def setUp(self):
        self.hours = pd.date_range("2023-01-02 01:00", periods=4, freq="h", tz="UTC")
        self.book = pd.DataFrame({-1: 2.0, 1: 3.0}, index=self.hours)
        ix = pd.date_range(self.hours[0], periods=48, freq="5min")
        self.prices = pd.Series(100.0, index=ix)

    def test_exact_hours_exclude_first_and_both_daily_boundaries(self):
        for year, days in [(2023, 365), (2024, 366), (2025, 365)]:
            hours = study.grid(year)
            self.assertEqual(len(hours), (days - 12) * 23)
            self.assertTrue((hours.day > 1).all())
            self.assertEqual(set(hours.hour), set(range(1, 24)))
            for t in [hours - pd.Timedelta("60s"), hours + 2 * study.STEP]:
                self.assertTrue(hours.normalize().equals(t.normalize()))
        for bad in ("2023-01-01 01:00", "2023-01-02 00:00", "2023-01-02 23:55"):
            with self.assertRaisesRegex(ValueError, "schedule"):
                study.panel(
                    pd.DatetimeIndex([bad], tz="UTC"), self.book, self.prices, []
                )

    def test_open_alignment_and_each_missing_bar(self):
        self.prices.iloc[:4] = [1, 100, 105, 900]
        bars = self.prices.drop(self.prices.index[[12, 25, 38]])
        panel = study.panel(self.hours, self.book, bars, [])
        self.assertEqual(panel.ratio.iloc[0], 1.05)
        self.assertTrue(panel.ratio.iloc[1:].isna().all())
        report = study.summarize(panel)
        self.assertEqual(report["missing_price_path_with_depth"], 3)
        self.assertEqual(report["observed_ask_heavy"], 4)
        self.assertEqual(report["usable"]["signals"], 1)
        self.assertEqual(report["usable"]["matched"], 0)
        net = report["usable"]["net_bp_by_one_way_cost"]["5"]
        self.assertAlmostEqual(net["all_signals"], 500 - 5 * 2.05)

    def test_funding_boundaries_and_missing_depth_are_excluded(self):
        events = [
            (self.hours[0] + study.STEP).value // 1000,
            (self.hours[1] + 2 * study.STEP).value // 1000,
            (self.hours[2] + 2 * study.STEP).value // 1000 + 1,
        ]
        panel = study.panel(self.hours, self.book.iloc[:3], self.prices, events)
        self.assertEqual(panel.funding.tolist(), [True, True, False, False])
        result = study.summarize(panel)
        self.assertEqual(result["eligible"], 1)
        self.assertEqual(result["missing_depth"], 1)
        self.assertEqual(result["funding_overlaps_with_prices_and_depth"], 2)

    def test_controls_are_event_weighted_and_trim_corresponding_signals(self):
        stamps = [
            "2023-01-02 01",
            "2023-01-03 01",
            "2023-01-04 01",
            "2023-01-05 01",
            "2023-01-02 02",
            "2023-01-03 02",
            "2023-02-03 02",
            "2024-01-03 02",
            "2023-01-06 01",
        ]
        data = pd.DataFrame(
            {
                "pressure": [-0.2, -0.3, 0.1, 0.3, -0.25, 0.1, 0.4, 0.5, np.nan],
                "ratio": [1.02, 1.03, 1.02, 0.98, 0.99, 1.09, 2.0, 3.0, 4.0],
                "funding": False,
            },
            index=pd.to_datetime(stamps, utc=True),
        )
        result = study.summarize(data)
        score = result["usable"]
        self.assertEqual(score["matched"], 3)
        self.assertAlmostEqual(
            score["net_bp_by_one_way_cost"]["2"]["control"], 300 - 2 * 2.03
        )
        trim = result["without_two_best"]
        self.assertEqual(trim["matched"], 1)
        self.assertAlmostEqual(trim["net_bp_by_one_way_cost"]["2"]["excess"], -999.8)
        self.assertLess(trim["break_even_one_way_bp"], 0)

    def test_archived_census_and_price_stresses(self):
        result = json.loads(study.OUTPUT.read_bytes())
        for path in (study.MANIFEST, study.EXTRA, study.FUNDING):
            self.assertEqual(
                result["source_manifest_sha256"][path.name],
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        self.assertEqual(set(result["assets"]), {"SOL", "ZEC"})
        for asset in result["assets"].values():
            pool = asset["pooled"]
            self.assertEqual(pool["scheduled_hours"], 24380)
            self.assertEqual(set(asset["years"]), {"2023", "2024", "2025"})
            self.assertEqual(
                pool["usable"]["signals"],
                sum(y["usable"]["signals"] for y in asset["years"].values()),
            )
            for row in [pool, *asset["years"].values()]:
                self.assertEqual(
                    row["scheduled_hours"],
                    sum(
                        row[k]
                        for k in (
                            "eligible",
                            "missing_depth",
                            "missing_price_path_with_depth",
                            "funding_overlaps_with_prices_and_depth",
                        )
                    ),
                )
                self.assertEqual(
                    row["usable"]["signals"] - 2, row["without_two_best"]["signals"]
                )
                for sample in (row["usable"], row["without_two_best"]):
                    gross = sample["mean_gross_bp"]
                    for b in (2, 5, 10):
                        net = sample["net_bp_by_one_way_cost"][str(b)]
                        self.assertAlmostEqual(
                            net["all_signals"], gross - b * (2 + gross / 1e4), places=5
                        )
                        self.assertAlmostEqual(
                            net["paired_signals"] - net["control"],
                            net["excess"],
                            places=5,
                        )
