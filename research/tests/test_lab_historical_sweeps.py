"""Historical ledger receipts bind the archives and preserve each return unit."""

from __future__ import annotations

import hashlib
import unittest
from pathlib import Path
from statistics import mean, variance
from tempfile import TemporaryDirectory

from backtester.core.trial_ledger import TrialLedger
from research.lab.global_ledger import global_stats
from research.lab.historical_sweeps import (
    GUM_LEDGER,
    REPO,
    SCALP_LEDGER,
    checked,
    expanded_rows,
    gum_sweep,
    scalp_trials,
)

ROOT = REPO / "research/json/lab"


class HistoricalSweepTests(unittest.TestCase):
    def test_changed_source_is_rejected(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "source"
            path.write_bytes(b"pinned")
            digest = hashlib.sha256(b"pinned").hexdigest()
            self.assertEqual(checked(path, digest), path)
            path.write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                checked(path, digest)

    def test_gum_sweep_uses_only_development_weeks(self) -> None:
        family, window, cost, sharpes = gum_sweep(REPO)
        ledger = TrialLedger.open_existing(ROOT / GUM_LEDGER)
        self.assertEqual(ledger.verify(expected_entries=2), [])
        trial, = ledger.records
        self.assertEqual((trial.kind, trial.n_configs, trial.n_obs), ("sweep", 6048, 4))
        self.assertEqual((trial.config, trial.data_window, trial.cost_scenario), (family, window, cost))
        self.assertAlmostEqual(trial.sharpe, mean(sharpes))
        self.assertAlmostEqual(trial.sharpe_variance, variance(sharpes))

    def test_scalp_trials_reproduce_the_trade_statistics(self) -> None:
        window, cost, trials = scalp_trials(REPO)
        ledger = TrialLedger.open_existing(ROOT / SCALP_LEDGER)
        self.assertEqual(ledger.verify(expected_entries=937), [])
        observed = {row.config["strategy"]: row for row in ledger.records}
        self.assertEqual(set(observed), {name for name, _, _ in trials})
        for name, sharpe, n in trials:
            row = observed[name]
            self.assertEqual((row.kind, row.n_obs, row.data_window, row.cost_scenario),
                             ("trial", n, window, cost))
            self.assertAlmostEqual(row.sharpe, sharpe)

    def test_template_counts_include_flat_rows_with_no_sharpe(self) -> None:
        hashes, provenance, rows = expanded_rows(REPO)
        ledger = TrialLedger.open_existing(ROOT / "global/ZEC-1m.jsonl")
        self.assertEqual(ledger.verify(expected_entries=86), [])
        scored, *unscored = ledger.records
        self.assertEqual((ledger.raw_trials, scored.n_configs, scored.n_obs), (len(rows), 1623, 1439))
        self.assertEqual(scored.config["fills_sha256"], hashes["fills.jsonl.gz"])
        self.assertEqual(scored.data_window["tape_sha256"], provenance["hashes"]["tape.npz"])
        self.assertEqual(len({r.config["candidate_id"] for r in unscored} & rows.keys()), 84)
        self.assertTrue(all(r.kind == "unscored" for r in unscored))
        self.assertEqual(ledger.trial_sharpe_stats()[2], 1623)
        self.assertAlmostEqual(scored.sharpe_variance, 0.0032042817007475804, places=14)

    def test_week_and_trade_statistics_do_not_enter_spot_bar_pool(self) -> None:
        stats = global_stats(ROOT, "ZEC", "1m")
        self.assertEqual((stats["n_total"], stats["scored"], stats["pending"]), (1707, 1623, 0))
        self.assertAlmostEqual(stats["variance"], 0.0032042817007475804, places=14)


if __name__ == "__main__":
    unittest.main()
