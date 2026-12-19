"""Offline integrity checks for the pinned Kraken minute archive loader."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from research.opportunities import kraken_tv_minutes as study

# Deliberate gap. A timestamp is only present when trades occurred.
RAW = b"1640995260,7,9,6,8,0.1,2\n1640995380,8,10,5,6,0.2,3\n"
REFERENCE = b"1640995200,7,10,5,6,0.3,5\n"


class KrakenMinuteInputs(unittest.TestCase):
    def test_manifest_range_budget_and_symbol(self):
        self.assertEqual(len(study.MEMBERS), 10)
        self.assertEqual(sum(v.length for v in study.MEMBERS.values()), 473803818)
        self.assertEqual(study.source("BTC")["name"], "XBTUSD_1.csv")
        for coin in study.MEMBERS:
            source = study.source(coin)
            self.assertTrue(source["url"].startswith("https://assets.kraken.com/"))
            self.assertEqual(len(bytes.fromhex(source["study_sha256"])), 32)

    def test_keep_raw_observations_and_missing_minutes(self):
        self.assertEqual(study.clip(b"1640995140,1,1,1,1,1,1\n" + RAW), RAW)
        result = study.reconcile(RAW, REFERENCE)
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["matched_hours"], 1)
        self.assertEqual(result["first"], study.START + 60)
        self.assertEqual(result["trades"], 5)
        self.assertEqual(
            result["missing_minutes"], (study.STOP - study.START) // 60 - 2
        )

    def test_reject_invalid_tape_or_future_print(self):
        for changed in (
            RAW + RAW,
            RAW.replace(b"1640995260", b"1640995261"),
            RAW.replace(b",9,6,", b",5,6,"),
            RAW.replace(b",0.1,", b",nan,"),
            RAW + f"{study.STOP},3,3,3,3,0.4,1\n".encode(),
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                study.reconcile(changed, REFERENCE)

    def test_compare_every_hour_and_all_six_fields(self):
        values = REFERENCE.decode().strip().split(",")
        for field in range(7):
            changed = values.copy()
            changed[field] = "1640998800" if field == 0 else "17"
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "hourly"),
            ):
                study.reconcile(RAW, ",".join(changed).encode())

    def test_network_requires_fetch_and_does_not_replace_local_files(self):
        ref = {"size": len(REFERENCE), "sha256": hashlib.sha256(REFERENCE).hexdigest()}
        archive = Mock()
        archive.read.return_value = REFERENCE
        pin = study.MEMBERS["BTC"]._replace(
            study_sha256=hashlib.sha256(RAW).hexdigest()
        )
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(study.MEMBERS, {"BTC": pin}),
            patch.object(study.kraken_data, "download", return_value=RAW) as download,
        ):
            args = (Path(folder), archive, "BTC", {"XBTUSD_60.csv": ref})
            with self.assertRaises(FileNotFoundError):
                study.prepare(*args, fetch=False)
            download.assert_not_called()
            receipt = study.prepare(*args, fetch=True)
            self.assertEqual(receipt, study.prepare(*args, fetch=False))
            path = Path(folder) / "BTC.csv"
            self.assertEqual(path.read_bytes(), RAW)
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed Kraken minute"):
                study.prepare(*args, fetch=True)
            download.assert_called_once()
            self.assertEqual(path.read_bytes(), b"changed")
