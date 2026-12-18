"""Run with --fixture 6, 7 or 8 for synthetic offline CLI input."""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from research.opportunities import quote_tape as qt


def snapshot(at, price):
    return {
        "event": at.isoformat(),
        "received": at.isoformat(),
        "at": at.isoformat(),
        "bids": [[price - 1, 0.5], [price - 2, 0.5]],
        "asks": [[price + 1, 0.5], [price + 2, 0.5]],
        "complete": True,
    }


def fixture(concept):
    """Mechanics only. No archive rows or historical performance here."""
    cut = pd.Timestamp("2024-01-10T00:00:00Z")
    method = {
        "version": 1,
        "concept": concept,
        "source": "synthetic example",
        "synthetic": True,
        "venue": "example",
        "base": "SOL",
        "currency": "USDC",
        "size_sol": 1,
        "fee_bp": 10,
        "delay_s": 1,
        "start": cut.isoformat(),
        "end": cut.isoformat(),
    }
    tape = {"method": method, "observations": []}
    if concept == 6:
        for j in range(170):
            row = snapshot(cut - pd.Timedelta(hours=169 - j), 100 + j)
            tape["observations"].append({**row, "high": 100 + j, "close": 100 + j})
    elif concept == 7:
        method["pool_ids"] = "resolved_accounts"
        for j in range(25):
            price = 100 if j < 24 else 105
            row = snapshot(cut - pd.Timedelta(hours=24 - j), price)
            tape["observations"].append({**row, "high": price - 1})
        tape["routes"] = []
        for sec, label, suffixes in [(1, "Path A", "23"), (10, "Path B", "45")]:
            t = (cut + pd.Timedelta(seconds=sec)).isoformat()
            tape["routes"].append(
                {
                    "received": t,
                    "event": t,
                    "size_sol": 1,
                    "label": label,
                    "pools": ["1" * 31 + x for x in suffixes],
                    "currency": "USDC",
                    "sell": 103.0,
                }
            )
        cut += pd.Timedelta(seconds=10)
    elif concept == 8:
        method.update(
            derivative_venue="example futures",
            price_kind="trade",
            start=(cut - pd.Timedelta(minutes=20)).isoformat(),
        )
        for i in range(5):
            t = cut - pd.Timedelta(minutes=5 * (4 - i))
            row = snapshot(t, 102 if i == 4 else 100)
            for name, value in (
                ("perp", 102 if i >= 3 else 100),
                ("oi", 20 if i >= 3 else 10),
            ):
                row[name] = {
                    "value": value,
                    "event": t.isoformat(),
                    "received": t.isoformat(),
                }
            tape["observations"].append(row)
    else:
        raise ValueError("expected concept 6, 7 or 8")
    t = cut + pd.Timedelta(seconds=1)
    price = 270 if concept == 6 else 104
    tape["quotes"] = [
        snapshot(t, price),
        snapshot(t + pd.Timedelta(hours=24 if concept == 6 else 4), price + 6),
    ]
    return tape


