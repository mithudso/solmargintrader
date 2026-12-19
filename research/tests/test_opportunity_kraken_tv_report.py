"""Ensure the offline page binds every account to its exact source row."""

from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path

from research.opportunities import kraken_tv_report as report


class FeeReport(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = dict.fromkeys(report.COVERAGE, "")
        self.source.update(
            id="study-1",
            coin="SOL",
            title="Alarm, </script><img src=x> 🚀",
            kind="indicator",
            basis="everget",
            rule="line one\nline two",
            url="javascript:alert(1)",
        )
        self.record = dict.fromkeys(report.MEASURES, 0)
        self.record.update(
            id="study-1",
            coin="SOL",
            window="evaluation",
            model="maker",
            ret_pct=-3.15,
            nofee_pct=2.5,
            peak_tier=1,
            end_tier=3,
            eligible=1,
        )
        self.write("coverage", self.source)
        self.write("accounts", self.record)

    def write(self, name: str, *rows: dict) -> None:
        with (self.folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)

    def test_script_integrity_and_untrusted_csv(self) -> None:
        page = report.build(self.folder).read_text()
        self.assertNotIn("<img src=x>", page)
        self.assertNotIn("javascript:alert", page)
        self.assertNotIn("innerHTML", page)
        self.assertIn("default-src 'none'", page)
        script = re.search(r"<script>(.*?)</script>", page, re.DOTALL)[1]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", page)
        packed = re.search(r'id="data">([^<]+)</script>', page)[1]
        payload = json.loads(gzip.decompress(base64.b64decode(packed, validate=True)))
        self.assertEqual(payload, json.loads(json.dumps(report._data(self.folder))))
        self.assertEqual(payload["coverage"], [self.source])
        self.assertEqual(len(list(self.folder.iterdir())), 3)

    def test_binding_by_market_and_subscription_fields(self) -> None:
        self.write(
            "coverage",
            dict(self.source, coin="BTC", reason="Unavailable"),
            self.source,
            dict(self.source, id="other", coin="", reason="Removed"),
        )
        self.write(
            "accounts",
            self.record,
            dict(self.record, model="app", peak_tier=None, end_tier=None),
        )
        data = report._data(self.folder)
        self.assertEqual(len(data["coverage"]), 3)
        self.assertEqual(data["accounts"][0][:3], [1, "evaluation", "maker"])
        app = dict(zip(data["fields"], data["accounts"][1][3:], strict=True))
        self.assertEqual(app["ret_pct"], -3.15)
        self.assertIsNone(app["end_tier"])

    def test_ambiguous_or_invalid_sources_are_rejected(self) -> None:
        for sources in (
            (self.source, self.source),
            (dict(self.source, coin="BTC"),),
            (dict(self.source, reason="Unavailable"),),
        ):
            self.write("coverage", *sources)
            with self.assertRaises(ValueError):
                report.build(self.folder)

    def test_invalid_results_are_rejected(self) -> None:
        for rows in (
            (self.record, self.record),
            (dict(self.record, turnover="nan"),),
            (dict(self.record, model="live"),),
        ):
            self.write("accounts", *rows)
            with self.assertRaises(ValueError):
                report.build(self.folder)
