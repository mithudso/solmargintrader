"""Tests of the fixed UTC window, decision timing, costs and risk objective."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import risk_objective as study

END = pd.Timestamp("2033-01-01", tz="UTC").timestamp()


def sample_index(year):
    return {k: f"{n:064x}" for n, k in enumerate(study.inventory(year), 1)}


def flat(dates):
    return pd.DataFrame(
        100.0, index=dates, columns=["open", "high", "low", "close", "volume"]
    )


class RiskObjectiveTests(unittest.TestCase):
    def test_decision_has_one_day_lag_and_exposure_cap(self):
        dates = pd.date_range("2021", periods=140, tz="UTC")
        close = pd.Series(np.exp(0.05 * np.sin(np.arange(140))), index=dates)
        rv = pd.Series(0.0025, index=dates)
        before, _ = study.weights(close, rv)
        close.iloc[-2] *= 3
        rv.iloc[-2] = 1.0
        changed, _ = study.weights(close, rv)
        pd.testing.assert_frame_equal(before.iloc[:-1], changed.iloc[:-1])
        self.assertTrue((changed.iloc[-1] < before.iloc[-1]).all())
        self.assertAlmostEqual(before.week.iloc[-1], 0.30 / np.sqrt(365 * 0.0025))
        capped, _ = study.weights(close * 0 + 1, rv * 0)
        self.assertEqual(capped.iloc[-1].tolist(), [1, 1, 1])

    def test_missing_day_forces_exactly_seven_subsequent_fallbacks(self):
        dates = pd.date_range("2021", periods=140, tz="UTC")
        close = pd.Series(100.0, index=dates)
        rv = pd.Series(0.0025, index=dates)
        rv.iloc[120] = np.nan
        weights, available = study.weights(close, rv)
        self.assertEqual(
            np.flatnonzero(~available)[-7:].tolist(), list(range(121, 128))
        )
        self.assertEqual(weights.week.iloc[121:128].tolist(), [1] * 7)
        self.assertLess(weights.week.iloc[120], 1)
        self.assertLess(weights.week.iloc[128], 1)
        for bad in (rv.iloc[1:], -rv, rv.fillna(np.inf)):
            with self.assertRaises(ValueError):
                study.weights(close, bad)

    def test_flat_market_charges_both_sides_and_drawdown_starts_in_cash(self):
        dates = pd.date_range("2024-02", periods=29, tz="UTC")
        for rate in study.RATES:
            factors, turnover = study.paths(flat(dates), np.ones(len(dates)), rate)
            stats, errors, _ = study._stats(factors[0], dates, turnover[0])
            charge = rate / 10000
            net = (1 - charge) / (1 + charge)
            self.assertAlmostEqual(stats["annual_log_bp"], 3650000 * np.log(net) / 29)
            self.assertAlmostEqual(stats["drawdown_pct"], 100 * (1 - net))
            self.assertAlmostEqual(turnover[0], (1 + 1 / (1 + charge)) * 365 / 29)
            daily = [1 / (1 + charge) - 1, *([0] * 27), -charge]
            self.assertAlmostEqual(
                errors.item(), abs(np.std(daily, ddof=1) * np.sqrt(365) * 100 - 30)
            )

    def test_assessment_direction_inclusive_thresholds_and_missing_measure(self):
        limit = [0.25, -200, 0, 12, 0.95]
        self.assertTrue(all(study.assess(*limit).values()))
        for i, (name, invalid) in enumerate(
            zip(
                ["tracking", "growth", "drawdown", "turnover", "coverage"],
                [0.24, -201, 0.01, 12.01, 0.94],
                strict=True,
            )
        ):
            values = limit.copy()
            values[i] = invalid
            self.assertEqual(
                [k for k, v in study.assess(*values).items() if not v], [name]
            )
            values[i] = np.nan
            with self.assertRaises(ValueError):
                study.assess(*values)

    def test_full_inventory_and_no_overlap(self):
        pins = sample_index(study.FUTURE)
        self.assertEqual(len(pins), 480)
        self.assertTrue(set(pins).isdisjoint(study.inventory(study.HISTORICAL)))
        self.assertTrue(all("2028-01" <= k[-11:-4] <= "2032-12" for k in pins))
        key, other = list(pins)[:2]
        study._validate_inputs(pins, study.FUTURE)
        for bad in [
            {},
            pins | {"extra": "0" * 64},
            pins | {key: "0"},
            pins | {key: pins[other]},
            pins | {key: None},
        ]:
            with self.assertRaisesRegex(ValueError, "source inventory"):
                study._validate_inputs(bad, study.FUTURE)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            json.loads('{"key": 1, "key": 2}', object_pairs_hook=study._unique)

    def test_wrong_archive_month_or_mismatched_ohlc_cannot_pass(self):
        def archive(key, digest):
            month = key[-11:-4]
            if "/1d/" in key:
                dates = pd.date_range(month, pd.Period(month).end_time.date(), tz="UTC")
                f = flat(dates)
            else:
                dates = pd.date_range(month, periods=288, freq="5min", tz="UTC")
                f = flat(dates)
                f.iloc[0, 0] = f.iloc[0, 1] = 101
            return f.assign(ts=dates.as_unit("ms").asi8)

        pins = sample_index(study.HISTORICAL)
        with (
            patch.object(study, "read", side_effect=archive),
            self.assertRaisesRegex(ValueError, "disagreeing daily boundaries"),
        ):
            study._inputs("BTC", pins, study.HISTORICAL)
        with (
            patch.object(
                study, "read", return_value=archive("BTC-1d-2020-01.zip", None)
            ),
            self.assertRaisesRegex(ValueError, "wrong source month"),
        ):
            study._inputs("BTC", pins, study.HISTORICAL)

    def test_closed_window_and_contract_checked_before_any_archive_access(self):
        with (
            patch.object(study.time, "time", return_value=END - 1) as clock,
            patch.object(study, "acquire") as download,
            patch.object(study, "_inputs") as inputs,
        ):
            for source in (None, Path("missing")):
                with self.assertRaisesRegex(ValueError, "calendar still open"):
                    study.future(source)
            with self.assertRaisesRegex(ValueError, "unknown evaluation"):
                study._evaluate({}, 2027)
            clock.return_value = END
            with (
                patch.object(study, "contract", return_value={}),
                self.assertRaisesRegex(ValueError, "contract or code changed"),
            ):
                study.future(None)
            download.assert_not_called()
            inputs.assert_not_called()

    def test_complete_future_synthetic_tape_and_wrong_provider_digest(self):
        dates = pd.date_range("2028", "2033", inclusive="left", tz="UTC")
        pins = sample_index(study.FUTURE)
        with (
            TemporaryDirectory() as folder,
            patch.object(study.time, "time", return_value=END),
        ):
            path = Path(folder) / "inventory.json"
            path.write_text(json.dumps(pins))
            sidecar = (Path(folder) / next(iter(pins))).with_suffix(".zip.CHECKSUM")
            sidecar.parent.mkdir(parents=True)
            sidecar.write_text("f" * 64)
            with (
                patch.object(study, "CACHE", Path(folder)),
                self.assertRaisesRegex(ValueError, "provider checksum"),
            ):
                study.future(path)
            with patch.object(
                study,
                "_inputs",
                return_value=(flat(dates), pd.Series(0.0, index=dates)),
            ):
                report = study.future(path)
            self.assertEqual(report["evaluation_years"], [2029, 2032])
            self.assertEqual(len(report["arms"]), 36)
            self.assertEqual(len(report["comparisons"]), 24)
            self.assertTrue(
                all(
                    v["point"]["failed"] == ["tracking"]
                    for v in report["comparisons"].values()
                )
            )

    def test_committed_report_matches_frozen_contract_and_uses_both_controls(self):
        report = json.loads(study.REPORT.read_text())
        self.assertEqual(report["contract"], study.contract())
        self.assertEqual(report["evaluation_years"], [2022, 2025])
        for asset in study.ASSETS:
            for label in ("point", "lower_bound"):
                expected = all(
                    report["comparisons"][f"{asset}/{rate}/{control}"][label]["meets"]
                    for rate in study.RATES
                    for control in ("week", "month")
                )
                self.assertEqual(
                    report["all_controls_and_rates"][asset][label], expected
                )
                self.assertFalse(expected)
