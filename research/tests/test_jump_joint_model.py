"""Offline tests with synthetic events only, including an independent ridge fit."""

import json
import unittest

import numpy as np
import pandas as pd

from research.jump_reversal import joint_model as model
from research.jump_reversal.replay import FEATURES, SPLIT


def _events():
    rng = np.random.default_rng(81)
    data = pd.DataFrame(rng.normal(size=(250, 6)), columns=FEATURES)
    data["at"] = SPLIT - 60_000 * np.arange(251, 1, -1)
    data["decision"] = data["at"] + 3000
    data["symbol"] = "SOL"
    data["observation"] = 3
    data["sign"] = np.sign(data["sign"])
    data["early_bust"] = data["progress"] > 0
    data["touch_even"] = data["retreat"] > 0
    data["mfe_bp"] = 2 * data["last_second"].abs()
    data["remaining_sec"] = rng.uniform(0, 30, len(data))
    data["net"] = data["bp"] * 10 - data["progress"] * 2
    return data


def _reference_ridge(x, y, query):
    # Solve by least squares on an augmented system rather than the normal equations.
    center, scale = x.mean(axis=0), x.std(axis=0)
    penalty = np.sqrt(0.05 * len(y)) * np.eye(x.shape[1])
    design = np.vstack([(x - center) / scale, penalty])
    labels = np.r_[y - y.mean(), np.zeros(x.shape[1])]
    beta = np.linalg.lstsq(design, labels, rcond=None)[0]
    return y.mean() + (query - center) / scale @ beta


