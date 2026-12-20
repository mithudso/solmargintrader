"""Offline controls for venue synchronization and forced-order attribution."""

import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.jump_reversal import venues


def event(sign=1):
    return pd.DataFrame(
        {
            "prev_at": [16_400],
            "at": [16_800],
            "received": [17_000],
            "decision": [20_000],
            "decision_at": [19_500],
            "sign": [sign],
            "start": [100.0],
            "decision_price": [100 + sign * 0.1],
        },
        index=[42],
    )


def books(sign=1):
    cb, gum = [], []
    for r in [16_400, 17_500, 18_500, 19_500]:
        price = 100 + sign * (r > 16_400) * 0.02
        cb.append({"r": r, "t": r - 25, "bid": price - 0.01, "ask": price + 0.01})
        # Different venue basis, six bp movement rather than two.
        price = 105 * (1 + sign * (r > 16_400) * 0.0006)
        gum.append(
            {
                "r": r,
                "t": r - 90,
                "bids": [[price - 0.01, 3]],
                "asks": [[price + 0.01, 4]],
            }
        )
    return cb, gum


def liquidations(rows):
    return pd.DataFrame(rows, columns=["t", "side", "usd", "id"])


class VenueTests(unittest.TestCase):
    def test_aligned_residual_on_both_sides(self):
        for sign in [-1, 1]:
            cb, gum = books(sign)
            self.assertAlmostEqual(venues._divergence(event(sign), cb, gum)[0], 4)
            # The original impulse has vanished.
            signals = event(sign).assign(decision_price=100.0)
            self.assertEqual(venues._divergence(signals, cb, gum)[0], 0)

    def test_stale_skew_crossed_and_missing_book(self):
        cb, gum = books()
        for broken in (
            [],
            [gum[0], gum[-1]],
            gum[:-1] + [{**gum[-1], "t": 18_400}],
            gum[:-1] + [{**gum[-1], "t": 18_550}],
            gum[:-1] + [{**gum[-1], "t": 19_525}],
            gum[:-1] + [{**gum[-1], "bids": [[110.0, 5]]}],
        ):
            self.assertTrue(np.isnan(venues._divergence(event(), cb, broken)[0]))

    def test_asof_receipt_uses_no_later_correction(self):
        cb, gum = books()
        old = venues._divergence(event(), cb, gum)
        cb.append({"t": 19_495, "r": 19_501, "bid": 200.0, "ask": 201.0})
        gum.append({**gum[0], "r": 20_001})
        np.testing.assert_array_equal(old, venues._divergence(event(), cb, gum))

    def test_independent_oi_proxy_only(self):
        oi = [
            {
                "r": r,
                "venueTime": r // 1000,
                "status": "active",
                "updatedMs": 500,
                "openInterestBase": 100.0 if r == 5000 else 98.0,
            }
            for r in range(5000, 20000, 2000)
        ]
        oi.append({**oi[-1], "r": 20000, "openInterestBase": 1.0})
        result = venues._oi_proxy(event(), oi)
        self.assertAlmostEqual(result[0], 0.02)
        self.assertTrue(np.isnan(venues._oi_proxy(event(), oi[:2] + oi[-2:])[0]))
        self.assertTrue(np.isnan(venues._oi_proxy(event(), oi[:6])[0]))
        oi[-2]["openInterestBase"] = 101
        self.assertEqual(venues._oi_proxy(event(), oi)[0], 0)
        oi[-2]["updatedMs"] = 5000
        self.assertTrue(np.isnan(venues._oi_proxy(event(), oi)[0]))

    def test_no_direct_evidence_from_any_order_book(self):
        cb, gum = books()

        def data(root, symbol, stream, end_hour):
            return {"coinbase-book": cb, "gum-book": gum}.get(stream, [])

        with patch.object(venues, "records", data):
            result = venues.features(Path("unused"), "BTC", event(), "20261220T07")
        self.assertAlmostEqual(result.at[42, "divergence"], 4)
        self.assertTrue(np.isnan(result.at[42, "cascade"]))
        self.assertTrue(np.isnan(result.at[42, "oi_proxy"]))


class ForcedOrderTests(unittest.TestCase):
    def test_lag_before_decision_and_order_direction(self):
        frame = liquidations(
            [
                (13_999, "buy", 400, "prior"),
                (14_000, "buy", 1, "a"),
                (14_000, "buy", 1, "a"),
                (18_999, "buy", 3, "b"),
                (19_000, "buy", 500, "late"),
                (14_500, "sell", 25, "c"),
            ]
        )
        coverage = [(14_000, 16_000), (16_000, 19_000)]
        signals = pd.concat([event(), event(-1).rename(index={42: 10})])
        score = venues.archived_cascade(signals, frame, coverage, 1000)
        self.assertEqual(score.to_dict(), {42: 4.0, 10: 0.0})
        self.assertTrue(
            venues.archived_cascade(signals, frame, coverage, 2000).isna().all()
        )
        self.assertEqual(
            venues.archived_cascade(signals, frame, [(0, 20_000)], 2000).at[42], 401.0
        )

    def test_observed_zero_versus_unknown(self):
        known = venues.archived_cascade(
            event(), liquidations([]), [(15_000, 20_000)], 0
        )
        self.assertEqual(known.at[42], 0)
        for gap in [[], [(15_000, 17_500), (17_501, 20_000)], [(15_000, 19_999)]]:
            self.assertTrue(
                np.isnan(
                    venues.archived_cascade(event(), liquidations([]), gap, 0).at[42]
                )
            )
        with self.assertRaises(ValueError):
            venues.archived_cascade(event(), liquidations([]), [(0, 20_000)], -10)

    def test_replays_do_not_create_cascades(self):
        rows = [(15_010, "buy", 5, "a"), (15_010, "buy", 5, "a")]
        coverage = [(0, 30_000)]

        def measure(other):
            return venues.archived_cascade(
                event(), liquidations(rows + other), coverage, 0
            ).at[42]

        self.assertEqual(measure([]), 0)
        self.assertEqual(measure([(20_001, "buy", 8, "a")]), 0)
        self.assertTrue(np.isnan(measure([(15_010, "buy", 8, "a")])))
        self.assertTrue(np.isnan(measure([(15_015, "buy", 8, None)])))
        self.assertTrue(np.isnan(measure([(15_015, "buy", 0, "b")])))

    def test_direct_heartbeat_gaps_and_future_record(self):
        beat = {"symbol": "BTC", "venue": "test", "kind": "heartbeat"}
        stream = [{**beat, "r": r, "t": r - 20} for r in range(15_000, 20_000, 1000)]
        stream.extend(
            {
                **beat,
                "r": r,
                "t": r - 20,
                "kind": "liquidation",
                "side": "sell",
                "usd": 5,
                "id": r,
            }
            for r in (19_010, 19_200, 20_000)
        )

        def score(data):
            return venues._direct_cascade(event(-1), data, "BTC").at[42]

        self.assertEqual(score(stream), 10.0)
        self.assertTrue(np.isnan(score(stream[1:])))
        self.assertTrue(np.isnan(score(stream[:2] + stream[3:])))
        self.assertTrue(
            np.isnan(
                score(stream[:3] + [{**beat, "r": 17_500, "kind": "gap"}] + stream[3:])
            )
        )
        with self.assertRaises(ValueError):
            score([{**stream[0], "symbol": "ETH"}])