class Intake(unittest.TestCase):
    def test_three_paper_replays(self):
        for concept, name in [(6, "curvature"), (7, "disjoint"), (8, "takeover")]:
            with self.subTest(concept=concept):
                r = qt.evaluate(fixture(concept))
                self.assertEqual(r["status"], "paper_replay")
                self.assertEqual(r["coverage"]["signals"][name], 1)
                arm = r["replay"]["arms"][name]
                self.assertEqual(arm["completed"], 1)
                price = 270 if concept == 6 else 104
                expected = ((price + 4.5) * 0.999 / ((price + 1.5) * 1.001) - 1) * 10000
                self.assertAlmostEqual(arm["mean_per_fill_bp"], expected)
                json.dumps(r, allow_nan=False)

    def test_pinned_input_and_duplicate_keys(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "tape.json"
            raw = json.dumps(fixture(7)).encode()
            p.write_bytes(raw)
            self.assertEqual(qt.run(p)["sha256"], hashlib.sha256(raw).hexdigest())
            p.write_bytes(b'{"method":1,"method":2}')
            with self.assertRaisesRegex(ValueError, "duplicate"):
                qt.run(p)

    def test_upfront_contract(self):
        for name, val in [
            ("base", "BTC"),
            ("size_sol", False),
            ("concept", 6.0),
            ("fee_bp", -1),
            ("delay_s", 0),
            ("price_kind", "unknown"),
            ("synthetic", 1),
            ("venue", ""),
            ("start", "2024-01-01T12:00:00"),
            ("end", "2024-01-10T12:00:01Z"),
        ]:
            x = fixture(8)
            x["method"][name] = val
            with self.subTest(field=name), self.assertRaises(ValueError):
                qt.evaluate(x)

    def test_bad_levels_and_incomplete_snapshots(self):
        for field, value in [
            ("bids", [[200, 1]]),
            ("bids", [[50, 1], [51, 2]]),
            ("asks", [[105, 1], [105, 1]]),
            ("asks", [[105, -1]]),
            ("bids", [[99, float("nan")]]),
            ("complete", False),
        ]:
            x = fixture(8)
            x["quotes"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                qt.evaluate(x)

    def test_missing_cuts_do_not_create_zero_signal_result(self):
        x = fixture(8)
        x["observations"] = []
        r = qt.evaluate(x)
        self.assertEqual(r["status"], "no_observations")
        self.assertIsNone(r["replay"])
        x = fixture(8)
        del x["observations"][2]
        self.assertEqual(qt.evaluate(x)["status"], "insufficient_history")
        x = fixture(8)
        x["observations"][3]["oi"]["value"] = 10
        self.assertEqual(qt.evaluate(x)["status"], "no_signals")

    def test_order_and_future_clocks(self):
        for key in ("observations", "quotes", "routes"):
            x = fixture(7)
            x[key].reverse()
            with self.assertRaises(ValueError):
                qt.evaluate(x)
        for field in ("event", "received"):
            x = fixture(8)
            x["observations"][2]["oi"][field] = x["observations"][3]["at"]
            with self.assertRaises(ValueError):
                qt.evaluate(x)
        x = fixture(8)
        x["quotes"][0]["received"] = x["quotes"][1]["at"]
        with self.assertRaises(ValueError):
            qt.evaluate(x)

    def test_exact_vwap_and_no_undersized_fill(self):
        x = fixture(6)
        q = qt._books(x["quotes"], x["method"])
        self.assertEqual(q.sell_small.iat[0], 269)
        self.assertEqual(q.sell.iat[0], 268.5)
        for amount in (0.4999, 0.4999999999999999):
            x["quotes"][0]["asks"][1][1] = amount
            r = qt.evaluate(x)
            self.assertEqual(r["status"], "no_complete_trades")
            self.assertEqual(r["replay"]["arms"]["curvature"]["missed_entry"], 1)

    def test_missing_sale_counts_and_stale_entry_does_not_fill(self):
        x = fixture(7)
        x["quotes"][1]["bids"] = []
        arm = qt.evaluate(x)["replay"]["arms"]["disjoint"]
        self.assertEqual(arm["unresolved_exit"], 1)
        self.assertEqual(arm["lower_per_opportunity_bp"], -10000)
        x["quotes"][0]["event"] = x["routes"][1]["received"]
        r = qt.evaluate(x)
        self.assertEqual(r["replay"]["arms"]["disjoint"]["missed_entry"], 1)

    def test_curvature_requires_full_week_and_earlier_calibration(self):
        x = fixture(6)
        del x["observations"][0]
        self.assertEqual(qt.evaluate(x)["status"], "insufficient_calibration")
        del x["observations"][0]
        self.assertEqual(qt.evaluate(x)["status"], "insufficient_history")

    def test_independent_oi_clock_and_no_late_routes(self):
        x = fixture(8)
        x["observations"][3]["oi"]["event"] = x["observations"][2]["at"]
        r = qt.evaluate(x)
        self.assertEqual(r["coverage"]["stale_oi"], 1)
        self.assertEqual(r["status"], "insufficient_history")
        x = fixture(7)
        x["routes"][1]["received"] = x["quotes"][0]["at"]
        self.assertEqual(qt.evaluate(x)["coverage"]["signals"]["labels"], 0)

    def test_only_disjoint_distinct_labels_at_same_size(self):
        x = fixture(7)
        x["routes"][1]["pools"][1] = x["routes"][0]["pools"][1]
        s = qt.evaluate(x)["coverage"]["signals"]
        self.assertEqual((s["labels"], s["disjoint"]), (1, 0))
        for label in ("Path A", "  pAth   a "):
            x = fixture(7)
            x["routes"][1]["label"] = label
            self.assertEqual(qt.evaluate(x)["coverage"]["signals"]["labels"], 0)
        x["routes"] = []
        self.assertEqual(qt.evaluate(x)["status"], "no_routes")

    def test_pool_resolution_must_be_supplied(self):
        x = fixture(7)
        r = qt.evaluate(x)
        self.assertIn("Supplied identities only", r["pool_identity"])
        self.assertEqual(r["coverage"]["breakouts_with_two_fresh_labels"], 1)
        x["method"]["pool_ids"] = "amm_key"
        with self.assertRaisesRegex(ValueError, "upstream"):
            qt.evaluate(x)

    def test_fail_closed_on_bad_paths(self):
        for key, val in [
            ("currency", "USD"),
            ("label", " "),
            ("size_sol", 0.1),
            ("pools", []),
            ("pools", ["unknown"]),
            ("pools", ["1" * 32]),
            ("pools", ["1" * 31 + "2"] * 2),
        ]:
            x = fixture(7)
            x["routes"][1][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError):
                qt.evaluate(x)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture":
        print(json.dumps(fixture(int(sys.argv[2])), allow_nan=False))
    else:
        unittest.main()
