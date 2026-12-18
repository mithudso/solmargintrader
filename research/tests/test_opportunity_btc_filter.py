"""Offline numerical and provenance checks for the Kraken BTC comparison."""

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import btc_filter as study
from research.opportunities.replay import Costs, replay
from research.tests.test_opportunity_timing_replication import fixture


class BtcFilter(unittest.TestCase):
    def test_first_open_is_queued_and_no_future_close_used(self):
        bars = fixture()
        first, last = "2018-06-25", "2018-11-26"
        sample, w = study.orders(
            bars, bars.close, bars.close.to_frame("peer"), first, last
        )
        prior = bars.loc[:"2018-06-24"].close.tail(200)
        self.assertEqual(w.btc_plain.iloc[0], float(prior.iloc[-1] > prior.mean()))
        self.assertEqual(w.passive.iloc[0], 1.0)
        self.assertAlmostEqual(w.matched.sum(), w.both.sum())
        altered = bars.copy()
        altered.loc[last:, ["open", "high", "low", "close"]] *= 10
        _, other = study.orders(
            altered, altered.close, altered.close.to_frame("peer"), first, last
        )
        pd.testing.assert_frame_equal(w, other)
        with self.assertRaisesRegex(ValueError, "invalid order calendar"):
            study.simulate(sample, w.iloc[::-1], 82)
        with self.assertRaisesRegex(ValueError, "invalid order calendar"):
            study.simulate(sample, w, 82, delay=0)

    def test_independent_cash_ledger_with_drift_and_settlement(self):
        bars = fixture(101)
        sample = bars.iloc[1:]
        t = pd.Series(np.tile([1.0, 0.0, 0.35, 0.73], 25), index=sample.index)
        weights = pd.DataFrame(0.0, index=t.index, columns=study.WEEK)
        weights["weekday_5"] = weights["target"] = t
        decisions = t.set_axis(bars.index[:-1]).reindex(bars.index, fill_value=0)
        for delay in [1, 2]:
            ledger = replay(
                bars, decisions, delay=delay, costs=Costs(fee=80, slippage=2)
            )
            wealth, turns, entries, exposure = study.simulate(
                sample, weights, 82, delay
            )
            np.testing.assert_allclose(
                wealth.target, ledger.equity.iloc[1:], atol=1e-12, rtol=0
            )
            np.testing.assert_allclose(wealth.stagger, (6 + wealth.target) / 7)
            for s in [turns, entries, exposure]:
                self.assertAlmostEqual(s.stagger, s.target / 7)
            self.assertEqual(entries.target, 26)
            np.testing.assert_allclose(
                study.growth(wealth).sum(axis=0) / 3650000, np.log(wealth.iloc[-1])
            )

    def test_spell_omission_replays_both_legs_including_boundaries(self):
        bars = fixture(6)
        weights = pd.DataFrame({"btc_plain": [1, 1, 0, 0, 1, 1]}, index=bars.index)
        audit = study.gate_audit([(bars, weights)])
        single = list(audit["omit_spell_by_entry_pct"].values())
        charge = 0.9918 / 1.0082
        self.assertAlmostEqual(
            single[0], 100 * (charge * bars.close.iloc[-1] / bars.open.iloc[4] - 1)
        )
        self.assertAlmostEqual(
            single[1], 100 * (charge * bars.open.iloc[2] / bars.open.iloc[0] - 1)
        )
        self.assertEqual(audit["timing_rank"]["rotations"], 5)
        # A wrapped four-day spell splits across the boundary in three
        # phases, including the observed phase.
        self.assertEqual(audit["equal_trip_rank"]["rotations"], 2)
        with self.assertRaisesRegex(ValueError, "synchronized"):
            study.gate_audit([(bars, weights), (bars, 1 - weights)])

    def test_hourly_timing_uses_later_print_and_rejects_long_gaps(self):
        gate = pd.Series([1, 0, 0], index=pd.date_range("2023", periods=3, tz="UTC"))
        ix = pd.date_range("2023", periods=55, freq="h", tz="UTC")
        opens = pd.Series(100.0 + np.arange(len(ix)), index=ix)
        trip = study.timed_trips(opens.drop(ix[1]), gate, 1, 4)
        self.assertEqual(trip["extra_wait_hours"], {str(ix[1]): 1})
        self.assertAlmostEqual(trip["net_pct"], 100 * (128 / 102 * 0.9918 / 1.0082 - 1))
        with self.assertRaisesRegex(ValueError, "no timely"):
            study.timed_trips(opens.drop(ix[1:8]), gate, 1, 4)
        with self.assertRaisesRegex(ValueError, "no timely"):
            study.timed_trips(opens, gate, 24, 0)
        with self.assertRaisesRegex(ValueError, "trip calendar"):
            study.timed_trips(opens, 1 - gate, 0, 0)

    def test_hourly_and_daily_full_position_parity(self):
        panels = json.loads(study.OUTPUT.read_bytes())["panels"]
        for key in ("main", "main_extra"):
            row = panels[key]
            execution = row["exploratory_hourly"]
            for delay, hour in [(1, 0), (2, 24)]:
                self.assertAlmostEqual(
                    execution["net_pct"][f"{hour}h_buy_{hour}h_sell"],
                    row["scenarios"][f"82bp_delay{delay}"]["btc_plain"],
                )
            for name, gain in execution["net_pct"].items():
                records = execution["trades_by_asset"]
                self.assertEqual(set(records), set(row["assets"]))
                self.assertAlmostEqual(
                    gain, np.mean([r[name]["net_pct"] for r in records.values()])
                )

    def test_exploratory_comparisons_have_equal_non_btc_funding(self):
        for row in json.loads(study.OUTPUT.read_bytes())["panels"].values():
            extra = row["exploratory_altcoins"]
            self.assertEqual(set(extra["assets"]), set(row["assets"]) - {"BTC"})
            self.assertEqual(len(extra["annual_gain_bands_bp"]), 7)
            for name, gain in extra["scenarios"]["82bp_delay1"].items():
                assets = extra["by_asset_pct"]
                self.assertAlmostEqual(
                    gain, np.mean([r[name] for r in assets.values()])
                )
            compare = row["leave_one_asset_out_pct"].get(
                "BTC", row["scenarios"]["82bp_delay1"]
            )
            self.assertAlmostEqual(
                extra["scenarios"]["82bp_delay1"]["btc_plain"], compare["btc_plain"]
            )
            self.assertAlmostEqual(
                extra["mean_target_pct"]["confirm"],
                extra["mean_target_pct"]["scaled_gate"],
            )
            skipped = extra["omit_spell_by_entry_pct"]
            self.assertEqual(
                skipped.keys(),
                row["exploratory_btc_plain"]["omit_spell_by_entry_pct"].keys(),
            )
            if len(skipped) == 1:
                self.assertFalse(any(next(iter(skipped.values())).values()))

    def test_reject_tampered_extra_market_cache(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(study.kraken_data, "ROOT", Path(tmp)),
        ):
            (Path(tmp) / "ADAUSD_1440.csv").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "member changed"):
                study.kraken_data.load("ADA", 1440, manifest=study.SOURCES)

    def test_manifest_dates_and_prior_results(self):
        out = json.loads(study.OUTPUT.read_bytes())
        self.assertEqual(
            set(json.loads(study.SOURCES.read_bytes())),
            {a + "USD_1440.csv" for a in study.EXTRA}
            | {a + "USD_60.csv" for a in ("SOL", "ETH", *study.EXTRA)},
        )
        for path in (
            study.SOURCES,
            study.kraken_data.SOURCES,
            study.kraken_plus.OUTPUT,
        ):
            self.assertEqual(
                out["input_sha256"][path.name],
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        panels = out["panels"]
        self.assertEqual(
            set(panels),
            {"early", "main", "main_extra", "recent", "recent_extra", "extended"},
        )
        previous = json.loads(study.kraken_plus.OUTPUT.read_bytes())
        for tag, old in (("main", "2022_2025"), ("extended", "2026_through_dec17")):
            prior = previous[old]["tier_one_net_pct"]
            for asset, row in panels[tag]["by_asset_pct"].items():
                for arm, key in (
                    ("both", "btc"),
                    ("passive", "passive"),
                    ("trailing", "btc_control"),
                    ("trend", "original"),
                ):
                    self.assertAlmostEqual(row[arm], prior[asset][key], places=7)
        for tag in ["main_extra", "recent_extra"]:
            self.assertEqual(panels[tag]["assets"], list(study.EXTRA))
        self.assertEqual(panels["extended"]["last"], "2026-12-17")
        self.assertEqual(panels["recent_extra"]["last"], "2026-09-30")

    def test_equal_initial_capital_and_timing_controls(self):
        for tag, row in json.loads(study.OUTPUT.read_bytes())["panels"].items():
            sims = row["scenarios"]
            self.assertEqual(
                set(sims),
                {
                    "0bp_delay1",
                    "40bp_delay1",
                    "82bp_delay1",
                    "110bp_delay1",
                    "82bp_delay2",
                },
            )
            net = sims["82bp_delay1"]
            self.assertEqual(set(net), set(study.ARMS) | {"stagger", "matched"})
            n = len(pd.date_range(row["first"], row["last"]))
            for arm, gain in net.items():
                avg = np.mean([v[arm] for v in row["by_asset_pct"].values()])
                self.assertAlmostEqual(gain, avg, places=7)
                self.assertAlmostEqual(
                    gain,
                    100 * np.expm1(row["annual_log_bp"][arm] * n / 3650000),
                    places=7,
                )
                self.assertLessEqual(sims["110bp_delay1"][arm], gain)
                self.assertLessEqual(gain, sims["40bp_delay1"][arm])
                self.assertLessEqual(sims["40bp_delay1"][arm], sims["0bp_delay1"][arm])
            self.assertEqual(study.qualify(row), row["screen"])
            self.assertEqual(len(row["annual_gain_bands_bp"]), 26)
            self.assertAlmostEqual(
                row["mean_target_pct"]["both"], row["mean_target_pct"]["matched"]
            )
            if tag in ("main", "main_extra"):
                rank = row["timing_rank"]
                self.assertEqual(rank["rotations"], n - 1)
                self.assertAlmostEqual(
                    rank["actual_log_bp_day"],
                    row["annual_gain_bands_bp"]["both_minus_matched"][0] / 365,
                )
                self.assertEqual(
                    set(row["omit_year_pct"]), {"2022", "2023", "2024", "2025"}
                )
            else:
                self.assertNotIn("timing_rank", row)
