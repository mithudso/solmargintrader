"""Independent accounting, calendar and causality checks without market access."""

import hashlib
import json
import unittest
import zlib
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

from research.opportunities import kraken_replay as k
from research.tests.test_opportunity_timing_replication import fixture


class KrakenHistory(unittest.TestCase):
    def test_ranges_and_dual_pins(self):
        raw = b"test published member"
        block = zlib.compress(raw, wbits=-15)
        spec = {
            "url": "https://example.org/part",
            "start": 50,
            "length": len(block),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size": len(raw),
            "compressed_sha256": hashlib.sha256(block).hexdigest(),
        }
        response = MagicMock(
            status=206, headers={"Content-Range": f"bytes 50-{49 + len(block)}/1000"}
        )
        response.read.return_value = block
        with patch.object(k.data, "urlopen") as fetch:
            fetch.return_value.__enter__.return_value = response
            self.assertEqual(k.data.download(spec), raw)
            with self.assertRaisesRegex(ValueError, "member changed"):
                k.data.download(dict(spec, sha256="changed"))
            response.read.return_value = block[::-1]
            with self.assertRaisesRegex(ValueError, "changed Kraken archive"):
                k.data.download(spec)
            response.status = 200
            with self.assertRaisesRegex(ValueError, "unexpected Kraken range"):
                k.data.download(spec)

    def test_gaps_must_be_declared_and_prices_agree(self):
        frame = fixture(48)
        frame.index = pd.date_range("2022", periods=48, freq="h", tz="UTC")
        daily = frame.resample("D").agg(
            {
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
                "volume": "sum",
            }
        )
        k.reconcile(frame, daily)
        subset = frame.drop(frame.index[12])
        with self.assertRaisesRegex(ValueError, "disagree"):
            k.reconcile(subset, daily)
        with self.assertRaisesRegex(ValueError, "calendar"):
            k.window(subset, frame.index[0], frame.index[-1], "h")
        with self.assertRaisesRegex(ValueError, "intraday"):
            k.reconcile(frame.assign(volume=-1), daily)

    def test_after_gap_cash_at_first_real_open_no_prior_sale(self):
        frame = fixture(180)
        frame.index = pd.date_range("2022", periods=180, freq="h", tz="UTC")
        frame = frame.drop(frame.index[90])

        def long(chunk, asset):
            return {"original": pd.Series(0.5, index=chunk.index)}

        with patch.object(k.base, "_pilot", long):
            orders = k.pilot_orders(frame, "ZEC")
        np.testing.assert_array_equal(orders.original.iloc[89:92], [0.5, 0, 0.5])
        self.assertTrue(orders.passive.iloc[1:].eq(1).all())
        short = k.pilot_orders(frame.iloc[:50], "ZEC")
        self.assertFalse(short.original.any())

    def test_actual_cash_and_units_with_delayed_holds(self):
        frame = fixture(301)
        rng = np.random.default_rng(224)
        target = pd.Series(rng.uniform(0.45, 0.55, len(frame)), index=frame.index)
        target.iloc[[24, 151]] = 0
        target.iloc[[33, 278]] = np.nan
        for delay in (1, 2):
            for band in (0, 0.05):
                cash, units = 1.0, 0.0
                buy, sell = k.Costs(80, 2).factors()
                pending = [None] * delay
                equity = []
                for row, t in zip(frame.itertuples(), target, strict=True):
                    w = pending.pop(0)
                    if w is not None:
                        value = units * row.open
                        diff = w * (cash + value) - value
                        price = buy if diff >= 0 else sell
                        trade = diff / (1 + w * (price - 1))
                        cash -= trade * price
                        units = (value + trade) / row.open
                    nav = cash + units * row.close
                    equity.append(nav)
                    fraction = units * row.close / nav
                    if not t > 0:
                        pending.append(0.0)
                    elif units and abs(fraction - t) < band:
                        pending.append(None)
                    else:
                        pending.append(t)
                equity[-1] = cash + units * frame.close.iat[-1] * sell
                weights = k.buffered(frame, target, delay=delay, band=band)
                actual, _ = k.paths(frame, weights, k.RATE)
                np.testing.assert_allclose(actual[0].cumprod(), equity, rtol=1e-11)
                if not band:
                    ref = k.replay(frame, target, costs=k.Costs(80, 2), delay=delay)
                    np.testing.assert_allclose(ref.equity, equity, rtol=1e-11)

    def test_close_decision_before_open_and_no_future_signal(self):
        frame = fixture(100)
        target = pd.Series(0.5, index=frame.index)
        changed = target.copy()
        changed.iloc[50:] = 0.98
        for lag in (1, 2):
            left = k.buffered(frame, target, delay=lag)
            right = k.buffered(frame, changed, delay=lag)
            np.testing.assert_array_equal(left[: 50 + lag], right[: 50 + lag])
            self.assertEqual(right[50 + lag], 0.98)
            mutated = frame.copy()
            mutated.iloc[50:, mutated.columns.get_loc("close")] = mutated.high.iloc[50:]
            np.testing.assert_array_equal(
                k.buffered(mutated, target, delay=lag)[: 50 + lag], left[: 50 + lag]
            )
        for params in ({"delay": 0}, {"band": np.nan}, {"band": 1}):
            with self.assertRaises(ValueError):
                k.buffered(frame, target, **params)

    def test_preserved_census_and_independent_primary_checks(self):
        result = json.loads(k.OUTPUT.read_bytes())
        self.assertEqual(
            result["sources_sha256"],
            hashlib.sha256(k.data.SOURCES.read_bytes()).hexdigest(),
        )
        previous = json.loads(k.prior.OUTPUT.read_bytes())["paths"]
        self.assertEqual(set(result["cases"]), set(previous))
        counts = {}
        for key, case in result["cases"].items():
            self.assertEqual(set(case["paths"]), set(previous[key]))
            status = case["status"]
            counts[status] = counts.get(status, 0) + len(case["paths"])
            for row in case["paths"].values():
                self.assertEqual(set(row["net_pct"]), set(k.prior.CHARGES))
                stress = row["kraken_1_execution_stress_pct"]
                self.assertEqual(stress[1], row["net_pct"]["kraken_1"])
                self.assertEqual(stress, sorted(stress, reverse=True))
        self.assertEqual(counts, {"matched": 81, "gap_reset": 4, "shortened": 4})
        for a in k.ASSETS:
            arms = result["turnover"]["2022_2025"]["arms_by_asset_delay_all_in_bp"][
                f"{a}/1/82"
            ]
            comparison = result["cases"][a]["paths"]
            for method, name in [("daily", "vol_only"), ("slow", "vol_only_control")]:
                self.assertAlmostEqual(
                    arms[method]["net_pct"], comparison[name]["net_pct"]["kraken_1"]
                )
            timing = result["timing"]["2022_2025"][a]
            for n, x in zip(timing["arms"], timing["net_pct"], strict=True):
                self.assertAlmostEqual(x, comparison[n]["net_pct"]["kraken_1"])
