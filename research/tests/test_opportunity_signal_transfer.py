"""No downloads. Verify timing, selection, insolvency and the historical record."""

import hashlib
import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities import premium_transfer as premium
from research.opportunities import rejected_shorts, signal_suite
from research.opportunities import signal_transfer as study
from research.tests.test_opportunity_market_signals import jump


def crosses():
    index = pd.date_range("2019-01-01", periods=250, tz="UTC")
    btc = pd.Series(100.0, index=index)
    btc.iloc[[201, 208, 216, 232]] = [101, 102, 100.9, 103]
    return btc


class ExpandingCutoff(unittest.TestCase):
    def test_prior_crossings_only(self):
        btc = crosses()
        first, cut = btc.index[[206, 217]]
        past = study.decisions(btc.iloc[:218], first, cut)
        self.assertEqual([1, 2], [r["past_crossings"] for r in past])
        btc.iloc[218:] = np.linspace(1, 300, len(btc) - 218)
        self.assertEqual(past, study.decisions(btc, first, btc.index[-1])[:2])
        with self.assertRaisesRegex(ValueError, "earlier crossings"):
            study.decisions(btc, btc.index[0], cut)

    def test_invalid_history(self):
        btc = crosses()
        with self.assertRaisesRegex(ValueError, "consecutive"):
            study.decisions(btc.iloc[::2], btc.index[206], btc.index[-1])
        btc.iloc[0] = np.nan
        with self.assertRaisesRegex(ValueError, "incomplete"):
            study.decisions(btc, btc.index[206], btc.index[-1])

    def test_next_open_no_inherited_position_and_no_hidden_gaps(self):
        btc = crosses()
        opens = pd.DataFrame({"peer": 100.0}, index=btc.index)
        opens.iloc[209] = 90
        first, last = btc.index[[202, -1]]
        r = study.daily(btc, opens, first, last)
        self.assertEqual(3, r["crossings"])
        trade = r["spells"][0]
        self.assertEqual(str(btc.index[209].date()), trade["entry"])
        self.assertAlmostEqual(
            100 / 90 * (1 - 0.0082) / (1 + 0.0082) - 1, trade["long"]
        )
        self.assertAlmostEqual(
            1 - 100 / 90 - 0.0082 * (1 + 100 / 90) - 7 * 0.0002, trade["short"]
        )
        opens.iloc[209] = np.nan
        with self.assertRaisesRegex(ValueError, "incomplete"):
            study.daily(btc, opens, first, last)

    def test_exhaustion_cannot_be_reinvested(self):
        rows = [
            {
                "long": 0.1,
                "short": s,
                "veto": i == 0,
                "buffer_veto": i == 1,
                "gap": g,
                "days": d,
            }
            for i, (s, g, d) in enumerate([(0.05, 2, 3), (0.09, 1, 3), (None, 4, 5)])
        ]
        result = study.census(rows)
        self.assertIsNone(study.returns(rows, {0, 2})["switch"])
        self.assertAlmostEqual(0.09, result["hindsight_smallest"]["short"])
        self.assertEqual(2, result["gap_disagreements"])
        self.assertEqual(1, result["ordering"]["short"]["equity_exhausted"])
        self.assertEqual(2, result["same_days_ordering"]["short"]["sets"])
        self.assertEqual(2, result["ordering"]["short"]["at_least_observed"])
        rows[2]["veto"], rows[0]["veto"] = True, False
        self.assertIsNone(study.census(rows)["ordering"]["short"]["at_least_observed"])

    def test_no_veto_has_no_rank(self):
        out = study.census([])
        self.assertIsNone(out["ordering"])
        self.assertEqual(0, out["durability"]["switch"])


