"""Time boundaries, source safety and reproducible public recorder snapshots."""

from __future__ import annotations

import gzip
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from research.jump_reversal import archive, seal

START = "20260101T00"
END = "20260101T0001"
BEGIN_MS = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1000)


def oracle(symbol: str, r: int) -> bytes:
    return json.dumps({"a": symbol, "p": 100, "e": r - 20, "r": r}).encode() + b"\n"


class SealTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "input"
        self.output = Path(temp.name) / "out"
        for symbol in seal.COINS:
            for stream in seal.STREAMS:
                path = self.root / symbol / stream
                old = path / "2025-12-31" / f"{symbol}-{stream}-20251231T23.jsonl.gz"
                active = path / "2026-01-01" / f"{symbol}-{stream}-{START}.jsonl"
                old.parent.mkdir(parents=True)
                active.parent.mkdir()
                old.write_bytes(gzip.compress(oracle(symbol, BEGIN_MS - 1)))
                active.write_bytes(
                    oracle(symbol, BEGIN_MS + 100)
                    + oracle(symbol, BEGIN_MS + 60_000)
                    + b'{"r":'
                )
        self.active = self.root / "BTC/oracle/2026-01-01/BTC-oracle-20260101T00.jsonl"
        self.old = self.root / "BTC/oracle/2025-12-31/BTC-oracle-20251231T23.jsonl.gz"

    def test_cli_seals_only_public_streams_before_cutoff_and_preserves_source(self):
        (self.root / "other").write_bytes(b"outside allowlist")
        original = self.active.read_bytes()
        stdout = io.StringIO()
        argv = [
            "seal",
            str(self.root),
            str(self.output),
            "--start",
            START,
            "--until",
            END,
        ]
        with patch("sys.argv", argv), redirect_stdout(stdout):
            seal.main()
        receipt = json.loads(stdout.getvalue())
        self.assertEqual(receipt["shards"], 48)
        self.assertEqual(receipt["rows"], 48)
        self.assertEqual(receipt["end_hour"], START)
        self.assertEqual(self.output.stat().st_mode & 0o077, 0)
        self.assertFalse((self.output / "other").exists())
        self.assertEqual(self.active.read_bytes(), original)
        rows = list(archive.records(self.output, "BTC", "oracle", START))
        self.assertEqual([r["r"] for r in rows], [BEGIN_MS - 1, BEGIN_MS + 100])
        with self.active.open("ab") as f:
            f.write(str(BEGIN_MS + 61_000).encode() + b"}\n")
        self.assertEqual(
            seal.seal(self.root, self.output.with_name("second"), START, END), receipt
        )

    def test_read_stops_at_initial_size_and_fails_on_short_read(self):
        self.assertEqual(
            list(seal._lines(io.BytesIO(b"one\ntwo\nthree\n"), 6)), [b"one\n"]
        )
        with self.assertRaises(EOFError):
            list(seal._lines(io.BytesIO(b"one\n"), 10))
        with self.assertRaises(EOFError):
            list(seal._lines(io.BytesIO(b"incomplete"), None))

    def test_reject_invalid_and_future_intervals(self):
        for start, end in [
            (START, "20260101T0000"),
            (START, "20260101T001"),
            ("20990101T00", "20990101T0001"),
        ]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                seal.seal(self.root, self.output, start, end)
        self.assertFalse(self.output.exists())

    def test_never_overwrite_or_write_under_source(self):
        self.output.mkdir()
        with self.assertRaises(FileExistsError):
            seal.seal(self.root, self.output, START, END)
        self.assertTrue(self.output.is_dir())
        with self.assertRaises(ValueError):
            seal.seal(self.root, self.root / "snapshot", START, END)
        self.assertFalse((self.root / "snapshot").exists())

    def test_bad_clock_price_or_complete_row_aborts_and_removes_partial_copy(self):
        good = json.loads(oracle("BTC", BEGIN_MS + 100))
        for patch_ in [
            {"r": True},
            {"e": BEGIN_MS + 60_000},
            {"p": float("nan")},
            {"a": "ETH"},
        ]:
            self.active.write_bytes(json.dumps(good | patch_).encode() + b"\n")
            with self.subTest(patch_=patch_), self.assertRaises(ValueError):
                seal.seal(self.root, self.output, START, END)
            self.assertFalse(self.output.exists())
        self.active.write_bytes(b'{"r":\n')
        with self.assertRaises(ValueError):
            seal.seal(self.root, self.output, START, END)
        self.assertFalse(self.output.exists())

    def test_damaged_closed_shard_and_ambiguous_rotation(self):
        packed = Path(str(self.active) + ".gz")
        packed.write_bytes(gzip.compress(oracle("BTC", BEGIN_MS + 1)))
        with self.assertRaisesRegex(ValueError, "exactly one"):
            seal.seal(self.root, self.output, START, END)
        packed.unlink()
        self.old.write_bytes(self.old.read_bytes()[:-6])
        with self.assertRaises(EOFError):
            seal.seal(self.root, self.output, START, END)
        self.assertFalse(self.output.exists())
