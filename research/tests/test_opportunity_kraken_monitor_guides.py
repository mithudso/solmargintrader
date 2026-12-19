"""Cross-check account descriptions against both actual experiment registrations."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from research.opportunities import kraken_grid_factorial as factorial
from research.opportunities import kraken_grid_paper as paper
from research.opportunities import kraken_grid_plan as plan
from research.opportunities import kraken_monitor as monitor
from research.opportunities import kraken_monitor_guides as guides
from research.opportunities import kraken_passive as passive
from research.opportunities import kraken_walk as walk

FIELDS = {
    "title",
    "summary",
    "selection",
    "entry",
    "exit",
    "cadence",
    "execution",
    "test",
}


def registered_rows():
    accounts = paper.protocol(1797670100)["accounts"]
    return {
        "walk": [
            {"id": ident, "rule": rule, "profile": profile}
            for ident, (rule, profile) in walk.roster().items()
        ],
        "grid": [
            {
                "id": a["case_id"],
                "coin": a["assets"],
                "rule": a["strategy"],
                "family": a["variant"],
                "gap": a["spacing_bp"],
                "target": a["target_bp"],
                "model": a["model"],
            }
            for a in accounts
        ],
    }


class MonitorGuides(unittest.TestCase):
    def test_all_registered_rows_survive_publication_and_missing_guide_is_local(self):
        rows = registered_rows()
        self.assertEqual([len(r) for r in rows.values()], [136, 29])
        unknown = {"id": "future", "rule": "unknown", "profile": "pro", "warning": ""}
        response = {s: {"rows": list(group)} for s, group in rows.items()}
        response["walk"]["rows"].append(unknown)
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(monitor, "snapshot", return_value=response),
            patch.object(
                monitor, "collector", return_value={"state": "ok", "label": "Running"}
            ),
        ):
            root = Path(folder) / "share" / "study"
            root.mkdir(parents=True)
            monitor.refresh(root)
            payload = (root / monitor.MONITOR / "snapshot.js").read_bytes()
        saved = json.loads(payload[len(monitor.CALLBACK) : -3])
        rejected = saved["walk"]["rows"].pop()
        self.assertNotIn("guide", rejected)
        self.assertIn("unavailable", rejected["warning"])
        for study, registered in rows.items():
            published = saved[study]["rows"]
            self.assertEqual(
                [r["id"] for r in registered], [r["id"] for r in published]
            )
            for item in published:
                with self.subTest(account=item["id"]):
                    self.assertEqual(set(item["guide"]), FIELDS)
                    for field in item["guide"].values():
                        self.assertTrue(isinstance(field, str) and field.strip())
                        self.assertNotIn("undefined", field)

    def test_execution_profiles_have_matching_rules_and_distinct_fill_conditions(self):
        rows = registered_rows()["walk"]
        cards = {r["id"]: guides.describe("walk", r) for r in rows}
        counts = Counter(r["profile"] for r in rows)
        self.assertEqual(counts, {"pro": 74, "app": 6, "strict": 55, "cash": 1})
        self.assertEqual(set(guides.PRIMARY), set(passive.PRIMARIES))
        self.assertEqual(
            set(guides.COMPARISONS),
            {name for group in passive.CONTROLS.values() for name in group}
            - set(passive.PRIMARIES),
        )
        for row in rows:
            if row["profile"] not in {"strict", "app"}:
                continue
            with self.subTest(account=row["id"]):
                pair, plain = cards[row["id"]], cards[row["rule"]]
                for key in FIELDS - {"test", "execution"}:
                    self.assertEqual(pair[key], plain[key])
                self.assertNotEqual(pair["execution"], plain["execution"])
                if row["profile"] == "strict":
                    self.assertIn("0.20%", pair["execution"])
                    self.assertIn("half", pair["execution"])
                    self.assertIn("queue", plain["execution"])
                else:
                    self.assertIn("$10,000", pair["execution"])
                    self.assertIn("Kraken+", pair["execution"])
                    self.assertNotIn("Kraken+", plain["execution"])
        self.assertIn("taker", cards["passive:immediate"]["execution"])
        self.assertNotIn("expire", cards["passive:hold"]["cadence"])
        self.assertNotIn("Signals", cards["turnover:basket"]["cadence"])
        self.assertIn("newest", cards["turnover:trend"]["cadence"])

    def test_registered_settings_match_descriptions_and_grid_controls(self):
        self.assertEqual(set(factorial.FIXED), set(guides.CHOICES))
        self.assertEqual(set(factorial.ARMS), set(guides.GRID))
        self.assertEqual(plan.RESERVE_USD, 250)
        self.assertEqual(paper.HOURS, 2160)
        self.assertEqual(paper.WARMUP, 168)
        counts = Counter()
        for r in registered_rows()["grid"]:
            g = guides.describe("grid", r)
            counts[r["rule"]] += 1
            if r["rule"] == "cash":
                self.assertIn("USD only", g["selection"])
                continue
            with self.subTest(account=r["id"]):
                self.assertIn(r["coin"] + "/USD", g["selection"])
                self.assertIn("$250", g["entry"])
                model = plan.MODELS[r["model"]]
                self.assertIn(f"{model.strict_through_bp / 100:.2f}%", g["execution"])
                self.assertIn(
                    f"{model.pair_volume_cap_bp / 100:g}% of hourly", g["execution"]
                )
                self.assertEqual(
                    "half" in g["execution"], model.max_original_leg_pct == 50
                )
                if r["rule"] == "hold":
                    self.assertIn("Never sell", g["exit"])
                    self.assertIn("0.15%", g["entry"])
                    continue
                self.assertIn(f"{r['gap'] / 100:g}% spacing", g["selection"])
                self.assertIn(f"{r['target'] / 100:g}% above entry", g["exit"])
                self.assertEqual(
                    "168" in g["selection"], r["family"] in ("trend", "combined")
                )
                self.assertEqual(
                    "⅔" in g["entry"], r["family"] in ("inventory", "combined")
                )
                self.assertEqual("each single" in g["test"], r["family"] == "combined")
                self.assertIn("30 cycles", g["test"])
                self.assertIn("25%", g["test"])
        self.assertEqual(counts, {"cash": 1, "hold": 4, "grid": 24})
