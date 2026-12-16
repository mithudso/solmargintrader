"""Fixed-universe rotation tests without external I/O."""

from __future__ import annotations

import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
import pandas as pd

from research.opportunities.replay import Costs, portfolio
from research.opportunities.rotation_trial import (
    FIRST_DECISION,
    SECTORS,
    SOURCE_LOG,
    _month,
    buy_hold,
    load,
    sources,
    targets,
)


def _panel(rows: int = 110) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(238)
    index = pd.date_range("2024-01-01", periods=rows, freq="1D", tz="UTC")
    data = {}
    for name, sector in SECTORS.items():
        close = 100 * np.exp(np.cumsum(rng.normal(0.002, 0.017, rows)))
        op = np.r_[100.0, close[:-1]]
        data[name] = pd.DataFrame(
            {
                "open": op,
                "high": np.maximum(op, close),
                "low": np.minimum(op, close),
                "close": close,
                "volume": rng.uniform(1e3, 1e4, rows),
                "sector": sector,
                "eligible": 1,
            },
            index=index,
        )
    for f in data.values():
        f["btc_close"] = data["BTC"].close
    return data


class RotationTests(unittest.TestCase):
    def test_exact_month_and_no_truncated_data(self) -> None:
        frame = _panel()["BTC"].iloc[31:60]
        daily = frame[["open", "high", "low", "close", "volume"]].copy()
        daily.insert(0, "start", daily.index.as_unit("ms").asi8)
        daily["end"] = daily.start + 86_399_999

        def packed(df):
            buffer = io.BytesIO()
            with ZipFile(buffer, "w") as archive:
                archive.writestr("daily.csv", df.to_csv(index=False, header=False))
            return buffer.getvalue()

        self.assertEqual(len(_month(packed(daily), "2024-02")), 29)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            _month(packed(daily.iloc[:-1]), "2024-02")

    def test_no_backfill_and_breadth_control(self) -> None:
        data = _panel()
        plans = targets(data)
        truncated = targets({k: v.iloc[:-7] for k, v in data.items()})
        for k, weights in plans.items():
            pd.testing.assert_frame_equal(weights.iloc[:-7], truncated[k])
            self.assertTrue(weights.iloc[:FIRST_DECISION].eq(0).all().all())
            self.assertTrue((weights.sum(axis=1) <= 1 + 1e-12).all())
        active = plans["top 5", False].iloc[FIRST_DECISION:]
        self.assertTrue(active.gt(0).sum(axis=1).eq(5).all())
        gated = plans["top 5", True].iloc[FIRST_DECISION:]
        self.assertEqual(set(gated.gt(0).sum(axis=1)), {0, 5})
        selected = plans["top 2 sectors", False].iloc[FIRST_DECISION:]
        for _, position in selected.iterrows():
            groups = position.groupby(SECTORS).sum()
            np.testing.assert_allclose(groups[groups > 0], [0.5, 0.5])

    def test_unrebalanced_baselines_have_the_same_execution_window(self) -> None:
        data = _panel()
        costs = Costs(fee=25, slippage=2)
        buy, sell = costs.factors()
        first = FIRST_DECISION + 1
        hold = buy_hold(data, costs)
        self.assertTrue(hold.equity.iloc[:first].eq(1.0).all())
        expected = np.mean(
            [
                v.close.iloc[-1] * sell / (v.open.iloc[first] * buy)
                for v in data.values()
            ]
        )
        self.assertAlmostEqual(hold.equity.iloc[-1], expected)
        btc = portfolio(data, targets(data)["BTC hold", False], costs)
        np.testing.assert_allclose(
            btc.equity, buy_hold({"BTC": data["BTC"]}, costs).equity
        )

    def test_source_receipts_and_configuration_coverage(self) -> None:
        log = pd.read_csv(SOURCE_LOG)
        self.assertEqual(
            list(log[["kind", "period", "url"]].itertuples(index=False, name=None)),
            sources(),
        )
        self.assertEqual(len(log), 96)
        self.assertTrue(log.sha256.str.fullmatch("[0-9a-f]{64}").all())
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "AAVE-2024-01.zip").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "modified archive"):
                load(Path(tmp))
        matrix = pd.read_csv(SOURCE_LOG.parent / "opportunity_rotation.csv")
        self.assertEqual(len(matrix), 62)
        self.assertFalse(
            matrix.duplicated(["strategy", "breadth_gate", "risk_gate", "fee_bp"]).any()
        )
        self.assertTrue(matrix.bars.eq(305).all())
        self.assertTrue(matrix.mean_close_exposure_pct.between(0, 100).all())
