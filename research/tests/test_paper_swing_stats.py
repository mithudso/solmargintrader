"""Keep overlap, censoring and hindsight distinct in the swing replay."""

from __future__ import annotations

import gzip
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from research.paper_validation import swing_stats as s


def row(received: int = 10_000, *, lag: int = 3000, **changes) -> dict:
    event = {
        "symbol": "BTC",
        "bp": 3,
        "kind": "low",
        "comparison": "Higher",
        "priorComparison": "Higher",
        "at": received - lag,
        "confirmedAt": received - 100,
        "receivedAt": received,
        "legBp": -4,
        "durationMs": 500,
    }
    for key in s.POLICIES:
        delay = {"fast": 1000, "slow": 5000}.get(key, 2000)
        entry = (event["at"] if key == "perfect" else received) + delay
        event[key] = {
            "entryMs": entry,
            "endMs": entry + 15_000 + delay,
            "net": -10,
            "bust": 0,
        }
    event.update(changes)
    return event


def group(*rows: dict) -> dict:
    return s.report(rows)["thresholds"]["3"]["ALL"]


class SwingStatsTest(unittest.TestCase):
    def test_books_are_separate_and_never_reenter_on_the_same_receipt(self):
        first = row()
        first["opposite"]["endMs"] = 50_000
        first["perfect"]["net"] = 120
        data = s.report([first, row(bp=5), row(symbol="ETH"), row(29_000), row(29_001)])
        all_three = data["thresholds"]["3"]["ALL"]
        self.assertEqual(all_three["events"]["follow"]["n"], 4)
        self.assertEqual(all_three["events"]["perfect"]["mean"], 22.5)
        self.assertNotIn("perfect", all_three["books"])
        self.assertEqual(all_three["books"]["follow"]["n"], 3)
        self.assertEqual(all_three["books"]["follow"]["per_signal"], -7.5)
        self.assertEqual(all_three["books"]["opposite"]["n"], 2)
        self.assertEqual(all_three["books"]["opposite"]["skipped_busy"], 2)
        self.assertEqual(data["thresholds"]["5"]["BTC"]["books"]["follow"]["n"], 1)
        self.assertIsNone(data["thresholds"]["20"]["SOL"]["events"]["follow"]["mean"])

    def test_missing_idle_path_cannot_make_the_next_entry_available_early(self):
        first = row(**dict.fromkeys(s.POLICIES))
        out = group(first, row(20_000), row(85_000), row(85_001))
        self.assertEqual(
            [out[k] for k in ("signals", "matched", "incomplete")], [4, 3, 1]
        )
        stats = out["books"]["follow"]
        self.assertEqual(
            [stats[k] for k in ("missing", "skipped_busy", "n")], [1, 2, 1]
        )
        self.assertIsNone(stats["per_signal"])
        self.assertAlmostEqual(stats["per_matched"], -10 / 3)
        self.assertEqual(stats["mean"], -10)
        self.assertIsNone(stats["without_two"])
        self.assertEqual(out["pairs"]["follow_minus_fade"]["n"], 3)
        self.assertIsNone(out["pairs"]["follow_minus_fade"]["interval"])

    def test_lag_uses_receipt_and_alignment_requires_both_comparisons(self):
        cases = [
            (row(), ("le3", "HH_HL", "trend")),
            (row(lag=3001, kind="high"), ("3to6", "HH_HL", "countertrend")),
            (
                row(lag=6000, comparison="Lower", priorComparison="Lower"),
                ("3to6", "LH_LL", "countertrend"),
            ),
            (
                row(lag=6001, kind="high", comparison="Lower", priorComparison="Lower"),
                ("gt6", "LH_LL", "trend"),
            ),
            (row(priorComparison="Lower"), ("le3", "mixed", "mixed")),
            (
                row(priorComparison="Equal", comparison="Equal"),
                ("le3", "mixed", "mixed"),
            ),
            (row(priorComparison=None), ("le3", "unknown", "unknown")),
        ]
        for event, expected in cases:
            labels = s.labels(event)
            self.assertEqual(
                tuple(labels[k] for k in ("lag", "structure", "alignment")), expected
            )

    def test_block_resampling_holds_coins_together_and_weights_events(self):
        a, b, c = row(), row(symbol="ETH"), row(10_000 + s.HOUR)
        a["follow"]["net"] = 40
        b["follow"]["net"] = 0
        c["follow"].update(net=-100, bust=1)
        a.update(durationMs=None, legBp=None)
        out = group(a, b, c)
        self.assertEqual(
            out["measurements"]["leg_bp"], {"n": 2, "mean": 4, "median": 4, "max": 4}
        )
        stats = out["events"]["follow"]
        self.assertEqual(stats["win_share"], 1 / 3)
        self.assertEqual(stats["bust_share"], 1 / 3)
        self.assertEqual(stats["without_two"], -100)
        self.assertEqual(stats["median"], 0)
        diff = out["pairs"]["follow_minus_fade"]
        self.assertEqual(
            diff, {"n": 3, "mean": -10, "blocks": 2, "interval": [-90, 30]}
        )
        self.assertEqual(out["pairs"]["opposite_minus_follow"]["mean"], 10)

    def test_hindsight_menus_are_matched_mandatory_and_exclude_perfect(self):
        a, b, c = row(), row(30_000), row(50_000)
        a["follow"]["net"] = 10
        b["fade"]["net"] = 20
        b["opposite"]["net"] = 5
        b["fadeOpposite"]["net"] = 30
        c["perfect"]["net"] = 120
        out = group(a, b, c, row(70_000, **dict.fromkeys(s.POLICIES)))
        self.assertEqual(
            out["bounds"],
            {
                "best_follow_exit": 5 / 3,
                "best_direction": 20 / 3,
                "best_both": 10,
                "gain_points": 10 / 3,
                "loss_points": 20 / 3,
                "loss_reduction": 0.5,
            },
        )
        self.assertEqual(out["books"]["follow"]["n"], 3)

    def test_hindsight_bounds_with_no_matches_or_no_losses(self):
        unknown = group(row(**dict.fromkeys(s.POLICIES)))["bounds"]
        self.assertTrue(all(x is None for x in unknown.values()))
        win = row()
        win["follow"]["net"] = 20
        self.assertIsNone(group(win)["bounds"]["loss_reduction"])
        self.assertEqual(group(win, row(30_000))["bounds"]["loss_reduction"], 0)
        self.assertEqual(group(row())["bounds"]["loss_reduction"], 1)

    def test_refuse_missing_policy_impossible_entry_and_nonfinite_returns(self):
        for patch in [
            {"entryMs": 11_999},
            {"endMs": 85_001},
            {"net": float("nan")},
            {"bust": 1},
        ]:
            event = row()
            event["follow"].update(patch)
            with self.assertRaises(ValueError):
                group(event)
        for events in [
            (row(slow=None),),
            (row(), row()),
            (row(11_000), row()),
            (row(symbol="X"),),
        ]:
            with self.assertRaises(ValueError):
                group(*events)

    def test_replay_hash_and_exclusive_output(self):
        with TemporaryDirectory() as d:
            src, dest = Path(d) / "input.gz", Path(d) / "out.json"
            lines = (json.dumps(row()) + "\n").encode()
            src.write_bytes(gzip.compress(lines))
            s.run(src, dest)
            payload = dest.read_bytes()
            self.assertEqual(
                json.loads(payload)["rowsSha256"], hashlib.sha256(lines).hexdigest()
            )
            with self.assertRaises(FileExistsError):
                s.run(src, dest)
            self.assertEqual(payload, dest.read_bytes())


if __name__ == "__main__":
    unittest.main()
