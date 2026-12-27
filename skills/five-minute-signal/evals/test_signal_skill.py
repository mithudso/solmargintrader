"""Reproduce the forward-costs-and-hit-rate case without reading a real ledger."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from soltui import compound


class ForwardEvidenceTests(unittest.TestCase):
    def test_mixed_costs_and_unchanged_price(self):
        ledger = []
        for i, (call, cost, move) in enumerate(
            [("UP", 2, 10), ("FLAT", 30, 0), ("FLAT", 30, 0), ("UP", 1, 0)]
        ):
            ledger.append(
                {
                    "type": "call",
                    "id": str(i),
                    "bar_ts": i * 300,
                    "price": 100,
                    "call": call,
                    "round_trip_bps": cost,
                }
            )
            ledger.append({"type": "resolve", "id": str(i), "ret_bps": move})

        with patch.object(compound, "read_ledger", return_value=ledger):
            status = compound.forward_status("SOL")

        self.assertEqual(status["resolved"], 4)
        self.assertEqual(status["round_trip_bps"], 15.75)
        row = status["compound"]
        self.assertEqual(row["calls"], 2)
        self.assertEqual(row["decided"], 1)
        self.assertEqual(row["hit_rate"], 1.0)
        self.assertEqual(row["gross_bps_per_call"], 5.0)
        # The unchanged bar still pays costs, while the FLAT signals owe none.
        self.assertEqual(row["net_bps_per_call_if_one_bar"], 3.5)
