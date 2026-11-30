"""The lab counts trials in the core ledger, once, and deflates against that count."""
from __future__ import annotations

import json
import math
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np

from backtester.core.trial_ledger import TrialLedger as CoreLedger
from research.lab.global_ledger import backfill, global_path, global_stats, mirror, open_global
from research.lab.ledger import global_trial_count
from research.lab.protocol import run_study
from research.tests.test_lab import study_args, write_bars

REPO = Path(__file__).resolve().parents[2]


def contract(asset: str = "SYN", interval: str = "1d", seed: int = 3, first_ts: int = 1_599_955_200) -> dict:
    return {"asset": asset, "interval": interval, "first_ts": first_ts, "last_ts": first_ts + 86400 * 999,
            "data_checksum": "abc", "discovery": [0, 600], "cpcv": {"k_test": 2, "n_groups": 8, "min_trades": 10},
            "costs": {"base": [6.0, 2.0], "stress": [25.0, 0.0]}, "seed": seed}


def trial(spec: dict, sharpe: float | None) -> dict:
    stress = {"insufficient": sharpe is None, "per_period_median": sharpe}
    return {"spec": spec, "label": "t", "stress": stress}


def write_lab_ledger(directory: Path, c: dict, admits: list[tuple[str, dict, float | None]],
                     closed: bool, score: bool = True) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    lines = [{"event": "contract", "hash": "h", "contract": c}]
    for tid, spec, _ in admits:
        lines.append({"event": "admit", "id": tid, "spec": spec})
    if score:
        for tid, spec, sharpe in admits:
            lines.append({"event": "trial", "id": tid, **trial(spec, sharpe)})
    if closed:
        lines.append({"event": "study_closed", "verdict": "no promotion"})
    (directory / "ledger.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")


def spec(n: int) -> dict:
    return {"strategy": "rsi", "params": {"window": n}}


class GlobalLedgerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)


class TestCounting(GlobalLedgerCase):
    def test_a_closed_study_is_mirrored_with_unscored_trials_counted_but_not_pooled(self) -> None:
        write_lab_ledger(self.root / "a", contract(),
                         [("t1", spec(1), 0.05), ("t2", spec(2), 0.01), ("t3", spec(3), None)], closed=True)
        stats = global_stats(self.root, "SYN", "1d")
        self.assertEqual((stats["n_raw"], stats["pending"], stats["n_total"], stats["scored"]), (3, 0, 3, 2))
        self.assertAlmostEqual(stats["variance"], float(np.var([0.05, 0.01], ddof=1)))

    def test_backfill_is_idempotent_and_survives_losing_the_global_file(self) -> None:
        write_lab_ledger(self.root / "a", contract(), [("t1", spec(1), 0.05), ("t2", spec(2), 0.02)], closed=True)
        first = global_stats(self.root, "SYN", "1d")
        self.assertEqual(backfill(self.root, "SYN", "1d"), 0)
        global_path(self.root, "SYN", "1d").unlink()
        again = global_stats(self.root, "SYN", "1d")
        self.assertEqual((again["n_total"], again["variance"]), (first["n_total"], first["variance"]))

    def test_the_same_spec_on_the_same_bars_counts_once_across_studies(self) -> None:
        write_lab_ledger(self.root / "a", contract(seed=1), [("t1", spec(1), 0.05), ("t2", spec(2), 0.02)], closed=True)
        write_lab_ledger(self.root / "b", contract(seed=2), [("t1", spec(1), 0.05), ("t3", spec(3), 0.03)], closed=True)
        self.assertEqual(global_stats(self.root, "SYN", "1d")["n_total"], 3)

    def test_the_same_spec_on_other_bars_is_a_new_trial(self) -> None:
        write_lab_ledger(self.root / "a", contract(first_ts=1_599_955_200), [("t1", spec(1), 0.05)], closed=True)
        write_lab_ledger(self.root / "b", contract(first_ts=1_700_000_000), [("t1", spec(1), 0.05)], closed=True)
        self.assertEqual(global_stats(self.root, "SYN", "1d")["n_total"], 2)

    def test_other_assets_and_intervals_do_not_mix(self) -> None:
        write_lab_ledger(self.root / "a", contract("SYN"), [("t1", spec(1), 0.05)], closed=True)
        write_lab_ledger(self.root / "b", contract("OTHER"), [("t1", spec(1), 0.05)], closed=True)
        write_lab_ledger(self.root / "c", contract("SYN", "1h"), [("t1", spec(1), 0.05)], closed=True)
        self.assertEqual(global_stats(self.root, "SYN", "1d")["n_total"], 1)

    def test_an_open_study_is_pending_until_it_closes_and_is_never_counted_twice(self) -> None:
        d = self.root / "a"
        write_lab_ledger(d, contract(), [("t1", spec(1), 0.05), ("t2", spec(2), 0.02)], closed=False, score=False)
        s = global_stats(self.root, "SYN", "1d")
        self.assertEqual((s["n_raw"], s["pending"], s["n_total"]), (0, 2, 2))
        write_lab_ledger(d, contract(), [("t1", spec(1), 0.05), ("t2", spec(2), 0.02)], closed=True)
        s = global_stats(self.root, "SYN", "1d")
        self.assertEqual((s["n_raw"], s["pending"], s["n_total"]), (2, 0, 2))

    def test_trials_an_open_study_already_mirrored_are_not_pending(self) -> None:
        c = contract()
        write_lab_ledger(self.root / "a", c, [("t1", spec(1), 0.05), ("t2", spec(2), 0.02)], closed=False)
        mirror(open_global(self.root, "SYN", "1d"), c, "t1", spec(1), trial(spec(1), 0.05))
        s = global_stats(self.root, "SYN", "1d")
        self.assertEqual((s["n_raw"], s["pending"], s["n_total"]), (1, 1, 2))

    def test_a_minimal_contract_cannot_be_mirrored_but_its_admissions_still_count(self) -> None:
        d = self.root / "l"
        d.mkdir()
        (d / "ledger.jsonl").write_text("\n".join(json.dumps(x) for x in [
            {"event": "contract", "hash": "h", "contract": {"asset": "SYN", "interval": "1d"}},
            {"event": "admit", "id": "x", "spec": spec(1)}]) + "\n")
        self.assertEqual(global_trial_count(self.root, "SYN", "1d"), 1)

    def test_the_head_hash_is_exposed_for_storage(self) -> None:
        write_lab_ledger(self.root / "a", contract(), [("t1", spec(1), 0.05)], closed=True)
        s = global_stats(self.root, "SYN", "1d")
        self.assertEqual(len(s["head_hash"]), 64)
        self.assertEqual(CoreLedger.open_existing(s["path"]).verify(expected_head=s["head_hash"],
                                                                    expected_entries=s["n_entries"]), [])


