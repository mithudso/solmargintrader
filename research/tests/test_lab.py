"""Strategy lab: the protocol cannot promote noise, and its records cannot be gamed.

Every test uses synthetic random-walk bars written to a temporary CSV, so no network
and no repository data are needed.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from backtester.core.engine import run_backtest
from research.lab import evaluate as ev
from research.lab import forward
from research.lab.ledger import LedgerError, TrialLedger, global_trial_count
from research.lab.protocol import load, run_study
from research.lab.space import complexity, make, sample, spec_id

DAY = 86400


def write_bars(path: Path, n: int, seed: int, drift: float = 0.0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100.0 * np.exp(np.cumsum(drift + 0.02 * rng.standard_normal(n)))
    open_ = np.concatenate([[100.0], close[:-1]])
    wick = np.abs(0.01 * rng.standard_normal(n)) * close
    frame = pd.DataFrame({
        "timestamp": 1_599_955_200 + DAY * np.arange(n),
        "open": open_, "high": np.maximum(open_, close) + wick, "low": np.minimum(open_, close) - wick,
        "close": close, "volume": 1_000.0 + rng.random(n),
    })
    frame.to_csv(path, index=False)
    return frame


def study_args(data: Path, out: Path, **over) -> dict:
    args = {"data": str(data), "asset": "SYN", "interval": "1d", "out": str(out), "budget": 6, "seed": 3,
            "families": ("ma_crossover", "rsi", "bb_breakout", "ts_momentum"), "gate_share": 0.3,
            "fee_bps": 6.0, "slippage_bps": 2.0, "stress_bps": 25.0, "null_draws": 20,
            "start": None, "end": None, "ledger_root": None}
    args.update(over)
    return args


class LabTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "SYN_1d.csv"
        write_bars(self.data, 1500, seed=11)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_noise_is_not_promoted_and_the_study_closes(self) -> None:
        out = self.root / "study"
        summary = run_study(study_args(self.data, out))
        self.assertFalse(summary["verdict"].startswith("promoted"), summary["verdict"])
        ledger = TrialLedger(out)
        self.assertEqual(len(ledger.admitted()), 6)
        self.assertTrue((out / "report.md").exists())
        again = run_study(study_args(self.data, out))
        self.assertEqual(again["status"], "closed")
        self.assertEqual(TrialLedger(out).looks(), ledger.looks(), "a rerun must not add validation looks")

    def test_contract_change_is_a_new_study(self) -> None:
        out = self.root / "study"
        run_study(study_args(self.data, out))
        with self.assertRaises(LedgerError):
            run_study(study_args(self.data, out, budget=7))

    def test_ledger_refuses_duplicates_budget_and_a_second_holdout(self) -> None:
        ledger = TrialLedger(self.root / "l")
        ledger.open({"asset": "SYN", "interval": "1d"})
        spec = sample(np.random.default_rng(0), ("rsi",), 0.0)
        self.assertTrue(ledger.admit(spec_id(spec), spec, budget=1))
        self.assertFalse(ledger.admit(spec_id(spec), spec, budget=1))
        other = sample(np.random.default_rng(1), ("ma_crossover",), 0.0)
        with self.assertRaises(LedgerError):
            ledger.admit(spec_id(other), other, budget=1)
        ledger.open_holdout(spec_id(spec))
        with self.assertRaises(LedgerError):
            TrialLedger(self.root / "l").open_holdout(spec_id(spec))
        self.assertEqual(global_trial_count(self.root, "SYN", "1d"), 1)

    def test_generator_respects_constraints_and_counts_complexity(self) -> None:
        rng = np.random.default_rng(5)
        for _ in range(200):
            spec = sample(rng, ("ma_crossover", "breakout", "rsi"), 0.5)
            for member in spec.get("members", [spec]):
                p = member["params"]
                if member["strategy"] == "ma_crossover":
                    self.assertLess(p["fast"], p["slow"])
                if member["strategy"] == "breakout":
                    self.assertLess(p["exit_lookback"], p["entry_lookback"])
            self.assertGreaterEqual(complexity(spec), 1)

    def test_episodes_include_the_exit_bar_and_skip_an_open_run(self) -> None:
        exposure = np.array([0, 1, 1, 0, 0, 1, 1], dtype=float)
        returns = np.array([0.0, 0.1, 0.1, -0.01, 0.0, 0.05, 0.05])
        closed, lengths = ev.episodes_of(returns, exposure)
        self.assertEqual(lengths, [2, 2])
        self.assertEqual(len(closed), 1)
        self.assertAlmostEqual(closed[0], 1.1 * 1.1 * 0.99 - 1.0)

    def test_random_entry_null_and_statistics(self) -> None:
        bars, _ = load(self.data, "SYN", "1d")
        cfg = ev.config("1d", 6.0, 2.0)
        factory = make({"strategy": "rsi", "params": {"period": 10, "oversold": 35.0, "exit_level": 55.0}})
        seg = ev.run_segment(factory, bars, 600, 1500, cfg)
        self.assertTrue(seg.usable)
        null = ev.random_entry_null(bars, seg, int(factory().warmup_bars()), cfg, draws=10, seed=0)
        self.assertEqual(null.size, 10)
        self.assertTrue(np.all(np.isfinite(null)))
        same = ev.paired_difference(seg.returns, seg.returns, block=5, draws=200)
        self.assertEqual(same["mean"], 0.0)
        self.assertEqual(same["mde"], 0.0)
        sharpes = np.array([0.10, -0.05, 0.02, 0.00, -0.02])
        # Short sample: sampling noise exceeds the spread, so the winner shrinks to the mean.
        self.assertAlmostEqual(ev.james_stein(sharpes, 0.10, n_obs=50), float(sharpes.mean()))
        # Long sample: partial shrinkage, strictly between the mean and the raw winner.
        partial = ev.james_stein(sharpes, 0.10, n_obs=2000)
        self.assertLess(partial, 0.10)
        self.assertGreater(partial, float(sharpes.mean()))

    def test_forward_records_only_new_bars_and_detects_rewritten_history(self) -> None:
        full = self.data
        frozen_view = self.root / "SYN_1d_frozen.csv"
        frame = pd.read_csv(full)
        frame.iloc[:1200].to_csv(frozen_view, index=False)
        fdir = self.root / "fwd"
        spec = {"strategy": "ma_crossover", "params": {"fast": 10, "slow": 30, "short_when_below": False}}
        meta = forward.freeze(fdir, spec, asset="SYN", interval="1d", data=frozen_view,
                              fee_bps=6.0, slippage_bps=2.0, stress_bps=25.0, bars_per_exit=20.0)
        with self.assertRaises(forward.ForwardError):
            forward.freeze(fdir, spec, asset="SYN", interval="1d", data=frozen_view,
                           fee_bps=6.0, slippage_bps=2.0, stress_bps=25.0)
        first = forward.tick(fdir, full)
        self.assertEqual(first["new"], 300)
        rows = [json.loads(x) for x in (fdir / "decisions.jsonl").read_text().splitlines()]
        self.assertTrue(all(r["ts"] > meta["freeze_ts"] for r in rows))
        self.assertEqual(forward.tick(fdir, full)["new"], 0)
        rep = forward.report(fdir, full)
        self.assertIn(rep["status"].split(" ")[0], {"running", "pass", "fail"})
        tampered = frame.copy()
        tampered.loc[1250:, ["open", "high", "low", "close"]] *= 1.5
        tampered.to_csv(full, index=False)
        with self.assertRaises(forward.ForwardError):
            forward.tick(fdir, full)

    def test_round_trip_returns_match_the_engine_equity(self) -> None:
        # Regression: returns were shifted one bar against held exposure, which
        # dropped each trade's entry fee and added the bar after its exit.
        bars, _ = load(self.data, "SYN", "1d")
        cfg = ev.config("1d", 6.0, 2.0)
        factory = make({"strategy": "ma_crossover", "params": {"fast": 5, "slow": 20, "short_when_below": False}})
        warm = int(factory().warmup_bars())
        start, end = 100, 1500
        seg = ev.run_segment(factory, bars, start, end, cfg)
        sub = {k: v[start - warm:end] for k, v in bars.items()}
        res = run_backtest(factory(), sub, cfg)
        eq = np.asarray(res.equity, dtype=float)
        trades = [tr for tr in res.trades if tr.bar_index >= warm]
        opens = [k for k, tr in enumerate(trades) if tr.reason == "open"]
        self.assertGreater(len(opens), 2)
        i, j = trades[opens[0]].bar_index, trades[opens[0] + 1].bar_index
        self.assertAlmostEqual(seg.episodes[0], eq[j] / eq[i - 1] - 1.0, places=10)
        self.assertEqual(seg.returns.size, seg.exposure.size)

    def test_spent_holdout_and_cheap_stress_are_refused(self) -> None:
        lab = self.root / "lab"
        with self.assertRaises(ValueError):
            run_study(study_args(self.data, lab / "cheap", stress_bps=5.0))
        ts = pd.read_csv(self.data)["timestamp"]
        spent = TrialLedger(lab / "earlier")
        spent.open({"asset": "SYN", "interval": "1d", "holdout_ts": [int(ts.iloc[1300]), int(ts.iloc[1499])]})
        spent.open_holdout("earlier-finalist")
        with self.assertRaises(LedgerError):
            run_study(study_args(self.data, lab / "second"))
        self.assertFalse((lab / "second" / "ledger.jsonl").exists(), "a refused study writes no contract")
        older = run_study(study_args(self.data, lab / "older", end="2023-12-31"))
        self.assertIn("verdict", older)

    def test_forward_refuses_rewritten_warmup_and_keeps_its_verdict(self) -> None:
        frame = pd.read_csv(self.data)
        view = self.root / "view.csv"
        frame.iloc[:1200].to_csv(view, index=False)
        fdir = self.root / "fwd2"
        spec = {"strategy": "ma_crossover", "params": {"fast": 5, "slow": 20, "short_when_below": False}}
        forward.freeze(fdir, spec, asset="SYN", interval="1d", data=view, fee_bps=6.0,
                       slippage_bps=2.0, stress_bps=25.0, min_exits=1)
        frame.to_csv(view, index=False)
        first = forward.report(fdir, view)
        self.assertTrue(first["status"].startswith(("pass", "fail")), first["status"])
        self.assertTrue((fdir / "verdict.json").exists())
        self.assertEqual(forward.report(fdir, view), first)
        rewritten = frame.copy()
        rewritten.loc[1195:1199, ["open", "high", "low", "close"]] *= 1.01
        rewritten.to_csv(view, index=False)
        with self.assertRaises(forward.ForwardError):
            forward.tick(fdir, view)


if __name__ == "__main__":
    unittest.main()