class PremiumReplay(unittest.TestCase):
    def setUp(self):
        self.data = jump()
        self.opens = pd.DataFrame({"open": 100.0}, index=self.data.index - premium.BAR)

    def test_scheduled_fill_and_no_backfill(self):
        self.opens.iloc[7] = 80
        result = premium.scenario(self.data, self.opens)
        self.assertAlmostEqual(0.25, result["portfolio"]["arms"]["takeover"]["gross"])
        self.assertEqual(0, result["different_from_momentum"])
        with self.assertRaisesRegex(ValueError, "bar opens"):
            premium.scenario(self.data, self.opens.set_axis(self.data.index))
        with self.assertRaises(ValueError):
            premium.scenario(self.data, self.opens, extra_lag=-1)
        # End the widened premium one cut after the jump. Otherwise the
        # delayed observation would simply trigger a bar later.
        self.data.loc[self.data.index[4], "spot"] = 102.0
        later = premium.scenario(self.data, self.opens, extra_lag=1)
        self.assertEqual(1, later["unusable"]["oi"])
        self.assertEqual(0, later["events"]["jump"])

    def test_relaxing_rise_still_needs_observations(self):
        data = self.data.assign(oi=5.0)
        self.assertEqual(0, premium.scenario(data, self.opens)["events"]["jump"])

        def count():
            return premium.scenario(data, self.opens, require_rising_oi=False)[
                "events"
            ]["jump"]

        self.assertEqual(1, count())
        data.loc[data.index[3], "oi"] = np.nan
        self.assertEqual(0, count())

    def test_archive_units_and_wrong_clock(self):
        for stamp in (1735689600000, 1735689600000000):
            frame = pd.DataFrame({"ts": [stamp], "open": [1], "close": [2]})
            out = premium._bars(frame, "2025-01")
            self.assertEqual(pd.Timestamp("2025-01-01", tz="UTC"), out.index[0])
            for bad in (pd.concat([frame, frame]), frame.assign(ts=stamp + 1000)):
                with self.assertRaisesRegex(ValueError, "timestamps"):
                    premium._bars(bad, "2025-01")
            with self.assertRaisesRegex(ValueError, "timestamps"):
                premium._bars(frame, "2025-02")


class Record(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(study.OUTPUT.read_bytes())

    def test_manifest(self):
        raw = premium.MANIFEST.read_bytes()
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(), self.data["premium_manifest_sha256"]
        )
        inputs = json.loads(raw)
        self.assertEqual(778, len(inputs))
        self.assertEqual(
            set(inputs), {k for y in premium.YEARS for k in premium.sources(y)}
        )
        for sha in inputs.values():
            self.assertRegex(sha, r"^[0-9a-f]{64}$")

    def test_independent_equity_and_equal_days(self):
        old = json.loads(rejected_shorts.OUTPUT.read_bytes())
        for first, _ in signal_suite.DATES:
            study_row = self.data["daily"][first]
            gains = study_row["durability"]
            self.assertEqual(old[first]["long_accepted"], gains["long"])
            self.assertEqual(old[first]["short_veto"]["base"]["net"], gains["short"])
            self.assertEqual(old[first]["long_plus_short"]["base"], gains["switch"])
        main = self.data["daily"]["2022-01-01"]
        self.assertEqual(1, main["gap_disagreements"])
        self.assertEqual(4368, main["ordering"]["short"]["sets"])
        self.assertEqual(3081, main["ordering"]["short"]["equity_exhausted"])
        self.assertEqual(30, main["veto_days"])
        self.assertEqual([3], main["shared_spell_indices"])
        self.assertEqual(21, main["spells"][3]["days"])
        restricted = main["same_days_ordering"]["short"]
        self.assertEqual(
            (36, 19, 1),
            tuple(restricted[k] for k in ("sets", "at_least_observed", "tied")),
        )
        self.assertIsNone(self.data["daily"]["2026-01-01"]["ordering"])

    def test_coverage_and_no_invented_fills(self):
        for year, trades in (("2023", 5), ("2025", 4)):
            base = self.data["premium"][year]["base"]
            self.assertEqual(0, base["different_from_momentum"])
            self.assertEqual(trades, base["events"]["takeover"])
            arm = base["portfolio"]["arms"]["takeover"]
            self.assertLess(arm["net"], 0)
            self.assertGreater(arm["ten_bp"], 0)
            self.assertLess(arm["ten_bp_without_best"], 0)
        for first, _ in signal_suite.DATES:
            book = self.data["leadership"][first]["combination"]
            self.assertIsNone(book["full_book_entries"])
            self.assertEqual(0, book["book_observations"])
            markets = self.data["hourly"]["panels"][first]
            self.assertEqual(8, len(markets["markets"]))
            for name in ("round_trip", "second", "defense"):
                self.assertLess(markets["arms"][name]["net"], 0)
