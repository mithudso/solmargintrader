"""No cache or network required to verify hourly feature timing and coverage."""

from __future__ import annotations

import io
import unittest
from zipfile import ZipFile

import numpy as np
import pandas as pd

from research.opportunities import derivative_trial, flow_trial


def _archive(fields: str) -> bytes:
    data = io.BytesIO()
    with ZipFile(data, "w") as z:
        z.writestr(
            "bars.csv", f"1704067200000,100,110,90,101,10,1704070799999,{fields}\n"
        )
    return data.getvalue()


def _panel(n=96):
    ix = pd.date_range(derivative_trial.START, periods=n, freq="1h")
    p = 100.0 + np.arange(n)
    spot = pd.DataFrame(
        {
            "open": p,
            "high": p + 1,
            "low": p - 1,
            "close": p,
            "volume": 10.0,
            "buy_volume": 6.0,
            "quote_volume_usd": 10 * p,
            "buy_quote": 6 * p,
            "trade_count": 3600.0,
        },
        index=ix,
    )
    metrics = pd.DataFrame({"open_interest": 10000.0}, index=ix + pd.Timedelta("45min"))
    payments = pd.DataFrame(
        {"last_funding_rate": np.arange(len(ix[::8])) / 100},
        index=ix[::8] + pd.Timedelta("1ms"),
    )
    return {
        "spot": spot,
        "perp": spot.assign(buy_volume=4.0, buy_quote=4 * p),
        "metrics": metrics,
        "funding": payments,
        "mark": spot,
        "fast": spot,
        "us": spot,
    }


class FlowTests(unittest.TestCase):
    def test_optional_fields_validated(self):
        raw = _archive("1000,30,6,600,0")
        regular = derivative_trial._decode(raw, "spot")
        flow = derivative_trial._decode(raw, "spot", flow=True)
        pd.testing.assert_frame_equal(flow[regular.columns], regular)
        self.assertEqual(flow.iloc[0, 5:].tolist(), [1000, 30, 6, 600])
        for bad in (
            "1000,30",
            "1000,30.5,6,600,0",
            "800,30,6,600,0",
            "1000,30,11,1100,0",
            "1000,30,6,700,0",
            "1000,30,6,660,0",
        ):
            with self.assertRaisesRegex(ValueError, "flow"):
                derivative_trial._decode(_archive(bad), "spot", flow=True)

    def test_utc_reset_asof_positioning_and_closed_prefix(self):
        inputs = _panel()
        data = flow_trial.features(inputs)
        self.assertEqual(data.index[0], derivative_trial.START + pd.Timedelta("1h"))
        self.assertEqual(data.spot.anchored_vwap.iloc[23], 111.5)
        self.assertEqual(data.spot.anchored_vwap.iloc[24], 124.0)
        self.assertEqual(data.spot.trade_arrival_per_second.iloc[1], 1.0)
        self.assertEqual(data.spot.cvd.iloc[1], 4)
        self.assertEqual(data.perp.cvd.iloc[1], -4)
        self.assertEqual(data.positioning.spot_perp_cvd_divergence.iloc[1], 804)
        self.assertEqual(data.positioning.funding_acceleration.iloc[7], 0)
        self.assertEqual(data.positioning.funding_acceleration.iloc[8], 0.01)
        pd.testing.assert_frame_equal(data.iloc[:72], flow_trial.features(_panel(72)))

    def test_missing_snapshot_and_perp_gap(self):
        inputs = _panel()
        inputs["metrics"] = inputs["metrics"].iloc[1:]
        inputs["perp"].iloc[43] = np.nan
        data = flow_trial.features(inputs)
        self.assertTrue(pd.isna(data.positioning.oi_to_spot_volume.iloc[0]))
        self.assertTrue(data.perp.iloc[43].isna().all())
        self.assertEqual(data.perp.cvd.iloc[44], -2)
        self.assertEqual(data.positioning.spot_perp_cvd_divergence.iloc[44], 4 * 144)
        self.assertTrue(data.perp.anchored_vwap.iloc[43:48].isna().all())
        self.assertEqual(data.perp.anchored_vwap.iloc[48], 148)
        ranks = flow_trial._ranks(data)
        for s in (ranks.perp.cvd, ranks.positioning.spot_perp_cvd_divergence):
            self.assertTrue(s.iloc[43:60].isna().all())
            self.assertTrue(np.isfinite(s.iloc[60]))

    def test_next_spot_open_is_common_outcome(self):
        inputs = _panel()
        inputs["spot"]["buy_volume"] = np.where(np.arange(96) % 2, 4.0, 6.0)
        inputs["perp"]["buy_volume"] = inputs["spot"].buy_volume
        inputs["perp"]["open"] += 1.0
        observed = flow_trial.evaluate(inputs)
        for hours in (1, 5, 20):
            rows = observed[
                (observed.hours == hours) & observed.indicator.eq("aggressor_buy_ratio")
            ]
            # The alternating tied sample attains the upper quartile only
            # once both groups have 32 members. Decision 64 enters at open 65.
            opens = inputs["spot"].open
            upper = (100 * hours / opens.iloc[65:-hours:2]).mean()
            lower = (100 * hours / opens.iloc[18:-hours:2]).mean()
            self.assertEqual(len(rows), 2)
            np.testing.assert_allclose(rows.upper_move_pct, upper)
            np.testing.assert_allclose(rows.lower_move_pct, lower)
            self.assertTrue(rows.status.eq("sparse").all())
            self.assertTrue(rows.simultaneous_low_pp.isna().all())

    def test_saved_family_coverage(self):
        df = pd.read_csv(derivative_trial.SOURCE_LOG.parent / "opportunity_flow.csv")
        self.assertEqual(len(df), 50 * 3)
        self.assertFalse(df.duplicated(["input", "indicator", "hours"]).any())
        self.assertTrue((df.matured == 8784 - df.hours - 1).all())
        self.assertTrue((df.ranked >= df.upper_n + df.lower_n).all())
        self.assertTrue((df.observed >= df.ranked).all())
        self.assertTrue((df.matured >= df.observed).all())
        self.assertEqual(df.status.eq("descriptive").sum(), 87)
        self.assertTrue((df.status.eq("unavailable") == df.observed.eq(0)).all())
        for field in ("simultaneous_low_pp", "simultaneous_high_pp"):
            self.assertTrue((df[field].notna() == df.status.eq("descriptive")).all())
