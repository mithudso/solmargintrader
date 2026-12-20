"""End-to-end guards for joint scoring on synthetic paper observations."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.jump_reversal import joint_model
from research.jump_reversal import joint_study as study
from research.jump_reversal.replay import FEATURES, SPLIT
from research.tests.test_jump_joint_model import _events


class JointStudyTests(unittest.TestCase):
    def setUp(self):
        self.historical = _events()
        self.models = {
            f"SOL-{obs}": joint_model.fit(self.historical.assign(observation=obs))
            for obs in study.OBSERVATIONS
        }
        self.prior = {
            "SOL": {
                "feature_names": FEATURES,
                "targets": study.score.TARGETS,
                "mean": [0.0] * 6,
                "scale": [1.0] * 6,
                "offset": [0.0] * 6,
                "coefficients": np.zeros((6, 3)).tolist(),
                "center": [0, 0.2, 0],
                "risk_cutoff": 0.2,
            }
        }
        self.sample = self.historical.iloc[:3].copy()
        self.sample["at"] = SPLIT + np.arange(3) * 60_000
        self.sample["period"] = "historical"
        self.sample["decision"] = self.sample["at"] + 3_000
        self.sample["hour"] = self.sample["at"] // 3_600_000

    def test_common_cohort_and_no_retrospective_inputs(self):
        self.sample.loc[1, "local_rms"] = np.nan
        sample = pd.concat(
            [self.sample, self.sample.assign(observation=6)], ignore_index=True
        )
        x = study.evaluate(sample, self.models, self.prior)
        y = study.evaluate(
            sample.assign(net=123, early_bust=0, remaining_sec=0),
            self.models,
            self.prior,
        )
        self.assertEqual(len(x), 4)
        self.assertEqual(x.keep_old_risk.notna().sum(), 2)
        self.assertTrue(x[x.observation == 3].keep_old_risk.all())
        pd.testing.assert_frame_equal(
            x.filter(regex="^(pred|keep|mean)_"), y.filter(regex="^(pred|keep|mean)_")
        )
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            study.evaluate(pd.concat([sample, sample]), self.models, self.prior)

    def test_exact_reference_and_pilot_mapping(self):
        self.sample.loc[1, "period"] = "pilot"
        new = study.evaluate(self.sample, self.models, self.prior)
        old = self.sample.assign(low_risk=True, pred_bust=0.2)
        old.loc[1, "period"] = "forward"
        study.verify_comparator(new, old.iloc[::-1])
        for changed in [
            old.iloc[:2],
            old.assign(low_risk=False),
            old.assign(net=0),
            old.assign(pred_bust=0.1),
        ]:
            with self.assertRaisesRegex(ValueError, "Prior comparison"):
                study.verify_comparator(new, changed)

    def test_model_file_cannot_be_replaced(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.json"
            digest = study.freeze(path, self.models)
            self.assertEqual(digest, study.freeze(path, self.models))
            with self.assertRaisesRegex(ValueError, "Changed input"):
                study.freeze(path, {})
            self.assertEqual(digest, study.freeze(path, self.models))

    def test_late_eligibility_and_touch_are_different(self):
        f = self.sample.assign(
            touch_even=[True, True, False],
            net=[-100, 3, -10],
            bust=[1, 0, 0],
            early_bust=[0, 0, 0],
            censored=[False, False, True],
            remaining_sec=[0, 4, 30],
            pred_remaining_sec=[10, 8, 20],
            mean_remaining_sec=[15, 15, 15],
            active_mean=[18, 18, 18],
            active_median=[30, 30, 30],
        )
        d = study.diagnostics(f)[0]
        self.assertEqual((d["touches"], d["survived"], d["late_busts"]), (2, 1, 1))
        self.assertEqual((d["active"], d["capped"], d["active_mae"]), (2, 1, 7))
        self.assertEqual(d["active_mean_sec"], 17)
        self.assertEqual(d["active_mean_mae"], 13)
        self.assertEqual(d["active_median_mae"], 13)

    def test_post_registration_cutoff_and_warmup(self):
        start, end = study.WINDOWS["forward"]
        lo, hi = [pd.Timestamp(t).value // 1_000_000 for t in (start, end)]
        events = pd.DataFrame({"at": [lo - 1, lo, hi - 60001, hi - 60000, hi]})
        events["close_at"] = events["at"] + 26_000
        trimmed = study.risk_validation.window(events, start, end)
        self.assertEqual(trimmed["at"].tolist(), [lo, hi - 60001])
        with (
            patch.object(study, "datetime") as clock,
            patch.object(study.risk_validation, "forward_snapshot") as seal,
        ):
            clock.now.return_value = pd.Timestamp(start)
            with self.assertRaisesRegex(ValueError, "still open"):
                study._capture(None, None, "forward", [])
            seal.assert_not_called()
