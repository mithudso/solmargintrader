"""Fixtures for the BTC shock path experiments. No market data or network."""

import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities.shock_paths import (
    ARMS,
    Event,
    _matches,
    _protection,
    build,
    calibrated_stop,
)


def _bars(size=100):
    index = pd.date_range("2022-01-01", periods=size, freq="h", tz="UTC")
    return pd.DataFrame({"btc": 100.0, "sol": 100.0}, index=index)


def _trend():
    frame = _bars(225)
    # The first 20 down hours establish a zero SOL reference return.
    frame.iloc[1:41:2, 0] = 99.5
    frame.iloc[50:101, 1] = np.linspace(100, 150, 51)
    frame.iloc[[101, 105], 0] = 99.5
    frame.iloc[101:105, 1] = 148
    frame.iloc[105:108, 1] = 146
    frame.iloc[108:120, 1] = 160
    frame.iloc[120:170, 1] = 120
    frame.iloc[170:, 1] = 175
    return frame


class TestShockPaths(unittest.TestCase):
    def test_resilience_vs_rebound_path_and_holding_time(self):
        for first, expected in [(99.4, 24), (99, 0), (97, 0)]:
            bars = _bars()
            bars.iloc[2, 0] = 98.0
            bars.iloc[2:4, 1] = (first, 101)
            targets, info = build(bars)
            self.assertEqual(tuple(targets), ARMS)
            self.assertEqual(targets.round_trip.sum(), expected)
            self.assertEqual(targets.round_strength.sum(), 24)
            self.assertEqual(targets.round_all.iloc[3:27].sum(), 24)
            self.assertEqual(info["round_trip"]["returned"], 1)
            self.assertEqual(info["price_proxy"], "close")
            json.dumps(info, allow_nan=False)

    def test_rejected_trip_locks_other_starts_and_next_panel_resets(self):
        bars = _bars()
        bars.iloc[[1, 5, 26], 0] = 99
        bars.iloc[[6, 27], 1] = 100.5
        targets, info = build(bars)
        self.assertEqual(info["round_trip"]["starts"], 2)
        self.assertEqual(targets.round_trip.iloc[6], 0)
        self.assertEqual(targets.round_trip.iloc[27], 1)
        targets, _ = build(bars, first=bars.index[5])
        self.assertEqual(targets.round_trip.iloc[6], 1)
        self.assertEqual(targets.round_all.iloc[:5].sum(), 0)

    def test_first_return_inclusive_expiry_and_timeout(self):
        for hours in [6, 7]:
            frame = _bars(45)
            frame.iloc[1 : 1 + hours, 0] = 99
            frame.iloc[1 + hours, 0] = 100.15
            targets, info = build(frame)
            self.assertEqual(info["round_trip"]["expired"], int(hours == 7))
            self.assertEqual(targets.round_all.sum(), 24 if hours == 6 else 0)

    def test_missing_and_right_censored_events(self):
        frame = _bars(15)
        frame.iloc[[1, 8, 14], 0] = 98
        frame.iloc[2, 0] = np.nan
        frame.iloc[9, 1] = np.nan
        targets, info = build(frame)
        self.assertEqual(info["round_trip"]["interrupted"], 1)
        self.assertEqual(info["round_trip"]["missing_sol"], 1)
        self.assertEqual(targets.round_all.sum(), 0)
        frame.iloc[8, 0] = 100
        _, info = build(frame)
        self.assertEqual(info["round_trip"]["incomplete"], 1)
        self.assertEqual(info["second"]["interrupted"], 1)
        self.assertEqual(info["second"]["incomplete"], 1)

    def test_second_shock_threshold_and_cooldown(self):
        frame = _bars(64)
        frame.iloc[[1, 25, 27, 29], 0] = [98, 97.75, 98, 98]
        frame.iloc[[1, 25, 27, 29], 1] = [96, 98, 97, 100]
        targets, info = build(frame)
        self.assertEqual(info["second"]["comparable"], 1)
        self.assertEqual(targets.second.iloc[25:37].sum(), 12)
        self.assertEqual(targets.second.sum(), 12)
        self.assertEqual(targets.second_simple.sum(), 0)

    def test_second_shock_requires_two_comparable_drops(self):
        frame = _bars(75)
        frame.iloc[[1, 26, 28, 30, 34], 0] = [99, 99, 98, 99, 99]
        frame.iloc[[1, 26, 28, 30, 34], 1] = [98, 98, 100, 100, 101]
        targets, info = build(frame)
        self.assertEqual(info["second"]["expired"], 1)
        self.assertEqual(info["second"]["unequal"], 1)
        self.assertEqual(targets.second.sum(), 0)
        self.assertEqual(targets.second_simple.iloc[34:46].sum(), 12)

    def test_twenty_prior_shocks_exclude_current(self):
        rb = np.full(23, -0.005)
        rs = np.array([0.02] * 10 + [0.0] * 10 + [-0.001, -0.01, 0.0])
        weak, previous = _protection(rb, rs)
        self.assertEqual(np.flatnonzero(weak).tolist(), [20, 21])
        self.assertEqual(previous[20], -1)
        self.assertEqual(previous[21], 20)
        rb[19] = np.nan
        weak, _ = _protection(rb, rs)
        self.assertFalse(weak.any())

    def test_defensive_exit_stays_flat_until_trend_resets(self):
        frame = _trend()
        targets, info = build(frame)
        self.assertEqual(targets.defense_trigger.iloc[105], 1)
        self.assertEqual(targets.defense.iloc[104], 1)
        self.assertEqual(targets.defense.iloc[105:120].sum(), 0)
        self.assertEqual(targets.stop.iloc[119], 1)
        self.assertEqual(targets.stop.iloc[120], 0)
        self.assertTrue(targets.defense.iloc[175:].any())
        self.assertEqual(info["defense"]["early_exits"], 1)
        self.assertEqual(info["defense"]["incomplete"], 0)
        self.assertEqual(info["defense_first_pair_match"]["selected"], 1)
        # Both shocks must occur during the trade.
        fresh, _ = build(frame, first=frame.index[101])
        self.assertEqual(fresh.defense.iloc[105], 1)

    def test_rebound_uses_next_open_and_censored_exit_stays_missing(self):
        frame = _trend()
        frame["sol_open"] = 130.0
        frame.iloc[106, 2] = 100
        _, info = build(frame)
        self.assertEqual(info["defense"]["rebounds_missed"], 1)
        self.assertAlmostEqual(info["defense"]["mean_rebound"], 0.3)
        _, info = build(frame.iloc[:110])
        self.assertEqual(info["defense"]["incomplete"], 1)

    def test_matches_use_next_open_costs_and_never_replace_missing_prices(self):
        bars = _bars(108)
        bars.iloc[[30, 70], 0] = 98
        bars.iloc[[30, 31, 70, 71], 1] = [99.4, 101, 97, 101]
        bars["sol_open"] = 100.0
        bars.iloc[56, 2] = 110
        targets, info = build(bars)
        paired = info["round_match"]
        self.assertEqual(paired["pairs"], 1)
        self.assertAlmostEqual(paired["mean_difference"], 0.1 * 0.9918 / 1.0082)
        self.assertAlmostEqual(paired["mean_control_long"], 0.9918 / 1.0082 - 1)
        bars.iloc[72, 2] = np.nan
        changed, info = build(bars)
        pd.testing.assert_frame_equal(targets, changed)
        self.assertEqual(info["round_match"]["endpoint_missing_pairs"], 1)
        self.assertIsNone(info["round_match"]["mean_difference"])

    def test_no_control_reuse_or_beyond_caliper_matching(self):
        events = [
            Event(1, True, (0.1,)),
            Event(3, True, (0.1,)),
            Event(5, False, (0.1,)),
            Event(7, False, (0.2,)),
        ]
        info = _matches(events, np.ones(10), 1, [0.01])
        self.assertEqual(info["pairs"], 1)
        self.assertEqual(info["unmatched_selected"], 1)

    def test_no_future_bar_changes_any_earlier_decision(self):
        bars = _trend()
        bars.iloc[[130, 134], 0] = 98
        bars.iloc[[130, 131, 134], 1] = [116, 122, 119]
        targets, _ = build(bars)
        for cut in (99, 100, 105, 106, 120, 130, 131, 132, 134, 135, 160):
            prefix, _ = build(bars.iloc[:cut])
            pd.testing.assert_frame_equal(prefix, targets.iloc[:cut])

    def test_bad_frames(self):
        frame = _bars(5)
        for invalid in (
            frame.iloc[:0],
            frame.iloc[::-1],
            frame.iloc[::2],
            frame.tz_localize(None),
            frame.assign(sol=np.inf),
            frame.assign(btc=0),
            frame.drop(columns="btc"),
        ):
            with self.assertRaises(ValueError):
                build(invalid)
        with self.assertRaises(ValueError):
            build(frame, first="2025-01-01")


