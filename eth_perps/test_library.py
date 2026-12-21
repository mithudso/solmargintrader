"""Daily catalog tests with artificial prices and no external data."""

import json
import math
import unittest

from backtester.core.strategies import REGISTRY
from eth_perps import library
from eth_perps.bars import DAY, START, Bar


def history(n, phase=0):
    rows = []
    for i in range(n):
        price = 100 + math.sin(i / 5 + phase) * 8 + i / 25
        close = price + math.cos(i + phase)
        rows.append(
            Bar(START + DAY * i, price, price + 1.5, price - 1.5, close, 100 + i % 17)
        )
    return rows


class LibraryTests(unittest.TestCase):
    def test_complete_catalog_is_causal_and_uses_direction_only(self):
        peers = {
            name: history(340, i / 3) for i, name in enumerate(library.tv.PEER_MARKETS)
        }
        rows = history(335, 0.2)
        full = library.collect("JUP", rows, peers=peers)
        prefix = library.collect("JUP", rows[:272], peers=peers)
        self.assertEqual(set(full), set(prefix))
        self.assertEqual({k[5:] for k in full if k.startswith("core.")}, set(REGISTRY))
        self.assertEqual(len(full), 34 + 127)
        json.dumps(full, allow_nan=False)
        for key, row in full.items():
            with self.subTest(key=key):
                self.assertTrue(row["title"] and row["rule"])
                self.assertEqual(len(row["target"]), len(rows))
                self.assertLessEqual(set(row["target"]), {0, 1})
                self.assertEqual(row["target"][:272], prefix[key]["target"])
        for tier in ("low", "medium", "high"):
            alias = full["core.lev_" + tier]
            self.assertEqual(alias["target"], full["core.macd"]["target"])
            self.assertIn("10×", alias["rule"])
        self.assertIn("common", full["core.grid"]["rule"])
        self.assertEqual(full["core.ma_crossover"]["target"][:50], [0] * 50)

    def test_peer_gaps_remain_explicit(self):
        rows = history(140)
        no_panel = library.collect("HYPE", rows)
        partial = library.collect("HYPE", rows, peers={"BTC": history(140, 1)})
        self.assertEqual(set(no_panel), set(partial))
        self.assertEqual(len(no_panel), 161)
        self.assertEqual(
            sum("reason" in v for k, v in no_panel.items() if k.startswith("tv.")), 6
        )
        self.assertIn("target", partial["tv.compare"])
        self.assertIn("reason", partial["tv.advance_decline"])
        self.assertIn("reason", partial["core.hurst_switch"])
        shifted = library.collect("HYPE", rows, peers={"BTC": history(141)[1:]})
        self.assertIn("reason", shifted["tv.compare"])

    def test_refuse_gapped_candles_and_unknown_price_ticks(self):
        rows = history(120)
        with self.assertRaises(ValueError):
            library.collect("HYPE", rows[:10] + rows[11:])
        with self.assertRaises(ValueError):
            library.collect("UNKNOWN", rows)
