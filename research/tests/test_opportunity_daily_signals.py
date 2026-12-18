"""Synthetic checks for daily crossover and breadth experiments."""

import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities import daily_signals as daily


def panel(n=450):
    return pd.DataFrame(
        100.0,
        index=pd.date_range("2021-01-01", periods=n, tz="UTC"),
        columns=["BTC", *daily.PEERS],
    )


def fragile():
    """On Jan 1, 100 with SMA 99.80. Holding at 100 gives SMA 100.15."""
    x = panel()
    x.iloc[166:173, 0] = 90
    x.iloc[173:364, 0] = (19960 - 7 * 90 - 99 - 100) / 191
    x.iloc[364, 0] = 99
    x.iloc[366:370, 0] = 120
    x.iloc[370, 0] = 80
    x.iloc[370, 1:] = 105
    return x


def select(x, i, names):
    x.iloc[i, 1:] = 90
    x.iloc[i, np.array(names) + 1] = 110


class DailySignals(unittest.TestCase):
    def test_scenarios_match_direct_flat_replacement(self):
        btc = panel().BTC.copy()
        btc[:] = np.random.default_rng(3).uniform(90, 110, len(btc))
        stress = daily._stress_gap(btc, btc.rolling(200).mean())
        self.assertTrue(stress.iloc[:199].isna().all())
        for i in range(199, len(btc), 13):
            values = list(btc.iloc[i - 199 : i + 1])
            price = values[-1]
            gaps = []
            for _ in range(7):
                values = values[1:] + [price]
                gaps.append((price - np.mean(values)) / price)
            self.assertAlmostEqual(stress.iloc[i], min(gaps))

    def test_fragility_vetoes_entire_spell_and_reports_missed_upside(self):
        x = fragile()
        t, d = daily.build(x)
        self.assertTrue(t.btc.iloc[365:370].eq(1).all())
        self.assertTrue(t.durable.iloc[365:370].eq(0).all())
        self.assertEqual(t.btc.iloc[370], 0)
        row = d["crossover"]["rejected_spells"][0]
        self.assertAlmostEqual(row["min_gap"], -0.0015)
        self.assertEqual(row["days_to_exit"], 5)
        self.assertAlmostEqual(row["basket_close_gross"], 0.05)
        json.dumps(d, allow_nan=False)
        early, info = daily.build(x.iloc[:369])
        pd.testing.assert_frame_equal(early, t.iloc[:369])
        self.assertIsNone(info["crossover"]["rejected_spells"][0]["days_to_exit"])

    def test_a_tie_in_an_intermediate_roll_is_a_veto(self):
        x = panel()
        x.iloc[166, 0] = 90
        x.iloc[167, 0] = 101
        x.iloc[364, 0] = 99
        t, d = daily.build(x)
        self.assertEqual(t.btc.iloc[365], 1)
        self.assertEqual(t.durable.iloc[365], 0)
        self.assertAlmostEqual(d["crossover"]["rejected_spells"][0]["min_gap"], 0)

    def test_no_live_spell_inherited_from_warmup(self):
        x = panel()
        x.iloc[355:380, 0] = 110
        x.iloc[381:, 0] = 115
        t, d = daily.build(x)
        self.assertEqual(t.btc.iloc[:381].sum(), 0)
        self.assertEqual(t.durable.iloc[381], 1)
        self.assertEqual(t.buffer.iloc[381], 1)
        self.assertEqual(d["crossover"]["calibration_2021_crossings"], 1)
        self.assertEqual(d["crossover"]["crossings"], 1)
        later, _ = daily.build(x, first="2022-01-20")
        self.assertEqual(later.btc.sum(), 0)

    def test_gap_rank_overlap_is_descriptive_and_tie_stable(self):
        gaps = pd.Series([0.01, 0.02, 0.02, 0.03])
        durable = pd.Series([False, False, True, True])
        row = daily._gap_overlap(gaps, durable)
        self.assertEqual(row["accepted"], 2)
        self.assertEqual(row["also_in_largest_gaps"], 1)
        self.assertEqual(row["only_in_durable"], 1)
        self.assertEqual(row["share"], 0.5)
        self.assertIsNone(daily._gap_overlap(gaps, durable & False)["share"])

    def test_buffer_minimizes_count_error_with_deterministic_ties(self):
        self.assertIsNone(daily._buffer(pd.Series(dtype=float), 0))
        gap = pd.Series([0.01, 0.02, 0.02, 0.03])
        self.assertEqual(daily._buffer(gap, 2), 0.01)
        self.assertEqual(daily._buffer(gap, 0), 0.03)

    def test_breadth_uses_fixed_denominator_and_shared_cooldown(self):
        x = panel()
        select(x, 362, range(6))
        select(x, 365, range(1, 7))  # five retained
        select(x, 368, range(3, 9))  # four retained, blocked
        select(x, 369, range(3, 9))
        select(x, 372, range(6))  # three retained, allowed
        t, d = daily.build(x)
        self.assertTrue(t.persist.iloc[365:372].eq(1).all())
        self.assertTrue(t.rotate.iloc[372:379].eq(1).all())
        self.assertEqual(t.six.sum(), 14)
        self.assertEqual(t.leaders.iloc[365], 1)
        self.assertEqual(t.leaders.iloc[372], 0)
        self.assertEqual(d["breadth"]["complete_pairs"], 1)
        self.assertEqual(d["breadth"]["pairs"][0]["vol_difference"], 0)
        x.iloc[361, 9] = np.nan
        t, _ = daily.build(x)
        self.assertEqual(t.six.iloc[365], 0)

    def test_leaders_are_available_during_cooldown_and_no_missing_reentry(self):
        x = panel()
        for i in range(362, 370):
            select(x, i, range(6))
        x.iloc[368, 9] = np.nan
        t, d = daily.build(x)
        self.assertEqual(t.leaders.iloc[365:368].sum(), 3)
        self.assertEqual(d["breadth"]["events"], 1)
        self.assertEqual(t.persist.sum(), 3)

    def test_match_controls_no_reuse_caliper_and_trend(self):
        x = panel()
        events = pd.Series(False, index=x.index)
        events.iloc[[365, 372, 379]] = True
        leaders = events.copy()
        leaders.iloc[379] = False
        pairs = daily._match(x.BTC, x.iloc[:, 1:], events, leaders)
        self.assertEqual(len(pairs), 1)
        x.iloc[379, 0] = 100.01  # opposite trend, near-identical volatility
        self.assertFalse(daily._match(x.BTC, x.iloc[:, 1:], events, leaders))
        x.iloc[379, 0] = 80  # matching trend but outside caliper
        self.assertFalse(daily._match(x.BTC, x.iloc[:, 1:], events, leaders))

    def test_serialization_and_prefix_invariance(self):
        x = panel(1000)
        x.iloc[:, :] = np.random.default_rng(11).uniform(80, 120, x.shape)
        t, d = daily.build(x)
        self.assertGreater(d["breadth"]["events"], 0)
        self.assertGreater(d["crossover"]["crossings"], 0)
        json.dumps(d, allow_nan=False)
        for end in [300, 365, 380, 597, 900]:
            short, _ = daily.build(x.iloc[:end])
            pd.testing.assert_frame_equal(short, t.iloc[:end])

    def test_rejects_bad_panel_or_calibration_overlap(self):
        x = panel()
        for bad in [
            x.iloc[::2],
            x.tz_localize(None),
            x.drop(columns="ZEC"),
            x.assign(SOL=np.inf),
            x.assign(BTC=0),
        ]:
            with self.assertRaises(ValueError):
                daily.build(bad)
        with self.assertRaises(ValueError):
            daily.build(x, first="2021-12-01")
