"""Offline controls for the same-price spot fee counterfactuals."""

import hashlib
import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities import venue_repricing as study


def sample():
    price = np.array([1.0, 100.0, 140.0])
    frame = pd.DataFrame(
        {"open": price, "close": price, "low": price, "high": price, "volume": 1.0},
        index=pd.date_range("2022", periods=3, tz="UTC"),
    )
    target = pd.Series([1.0, 1.0, 1.0], index=frame.index)
    return frame, target


def round_trip(bp):
    return 100 * (1.4 * (10000 - bp) / (10000 + bp) - 1)


class FeeComparison(unittest.TestCase):
    def test_spot_taker_and_platform_charges(self):
        self.assertEqual(len(study.CHARGES), 20)
        rates = [study.CHARGES[f"kraken_{i}"]["BTC"] for i in range(1, 18)]
        self.assertEqual(
            rates, [80, 60, 38, 35, 30, 25, 22, 20, 18, 15, 12, 10, 9, 8, 7, 6, 5]
        )
        self.assertEqual(
            study.CHARGES["ultra"], {"SOL": 2, "ETH": 10, "BTC": 10, "ZEC": 10}
        )
        self.assertEqual(set(study.CHARGES["manual"].values()), {0})
        self.assertTrue(
            all(set(group) == set(study.ASSETS) for group in study.CHARGES.values())
        )

    def test_next_open_terminal_sale_and_fee_stresses(self):
        frame, target = sample()
        expected = {"net_pct": {str(r): round_trip(r) for r in [27, 92]}}
        for asset, ultra in [("SOL", 2), ("ZEC", 10)]:
            row, logs = study.score(frame, target, asset, expected)
            for name, f in [
                ("coinbase", 90),
                ("kraken_1", 80),
                ("ultra", ultra),
                ("manual", 0),
            ]:
                diag = row["diagnostics"][name]
                self.assertAlmostEqual(
                    row["net_pct"][name], round_trip(f + 2), places=5
                )
                self.assertAlmostEqual(
                    logs[name].sum(), 10000 * np.log1p(round_trip(f + 2) / 100)
                )
                self.assertEqual(diag["round_trips"], 1)
                self.assertAlmostEqual(diag["omit_two_pct"], 0)
                np.testing.assert_allclose(
                    row["execution_sensitivity_pct"][name],
                    [round_trip(f + x) for x in (0, 2, 5, 10, 30)],
                    rtol=0,
                    atol=1e-6,
                )

    def test_prior_return_and_census_drift_fail_closed(self):
        frame, target = sample()
        for rate in (27, 92):
            prior = {str(r): round_trip(r) for r in (27, 92)}
            prior[str(rate)] += 0.01
            with self.assertRaisesRegex(ValueError, f"{rate} bp baseline"):
                study.score(frame, target, "SOL", {"net_pct": prior})
        with self.assertRaisesRegex(ValueError, "candidate census"):
            study.compare([("SOL", frame, {"original": target}, {})])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            study.compare([])

    def test_all_prior_paths_reconcile_with_stored_results(self):
        data = json.loads(study.OUTPUT.read_bytes())
        before = study.PRIOR.read_bytes()
        self.assertEqual(
            data["prior_report_sha256"], hashlib.sha256(before).hexdigest()
        )
        prior = json.loads(before)
        previous = prior["daily_2022_2025"] | {
            k: v["paths"] for k, v in prior["earlier_pilots"].items()
        }
        self.assertEqual(data["paths"].keys(), previous.keys())
        self.assertEqual(data["fee_bp_per_side"], study.CHARGES)
        self.assertEqual(data["fee_sources_sha256_2026_12_16"], study.FEE_SOURCES)
        count = 0
        for key, rows in data["paths"].items():
            self.assertEqual(rows.keys(), previous[key].keys())
            for name, row in rows.items():
                net = row["net_pct"]
                old = previous[key][name]["net_pct"]
                self.assertEqual(set(net), set(study.CHARGES))
                for schedule, rate in [("coinbase", "92"), ("kraken_6", "27")]:
                    self.assertAlmostEqual(net[schedule], old[rate], places=5)
                for s in study.PRIMARY:
                    self.assertEqual(net[s], row["execution_sensitivity_pct"][s][1])
                self.assertTrue(
                    all(
                        net[f"kraken_{i}"] <= net[f"kraken_{i + 1}"]
                        for i in range(1, 17)
                    )
                )
                count += 1
        self.assertEqual(count, 89)
        for name in study.PRIMARY:
            self.assertEqual(
                len(data["paired_gate_log_bp_day_60d_simultaneous"][name]), 16
            )
            self.assertEqual(
                data["positive_paths"][name],
                sum(
                    row["net_pct"][name] > 0
                    for p in data["paths"].values()
                    for row in p.values()
                ),
            )
            self.assertEqual(
                data["positive_paths"][name], data["positive_by_execution_bp"][name][1]
            )