class JointModelTests(unittest.TestCase):
    def setUp(self):
        self.data = _events()
        self.query = self.data[FEATURES].iloc[:7].copy()
        self.query["at"] = SPLIT + np.arange(len(self.query)) * 60_000

    def test_serializable_frozen_chronology(self):
        state = model.fit(self.data.sample(frac=1, random_state=4))
        self.assertEqual(
            json.loads(json.dumps(state, allow_nan=False)), model.fit(self.data)
        )
        self.assertEqual(state["n"], 250)
        self.assertEqual(list(state["means"]), model.TARGETS)
        np.testing.assert_allclose(
            list(state["means"].values()), self.data[model.TARGETS].mean()
        )
        folds = state["folds"]
        self.assertEqual([f["train_n"] for f in folds], [99, 149, 199])
        self.assertEqual([f["stack_train_n"] for f in folds], [0, 49, 99])
        for i, fold in enumerate(folds):
            self.assertEqual(fold["validation_n"], 50)
            self.assertEqual(
                fold["first_validation_at"], self.data.loc[100 + 50 * i, "at"]
            )
            self.assertLess(fold["last_train_at"] + 60_000, fold["first_validation_at"])

    def test_purged_labels_cannot_influence_validation_or_nested_rank(self):
        at = self.data["at"].to_numpy()
        x = self.data[FEATURES].to_numpy()
        y = self.data[model.TARGETS].to_numpy(dtype=float)
        oof, _, nested, _ = model._cross_fit(at, x, y)
        for end in (99, 149, 199):
            poisoned = y.copy()
            poisoned[end:] = 1e6
            other, _, ranks, _ = model._cross_fit(at, x, poisoned)
            np.testing.assert_array_equal(oof[: end - 49], other[: end - 49])
            np.testing.assert_array_equal(nested[: end - 99], ranks[: end - 99])

    def test_shared_neighbors_standardization_and_ties(self):
        self.data.loc[0, "bp"] = 1e6
        self.query.loc[0, "bp"] = 2e6
        x = self.data[FEATURES].to_numpy()
        q = self.query[FEATURES].to_numpy()
        z = np.clip((x - x.mean(0)) / x.std(0), -5, 5)
        zq = np.clip((q - x.mean(0)) / x.std(0), -5, 5)
        y = self.data[model.TARGETS].to_numpy(dtype=float)
        expected = []
        for point in zq:
            distances = np.linalg.norm(z - point, axis=1)
            nearest = sorted(range(len(x)), key=distances.__getitem__)[:80]
            expected.append(y[nearest].mean(0))
        predictions = model.predict(model.fit(self.data), self.query)
        np.testing.assert_allclose(
            predictions[["pred_" + name for name in model.TARGETS]], expected
        )
        self.data[FEATURES] = 0
        self.data["net"] = np.arange(len(self.data))
        predictions = model.predict(model.fit(self.data.iloc[::-1]), self.query)
        np.testing.assert_array_equal(predictions["pred_net"], 39.5)

    def test_ridge_refits_and_percentile_rules(self):
        state = model.fit(self.data)
        predictions = model.predict(state, self.query)
        points = predictions[["pred_" + name for name in model.TARGETS]].to_numpy()
        oof, net, _, _ = model._cross_fit(
            self.data["at"].to_numpy(),
            self.data[FEATURES].to_numpy(),
            self.data[model.TARGETS].to_numpy(dtype=float),
        )
        expected = _reference_ridge(oof, net, points)
        np.testing.assert_allclose(predictions["pred_joint"], expected)
        np.testing.assert_array_equal(predictions["keep_joint"], expected > 0)
        ranked = np.r_[
            _reference_ridge(oof[:49], net[:49], oof[50:100]),
            _reference_ridge(oof[:99], net[:99], oof[100:]),
        ]
        cutoff = np.quantile(ranked, 0.8)
        self.assertAlmostEqual(state["cutoffs"]["rank"], cutoff)
        np.testing.assert_array_equal(predictions["keep_rank"], expected >= cutoff)
        for i, name in enumerate(model.TARGETS):
            reduced = _reference_ridge(
                np.delete(oof, i, axis=1), net, np.delete(points, i, axis=1)
            )
            np.testing.assert_allclose(predictions["pred_drop_" + name], reduced)
            low = name in {"early_bust", "remaining_sec"}
            cutoff = np.quantile(oof[:, i], 0.2 if low else 0.8)
            self.assertEqual(state["cutoffs"][name], cutoff)
            keep = points[:, i] <= cutoff if low else points[:, i] >= cutoff
            np.testing.assert_array_equal(predictions["keep_" + name], keep)

    def test_predictions_ignore_outcomes_and_other_rows(self):
        state = model.fit(self.data)
        self.query.index = [8, 8, 2, 1, 44, 0, 9]
        base = model.predict(state, self.query[FEATURES])
        self.query[model.TARGETS + ["future_price", "close_at"]] = "never read"
        pd.testing.assert_frame_equal(model.predict(state, self.query), base)
        self.query.iloc[-1, 0] = 1e6
        pd.testing.assert_frame_equal(
            model.predict(state, self.query).iloc[:-1], base.iloc[:-1]
        )
        pd.testing.assert_frame_equal(
            model.predict(state, self.query.iloc[:1]), base.iloc[:1]
        )

    def test_zero_expected_value_and_missing_features(self):
        self.data[model.TARGETS] = 0.0
        self.data.loc[42, "local_rms"] = np.nan
        state = model.fit(self.data)
        self.assertEqual(state["n"], 249)
        forecasts = model.predict(state, self.query)
        self.assertFalse(forecasts["keep_joint"].any())
        self.assertTrue(
            forecasts.drop(columns="keep_joint").filter(regex="^keep_").all().all()
        )
        self.query.loc[0, "bp"] = np.inf
        self.query.loc[1, "last_second"] = np.nan
        for bad in [
            self.query.iloc[:2],
            self.query.drop(columns="sign"),
            pd.DataFrame(),
        ]:
            out = model.predict(state, bad)
            self.assertTrue(out.index.equals(bad.index))
            self.assertTrue(out.columns.equals(forecasts.columns))
            self.assertTrue(out.filter(regex="^pred_").isna().all().all())
            self.assertFalse(out.filter(regex="^keep_").any().any())

    def test_reject_mixed_assets_or_windows_where_identified(self):
        state = model.fit(self.data)
        for column, wrong in [("symbol", "BTC"), ("observation", 6)]:
            with self.subTest(column=column):
                bad = self.data.copy()
                bad.loc[0, column] = wrong
                with self.assertRaisesRegex(ValueError, column):
                    model.fit(bad)
                with self.assertRaisesRegex(ValueError, column):
                    model.predict(state, self.query.assign(**{column: wrong}))

    def test_fail_closed_on_invalid_training_or_evaluation(self):
        for name, value in [
            ("at", SPLIT - 60_000),
            ("at", self.data.loc[1, "at"]),
            ("decision", self.data.loc[0, "at"] + 30_000),
            ("early_bust", 2),
            ("remaining_sec", 31),
            ("net", np.nan),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                bad = self.data.copy()
                bad[name] = bad[name].astype(object)
                bad.loc[0, name] = value
                model.fit(bad)
        with self.assertRaisesRegex(ValueError, "80"):
            model.fit(self.data.iloc[:200])
        with self.assertRaisesRegex(ValueError, "split"):
            model.predict(model.fit(self.data), self.data)
