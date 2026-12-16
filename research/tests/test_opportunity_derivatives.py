"""Offline verification of SOLUSDT archive contracts and funding time alignment."""

from __future__ import annotations

import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
import pandas as pd

from research.opportunities.derivative_trial import (
    SOURCE_LOG,
    START,
    _decode,
    _frames,
    _result,
    load,
    sources,
)
from research.opportunities.replay import Costs
from research.opportunities.signals import HEDGED, hedged_positions


def _zip(text: str) -> bytes:
    content = io.BytesIO()
    with ZipFile(content, "w") as z:
        z.writestr("bars.csv", text)
    return content.getvalue()


def _sample() -> dict[str, pd.DataFrame]:
    ix = pd.date_range(START, periods=42, freq="1h")
    data = pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 5.0},
        index=ix,
    )
    paid = pd.DataFrame(
        {"last_funding_rate": [0.0, 0.01, 0.002, 0.003, 0.002, 0.003]},
        index=ix[::8] + pd.Timedelta("2ms"),
    )
    metrics = pd.DataFrame({"open_interest": 1e7}, index=ix + pd.Timedelta("45min"))
    return {
        "spot": data,
        "perp": data.assign(open=101.0, close=101.0),
        "mark": data,
        "fast": data,
        "us": data,
        "funding": paid,
        "metrics": metrics,
    }


class DerivativeTests(unittest.TestCase):
    def test_pinned_inventory_and_bad_cache(self) -> None:
        history = pd.read_csv(SOURCE_LOG)
        self.assertEqual(
            list(history[["kind", "period", "url"]].itertuples(index=False, name=None)),
            sources(),
        )
        self.assertTrue(history.sha256.str.fullmatch("[0-9a-f]{64}").all())
        self.assertTrue(history.url.is_unique)
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "fast-2024-01.zip").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "modified or incomplete"):
                load(Path(tmp))

    def test_candle_and_settlement_schema(self) -> None:
        df = _decode(_zip("1704067200000,100,110,90,101,1,1704070799999\n"), "spot")
        self.assertEqual(df.index[0], START)
        with self.assertRaisesRegex(ValueError, "candle duration"):
            _decode(_zip("1704067200000,100,110,90,101,1,1704067200001\n"), "spot")
        with self.assertRaisesRegex(ValueError, "funding period"):
            _decode(
                _zip(
                    "calc_time,funding_interval_hours,last_funding_rate\n1704067200000,4,.001\n"
                ),
                "funding",
            )

    def test_cashflow_is_not_the_entry_forecast(self) -> None:
        inputs = _sample()
        snapshot = START + pd.Timedelta("1h45min")
        inputs["metrics"] = inputs["metrics"].drop(snapshot)
        bars = _frames(inputs)
        self.assertTrue(pd.isna(bars[6].open_interest.iloc[1]))
        self.assertEqual(bars[6].funding_rate.iloc[7], 0)
        self.assertEqual(bars[6].funding_rate.iloc[8], 0.01)
        packages = bars[18].assign(roundtrip_cost=0.0054)
        self.assertEqual(packages.index[0], START + pd.Timedelta("1h"))
        self.assertEqual(packages.index[1], START + pd.Timedelta("9h"))
        self.assertEqual(packages.funding_rate.iloc[0], 0.01)
        self.assertEqual(packages.realized_funding.iloc[1], 0.002 * 100 / 101)
        # The first payment covers 6bp fees plus 2bp friction, not 25bp fees.
        self.assertEqual(hedged_positions(packages).iloc[1][HEDGED[0]], 0.0)
        result = _result(18, packages, Costs(fee=6))[0]
        self.assertEqual(result["entries"], 1)
        self.assertAlmostEqual(result["net_pct"], 100 * (0.002 * 100 / 201 - 0.0016))
        inputs["funding"].iloc[2, 0] = -0.01
        replaced = _frames(inputs)[18].assign(roundtrip_cost=0.0016)
        self.assertEqual(hedged_positions(replaced).iloc[1][HEDGED[0]], 1.0)
        self.assertLess(
            _result(18, replaced, Costs(fee=6))[0]["net_pct"], result["net_pct"]
        )

    def test_recorded_summary_does_not_promote_missing_evidence(self) -> None:
        data = pd.read_csv(SOURCE_LOG.parent / "opportunity_derivatives.csv")
        self.assertEqual(set(data["rank"]), {6, 11, 12, 18})
        self.assertTrue((data.entries <= data.signals).all())
        self.assertTrue((data.signals <= data.ready).all())
        self.assertTrue(np.isfinite(data.net_pct).all())
        self.assertTrue((data.loc[data.entries.eq(0), "net_pct"] == 0.0).all())
