"""Synthetic acceptance, scoring and denominator checks for the joint study."""

import json
import unittest

import numpy as np
import pandas as pd

from research.jump_reversal import joint_metrics, joint_model


def fixture(observation=3, period="historical"):
    data = pd.DataFrame(
        {
            "hour": [0, 1, 0, 1],
            "symbol": ["BTC", "BTC", "SOL", "SOL"],
            "observation": observation,
            "period": period,
            "net": [40, -20, 0, -100],
            "bust": [0, 0, 0, 1],
            "early_bust": [0, 0, 0, 1],
            "touch_even": [True, True, False, False],
            "mfe_bp": [6, 5, 1, 0],
            "remaining_sec": [0, 30, 20, 30],
            "keep_joint": [True, False, True, True],
            "keep_rank": False,
            "pred_joint": [10, -10, 10, 20],
        }
    )
    data["net_slip"] = data.net - 1
    data["net_slow"] = data.net + 3
    data["net_fast"] = data.net - 7
    if observation == 3:
        data["keep_old_risk"] = [True, True, False, False]
    for name in joint_model.TARGETS:
        data["keep_" + name] = True
        data["pred_" + name] = data[name].astype(float)
        data["mean_" + name] = [0.125, 0.125, 0.25, 0.25]
        data["pred_drop_" + name] = [-2, 0, 1, 2]
    data["pred_early_bust"] = [0, 0.5, 0.75, 1]
    data["mean_net"] = [10, 10, -10, -10]
    return data


def select(rows, symbol="pooled", observation=3, period="historical", **filters):
    keys = dict(symbol=symbol, observation=observation, period=period, **filters)
    (result,) = [r for r in rows if all(r[key] == value for key, value in keys.items())]
    return result


class JointMetricsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = joint_metrics.summarize(fixture())

    def test_selection_and_random_control(self):
        row = select(self.report["rows"], name="joint")
        self.assertEqual((row["n"], row["kept"]), (4, 3))
        self.assertEqual(
            (row["net"], row["base"], row["per_signal"], row["delta"]),
            (-20, -20, -15, 5),
        )
        self.assertEqual((row["slip"], row["slow"], row["fast"]), (-21, -17, -27))
        self.assertAlmostEqual(row["win"], 100 / 3)
        self.assertAlmostEqual(row["bust"], 100 / 3)
        self.assertEqual(row["matched"], -30)
        self.assertEqual(row["ci"], [None, None])
        old = select(self.report["rows"], name="old_risk")
        self.assertEqual((old["kept"], old["matched"]), (2, 10))

    def test_no_selections_versus_no_signals(self):
        row = select(self.report["rows"], name="rank")
        self.assertEqual((row["kept"], row["per_signal"], row["delta"]), (0, 0, 20))
        for name in ("net", "win", "bust", "matched", "slip", "slow", "fast"):
            self.assertIsNone(row[name])
        quiet = select(self.report["rows"], name="all", symbol="ETH")
        self.assertEqual((quiet["n"], quiet["kept"]), (0, 0))
        for name in ("net", "base", "per_signal", "delta"):
            self.assertIsNone(quiet[name])
        errors = select(self.report["errors"], target="net", symbol="ETH")
        self.assertIsNone(errors["score"])
        self.assertIsNone(errors["baseline_rmse"])
        json.dumps(self.report, allow_nan=False)
        self.assertEqual(
            joint_metrics.summarize(pd.DataFrame()),
            {"rows": [], "errors": [], "ablation": []},
        )

    def test_probability_scores_and_cash_baseline(self):
        early = select(self.report["errors"], target="early_bust")
        self.assertEqual(
            (early["metric"], early["actual"], early["predicted"]),
            ("Brier", 0.25, 0.5625),
        )
        self.assertEqual(early["score"], (0.5**2 + 0.75**2) / 4)
        self.assertEqual(early["baseline"], (2 * 0.125**2 + 0.25**2 + 0.75**2) / 4)
        self.assertIsNone(early["rmse"])
        joint = select(self.report["errors"], target="joint")
        self.assertEqual(
            (joint["metric"], joint["score"], joint["baseline"]), ("MAE", 42.5, 40)
        )
        self.assertAlmostEqual(
            joint["rmse"], np.sqrt((30**2 + 10**2 + 10**2 + 120**2) / 4)
        )
        self.assertAlmostEqual(
            joint["baseline_rmse"], np.sqrt((30**2 + 30**2 + 10**2 + 90**2) / 4)
        )
        self.assertEqual(select(self.report["errors"], target="net")["score"], 0)

    def test_ablations_exclude_zero_but_score_all(self):
        for name in joint_model.TARGETS:
            row = select(self.report["ablation"], dropped=name)
            self.assertEqual(
                (row["n"], row["kept"], row["net"], row["per_signal"]), (4, 2, -50, -25)
            )
            self.assertEqual(row["mae"], (42 + 20 + 1 + 102) / 4)

    def test_period_and_horizon_separation_with_repeated_dataframe_indices(self):
        frame = pd.concat(
            [fixture(), fixture(6).assign(net=5), fixture(3, "pilot").assign(net=-2)]
        )
        before = frame.copy()
        out = joint_metrics.summarize(frame)
        pd.testing.assert_frame_equal(frame, before)
        self.assertEqual(
            [len(out[k]) for k in ("rows", "errors", "ablation")], [180, 120, 100]
        )
        self.assertEqual(select(out["rows"], name="all", observation=6)["net"], 5)
        self.assertEqual(select(out["rows"], name="all", period="pilot")["net"], -2)
        old = select(out["rows"], name="old_risk", observation=6)
        self.assertEqual((old["n"], old["kept"], old["base"]), (0, 0, None))
        json.dumps(out, allow_nan=False)

    def test_hour_blocks_pair_skips_across_assets(self):
        # Each hour has two accepted/declined opportunities together.
        frame = pd.concat([fixture().assign(hour=h) for h in range(8)])
        rows = joint_metrics.summarize(frame)["rows"]
        self.assertEqual(select(rows, name="joint")["ci"], [5, 5])
        self.assertEqual(select(rows, name="all")["ci"], [0, 0])
        self.assertEqual(select(rows, name="rank")["ci"], [20, 20])

    def test_reject_partial_or_invalid_forecasts(self):
        for key, value in (
            ("pred_joint", np.nan),
            ("pred_early_bust", 1.1),
            ("keep_joint", 2),
        ):
            with self.assertRaises(ValueError):
                joint_metrics.summarize(fixture().assign(**{key: value}))
