"""Offline invariants for the independent author-distributed Pine study."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from research.opportunities import kraken_tv_everget as study


class EvergetStudy(unittest.TestCase):
    def test_unknown_source_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "movings").mkdir()
            (root / "movings/test.pine").write_text("unreviewed contents")
            with self.assertRaisesRegex(ValueError, "unexpected Pine corpus"):
                study.sources(root)

    def test_legacy_default_source_and_named_length(self):
        demo = """//@version=3
study(title="Demo")
period = input(title="Length", defval=9, minval=1)
data = input(title="Source", type=source, defval=high)
plot(sma(data, period), offset=2, title="Shifted")
"""
        meta, body, mode = study.template("movings/example.pine", demo)
        self.assertEqual(mode, "above")
        self.assertEqual(meta["title"], "Demo")
        self.assertIn("period = 9", body)
        self.assertIn("data = high", body)
        self.assertIn("ta.sma(data, period)", body)
        self.assertNotIn("offset", body)

    def test_skip_external_symbol_and_utility(self):
        for path, src in (
            ("movings/other.pine", 'p = request.security("other", "D", close)'),
            ("utils/code.pine", "plot(close)"),
        ):
            meta, body, mode = study.template(path, src)
            self.assertTrue(meta["reason"])
            self.assertEqual((body, mode), ("", ""))

    def test_apply_at_close_without_future_information(self):
        data = np.r_[np.ones(20), 2.0, -1.0, 4.0]
        close = np.full(len(data), 1.2)
        for mode in ("trend", "positive", "above"):
            full = study.position(data, close, mode)
            for cut in (1, 19, 20, 21, 22):
                np.testing.assert_array_equal(
                    study.position(data[:cut], close[:cut], mode), full[:cut]
                )
        target = study.position(data, close, "trend")
        self.assertFalse(target[:20].any())
        self.assertEqual(target[20:].tolist(), [True, False, True])
        data[1] = np.nan
        self.assertFalse(study.position(data, close, "trend")[20])

    def test_reject_shifted_output_control(self):
        bars = np.ones((50, 6))
        controls = {
            "movings/simple_moving_average.pine": [None] * 13 + [1.0] * 37,
            "oscillators/awesome_oscillator.pine": [None] * 33 + [0.0] * 17,
            "research/momentum.pine": [None] * 7 + [0.0] * 43,
            "volume/volume_accumulation.pine": [1.0] * 50,
        }
        study.validate_lines(controls, bars)
        controls["research/momentum.pine"][6] = 0.0
        with self.assertRaisesRegex(ValueError, "numeric control failed"):
            study.validate_lines(controls, bars)

    def test_screen_rejects_changed_history_and_missing_evaluation(self):
        rows = np.ones((1734, 6))
        rows[:, 0] = 1640995200 + 86400 * np.arange(1734)
        templates = {
            k: ({"reason": ""}, "placeholder", "above")
            for k in ("causal", "changed", "missing")
        }
        sample = {
            "causal": [0.0] * 1734,
            "changed": [0.0] * 1734,
            "missing": [1.0] * 1096 + [None] * 638,
        }
        prefix = {k: v[:1096] for k, v in sample.items()}
        prefix["changed"][-1] = 1.0
        with (
            patch.object(study, "calculate", side_effect=[sample, prefix]),
            patch.object(study, "validate_lines"),
        ):
            accepted, changed, missing = list(
                study.screen(Path(), templates, "BTC", rows.tolist())
            )
        self.assertEqual(accepted["target"], "1" * 1734)
        self.assertIn("changed", changed["reason"])
        self.assertIn("No finite", missing["reason"])
        self.assertEqual(changed["target"], "")
        self.assertEqual(missing["target"], "")
