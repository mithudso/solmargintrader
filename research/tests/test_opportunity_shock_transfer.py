"""Offline fixtures for cross-market reuse of the three hourly hypotheses."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import shock_transfer as transfer


def _bars():
    index = pd.date_range("2021-10-01", "2022-01-03 23:00", freq="h", tz="UTC")
    bars = pd.DataFrame({"btc": 100.0, "sol": 100.0, "sol_open": 100.0}, index=index)
    bars.loc["2021", "sol"] = np.linspace(90, 100, 2208)
    bars.loc["2022-01-01 01:00", ["btc", "sol"]] = [98, 99.4]
    bars.loc["2022-01-01 02:00", "sol"] = 101
    # Signal on bar 02, next open 03, exit open one day later.
    bars.loc["2022-01-01 02:00", "sol_open"] = 90
    bars.loc["2022-01-02 03:00", "sol_open"] = 110
    return bars


class TransferTest(unittest.TestCase):
    def test_fixed_capital_idle_cash_and_drawdown_from_start(self):
        # Equal initially funded sleeves. One halves and then doubles, one stays
        # in cash. A daily rebalanced portfolio would gain 12.5% instead.
        logs, drawdown = transfer._combine(
            {"A": pd.Series(np.log([0.5, 2.0])), "B": pd.Series([0.0, 0.0])}
        )
        np.testing.assert_allclose(np.exp(logs.cumsum()), [0.75, 1.0])
        self.assertAlmostEqual(drawdown, 0.25)

    def test_mismatched_calendar_or_missing_asset_cannot_change_weights(self):
        with self.assertRaises(ValueError):
            transfer._combine({"A": pd.Series([0.1]), "B": pd.Series([0.1, 0.2])})
        with self.assertRaises(ValueError):
            transfer._combine({"A": pd.Series([np.nan]), "B": pd.Series([0.1])})
        with self.assertRaises(ValueError):
            transfer._aggregate({})

    def test_delay_costs_and_unmoved_decision(self):
        bars = _bars()
        report, _, buys = transfer._sleeve(bars, "2022-01-01")
        row = report["arms"]["round_trip"]
        self.assertEqual(
            buys["round_trip"], {pd.Timestamp("2022-01-01 03:00", tz="UTC")}
        )
        self.assertAlmostEqual(row["net"], 1.1 * 0.9918 / 1.0082 - 1)
        self.assertAlmostEqual(row["gross"], 0.1)
        self.assertAlmostEqual(row["high_cost"], 1.1 * 0.989 / 1.011 - 1)
        self.assertAlmostEqual(row["late"], 0.9918 / 1.0082 - 1)
        self.assertEqual(report["events"]["round_match"]["selected"], 1)
        bars.loc["2022-01-01 03:00", "sol_open"] = np.nan
        bars.loc["2022-01-01 04:00", "sol_open"] = 105
        changed, _, later = transfer._sleeve(bars, "2022-01-01")
        self.assertEqual(
            later["round_trip"], {pd.Timestamp("2022-01-01 04:00", tz="UTC")}
        )
        self.assertEqual(changed["arms"]["round_trip"]["deferred_switches"], 1)
        self.assertAlmostEqual(
            changed["arms"]["round_trip"]["net"], 110 / 105 * 0.9918 / 1.0082 - 1
        )

    def test_common_shock_counts_one_entry_hour(self):
        replay = transfer._sleeve(_bars(), "2022-01-01")
        panel = transfer._aggregate(dict.fromkeys(transfer.ASSETS, replay))
        row = panel["arms"]["round_trip"]
        self.assertEqual(row["distinct_entry_hours"], 1)
        self.assertEqual(row["sleeve_entries"], 8)
        self.assertAlmostEqual(row["net"], replay[0]["arms"]["round_trip"]["net"])
        self.assertAlmostEqual(row["without_best_market"], row["net"])
        self.assertIsNone(panel["contrasts"]["round_trip"]["cash"]["adjusted_interval"])
        json.dumps(panel, allow_nan=False)

    def test_calibration_failure_preserves_other_arms_without_reweighting(self):
        flat = _bars()
        flat.loc["2021", "sol"] = 100
        data = dict.fromkeys(transfer.ASSETS, transfer._sleeve(_bars(), "2022-01-01"))
        data["ZEC"] = transfer._sleeve(flat, "2022-01-01")
        panel = transfer._aggregate(data)
        self.assertIn(
            "unavailable", panel["markets"]["ZEC"]["events"]["stop_calibration"]
        )
        self.assertIn("stop", panel["arms"])
        self.assertNotIn("calibrated_stop", panel["arms"])
        self.assertIsNone(panel["contrasts"]["defense"]["calibrated_stop"])

    def test_pinned_hourly_members_no_sol_or_downloads(self):
        bars = _bars()

        def load(asset, minutes, *, manifest=transfer.kraken_data.SOURCES):
            self.assertEqual(minutes, 60)
            self.assertEqual(
                manifest,
                transfer.kraken_data.SOURCES
                if asset in ("BTC", "ZEC")
                else transfer.btc_filter.SOURCES,
            )
            return pd.DataFrame(
                {
                    "open": bars.sol_open,
                    "close": bars.btc if asset == "BTC" else bars.sol,
                }
            )

        with (
            patch.object(transfer.kraken_data, "load", side_effect=load) as reader,
            patch.object(transfer.kraken_data, "download", side_effect=AssertionError),
            patch.object(transfer, "WINDOWS", (("2022-01-01", "2022-01-03"),)),
        ):
            report = transfer.run()
        self.assertEqual(
            [c.args[0] for c in reader.call_args_list],
            ["BTC", "ETH", "ZEC", "ADA", "BCH", "DOT", "LINK", "LTC", "XRP"],
        )
        self.assertEqual(len(report["manifests"]), 2)
        self.assertEqual(
            report["panels"]["2022-01-01"]["arms"]["round_trip"][
                "distinct_entry_hours"
            ],
            1,
        )
        json.dumps(report, allow_nan=False)