class TestStudyIntegration(GlobalLedgerCase):
    def test_a_study_deflates_against_the_core_count_and_variance(self) -> None:
        data = self.root / "SYN_1d.csv"
        write_bars(data, 1500, seed=11)
        out = self.root / "lab" / "s1"
        summary = run_study(study_args(data, out, ledger_root=str(self.root / "lab")))
        search = summary["search"] if "search" in summary else json.loads((out / "summary.json").read_text())["search"]
        core = CoreLedger.open_existing(global_path(self.root / "lab", "SYN", "1d"))
        self.assertEqual(search["trials_global"], core.raw_trials)
        self.assertGreaterEqual(core.raw_trials, 6)
        self.assertEqual(search["trials_global_head_hash"], core.head_hash)
        if math.isfinite(search["trial_variance"]):
            self.assertAlmostEqual(search["trial_variance"], core.trial_sharpe_stats()[1])
        self.assertEqual(core.verify(), [])

    def test_a_second_study_on_the_same_asset_adds_to_the_count(self) -> None:
        data = self.root / "SYN_1d.csv"
        write_bars(data, 1500, seed=11)
        root = self.root / "lab"
        run_study(study_args(data, root / "s1", ledger_root=str(root), seed=3))
        first = global_trial_count(root, "SYN", "1d")
        run_study(study_args(data, root / "s2", ledger_root=str(root), seed=4))
        second = global_trial_count(root, "SYN", "1d")
        self.assertGreater(second, first)


class TestCommittedLedgers(GlobalLedgerCase):
    def test_the_repositorys_own_lab_ledgers_reconcile(self) -> None:
        src = REPO / "research" / "json" / "lab"
        if not src.is_dir():
            self.skipTest("no committed lab ledgers")
        shutil.copytree(src, self.root / "lab", ignore=shutil.ignore_patterns("global"))
        for study in (self.root / "lab").glob("*/ledger.jsonl"):
            events = [json.loads(line) for line in study.read_text().splitlines() if line.strip()]
            c = next(e["contract"] for e in events if e["event"] == "contract")
            admitted = len({e["id"] for e in events if e["event"] == "admit"})
            closed = any(e["event"] in ("holdout_result", "study_closed") for e in events)
            stats = global_stats(self.root / "lab", c["asset"], c["interval"])
            self.assertGreaterEqual(stats["n_total"], admitted if closed else 0)
            self.assertEqual(stats["pending"], 0)
            self.assertEqual(CoreLedger.open_existing(stats["path"]).verify(), [])


if __name__ == "__main__":
    unittest.main()
