"""Closed-bar market, native hand-off and next-open accounting invariants."""

import copy
import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import sniper
from research.opportunities import sniper_v2 as v2
from research.opportunities.sniper_replay import simulate


def panel(count=300, step=v2.DAY):
    ix = pd.date_range(
        end=pd.Timestamp("2026-07-01", tz="UTC"), periods=count + 1, freq=f"{step}s"
    )[:-1]
    frames = {}
    for i, s in enumerate(v2.PANEL):
        n = np.arange(count)
        c = 100 * np.exp((i + 1) * n / 1000 + np.sin(n * 1.7) / 1000)
        frames[s] = pd.DataFrame(
            {"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": n + 1.0},
            index=ix,
        )
    return frames


NOW = int(pd.Timestamp("2026-07-01", tz="UTC").timestamp())


class MarketTest(unittest.TestCase):
    def test_snapshot_matches_full_replay_at_the_same_close_and_ranks_peers(self):
        frames = panel()
        d = v2.daily_features("SOL", frames)
        v = v2.snapshot("SOL", 86400, frames, frames, NOW)
        self.assertEqual((v["btc"], v["breadth"], v["status"]), (1, 5, "long"))
        self.assertEqual(v["weight"], d.target.iloc[-1])
        self.assertEqual([x["asset"] for x in v["leaders"]], list(reversed(v2.PANEL)))
        self.assertAlmostEqual(
            v["leaders"][0]["week"],
            100 * (frames["LINK"].close.iloc[-1] / frames["LINK"].close.iloc[-8] - 1),
        )
        self.assertGreater(v["metrics"]["atr"], 0)
        self.assertGreater(v["metrics"]["volume"], 1)
        self.assertEqual(json.loads(json.dumps(v, allow_nan=False)), v)
        before = {k: f.iloc[:-20] for k, f in frames.items()}
        pd.testing.assert_frame_equal(v2.daily_features("SOL", before), d.iloc[:-20])

    def test_local_support_cannot_override_bear_or_breadth(self):
        for coins in (("BTC",), ("ETH", "LTC", "LINK")):
            frames = panel()
            for coin in coins:
                bars = frames[coin]
                bars.iloc[:] = bars.iloc[::-1].to_numpy()
            v = v2.snapshot("SOL", 86400, frames, frames, NOW)
            self.assertEqual((v["status"], v["weight"]), ("cash", 0))
            self.assertIn("BTC" if len(coins) == 1 else "Fewer", v["reason"])

    def test_missing_flat_stale_and_incomplete_inputs_never_vote(self):
        for tag in ("flat", "absent", "gap", "short", "old", "invalid", "late"):
            frames = panel(219 if tag == "short" else 300)
            if tag == "flat":
                frames["LINK"].iloc[-20:] = frames["LINK"].iloc[-1].to_numpy()
            if tag == "absent":
                del frames["LINK"]
            if tag == "gap":
                frames["ETH"] = frames["ETH"].drop(frames["ETH"].index[-4])
            if tag == "invalid":
                frames["BTC"].iloc[-1, 1] = 0
            if tag == "late":
                frames["SOL"].index += pd.Timedelta(milliseconds=100)
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                v2.snapshot("SOL", 86400, frames, frames, NOW + 86400 * (tag == "old"))

    def test_intraday_requires_complete_previous_day_and_interval_pulse(self):
        frames = panel()
        for step in (300, 3600):
            market = panel(step=step)
            v = v2.snapshot("SOL", step, market, frames, NOW)
            self.assertTrue(v["pulse"])
            market["SOL"].iloc[-1] = [10, 11, 9, 10, 100]
            self.assertEqual(
                v2.snapshot("SOL", step, market, frames, NOW)["status"], "cash"
            )
            with self.assertRaises(ValueError):
                v2.snapshot(
                    "SOL",
                    step,
                    market,
                    {s: f.iloc[:-1] for s, f in frames.items()},
                    NOW,
                )

    def test_flat_btc_pulse_or_nonpanel_daily_asset_cannot_admit_a_trade(self):
        daily = panel()
        daily["ZEC"] = daily["SOL"].copy()
        for step in (300, 3600):
            market = panel(step=step)
            with self.subTest(step=step):
                self.assertEqual(
                    v2.snapshot("SOL", step, market, daily, NOW)["status"], "long"
                )
                btc = market["BTC"]
                btc.iloc[-20:] = btc.iloc[-1].to_numpy()
                with self.assertRaisesRegex(ValueError, "flat signal"):
                    v2.snapshot("SOL", step, market, daily, NOW)

        market = panel(step=300)
        market["ZEC"] = market["SOL"].copy()
        zec = daily["ZEC"]
        zec.iloc[-20:] = zec.iloc[-1].to_numpy()
        self.assertGreater(zec.close.pct_change().tail(20).std(), 0)
        with self.assertRaisesRegex(ValueError, "unavailable daily"):
            v2.snapshot("ZEC", 300, market, daily, NOW)

    def test_native_allows_exact_payload_and_original_rows_on_peer_loss(self):
        native = runpy.run_path(
            str(Path(__file__).resolve().parents[2] / "soltui/scalp_sides.py")
        )
        frames = panel()
        with (
            patch.object(sniper.time, "time", return_value=NOW + 5),
            patch.object(sniper, "load_market", return_value=frames),
        ):
            report = sniper.current_scan("SOL", 86400)
            self.assertTrue(native["_valid_scan"](report, "SOL", 86400))
            bad = copy.deepcopy(report)
            bad["v2"]["leaders"][0]["unexpected"] = "x"
            self.assertFalse(native["_valid_scan"](bad, "SOL", 86400))
            del frames["LINK"]
            report = sniper.current_scan("SOL", 86400)
            self.assertIsNone(report["v2"])
            self.assertEqual(len(report["rows"]), 25)
            self.assertTrue(native["_valid_scan"](report, "SOL", 86400))

    def test_standalone_skips_25_replays_but_matches_full_signal(self):
        from sniper_bot.engine import read_signal

        daily = panel()
        for interval in v2.STEPS:
            intraday = panel(step=interval)
            with (
                self.subTest(step=interval),
                patch.object(sniper.time, "time", return_value=NOW + 5),
                patch.object(
                    sniper,
                    "load_market",
                    side_effect=lambda _, s, bars=intraday: (
                        daily if s == v2.DAY else bars
                    ),
                ),
            ):
                expected = sniper.current_scan("SOL", interval)["v2"]
                self.assertIsNotNone(expected)
                with patch.object(sniper, "replay", side_effect=AssertionError):
                    self.assertEqual(read_signal("SOL", interval), expected)
                    sniper.time.time.return_value = NOW + interval
                    with self.assertRaisesRegex(ValueError, "expired"):
                        read_signal("SOL", interval)

    def test_fill_is_next_open_with_entry_size_locked_and_both_fees(self):
        idx = pd.date_range("2026-01-01", periods=4)
        bars = pd.DataFrame(
            {"open": [1, 100, 110, 120], "close": [1, 110, 120, 90]}, index=idx
        )
        targets = pd.Series([0.5, 1.0, 0.0, 0.0], index=idx)
        result = simulate(bars, targets, idx[1], idx[-1], 100, 1)
        self.assertEqual((result["trades"], result["days"]), (1, 2))
        self.assertAlmostEqual(
            result["net_pct"], 100 * (0.5 + (0.5 / 101) * 120 * 0.99 - 1), places=4
        )
        with self.assertRaises(ValueError):
            simulate(bars, targets, idx[1], idx[-1], 100, 0)
        with self.assertRaises(ValueError):
            simulate(bars, targets, idx[0], idx[-1], 100, 1)

    def test_daily_replay_refuses_shortened_windows_and_missing_decision_bars(self):
        idx = pd.date_range("2026-01-01", periods=6, tz="UTC")
        ok = pd.DataFrame({"open": 10.0, "close": 10.0}, index=idx)
        bad_price = ok.copy()
        bad_price.loc[idx[-1], "close"] = np.nan
        for bars in (ok.drop(idx[1]), ok.iloc[:-1], bad_price):
            with (
                self.subTest(first=bars.index[1], last=bars.index[-1]),
                self.assertRaises(ValueError),
            ):
                simulate(bars, pd.Series(1.0, index=bars.index), idx[2], idx[-1], 82, 1)
        target = pd.Series(1.0, index=idx)
        result = simulate(ok, target, idx[2], idx[-1], 82, 1)
        self.assertEqual((result["days"], result["trades"]), (4, 1))
        self.assertAlmostEqual(result["net_pct"], 100 * (0.9918 / 1.0082 - 1), places=4)
