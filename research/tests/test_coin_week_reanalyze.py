"""Reanalysis must re-score the frozen inputs without touching or trusting a changed source."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from research.coin_week_data import load, save

from research import coin_week, coin_week_data
from research import coin_week_reanalyze as reanalyze

# make_plan only counts the catalogue's candidates, so a tiny one stands in for the real
# catalogue; the tests assert it is carried over unchanged, not rebuilt from today's code.
CATALOGUE = {"candidates": [{"id": "alpha"}, {"id": "beta"}], "marker": "source-catalogue"}


def tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class ReanalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # identity() hashes the whole backtester tree, so build the plan once.
        cls.base_plan = coin_week.make_plan(
            coin="ETH", provider="coinbase", quote="USD", references=["BTC"], start=0,
            stop=86400, days=1, replicates=199, candidate_limit=0, workers=1,
            gap_policy="strict", catalogue=CATALOGUE,
        )

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.output = self.root / "reanalysis"

    def make_source(self, mutate=None, name="source") -> Path:
        """A finished-looking study: plan, tiny inputs and the ledger analyze froze."""
        source = self.root / name
        plan = copy.deepcopy(self.base_plan)
        if mutate:
            mutate(plan)
        save(source / "run-plan.json.zlib", plan)
        for coin in ("ETH", "BTC"):
            save(source / "inputs" / f"{coin}.json.zlib", {"coin": coin, "rows": [1, 2, 3]})
        coin_week.frozen_inputs(source)
        return source

    def test_happy_path_copies_inputs_and_writes_provenance_without_touching_source(self):
        source = self.make_source()
        before = tree(source)
        provenance = reanalyze.prepare(source, self.output, 3, False)
        self.assertEqual(tree(source), before)
        for name, raw in before.items():
            if name.startswith("inputs/"):
                self.assertEqual((self.output / name).read_bytes(), raw)
        plan = load(self.output / "run-plan.json.zlib")
        self.assertEqual(plan["catalogue"], CATALOGUE)
        self.assertEqual(plan["workers"], 3)
        self.assertEqual(plan["identity"], coin_week.identity())
        self.assertEqual(plan["coin"], "ETH")
        self.assertEqual(plan["references"], ["BTC"])
        self.assertEqual(load(self.output / "coverage.json"), plan["coverage"])
        recorded = json.loads((self.output / "reanalysis.json").read_text())
        self.assertEqual(recorded, provenance)
        self.assertEqual(recorded["source"], str(source))
        self.assertEqual(recorded["source_input_sha256"], load(source / "run-inputs.json")["input_sha256"])
        self.assertEqual(recorded["source_commit"], self.base_plan["source_commit"])
        self.assertEqual(recorded["runtime_differs"], [])
        self.assertEqual(recorded["changed_code_files"], [])
        # The ledger is frozen from the source's verified hashes, not from whatever analyze finds.
        ledger = load(self.output / "run-inputs.json")
        self.assertEqual(ledger["input_sha256"], recorded["source_input_sha256"])
        self.assertEqual(coin_week.frozen_inputs(self.output), ledger["input_sha256"])

    def test_changed_added_and_removed_code_files_are_all_counted(self):
        def mutate(plan):
            files = plan["identity"]["files"]
            files["research/scripts/coin_week.py"] = "0" * 64
            files["research/scripts/deleted_since.py"] = "1" * 64
            del files["research/scripts/coin_week_data.py"]

        provenance = reanalyze.prepare(self.make_source(mutate), self.output, 1, False)
        self.assertEqual(provenance["removed_code_files"], ["research/scripts/deleted_since.py"])
        self.assertEqual(provenance["added_code_files"], ["research/scripts/coin_week_data.py"])
        self.assertEqual(
            provenance["changed_code_files"],
            ["research/scripts/coin_week.py", "research/scripts/coin_week_data.py",
             "research/scripts/deleted_since.py"],
        )

    def test_refuses_source_inputs_that_differ_from_the_ledger(self):
        source = self.make_source()
        save(source / "inputs" / "ETH.json.zlib", {"coin": "ETH", "rows": [9]})
        with self.assertRaisesRegex(ValueError, "no longer match the ledger"):
            reanalyze.prepare(source, self.output, 1, False)
        self.assertFalse(self.output.exists())

    def test_records_parameters_that_differ_and_the_source_manifest(self):
        source = self.make_source(lambda plan: plan.update(slippage_bps_per_fill=7))
        (source / "manifest.json").write_text('{"done": true}')
        provenance = reanalyze.prepare(source, self.output, 1, False)
        self.assertEqual(provenance["parameter_changes"],
                         {"slippage_bps_per_fill": {"source": 7, "current": 2}})
        self.assertEqual(provenance["source_manifest_sha256"],
                         coin_week_data.digest(b'{"done": true}'))
        other = reanalyze.prepare(self.make_source(name="unfinished"), self.root / "second", 1, False)
        self.assertIsNone(other["source_manifest_sha256"])
        self.assertEqual(other["parameter_changes"], {})

    def test_refuses_a_ledger_from_another_plan(self):
        source = self.make_source()
        ledger = load(source / "run-inputs.json")
        save(source / "run-inputs.json", {**ledger, "plan_sha256": "f" * 64})
        with self.assertRaisesRegex(ValueError, "another plan"):
            reanalyze.prepare(source, self.output, 1, False)
        self.assertFalse(self.output.exists())

    def test_refuses_a_source_that_was_never_frozen(self):
        source = self.make_source()
        (source / "run-inputs.json").unlink()
        with self.assertRaisesRegex(ValueError, "not a frozen study"):
            reanalyze.prepare(source, self.output, 1, False)

    def test_refuses_plan_inputs_missing_from_the_source(self):
        source = self.make_source()
        (source / "inputs" / "BTC.json.zlib").unlink()
        save(source / "run-inputs.json", {
            "plan_sha256": load(source / "run-inputs.json")["plan_sha256"],
            "input_sha256": coin_week.input_hashes(source),
        })
        with self.assertRaisesRegex(ValueError, "lacks the inputs its plan names: inputs/BTC.json.zlib"):
            reanalyze.prepare(source, self.output, 1, False)
        self.assertFalse(self.output.exists())

    def test_refuses_an_unknown_plan_schema(self):
        source = self.make_source(lambda plan: plan.update(schema="weekly-coin-plan/v1"))
        with self.assertRaisesRegex(ValueError, "cannot re-score"):
            reanalyze.prepare(source, self.output, 1, False)

    def test_refuses_a_non_empty_output_and_leaves_it_alone(self):
        source = self.make_source()
        self.output.mkdir()
        (self.output / "keep.txt").write_text("mine")
        with self.assertRaisesRegex(ValueError, "new or empty"):
            reanalyze.prepare(source, self.output, 1, False)
        self.assertEqual(tree(self.output), {"keep.txt": b"mine"})

    def test_accepts_an_existing_empty_output(self):
        self.output.mkdir()
        reanalyze.prepare(self.make_source(), self.output, 1, False)
        self.assertTrue((self.output / "run-plan.json.zlib").is_file())

    def test_refuses_an_output_that_is_a_file(self):
        source = self.make_source()
        self.output.write_text("not a directory")
        with self.assertRaisesRegex(ValueError, "new or empty"):
            reanalyze.prepare(source, self.output, 1, False)

    def test_refuses_an_output_inside_or_around_the_source(self):
        source = self.make_source()
        before = tree(source)
        for output in (source, source / "again", source / "inputs" / "again", self.root):
            with self.subTest(output=output), self.assertRaisesRegex(ValueError, "non-nested"):
                reanalyze.prepare(source, output, 1, False)
        self.assertEqual(tree(source), before)

    def test_refuses_an_output_that_the_filesystem_says_is_inside_the_source(self):
        source = self.make_source(name="Source")
        alias = self.root / "SOURCE"
        if not alias.exists():
            self.skipTest("case-sensitive filesystem")
        with self.assertRaisesRegex(ValueError, "non-nested"):
            reanalyze.prepare(source, alias / "new", 1, False)
        self.assertFalse((source / "new").exists())

    def test_refuses_a_source_plan_that_changes_while_being_read(self):
        source = self.make_source()
        real_load = reanalyze.coin_week_data.load

        def load_then_change(path):
            value = real_load(path)
            if path.name == "run-plan.json.zlib":
                save(path, {**value, "days": 2})
            return value

        with mock.patch.object(reanalyze.coin_week_data, "load", load_then_change), \
                self.assertRaisesRegex(ValueError, "changed while it was being read"):
            reanalyze.prepare(source, self.output, 1, False)
        self.assertFalse(self.output.exists())

    def test_refuses_workers_outside_the_range_before_writing(self):
        source = self.make_source()
        for workers in (0, reanalyze.MAX_WORKERS + 1):
            with self.subTest(workers=workers), self.assertRaisesRegex(ValueError, "workers must be"):
                reanalyze.prepare(source, self.output, workers, False)
        self.assertFalse(self.output.exists())

    def test_runtime_mismatch_is_refused_unless_allowed_and_then_recorded(self):
        source = self.make_source(lambda plan: plan["identity"].update(python="0.0.1"))
        with self.assertRaisesRegex(ValueError, r"runtime differs from the source run \(python\)"):
            reanalyze.prepare(source, self.output, 1, False)
        self.assertFalse(self.output.exists())
        provenance = reanalyze.prepare(source, self.output, 1, True)
        self.assertEqual(provenance["runtime_differs"], ["python"])
        self.assertEqual(provenance["source_runtime"]["python"], "0.0.1")
        self.assertEqual(provenance["current_runtime"], reanalyze.current_runtime())

    def test_a_corrupt_copy_is_refused_and_the_output_can_be_reused(self):
        source = self.make_source()
        real_copy = reanalyze.shutil.copyfile

        def corrupt(src, dst):
            real_copy(src, dst)
            with open(dst, "ab") as handle:
                handle.write(b"x")

        with mock.patch.object(reanalyze.shutil, "copyfile", corrupt), \
                self.assertRaisesRegex(ValueError, "do not match the source ledger"):
            reanalyze.prepare(source, self.output, 1, False)
        self.assertFalse(self.output.exists())
        reanalyze.prepare(source, self.output, 1, False)
        self.assertTrue((self.output / "run-plan.json.zlib").is_file())

    def test_a_failure_after_the_copy_removes_only_what_the_call_wrote(self):
        source = self.make_source()
        self.output.mkdir()
        with mock.patch.object(reanalyze.coin_week_data, "save", side_effect=OSError("disk full")), \
                self.assertRaisesRegex(OSError, "disk full"):
            reanalyze.prepare(source, self.output, 1, False)
        self.assertEqual(tree(self.output), {})
        self.assertTrue(self.output.is_dir())

    def test_main_hands_the_prepared_directory_to_the_offline_analyze_phase(self):
        source = self.make_source()
        with mock.patch.object(coin_week, "main", return_value=0) as analyze, \
                mock.patch("builtins.print"):
            code = reanalyze.main(["--source", str(source), "--output", str(self.output),
                                   "--workers", "2"])
        self.assertEqual(code, 0)
        analyze.assert_called_once_with(
            ["--output", str(self.output), "--phase", "analyze", "--workers", "2"])
        self.assertTrue((self.output / "run-plan.json.zlib").is_file())


if __name__ == "__main__":
    unittest.main()
