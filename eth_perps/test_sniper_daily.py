"""Closed-bar Sniper directions on synthetic, staggered listing dates."""

import json
import math
import unittest

from eth_perps import bars, sniper_daily
from research.opportunities import sniper, sniper_v2


def candles(offset, count, phase):
    rows = []
    for i in range(offset, offset + count):
        price = 100 + 0.2 * i + 6 * math.sin(i * 0.17 + phase)
        rows.append(
            bars.Bar(
                bars.START + i * bars.DAY, price, price + 1, price - 1, price, 100 + i
            )
        )
    return rows


class SniperDailyTests(unittest.TestCase):
    def setUp(self):
        self.peers = {name: candles(0, 410, i) for i, name in enumerate(sniper.PANEL)}
        self.rows = candles(48, 350, 0.35)

    def test_inventory_separates_cadence_packages_membership_and_missing_features(self):
        result = sniper_daily.collect("HYPE", self.rows, self.peers)
        self.assertEqual(len(result), 27)
        json.dumps(result, allow_nan=False)
        self.assertEqual(
            {k for k, r in result.items() if "target" in r},
            {"sniper." + s for s in ("1", "8", "15", "16", "17", "v2", "btc200")},
        )
        for key, row in result.items():
            self.assertTrue(row["title"] and row["rule"])
            if "target" in row:
                self.assertEqual(len(row["target"]), len(self.rows))
                self.assertTrue(
                    all(type(t) is int and t in (0, 1) for t in row["target"])
                )
            else:
                self.assertTrue(row["reason"], key)
        self.assertIn("4h", result["sniper.2"]["reason"])
        self.assertIn("panel", result["sniper.5"]["reason"])
        self.assertIn("Hedged", result["sniper.18"]["reason"])
        self.assertIn("event scores", result["sniper.20"]["reason"])
        self.assertIn("panel", result["sniper.23"]["reason"])

    def test_prefix_matches_even_when_asset_and_peers_have_future_bars(self):
        cut = 287
        full = sniper_daily.collect("NEAR", self.rows, self.peers)
        peers = {name: data[48 : 48 + cut] for name, data in self.peers.items()}
        prefix = sniper_daily.collect("NEAR", self.rows[:cut], peers)
        for key, row in full.items():
            if "target" in row:
                self.assertEqual(prefix[key]["target"], row["target"][:cut], key)
        daily = {name: sniper_daily._frame(data) for name, data in peers.items()}
        daily["NEAR"] = sniper_daily._frame(self.rows[:cut])
        end = self.rows[cut - 1].time + bars.DAY
        scan = sniper.scan("NEAR", bars.DAY, daily)
        for rule in scan["rows"]:
            row = prefix[f"sniper.{rule['id']}"]
            if "target" in row:
                self.assertEqual(row["target"][-1], int(rule["status"] == "long"))
        view = sniper_v2.snapshot("NEAR", bars.DAY, daily, daily, end)
        self.assertEqual(
            prefix["sniper.v2"]["target"][-1], int(view["status"] == "long")
        )
        self.assertEqual(
            prefix["sniper.btc200"]["target"][-1], int(view["metrics"]["gap"] > 0)
        )
        self.assertEqual(sum(full["sniper.btc200"]["target"][:219]), 0)
        self.assertGreater(sum(full["sniper.btc200"]["target"]), 0)

    def test_same_coin_in_panel_can_rotate(self):
        result = sniper_daily.collect("SOL", self.peers["SOL"], self.peers)
        for key in ("sniper.5", "sniper.23"):
            self.assertGreater(sum(result[key]["target"]), 0)

    def test_peer_gap_blocks_dependent_signals_without_shrinking_panel(self):
        del self.peers["LINK"][200]
        result = sniper_daily.collect("JUP", self.rows, self.peers)
        for key in ("sniper.1", "sniper.16", "sniper.v2", "sniper.btc200"):
            self.assertIn("LINK", result[key]["reason"])
            self.assertNotIn("target", result[key])
        self.assertIn("target", result["sniper.17"])
        with self.assertRaises(ValueError):
            sniper_daily.collect("JUP", self.rows[::2], self.peers)
