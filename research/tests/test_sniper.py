"""Closed-bar Scalp scan parity, independence and missing-input behavior."""

import io
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import signals, sniper
from research.opportunities.replay import replay


def bars(step, seed=1, count=300):
    ix = pd.date_range("2025-01-01", periods=count, freq=f"{step}s", tz="UTC")
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(rng.normal(0.0001, 0.01, count).cumsum())
    return pd.DataFrame(
        {
            "open": c,
            "high": c + 1,
            "low": c - 1,
            "close": c,
            "volume": rng.uniform(5, 20, count),
        },
        index=ix,
    )


class SniperTest(unittest.TestCase):
    def test_hourly_parity_and_costs_with_shorter_peer(self):
        f = bars(3600, count=1440)
        peer = bars(3600, 2, 1440).tail(300)
        report = sniper.scan("SOL", 3600, {"SOL": f, "BTC": peer})
        self.assertEqual(report["as_of"], f.index[-1].timestamp() + 3600)
        self.assertEqual(report["expires_at"], report["as_of"] + 3600)
        self.assertEqual(len(report["rows"]), 25)
        json.dumps(report, allow_nan=False)
        joined = f.assign(btc_close=peer.close, peer_close=peer.close)
        targets = signals.exposure(joined)
        for i, row in enumerate(report["rows"], 1):
            self.assertEqual((row["id"], row["name"]), (i, signals.STRATEGIES[i - 1]))
            target = targets[row["name"]]
            if pd.isna(target.iloc[-1]):
                self.assertEqual(row["status"], "unavailable")
                self.assertTrue(row["reason"])
                self.assertIsNone(row["weight"])
                self.assertIsNone(row["net_pct"])
            else:
                self.assertEqual(row["weight"], target.iloc[-1])
                path = replay(joined, target, settle=False)
                if (path.weight > 0).any():
                    self.assertAlmostEqual(
                        row["net_pct"], 100 * (path.equity.iloc[-1] - 1)
                    )
                else:
                    self.assertEqual(row["trades"], 0)
                    self.assertIsNone(row["net_pct"])
        self.assertIsNotNone(report["rows"][9]["weight"])
        self.assertNotIn("btc_close", f)

    def test_rotation_uses_full_daily_panel_and_selected_slice_only(self):
        market = {symbol: bars(86400, i) for i, symbol in enumerate(sniper.PANEL)}
        rows = sniper.scan("SOL", 86400, market)["rows"]
        for i in (5, 16, 23):
            self.assertIsNotNone(rows[i - 1]["weight"])
        for i in (18, 24):
            self.assertIsNone(rows[i - 1]["weight"])
            self.assertIn("Hedged", rows[i - 1]["reason"])
        market.pop("LINK")
        missing = sniper.scan("SOL", 86400, market)["rows"]
        for i in (5, 16, 23):
            self.assertIsNone(missing[i - 1]["weight"])
        self.assertIsNotNone(missing[14]["weight"])

    def test_no_self_lead_or_fabricated_volume_or_depth(self):
        rows = sniper.scan("BTC", 300, {"BTC": bars(300)})["rows"]
        for i in (3, 4, 9, 10, 11, 12, 13, 14):
            self.assertIsNone(rows[i - 1]["weight"])
        self.assertIn("hourly", rows[9]["reason"])
        self.assertIsNotNone(rows[16]["weight"])

    def test_rejects_gaps_zero_volume_and_unaligned_peers(self):
        f = bars(300)
        for peer in (f.iloc[:-1], f.drop(f.index[5]), f.assign(volume=0), bars(3600)):
            with self.assertRaises(ValueError):
                sniper.scan("SOL", 300, {"SOL": f, "BTC": peer})

    def test_command_does_not_publish_a_stale_scan(self):
        with (
            patch("sys.argv", ["sniper", "--asset", "SOL", "--step", "300"]),
            patch.object(sniper, "load_market", return_value={"SOL": bars(300)}),
            patch.object(sniper.time, "time", return_value=2_000_000_000),
            self.assertRaisesRegex(ValueError, "expired"),
        ):
            sniper.main()

    def test_command_has_distinct_exit_for_incomplete_selected_market(self):
        from research.opportunities import sniper_market

        def gap(asset, step):
            end = int(pd.Timestamp("2026-12-19 18:00", tz="UTC").timestamp())
            return sniper_market._history(asset, {}, step, end)

        with (
            patch("sys.argv", ["sniper", "--asset", "ETH", "--step", "3600"]),
            patch.object(sniper, "load_market", side_effect=gap),
            patch("sys.stdout", new_callable=io.StringIO) as output,
            patch("sys.stderr", new_callable=io.StringIO) as error,
            self.assertRaises(SystemExit) as exit_,
        ):
            sniper.main()
        self.assertEqual(exit_.exception.code, 3)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("ETH-USD", error.getvalue())
        self.assertIn("2026-12-19 17:00 UTC", error.getvalue())
