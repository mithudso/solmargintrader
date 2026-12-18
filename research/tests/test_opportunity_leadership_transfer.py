"""Offline checks on participation controls and shared event support."""

import itertools
import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities import leadership_transfer as study
from research.opportunities.daily_signals import PEERS


def features(n=40):
    index = pd.date_range("2022", periods=n, tz="UTC")
    return pd.DataFrame(
        {
            "eligible": False,
            "excess": 1.0,
            "before": 6,
            "now": 6,
            "retained": 5,
            "sd": 0.02,
            "above": True,
        },
        index=index,
    )


def matched_times(positions):
    frame = features()
    frame.loc[frame.index[positions], "eligible"] = True
    frame.loc[frame.index[positions[-1]], ["excess", "retained"]] = [0.0, 4]
    return frame


class LeadershipTransfer(unittest.TestCase):
    def test_conditional_overlap_matches_all_84_possible_six_coin_sets(self):
        # Keep the first six fixed. Only endpoint identities change.
        x = pd.DataFrame(
            100.0,
            index=pd.date_range("2021-08-01", periods=210, tz="UTC"),
            columns=["BTC", *PEERS],
        )
        x.iloc[-4, 1:7] = 110
        observed = []
        for group in itertools.combinations(range(1, 10), 6):
            x.iloc[-1, 1:] = 90
            x.iloc[-1, list(group)] = 110
            row = study._features(x, "2022").iloc[-1]
            self.assertTrue(row.eligible)
            self.assertEqual((row.before, row.now), (6, 6))
            self.assertEqual(row.excess, row.retained - 4)
            observed.append(int(row.retained))
        self.assertEqual(len(observed), 84)
        self.assertEqual(np.mean(observed), 4)
        self.assertEqual(sum(k >= 5 for k in observed), 19)
        x.iloc[-20, 9] = np.nan
        self.assertFalse(study._features(x, "2022").eligible.iloc[-1])

    def test_requires_matching_both_endpoint_counts_trend_and_volatility(self):
        base = matched_times([0, 7])
        self.assertEqual(study._pairs(base), [(0, 7)])
        for col, value in [("before", 5), ("now", 7), ("above", False), ("sd", 0.026)]:
            frame = base.copy()
            frame.loc[frame.index[0], col] = value
            self.assertEqual(study._pairs(frame), [])

    def test_earlier_control_allowed_and_cannot_be_reused(self):
        frame = matched_times([9, 16])
        frame.loc[frame.index[0], ["eligible", "excess"]] = [True, -1.0]
        frame.loc[frame.index[[23, 30]], "eligible"] = True
        self.assertEqual(study._pairs(frame), [(9, 0), (23, 16)])

    def test_nearest_earlier_match_ties_and_nonoverlap(self):
        frame = matched_times([0, 1, 8])
        self.assertEqual(study._pairs(frame), [(0, 8)])
        frame.loc[frame.index[0], "sd"] = 0.021
        self.assertEqual(study._pairs(frame), [(1, 8)])
        frame.loc[frame.index[14], ["eligible", "excess"]] = [True, -1.0]
        self.assertEqual(study._pairs(frame), [(1, 8)])
        self.assertEqual(study._pairs(matched_times([0, 6])), [])

    def test_outcome_uses_next_open_and_missing_endpoint_does_not_rematch(self):
        frame = matched_times([0, 1, 8])
        opens = pd.DataFrame(100.0, index=frame.index, columns=PEERS)
        opens.iloc[0] = 500
        opens.iloc[8] = 120
        report = study._comparison(frame, opens)
        self.assertAlmostEqual(report["mean_difference"], 0.2 * 0.9918 / 1.0082)
        self.assertEqual(report["complete_pairs"], 1)
        self.assertIsNone(report["mean_without_best"])
        opens.iloc[1, 1] = np.nan
        missing = study._comparison(frame, opens)
        self.assertEqual(len(missing["pairs"]), 1)
        self.assertEqual(missing["complete_pairs"], 0)
        self.assertIsNone(missing["mean_difference"])
        self.assertIsNone(study._basket(opens, len(opens) - 8))
        json.dumps(missing, allow_nan=False)
        with self.assertRaises(ValueError):
            study._comparison(frame, opens.drop(columns="SOL"))

    def test_consolidate_multiasset_signals_and_respect_24h_spacing(self):
        clock = pd.date_range("2022", periods=26, freq="h", tz="UTC")
        counts = study._support([clock[24], clock[0], clock[0], clock[23]])
        self.assertEqual(
            counts,
            {"asset_events": 4, "unique_times": 3, "utc_days": 2, "spaced_24h": 2},
        )

    def test_full_book_is_unscored_in_transfer(self):
        days = pd.date_range("2022", periods=5, tz="UTC")
        hours = pd.date_range("2022", periods=120, freq="h", tz="UTC")
        daily = pd.DataFrame({"durable": 1.0, "leaders": 1.0}, index=days)
        prices = pd.DataFrame(
            {"btc": 100.0, "sol": 100.0, "sol_open": 100.0}, index=hours
        )
        prices.iloc[30, 0] = 98
        prices.iloc[31, 1] = 101
        row = study._transfer(
            {"SOL": prices, "ETH": prices}, daily, "2022-01-01", "2022-01-05"
        )
        self.assertIsNone(row["full_book_entries"])
        self.assertEqual(row["book_observations"], 0)
        counts = row["pooled"]["without_book_entries"]
        self.assertEqual(counts["asset_events"], 2)
        self.assertEqual(counts["unique_times"], 1)

    def test_next_day_gate_timestamp_and_signal_while_held(self):
        days = pd.date_range("2022", periods=10, tz="UTC")
        hours = pd.date_range("2022", periods=24 * 10, freq="h", tz="UTC")
        daily = pd.DataFrame({"durable": 1.0, "leaders": 0.0}, index=days)
        daily.loc[days[0], "leaders"] = 1
        hourly = pd.DataFrame(
            {"round_trip": 0.0, "defense_trigger": 0.0, "defense_shock": 0.0},
            index=hours,
        )
        hourly.loc[hours[[20, 23, 56, 191]], "round_trip"] = 1
        stages = study._clocks(hourly, daily)
        self.assertEqual(len(stages["fresh_round_trip"]), 4)
        self.assertEqual(len(stages["during_durable"]), 3)
        # Same-day gate cannot enter until the 23:00 bar closes. It expires in a week.
        self.assertEqual(list(stages["candidates"]), [hours[24], hours[57]])
        self.assertEqual(list(stages["without_book_entries"]), [hours[24]])