class TestExposureStop(unittest.TestCase):
    @staticmethod
    def history():
        quarter = pd.date_range("2021-10-01", "2021-12-31 23:00", freq="h", tz="UTC")
        pattern = _trend()
        history = pd.DataFrame(
            np.resize(pattern.to_numpy(), (len(quarter), 2)),
            index=quarter,
            columns=["btc", "sol"],
        )
        return pd.concat([history, pattern])

    def test_calibration_ignores_all_scored_observations(self):
        data = self.history()
        target, summary = calibrated_stop(data, "2022-01-01")
        self.assertTrue(target.loc["2021"].eq(0).all())
        self.assertTrue(target.loc["2022"].isin([0, 1]).all())
        self.assertTrue(summary["post_hoc_exposure_control"])
        goal = summary["defense_hours"]
        self.assertLessEqual(
            abs(summary["calibrated_hours"] - goal),
            abs(summary["original_stop_hours"] - goal),
        )
        modified = data.copy()
        modified.loc["2022", "sol"] = 100.0
        modified.loc["2022", "btc"] = 100.0
        _, other = calibrated_stop(modified, "2022-01-05")
        self.assertEqual(summary, other)
        prefix, _ = calibrated_stop(data.iloc[:-50], "2022-01-01")
        pd.testing.assert_series_equal(prefix, target.iloc[:-50])

    def test_equal_exposure_tie_keeps_original_stop_and_exit_latch(self):
        data = self.history()
        data.loc["2021", "sol"] = np.linspace(1, 100, 2208)
        data.loc["2021", "btc"] = 100.0
        target, summary = calibrated_stop(data, "2022-01-01")
        self.assertEqual(summary["stop_bp"], 500)
        original, _ = build(data, first="2022-01-01")
        pd.testing.assert_series_equal(target, original.stop, check_names=False)
        self.assertEqual(target.loc["2022"].iloc[120], 0)

    def test_no_calibration_without_valid_training_panel(self):
        data = self.history()
        with self.assertRaises(ValueError):
            calibrated_stop(data.iloc[1:], "2022-01-01")
        with self.assertRaises(ValueError):
            calibrated_stop(data, "2021-12-31")
        with self.assertRaises(ValueError):
            calibrated_stop(data.assign(sol_open=np.nan), "2022-01-01")
