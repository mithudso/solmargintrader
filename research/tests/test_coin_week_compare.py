from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from research.coin_week_data import save

from research import coin_week_compare as compare

COLUMNS = ["candidate_id", "mode", "interval", "fee_bps_per_fill", "split", "status", "total_return"]


def write_study(root: Path, returns: dict[str, float]) -> None:
    plan = {"catalogue": {"candidates": [
        {"candidate_id": "vt", "config": {"mode": "single", "members": [{"strategy": "voltarget"}]}},
        {"candidate_id": "gated", "config": {"mode": "all", "members": [{"strategy": "rsi"}],
                                             "gate": {"strategy": "voltarget"}}},
        {"candidate_id": "plain", "config": {"mode": "single", "members": [{"strategy": "rsi"}]}},
    ]}}
    save(root / "run-plan.json.zlib", plan)
    for interval in compare.INTERVALS:
        rows = [[cid, "baseline", interval, 10, "full", "completed", value] for cid, value in returns.items()]
        pd.DataFrame(rows, columns=COLUMNS).to_csv(root / f"strategies-{interval}.csv.gz", index=False)
        (root / f"selected-{interval}.json").write_text(json.dumps(
            [{"fee_bps_per_fill": 10, "candidate_id": "plain", "mode": "baseline", "splits": {}}]))


class CompareTests(unittest.TestCase):
    def test_members_include_gates_and_fallbacks(self):
        config = {"members": [{"strategy": "rsi"}], "gate": {"strategy": "voltarget"},
                  "fallback": {"members": [{"strategy": "macd"}]}}
        self.assertEqual(compare.members(config), {"rsi", "voltarget", "macd"})

    def test_watched_changes_pass_and_any_other_change_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp, "old"), Path(tmp, "new")
            old.mkdir(), new.mkdir()
            write_study(old, {"vt": 0.0, "gated": 0.1, "plain": 0.2})
            write_study(new, {"vt": 0.5, "gated": 0.3, "plain": 0.2})
            self.assertEqual(compare.main(["--old", str(old), "--new", str(new)]), 0)
            write_study(new, {"vt": 0.5, "gated": 0.3, "plain": 0.25})
            self.assertEqual(compare.main(["--old", str(old), "--new", str(new)]), 1)


if __name__ == "__main__":
    unittest.main()
