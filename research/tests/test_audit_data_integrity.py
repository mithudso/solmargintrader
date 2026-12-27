from __future__ import annotations

import tempfile
import unittest
import warnings
from concurrent.futures import Future
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from research import dso_audit, minute_sweep, perturb


class AuditDataIntegrityTests(unittest.TestCase):
    def report(self, median=1.0, iqr=1.0, evaluable=True):
        baseline = perturb.Trial("b", "baseline", median, iqr, 1.0, 0.1, 100, evaluable)
        trial = perturb.Trial("p", "variant", median + 0.25, 1.0, 1.0, 0.1, 100, True)
        return perturb.Report("x", "long", baseline, trials=[trial])

    def test_undefined_or_insufficient_baseline_cannot_be_stable(self):
        for report in (self.report(iqr=0), self.report(evaluable=False), self.report(median=float("nan"))):
            with self.subTest(baseline=report.baseline):
                self.assertTrue(report.verdict().startswith("INCONCLUSIVE"))

    def test_constant_rank_inputs_cannot_claim_directional_stability(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            text = perturb.render_batch("long", [self.report(median=x) for x in (1.0, 2.0, 3.0)])
        self.assertNotIn("MORE stable", text)
        self.assertIn("undefined", text)

    def test_batch_threads_selected_asset_without_evaluating(self):
        with patch.object(perturb, "run") as run, redirect_stderr(StringIO()):
            perturb.run_all_singles("long", 0.1, 8, 2, asset="BTC")
        self.assertTrue(run.called)
        self.assertTrue(all(call.kwargs.get("asset") == "BTC" for call in run.call_args_list))

    def test_changed_csv_invalidates_the_slice(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.csv"
            source.write_text("timestamp\n0\n60\n120\n")
            with (patch.object(minute_sweep, "SLICES", root / "slices"),
                  patch.object(minute_sweep, "minute_path", return_value=source),
                  patch.object(minute_sweep, "load_minutes", side_effect=lambda _: pd.read_csv(source))):
                first = minute_sweep.build_slice("BTC", 2, None)
                original = first.read_bytes()
                binding = first.with_suffix(".json")
                original_binding = binding.read_bytes()
                # A frozen source binding must survive refusal; use a new directory.
                source.write_text("timestamp\n0\n60\n120\n180\n")
                with self.assertRaisesRegex(ValueError, "binding changed"):
                    minute_sweep.build_slice("BTC", 2, None)
                self.assertEqual(first.read_bytes(), original)
                self.assertEqual(binding.read_bytes(), original_binding)
                with patch.object(minute_sweep, "SLICES", root / "fresh-slices"):
                    second = minute_sweep.build_slice("BTC", 2, None)
                with np.load(second) as data:
                    self.assertEqual(int(data["timestamp"][-1]), 180)
                self.assertNotEqual(first, second)

    def test_prepared_slice_loads_its_bound_path_without_an_extra_suffix(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.csv"
            pd.DataFrame({"timestamp": [0, 60, 120], "open": [1., 1., 1.],
                          "high": [1., 1., 1.], "low": [1., 1., 1.],
                          "close": [1., 1., 1.], "volume": [1., 1., 1.]}).to_csv(source, index=False)
            with (patch.object(minute_sweep, "SLICES", root / "slices"),
                  patch.object(minute_sweep, "minute_path", return_value=source),
                  patch.object(minute_sweep, "_ARRAYS", {})):
                prepared = minute_sweep.build_slice("BTC", 2, None)
                _, first, last = minute_sweep._arrays_for("BTC", 2, None, prepared)
                self.assertEqual((first, last), (60, 120))
                self.assertEqual(len(minute_sweep._ARRAYS), 1)

    def test_interrupted_slice_does_not_publish_partial_zip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.csv"
            source.write_text("timestamp\n0\n60\n")

            def fail(target, **_):
                if hasattr(target, "write"):
                    target.write(b"partial zip")
                else:
                    Path(target).write_bytes(b"partial zip")
                raise OSError("synthetic disk failure")

            with (patch.object(minute_sweep, "SLICES", root / "slices"),
                  patch.object(minute_sweep, "minute_path", return_value=source),
                  patch.object(minute_sweep, "load_minutes", return_value=pd.DataFrame({"timestamp": [0, 60]})),
                  patch.object(minute_sweep.np, "savez", side_effect=fail), self.assertRaises(OSError)):
                minute_sweep.build_slice("BTC", 2, None)
            self.assertEqual(list((root / "slices").glob("*.npz")), [])

    def test_unknown_measurements_are_explicit(self):
        frame = pd.DataFrame([{"strategy": "x", "_file": "fixture.csv", "median_sharpe": 1.0,
                               "total_trades": np.nan, "q1_sharpe": np.nan}])
        self.assertTrue(dso_audit.s3_evidence_floor(frame, 30))

    def test_unavailable_counts_do_not_abort_or_mask_a_real_floor_warning(self):
        frame = pd.DataFrame({
            "strategy": ["bad", "unknown", "negative", "partial", "thin", "ok"],
            "_file": "sample.csv",
            "total_trades": [-np.inf, "unknown", -1, 9.5, "12", 30],
            "q1_sharpe": [1, "unknown", 1, 1, "0", 1],
            "median_sharpe": 1.0,
        })
        report = "\n".join(dso_audit.s3_evidence_floor(frame, 30))
        self.assertEqual(report.count("total_trades unavailable"), 4)
        self.assertIn("unknown: q1_sharpe unavailable", report)
        self.assertIn("thin: 12 trades (floor 30)", report)
        self.assertIn("thin: q1_sharpe = 0.000", report)
        self.assertEqual(report.count("(floor 30)"), 1)

    def test_missing_sharpe_keeps_the_trade_count_and_never_invents_a_score(self):
        frame = pd.DataFrame([{"strategy": "thin", "_file": "x.csv", "total_trades": 6}])
        report = "\n".join(dso_audit.s3_evidence_floor(frame, 30))
        self.assertIn("median_sharpe unavailable", report)
        self.assertIn("6 trades (floor 30)", report)
        self.assertNotIn("nan", report.lower())

    def test_collision_requires_three_complete_finite_outputs(self):
        frame = pd.DataFrame({
            "strategy": ["a", "b"], "_file": "sample.csv",
            "median_sharpe": 0.75, "median_return": 0.1, "total_trades": 40,
        })
        self.assertIn("a == b", "\n".join(dso_audit.s4_degeneracy(frame)))
        for key in dso_audit.RESULT_KEYS:
            with self.subTest(key=key):
                missing = "\n".join(dso_audit.s4_degeneracy(frame.drop(columns=key)))
                invalid = "\n".join(dso_audit.s4_degeneracy(frame.assign(**{key: np.inf})))
                self.assertIn(f"missing {key}", missing)
                self.assertIn("2 incomplete rows", invalid)
                self.assertNotIn("a == b", missing + invalid)

    def test_header_only_results_are_not_a_completed_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "empty.csv"
            path.write_text("strategy,median_sharpe,total_trades\n")
            with self.assertRaisesRegex(dso_audit.AuditError, "no trial rows"):
                dso_audit.load(path)

    def test_equal_scores_share_rank_independent_of_input_order(self):
        frame = pd.DataFrame({"strategy": ["a", "b", "c"], "median_sharpe": [1., 1., 0.],
                              "total_trades": 30})
        self.assertFalse(dso_audit.s5_attribution({"a": frame, "b": frame.iloc[::-1]}, 1))
        other = frame.assign(median_sharpe=[0., 0., 1.])
        changes = dso_audit.s5_attribution({"a": frame, "b": other}, 2)
        self.assertEqual(len(changes), 1)
        self.assertIn("c: #1 on b but #3 on a", changes[0])

    def test_report_discloses_cross_file_overlap_without_dropping_trials(self):
        frame = pd.DataFrame({"strategy": ["a", "b", "c"], "asset": "BTC",
                              "median_sharpe": ["unknown", "1.5", "-1.2"], "total_trades": 30})
        frames = {"one_1d.csv": frame, "two_1d.csv": frame, "three_1h.csv": frame}
        with patch.object(dso_audit, "bars_for", return_value=(1875, "synthetic")):
            report = "\n".join(dso_audit.s2_burden(frames, 1875, 8, 2, 1))
        self.assertIn("TOTAL 9 configurations", report)
        self.assertIn("3 repeated asset/interval/strategy", report)
        self.assertEqual(report.count("BTC b "), 3)
        self.assertFalse(dso_audit.s5_attribution(frames, 1))

    def test_trade_floor_withholds_verdict_without_changing_trial_burden(self):
        frame = pd.DataFrame({"strategy": ["thin", "eligible", "other"],
                              "median_sharpe": [3.1, 3., 2.8], "total_trades": [1, 35, 32]})
        with patch.object(dso_audit, "bars_for", return_value=(1875, "synthetic")):
            for trades in (1, -1, 1.5, np.inf, np.nan, True):
                with self.subTest(trades=trades):
                    sample = frame.assign(total_trades=[trades, 35, 32])
                    lines = dso_audit.s2_burden({"sample": sample}, 1875, 8, 2, 1, 35)
                    report = "\n".join(lines)
                    self.assertIn("TOTAL 3 configurations", report)
                    self.assertIn("Withheld 2 verdicts", report)
                    self.assertIn("SOL eligible", report)
                    self.assertNotIn("SOL thin", report)
            missing = frame.drop(columns="total_trades")
            text = "\n".join(dso_audit.s2_burden({"sample": missing}, 1875, 8, 2, 3))
            self.assertIn("Withheld 3 verdicts", text)
            self.assertNotIn("beats the benchmark", text)

    def test_trial_discount_requires_confirmed_market_and_matching_outputs(self):
        frame = pd.DataFrame({"strategy": ["bb_reversion", "zscore", "c"], "asset": "BTC",
                              "median_sharpe": [2., 2., 1.8], "median_return": [.1, .1, .07],
                              "total_trades": [50, 50, 32]})
        cases = [
            ("sample_1d.csv", frame, 2),
            ("sample_1d.csv", frame.assign(median_sharpe=[2., -3., 1.8]), 3),
            ("sample_1d.csv", frame.assign(median_return=[.1, np.nan, .07]), 3),
            ("sample_1d.csv", frame.assign(q1_sharpe=[.1, -.1, .07]), 3),
            ("sample_1d.csv", frame.assign(asset="SOL"), 3),
            ("sample_1h.csv", frame, 3),
            ("sample.csv", frame, 3),
        ]
        with patch.object(dso_audit, "bars_for", return_value=(1875, "synthetic")):
            for name, sample, count in cases:
                report = "\n".join(dso_audit.s2_burden({name: sample}, 1875, 8, 2, 3))
                self.assertIn(f"{count} after collapsing", report)

    def test_unbuildable_groups_cannot_manufacture_observations(self):
        frame = pd.DataFrame({"strategy": ["a", "b", "c"], "median_sharpe": [1., 3., 2.],
                              "total_trades": 30})
        for bars, groups, k in ((1875, 8000, 2), (8, 8, 1), (16, 8, 2)):
            with patch.object(dso_audit, "bars_for", return_value=(bars, "synthetic")):
                lines = dso_audit.s2_burden({"sample": frame}, bars, groups, k, 1)
                self.assertIn("insufficient observations", "\n".join(lines))
                self.assertNotIn("T=", "\n".join(lines))

    def test_benchmark_is_invariant_to_splitting_the_same_trials_across_exports(self):
        frame = pd.DataFrame({"asset": "BTC", "strategy": list("abcd"),
                              "median_sharpe": [2.2, 2., -1., -2.], "total_trades": 60})
        split = {"one_1d.csv": frame.iloc[:2], "two_1d.csv": frame.iloc[2:]}
        with patch.object(dso_audit, "bars_for", return_value=(1875, "synthetic")):
            whole = dso_audit.s2_burden({"all_1d.csv": frame}, 1875, 8, 2, 4)
            parts = dso_audit.s2_burden(split, 1875, 8, 2, 4)
        expected = [s for s in whole if "T=" in s]
        self.assertEqual(len(expected), 4)
        self.assertEqual(expected, [s for s in parts if "T=" in s])

    def test_trial_discount_also_removes_the_duplicate_from_variance(self):
        frame = pd.DataFrame({"asset": "BTC", "strategy": ["bb_reversion", "zscore", "c"],
                              "median_sharpe": [1., 1., -2.], "median_return": [.2, .2, -.01],
                              "total_trades": 61})
        with patch.object(dso_audit, "bars_for", return_value=(1875, "synthetic")):
            both = dso_audit.s2_burden({"all_1d.csv": frame}, 1875, 8, 2, 3)
            one = dso_audit.s2_burden({"all_1d.csv": frame.drop(0)}, 1875, 8, 2, 3)
        self.assertEqual(next(s for s in both if "BTC zscore" in s),
                         next(s for s in one if "BTC zscore" in s))

    def test_unusable_paths_cannot_earn_verdicts_or_move_peer_ranks(self):
        frame = pd.DataFrame({"strategy": list("abc"), "total_trades": 41,
                              "median_sharpe": [1., 1., .1], "n_paths": 21, "usable_blocks": 7})
        other = frame.assign(median_sharpe=[-1., 1., .1])
        with patch.object(dso_audit, "bars_for", return_value=(1875, "synthetic")):
            for field, value in (("n_paths", 0), ("n_paths", 20), ("n_paths", 28),
                                 ("usable_blocks", 1), ("usable_blocks", 8), ("usable_blocks", 9)):
                sample = other.copy()
                sample.loc[0, field] = value
                reports = {"left": frame, "right": sample}
                self.assertFalse(dso_audit.s5_attribution(reports, 1))
                report = "\n".join(dso_audit.s2_burden({"right": sample}, 1875, 8, 2, 3))
                self.assertNotIn("SOL a ", report)
                self.assertIn("SOL b ", report)
                self.assertIn("TOTAL 3 configurations", report)
                self.assertIn("benchmark uses 2 finite", report)

    def test_path_counts_follow_the_requested_combination_size(self):
        frame = pd.DataFrame({"strategy": list("abc"), "total_trades": 41,
                              "median_sharpe": [8., 1., .1], "n_paths": [21, 35, 35],
                              "usable_blocks": 7})
        with patch.object(dso_audit, "bars_for", return_value=(80, "synthetic")):
            report = "\n".join(dso_audit.s2_burden({"sample": frame}, 80, 8, 3, 3))
        self.assertNotIn("SOL a ", report)
        self.assertIn("SOL b ", report)
        self.assertIn("benchmark uses 2 finite", report)

    def test_path_count_without_blocks_still_has_to_be_possible(self):
        frame = pd.DataFrame({"strategy": list("abcd"), "total_trades": 41,
                              "median_sharpe": [4., 3., 2., 1.], "n_paths": [999, 22, 21, 28]})
        with patch.object(dso_audit, "bars_for", return_value=(80, "synthetic")):
            report = "\n".join(dso_audit.s2_burden({"sample": frame}, 80, 8, 2, 4))
        self.assertIn("Withheld 2 verdicts", report)
        self.assertNotIn("SOL a ", report)
        self.assertNotIn("SOL b ", report)
        self.assertIn("SOL c ", report)
        self.assertIn("SOL d ", report)

    def test_observations_count_elapsed_returns_in_the_shortest_path(self):
        frame = pd.DataFrame({"strategy": ["a", "b"], "total_trades": 40,
                              "median_sharpe": [1., .5]})
        # Eight ten-bar blocks each contribute nine returns. With 87 bars,
        # seven blocks have ten returns and the shortest one still has nine.
        # With 23 bars, only the seven three-bar blocks are long enough.
        for bars, expected in ((80, 18), (87, 19), (23, 4)):
            with self.subTest(bars=bars), patch.object(
                dso_audit, "bars_for", return_value=(bars, "synthetic"),
            ):
                report = "\n".join(dso_audit.s2_burden({"sample": frame}, bars, 8, 2, 2))
                self.assertEqual(report.count(f"T={expected} "), 2)

    def test_missing_values_identify_the_market(self):
        frame = pd.DataFrame({"asset": ["BTC", "ETH"], "strategy": "a", "_file": "sample",
                              "median_sharpe": [1., np.nan], "total_trades": [np.nan, 35]})
        report = "\n".join(dso_audit.s3_evidence_floor(frame, 30))
        self.assertIn("[sample] BTC a: total_trades unavailable", report)
        self.assertIn("[sample] ETH a: median_sharpe unavailable", report)

    def test_mutable_cache_does_not_rewrite_historical_duration(self):
        frame = pd.DataFrame({"strategy": list("ab"), "total_trades": 40,
                              "median_sharpe": [2., 1.]})
        with tempfile.TemporaryDirectory() as directory, patch.object(
            dso_audit, "DATA_DIR", Path(directory), create=True,
        ):
            def report():
                return "\n".join(dso_audit.s2_burden({"trial_1h.csv": frame}, 1875, 8, 2, 1))

            before = report()
            (Path(directory) / "SOL_1h.csv").write_text("timestamp\n" + "0\n" * 33754)
            self.assertEqual(before, report())
            self.assertIn("assumed", before)
            self.assertIn("conditional", before)
            self.assertIn("interval 1h", before)
            self.assertIn("T=466 ", before)

    def test_infeasible_blocks_cannot_set_variance_replace_leader_or_move_ranks(self):
        frame = pd.DataFrame({"strategy": list("abc"), "total_trades": 40,
                              "median_sharpe": [9., 2., 1.], "n_paths": [21, 1, 1],
                              "usable_blocks": [7, 2, 2]})
        report = "\n".join(dso_audit.s2_burden({"tiny": frame}, 18, 8, 2, 1))
        self.assertIn("benchmark uses 2 finite", report)
        self.assertIn("SOL b ", report)
        self.assertNotIn("SOL a ", report)
        other = frame.assign(median_sharpe=[-4., 2., 1.])
        self.assertFalse(dso_audit.s5_attribution({"x": frame, "y": other}, 1, bars=18))

    def test_exported_evidence_flags_and_block_geometry_gate_scores_and_ranks(self):
        frame = pd.DataFrame({"strategy": list("abc"), "total_trades": 40,
                              "median_sharpe": [9., 2., 1.]})
        for col, values in (("insufficient", [True, False, False]),
                            ("insufficient", ["yes", "False", "0"]),
                            ("n_groups", [7, 8, 8]), ("k_test", [1, 2, 2])):
            with self.subTest(col=col, values=values):
                bad = frame.assign(**{col: values})
                report = "\n".join(dso_audit.s2_burden({"sample": bad}, 1875, 8, 2, 1))
                self.assertIn("benchmark uses 2 finite", report)
                self.assertIn("SOL b ", report)
                other = frame.assign(median_sharpe=[-1., 2., 1.])
                self.assertFalse(dso_audit.s5_attribution({"x": bad, "y": other}, 1))

    def test_mixed_horizons_use_their_own_intervals_and_comparison_sets(self):
        frame = pd.DataFrame({"strategy": list("abab"), "total_trades": 40,
                              "median_sharpe": [9., 2., 1., 2.],
                              "horizon": ["short", "short", "medium", "medium"]})
        report = "\n".join(dso_audit.s2_burden({"sample.csv": frame}, 1875, 8, 2, 2))
        self.assertEqual(report.count("T="), 4)
        self.assertIn("interval 1h", report)
        self.assertIn("interval 1d", report)
        self.assertIn("short", report)
        self.assertIn("medium", report)
        conflict = "\n".join(dso_audit.s2_burden({"sample_1d.csv": frame}, 1875, 8, 2, 2))
        self.assertIn("benchmark uses 2 finite", conflict)
        self.assertEqual(conflict.count("T="), 2)
        incompatible = {"sample_1d.csv": frame[frame.horizon == "short"]}
        self.assertFalse(dso_audit.s5_attribution(incompatible, 1))
        coverage = dso_audit.s5_attribution(incompatible, 1, include_coverage=True)
        self.assertIn("Insufficient comparable results", "\n".join(coverage))

    def test_rank_comparisons_require_shared_unambiguous_peers(self):
        frame = pd.DataFrame({"strategy": ["a", "b", "c"], "median_sharpe": [1., 3., 2.],
                              "total_trades": 40})
        repeated = frame.assign(strategy=["a", "a", "b"])
        self.assertFalse(dso_audit.s5_attribution({"a": repeated, "b": repeated.iloc[::-1]}, 1))
        for other in (frame.assign(median_sharpe=[1., np.nan, 2.]),
                      frame.assign(total_trades=[40, 30, 40]), frame.iloc[[0, 2]]):
            self.assertFalse(dso_audit.s5_attribution({"a": frame, "b": other}, 1, 35))

    def test_recursive_audit_preserves_source_and_honors_custom_floor(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(dso_audit, "RESULTS", Path(directory)):
            for folder in ("left_1h", "right"):
                path = Path(directory) / folder / "trial_1d.csv"
                path.parent.mkdir()
                path.write_text("strategy,median_sharpe,total_trades\na,3,30\nb,1,32\nc,2,31\n")
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(dso_audit.main(["--glob", "**/*.csv", "--floor", "35"]), 0)
            report = output.getvalue()
            self.assertIn("TOTAL 6 configurations across 2 files", report)
            self.assertIn("3 repeated asset/interval/strategy", report)
            self.assertIn("left_1h/trial_1d.csv", report)
            self.assertIn("right/trial_1d.csv", report)
            self.assertIn("0 strategies have one finite score", report)
            self.assertEqual(report.count("Withheld 3 verdicts"), 2)
            for label in (",BTC", "   ,BTC", "a,"):
                path.write_text(f"strategy,asset,median_sharpe\n{label},1\n")
                with self.assertRaisesRegex(dso_audit.AuditError, "empty .* identifier"):
                    dso_audit.load(path)

    def test_all_failed_cells_have_nonzero_exit_without_starting_workers(self):
        class SyntheticPool:
            def __init__(self, **_):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def submit(self, *_):
                future = Future()
                future.set_result({"asset": "BTC", "strategy": "ma_crossover", "error": "fixture-failed"})
                return future

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.csv"
            source.write_text("timestamp\n0\n60\n")
            with (patch.object(minute_sweep, "OUT", root),
                  patch.object(minute_sweep, "minute_path", return_value=source),
                  patch.object(minute_sweep, "build_slice", return_value=source),
                  patch.object(minute_sweep, "render", return_value="FAILED CELLS"),
                  patch.object(minute_sweep, "ProcessPoolExecutor", SyntheticPool),
                  redirect_stdout(StringIO()), redirect_stderr(StringIO())):
                self.assertEqual(minute_sweep.main(["--asset", "BTC", "--strategy", "ma_crossover", "--bars", "2", "--workers", "1"]), 1)

    def test_zero_sharpe_does_not_prove_no_trades(self):
        frame = pd.DataFrame([{"strategy": "x", "_file": "fixture.csv", "median_sharpe": 1.0,
                               "total_trades": 100, "q1_sharpe": 0.0}])
        self.assertNotIn("paths took no trade", " ".join(dso_audit.s3_evidence_floor(frame, 30)))

    def test_unrelated_two_row_audit_keeps_two_trials(self):
        frame = pd.DataFrame({"strategy": ["a", "b"], "median_sharpe": [0.1, 0.2]})
        with patch.object(dso_audit, "bars_for", return_value=(1875, "synthetic")):
            result = dso_audit.s2_burden({"fixture_1d.csv": frame}, 1875, 8, 2, 5)
        self.assertIn("2 after", " ".join(result))
