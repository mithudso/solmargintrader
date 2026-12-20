import json
import unittest
from datetime import timedelta
from unittest.mock import patch

from website.scripts.build_journal import SCHEDULE, compile_journal, releases
from website.scripts.export_research import has_local_reference, public_body


class JournalScheduleTest(unittest.TestCase):
    @staticmethod
    def schedule(*days):
        return releases(
            [{"slug": f"paper-{i}", "date": day} for i, day in enumerate(days)]
        )

    def test_rejects_skipped_repeated_or_reversed_days(self):
        for day in ["2026-12-22", "2026-12-20", "2026-12-19"]:
            with self.subTest(day=day), self.assertRaises(ValueError):
                self.schedule("2026-12-20", day)

    def test_preserves_morning_through_both_clock_changes(self):
        for days, hours in [
            (("2027-03-13", "2027-03-14"), 23),
            (("2027-11-06", "2027-11-07"), 25),
        ]:
            before, after = self.schedule(*days)
            self.assertEqual(after - before, timedelta(hours=hours))

    def test_does_not_reschedule_published_papers(self):
        with self.assertRaises(ValueError):
            releases([{"slug": "zec-two-bar-reversal", "date": "2026-12-20"}])


class PublicationPrivacyTest(unittest.TestCase):
    def test_cleaned_guide_does_not_expose_older_revision(self):
        editions = json.loads(compile_journal())
        kraken = next(row for row in editions if row["slug"] == "kraken-chart-rules")
        self.assertEqual(len(kraken["sources"]), 1)
        self.assertIsNone(kraken["sources"][0]["url"])
        self.assertTrue(any(s["url"] for row in editions for s in row["sources"]))

    def test_new_source_revision_requires_its_own_review(self):
        schedule = json.loads(SCHEDULE.read_text(encoding="utf-8"))
        schedule["sourceRevision"] = "0" * 40
        with patch("website.scripts.build_journal.SCHEDULE") as manifest:
            manifest.read_text.return_value = json.dumps(schedule)
            with self.assertRaisesRegex(ValueError, "citation revision"):
                compile_journal()

    def test_machine_references_are_blocked_or_removed(self):
        roots = (
            "/Volumes",
            "/Users",
            "/private",
            "/home",
            "/mnt",
            "/tmp",
            "/opt",
            "~",
            "$HOME",
            "${HOME}",
            "file:///Users",
            "C:",
            "%2FVolumes",
            "&#47;Users",
            r"Z:\archive",
            r"\\server\share",
            "%USERPROFILE%",
        )
        for root in roots:
            with self.subTest(root=root):
                text = f"Result [42]({root}/internal/evidence.md) still holds."
                self.assertTrue(has_local_reference(text))
                clean = public_body(text)
                self.assertNotIn("evidence.md", clean)
                self.assertFalse(has_local_reference(clean))
                self.assertIn("still holds.", clean)
                self.assertEqual(public_body(clean), clean)

    def test_external_urls_and_estimates_remain_intact(self):
        text = "Prices moved ~2.5%/year. See https://example.org/media/chart"
        self.assertEqual(public_body(text), text)
