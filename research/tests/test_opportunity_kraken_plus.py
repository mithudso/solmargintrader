"""No network or subscription required for pricing and receipt regressions."""

import json
import unittest

import numpy as np
import pandas as pd

from research.opportunities import kraken_plus as k


def cost(values, start="2026-01-01"):
    return k.subscription(
        pd.Series(values, index=pd.date_range(start, periods=len(values), tz="UTC"))
    )


class KrakenPlus(unittest.TestCase):
    def test_fee_waiver_and_shared_monthly_cap(self):
        self.assertAlmostEqual(
            cost([499])["standard_1pct"]["monthly_plan_saving_usd"], 0
        )
        self.assertAlmostEqual(
            cost([4999])["standard_1pct"]["annual_plan_saving_usd"], 0
        )
        result = cost([9500, 1500, 400], "2026-01-30")
        self.assertEqual(result["covered_usd"], 10400)
        self.assertEqual(result["total_usd"], 11400)
        self.assertAlmostEqual(result["custom"]["monthly_plan_saving_usd"], 156 - 9.98)
        self.assertAlmostEqual(
            result["standard_1pct"]["monthly_plan_saving_usd"], 104 - 9.98
        )
        self.assertEqual(result["standard_1pct"]["months_above_monthly_cost"], 1)

    def test_rolling_pro_only_past_days_and_expiry(self):
        fees = cost([2500, 7500, 100] + [0] * 28 + [100])
        expected = (2500 * 82 + 7500 * 62 + 100 * 40 + 100 * 62) / 1e4
        self.assertAlmostEqual(fees["rolling_pro_plus_2bp_usd"], expected)
        self.assertAlmostEqual(
            cost([1000])["standard_1pct"]["monthly_plan_max_extra_app_bp_vs_pro"], 32.1
        )

    def test_empty_and_inactive_months_still_pay(self):
        result = cost([0] * 366)["standard_1pct"]
        self.assertAlmostEqual(result["annual_plan_saving_usd"], -99.98)
        self.assertAlmostEqual(result["monthly_plan_saving_usd"], -4.99 * 13)
        self.assertIsNone(result["monthly_plan_max_extra_app_bp_vs_pro"])
        for bad in ([10, -1], [np.nan], [np.inf], []):
            with self.assertRaises(ValueError):
                cost(bad)

    def test_cover_only_complete_candles_and_refuse_wrong_pair(self):
        rows = [
            [x, "1", "2", "1", "2", "1.5", "100", 2]
            for x in range(1790812800, 1797552001, 86400)
        ]
        rows[-1][4] = "9999999"

        def payload():
            return json.dumps(
                {"error": [], "result": {"SOLUSD": rows, "last": rows[-2][0]}}
            )

        frame = k.bars(payload(), "SOL", 1440)
        self.assertEqual(len(frame), 78)
        self.assertEqual(frame.close.iat[-1], 2)
        with self.assertRaises(ValueError):
            k.bars(payload(), "BTC", 1440)
        rows.pop(3)
        with self.assertRaisesRegex(ValueError, "calendar"):
            k.bars(payload(), "SOL", 1440)

    def test_saved_schedule_prices_and_prior_returns(self):
        result = json.loads(k.OUTPUT.read_bytes())
        old = json.loads(k.study.OUTPUT.read_bytes())
        self.assertEqual(result["pro"]["verified_tiers"], 17)
        self.assertEqual(result["archive_manifest_sha256"], old["sources_sha256"])
        for a, rows in result["2022_2025"]["tier_one_net_pct"].items():
            for name, row in old["cases"][a]["paths"].items():
                self.assertAlmostEqual(rows[name], row["net_pct"]["kraken_1"])
            self.assertEqual(len(result["depth"][a]["cost_bp_from_mid"]), 8)
        for name in ("2022_2025", "2026_through_dec17"):
            for group in result[name]["same_volume"].values():
                self.assertAlmostEqual(
                    group["10000"]["total_usd"],
                    10 * group["1000"]["total_usd"],
                    places=6,
                )
                for row in group.values():
                    self.assertAlmostEqual(
                        row["covered_usd"],
                        sum(min(m, 10000) for m in row["monthly_usd"]),
                        places=5,
                    )
