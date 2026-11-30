"""Per-bar scoring of the HYPE RSI forward trial: the null, the statistics, the labels and the read-only promise.

Every store is built with the trial's own code on synthetic bars, so no network and no real
trial data are used. The real store is never opened here.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from types import MappingProxyType, SimpleNamespace

import numpy as np
from research.hype_study import forward_per_bar as F

from ecosystem import hype_forward as hf
from ecosystem.tests import test_hype_forward as T

NOTE = Path(__file__).resolve().parents[1] / "papers" / "results" / "hype_forward_per_bar_scoring_2026-11-30.md"
SAW = lambda i: 100.0 + 8.0 * np.sin(i / 9.0) + (i % 50) * 0.15
FAST = {"draws": 300, "boot_resamples": 400}


def build(home, price, *, complete=True, hourly=0):
    """A store from the trial's own initialize and tick. `hourly` ticks bar by bar first."""
    feed = T.Feed(T.series(T.TOTAL, price))
    meta = T.init(home, feed)["metadata"]
    for k in range(hourly):
        T.tick(home, feed, T.NOW + (k + 1) * T.STEP)
    if complete:
        T.tick(home, feed, meta["last_sample_bar"] + T.STEP + 100)
    return meta


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Stores(unittest.TestCase):
    """Completed stores shared by the read-only tests."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.saw, cls.flat, cls.live = root / "saw", root / "flat", root / "live"
        build(cls.saw, SAW)
        build(cls.flat, T.drift)
        build(cls.live, SAW, hourly=40)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class NullPlacement(unittest.TestCase):
    def test_placements_keep_durations_and_never_overlap(self):
        rng = np.random.default_rng(1)
        holds, n, delay = [5, 12, 3, 27], 336, 2
        for _ in range(300):
            runs = F.placements(holds, n, rng, delay)
            self.assertEqual(sorted(x - u for u, x in runs), sorted(holds))
            runs.sort()
            self.assertGreaterEqual(runs[0][0], 0)
            self.assertLessEqual(runs[-1][1], n - delay)
            for (_, exit_), (enter, _) in itertools.pairwise(runs):
                self.assertGreaterEqual(enter, exit_ + 1)  # a new entry decision needs a bar after the exit

    def test_one_run_is_uniform_over_its_valid_starts(self):
        rng = np.random.default_rng(2)
        n, delay, hold = 30, 2, 5
        starts = [F.placements([hold], n, rng, delay)[0][0] for _ in range(24_000)]
        counts = np.bincount(starts, minlength=n)
        valid = n - delay - hold + 1  # u in [0, n - delay - hold]
        self.assertTrue(np.all(counts[valid:] == 0))
        self.assertTrue(np.all(counts[:valid] > 0.85 * 24_000 / valid))
        self.assertTrue(np.all(counts[:valid] < 1.15 * 24_000 / valid))

    def test_holdings_that_cannot_fit_are_refused(self):
        with self.assertRaises(F.ScoringError):
            F.placements([20, 20], 30, np.random.default_rng(0), 2)

    def test_the_actual_schedule_reproduces_the_accounts_own_return(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "h"
            build(home, SAW)
            report = F.score(home, **FAST)
        self.assertTrue(report["primary"]["identity"]["ok"])
        self.assertLess(abs(report["primary"]["identity"]["schedule_log_return"] - report["primary"]["observed"]), 1e-9)


class Trades(unittest.TestCase):
    @staticmethod
    def fills(*spec):
        return [SimpleNamespace(bar_index=i, side=side) for i, side in spec]

    def test_closed_and_open_holdings_are_measured_fill_to_fill_and_to_the_last_bar(self):
        trades = self.fills((12, "long"), (20, "close"), (40, "long"))
        self.assertEqual(F.entries_and_holds(trades, 10, 300, 2), ([2, 30], [8, 270]))

    def test_no_trades_means_no_entries(self):
        self.assertEqual(F.entries_and_holds([], 0, 300, 2), ([], []))

    def test_an_entry_before_the_first_possible_fill_is_refused(self):
        with self.assertRaises(F.ScoringError):
            F.entries_and_holds(self.fills((11, "long")), 10, 300, 2)

    def test_inconsistent_fill_sequences_are_refused(self):
        with self.assertRaises(F.ScoringError):
            F.entries_and_holds(self.fills((15, "close")), 10, 300, 2)
        with self.assertRaises(F.ScoringError):
            F.entries_and_holds(self.fills((15, "long"), (20, "long")), 10, 300, 2)


class Statistics(unittest.TestCase):
    def test_hac_regression_recovers_alpha_and_beta(self):
        rng = np.random.default_rng(3)
        x = rng.standard_normal(2000) * 0.01
        y = 0.0004 + 0.5 * x + rng.standard_normal(2000) * 0.002
        coef, se = F.newey_west_ols(y, x, 24)
        self.assertAlmostEqual(coef[1], 0.5, delta=4 * se[1])
        self.assertAlmostEqual(coef[0], 0.0004, delta=4 * se[0])

    def test_hac_errors_widen_under_autocorrelation_and_match_ols_without_it(self):
        rng = np.random.default_rng(4)
        n = 4000
        iid = rng.standard_normal(n)
        ar = np.zeros(n)
        for t in range(1, n):
            ar[t] = 0.8 * ar[t - 1] + rng.standard_normal()
        _, se_iid = F.newey_west_ols(iid, rng.standard_normal(n), 24)
        _, se_ar = F.newey_west_ols(ar, rng.standard_normal(n), 24)
        self.assertAlmostEqual(se_iid[0], 1 / np.sqrt(n), delta=0.2 / np.sqrt(n))
        self.assertGreater(se_ar[0], 2.0 * (ar.std() / np.sqrt(n)))

    def test_a_constant_hold_return_is_refused(self):
        with self.assertRaises(F.ScoringError):
            F.newey_west_ols(np.arange(50.0), np.ones(50), 5)

    def test_bootstrap_interval_is_seeded_and_brackets_the_mean(self):
        x = np.random.default_rng(5).standard_normal(336) * 0.01 + 0.002
        a = F.stationary_bootstrap_mean(x, 24, 500, 9)
        self.assertEqual(a, F.stationary_bootstrap_mean(x, 24, 500, 9))
        self.assertNotEqual(a, F.stationary_bootstrap_mean(x, 24, 500, 10))
        self.assertLess(a[0], x.mean())
        self.assertGreater(a[1], x.mean())

    def test_bootstrap_widens_for_a_trending_series_when_blocks_are_longer(self):
        x = np.sin(np.arange(336) / 20.0) * 0.01  # strong serial dependence
        short = F.stationary_bootstrap_mean(x, 1, 800, 1)
        long = F.stationary_bootstrap_mean(x, 72, 800, 1)
        self.assertGreater(long[1] - long[0], short[1] - short[0])


class Labels(unittest.TestCase):
    primary = MappingProxyType({"p_value": 0.01, "mde": 0.02, "identity": {"ok": True}})
    desc = MappingProxyType({"alpha_interval95": [0.0001, 0.001]})

    def test_each_label_is_reachable(self):
        c = F.classify
        self.assertEqual(c("running", [1], self.primary, self.desc, 0.1, 0.03)[0], "No verdict")
        self.assertEqual(c("completed", [], None, self.desc, 0.0, 0.03)[0], "No entries")
        self.assertEqual(c("completed", [1], {**self.primary, "identity": {"ok": False}}, self.desc, 0.1, 0.03)[0], "No verdict")
        self.assertEqual(c("completed", [1], self.primary, self.desc, 0.1, 0.03)[0], "Exposure-matched signal")
        self.assertEqual(c("completed", [1], {**self.primary, "p_value": 0.2}, self.desc, 0.1, 0.03)[0], "Not established, informative")
        self.assertEqual(c("completed", [1], {**self.primary, "p_value": 0.2, "mde": 0.05}, self.desc, 0.1, 0.03)[0],
                         "Not established, uninformative")

    def test_a_signal_needs_p_alpha_and_a_positive_return_together(self):
        c = F.classify
        weak_alpha = {"alpha_interval95": [-0.0001, 0.001]}
        self.assertNotEqual(c("completed", [1], self.primary, weak_alpha, 0.1, 0.03)[0], "Exposure-matched signal")
        self.assertNotEqual(c("completed", [1], self.primary, self.desc, -0.01, 0.03)[0], "Exposure-matched signal")

    def test_the_margin_is_the_registered_three_percent(self):
        self.assertEqual(F.MDE_MARGIN, 0.03)


class EndToEnd(Stores):
    def test_a_trading_store_gets_one_registered_label_and_every_output(self):
        report = F.score(self.saw, **FAST)
        self.assertIn(report["label"], F.LABELS)
        self.assertFalse(report["partial"])
        self.assertEqual(report["trial"]["sample_bars"], hf.MAX_BARS)
        self.assertEqual(set(report["accounts"]), {a["id"] for a in hf.ACCOUNTS if a["kind"] == "rsi"})
        item = report["accounts"][F.STRICT]
        for key in ("alpha_per_bar", "beta", "alpha_interval95", "excess_bootstrap95", "time_in_market", "return_over_cash"):
            self.assertIn(key, item)
        self.assertIn("6", item["excess_bootstrap95_sensitivity"])
        self.assertIn("72", item["excess_bootstrap95_sensitivity"])
        self.assertEqual(report["primary"]["account"], F.STRICT)
        self.assertGreater(report["primary"]["entries"], 0)
        self.assertTrue(report["checks"]["last_snapshot_matches_status"])
        self.assertIn("never replaces or raises", report["existing_read_out_unchanged"])

    def test_a_store_with_no_entries_says_so_and_runs_no_null(self):
        report = F.score(self.flat, **FAST)
        self.assertEqual(report["label"], "No entries")
        self.assertNotIn("p_value", report["primary"])
        self.assertIn("alpha_per_bar", report["accounts"][F.STRICT])

    def test_the_run_is_deterministic(self):
        self.assertEqual(F.score(self.saw, **FAST), F.score(self.saw, **FAST))

    def test_the_store_and_its_directory_are_untouched(self):
        before = (sha(hf._path(self.saw)), sorted(p.name for p in self.saw.iterdir()))
        F.score(self.saw, **FAST)
        self.assertEqual(before, (sha(hf._path(self.saw)), sorted(p.name for p in self.saw.iterdir())))

    def test_changing_a_registered_parameter_is_recorded_as_a_deviation(self):
        report = F.score(self.saw, **FAST)
        self.assertTrue(any("draws = 300" in d for d in report["deviations"]))
        self.assertTrue(any("boot_resamples = 400" in d for d in report["deviations"]))

    def test_registered_parameters_produce_no_parameter_deviation(self):
        report = F.score(self.flat)  # the registered 10,000 bootstrap resamples; a no-entry store runs no null
        self.assertFalse([d for d in report["deviations"] if d.startswith("parameter")])
        self.assertEqual(report["parameters"], F.REGISTERED)

    def test_provenance_names_the_script_store_and_checkout(self):
        provenance = F.score(self.flat, **FAST)["provenance"]
        self.assertEqual(provenance["script_sha256"], sha(F.__file__))
        self.assertEqual(provenance["store_sha256"], sha(hf._path(self.flat)))
        self.assertIn("script_matches_head", provenance)

    def test_bars_without_a_snapshot_are_filled_from_the_replay_and_disclosed(self):
        report = F.score(self.live, **FAST)
        filled = report["checks"]["snapshot_bars_filled_from_replay"]
        self.assertTrue(filled)
        self.assertLess(max(filled.values()), hf.MAX_BARS)  # some bars had their own stored snapshot
        self.assertLessEqual(report["checks"]["replay_vs_snapshot_max_abs_diff"], 1e-9)
        self.assertTrue(any("engine replay" in d for d in report["deviations"]))

    def test_stored_snapshots_and_replay_agree_on_every_bar(self):
        _state, meta, arrays, snaps = F.load_store(self.live)
        for account in hf.ACCOUNTS:
            result, _ = F.replay(account, arrays, meta["activation"])
            totals = F.replayed_totals(result)
            for bar, metrics in snaps[account["id"]]:
                if bar < meta["activation"] or (account["kind"] == "hold" and bar < meta["activation"] + 2 * hf.STEP):
                    continue  # before the sample, and the trial's 0.0 placeholders for a window under 3 bars
                self.assertAlmostEqual(metrics["total_return"], totals[bar], places=12, msg=(account["id"], bar))

    def test_an_unfinished_trial_gets_no_verdict_and_is_marked_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "running"
            build(home, SAW, complete=False, hourly=60)
            report = F.score(home, **FAST)
        self.assertEqual((report["label"], report["partial"]), ("No verdict", True))
        self.assertNotIn("p_value", report["primary"])


class Command(Stores):
    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = F.main(list(args))
            except SystemExit as exit_:
                code = exit_.code
        return code, out.getvalue(), err.getvalue()

    def test_report_is_json_and_written_next_to_not_inside_the_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "report.json"
            code, out, _ = self.run_main("--home", str(self.flat), "--out", str(target))
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out), json.loads(target.read_text()))

    def test_an_unwritable_output_path_is_an_error_not_a_traceback(self):
        code, _, err = self.run_main("--home", str(self.flat), "--out", str(Path(self.tmp.name) / "no" / "such" / "dir" / "r.json"))
        self.assertEqual(code, 2)
        self.assertIn("forward_per_bar", err)

    def test_an_output_path_inside_the_trial_home_is_refused(self):
        code, _, err = self.run_main("--home", str(self.flat), "--out", str(self.flat / "report.json"))
        self.assertEqual(code, 2)
        self.assertFalse((self.flat / "report.json").exists())
        self.assertIn("must not be inside", err)

    def test_a_missing_store_is_an_error_not_a_crash(self):
        nowhere = Path(self.tmp.name) / "nowhere"
        code, _, err = self.run_main("--home", str(nowhere))
        self.assertEqual(code, 2)
        self.assertFalse(nowhere.exists())  # reading a missing store must not create one
        self.assertIn("forward_per_bar", err)


class MatchesTheNote(unittest.TestCase):
    """The registered numbers in code must be the numbers in the pre-registration note."""

    def test_constants_are_the_registered_ones(self):
        text = NOTE.read_text()
        self.assertIn("Draws: 20,000", text)
        self.assertIn("Seed: 20261127", text)
        self.assertIn("rsi-fill2-fee25", text)
        self.assertIn("mean block length 24 bars; 6 and 72", text)
        self.assertIn("Newey-West standard errors at lag 24", text)
        self.assertIn("`MDE <= 0.03`", text)
        self.assertEqual((F.DRAWS, F.SEED, F.STRICT, F.BOOT_BLOCK, F.BOOT_SENSITIVITY, F.NW_LAG, F.MDE_MARGIN, F.BOOT_RESAMPLES),
                         (20_000, 20261127, "rsi-fill2-fee25", 24, (6, 72), 24, 0.03, 10_000))

    def test_the_strict_account_and_hold_account_exist_in_the_trial(self):
        ids = {a["id"] for a in hf.ACCOUNTS}
        self.assertIn(F.STRICT, ids)
        self.assertIn(F.HOLD, ids)


if __name__ == "__main__":
    unittest.main()
