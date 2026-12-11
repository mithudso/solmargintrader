from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from research.hype_study import scheduled_readout as hype

from ecosystem import hype_forward as hf
from ecosystem.tests import test_hype_forward as th
from research import zec_adx_forward_per_bar as adx
from research.tests.test_hype_forward_per_bar import build

SCORER = Path(hype.__file__).with_name("forward_per_bar.py")


class HypeScheduleTests(unittest.TestCase):
    def test_before_window_exits_without_opening_store_or_scorer(self):
        with patch.object(hype.time, "time", return_value=hype.START - 1):
            hype.run(SimpleNamespace(preflight=False))

    def test_scores_a_terminal_copy_once_and_preserves_original_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home, out = root / "home", root / "out"
            out.mkdir()
            meta = build(home, th.drift)
            original = hype.sha256(hf._path(home))
            args = SimpleNamespace(home=home, output=out, scorer=SCORER, preflight=False)
            start = meta["last_sample_bar"] + hf.STEP
            with patch.object(hype, "START", start), patch.object(hype.time, "time", return_value=start + 30):
                hype.run(args)
                hype.run(args)
            report = json.loads((out / hype.REPORT).read_text())
            self.assertEqual(report["original_readout"]["verdict"], "inconclusive")
            self.assertEqual(report["provenance"]["store_sha256"], original)
            self.assertEqual(hype.sha256(hf._path(home)), original)
            self.assertTrue((out / "scoring-started.json").is_file())


class AdxCompanionTests(unittest.TestCase):
    def test_early_read_never_opens_candles(self):
        with (
            patch.object(adx, "read_freeze", return_value={"freeze_ts": adx.FREEZE}),
            self.assertRaisesRegex(ValueError, "still open"),
        ):
            adx.score(Path("unused"), Path("missing"), now=adx.FREEZE)

    def test_null_preserves_closed_holding_and_terminal_open_trade(self):
        prices = np.linspace(60, 70, 14)
        bars = {"ts": np.arange(len(prices)) * adx.STEP, "open": prices, "high": prices,
                "low": prices, "close": prices, "volume": np.ones(len(prices))}
        cfg = adx.ev.config("1d", *adx.COST)
        result = adx.schedule_result(bars, cfg, [(2, 5)], 10)
        returns = adx.changes(result, 0, cfg.initial_capital)
        test = adx.timing_null(bars, cfg, result.exposure, returns, draws=20)
        self.assertEqual(test["closed_holding_days"], [3])
        self.assertEqual(test["open_holding_days"], 4)
        self.assertEqual(test, adx.timing_null(bars, cfg, result.exposure, returns, draws=20))
        with self.assertRaisesRegex(ValueError, "per-bar P&L do not match"):
            adx.timing_null(bars, cfg, result.exposure, returns + 0.01, draws=20)
