"""Offline examples for receipt-time depth and trade-flow signals."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from research.jump_reversal import micro

RECEIVED = 100_000


def depth(received=RECEIVED):
    # A baseline of 10 asks drops to 2 and recovers to 7. Bids stay level.
    return [
        {"r": received + offset, "bid": 99.99, "ask": 100.01, "ask5": size, "bid5": 10}
        for offset, size in zip(
            range(-4500, 3000, 1000), [12, 10, 10, 8, 2, 4, 6, 7], strict=True
        )
    ]


def trades(received=RECEIVED):
    # First row is the prior continuity witness. Buy pressure is $300 in the
    # early window, then $100 in the late window, over $600 total turnover.
    return [
        {
            "r": received + offset,
            "t": received + offset - 15,
            "price": 100,
            "size": size,
            "tradeId": i,
            "side": side,
        }
        for i, (offset, side, size) in enumerate(
            [
                (-2000, "buy", 100),
                (-1000, "sell", 4),
                (999, "buy", 1),
                (2200, "sell", 1),
            ],
            start=1,
        )
    ]


def run_scores(books, prints, events=None):
    if events is None:
        events = pd.DataFrame(
            {"received": [RECEIVED], "decision": [RECEIVED + 3000], "sign": [1]}
        )
    streams = {"coinbase-depth": books, "coinbase-trades": prints}
    with patch.object(
        micro, "records", side_effect=lambda _, __, name, ___: iter(streams[name])
    ):
        return micro.features(Path("."), "BTC", events, "20261220T07")


class MicrostructureTests(unittest.TestCase):
    def test_refill_and_maker_sign(self):
        scores = run_scores(depth(), trades()).iloc[0]
        self.assertAlmostEqual(scores.refill, 0.5)
        self.assertAlmostEqual(scores.exhaustion, 1 / 3)

    def test_equivalent_dip(self):
        books = depth()
        for row in books:
            row["ask5"], row["bid5"] = row["bid5"], row["ask5"]
        prints = trades()
        for row in prints:
            row["side"] = "buy" if row["side"] == "sell" else "sell"
        events = pd.DataFrame(
            {"received": [RECEIVED], "decision": [RECEIVED + 3000], "sign": [-1]}
        )
        pd.testing.assert_frame_equal(
            run_scores(books, prints, events), run_scores(depth(), trades())
        )

    def test_no_depletion_or_no_slowdown_is_zero(self):
        flat = [dict(row, ask5=10) for row in depth()]
        prints = trades()
        prints[-1]["size"] = 5
        scores = run_scores(flat, prints).iloc[0]
        self.assertEqual(scores.refill, 0)
        self.assertEqual(scores.exhaustion, 0)

    def test_refill_is_capped_by_depletion(self):
        books = depth()
        books[-1]["ask5"] = 80
        self.assertAlmostEqual(run_scores(books, []).iloc[0].refill, 0.8)

    def test_missing_and_invalid_depth(self):
        for books in (
            [],
            depth()[:-2],
            depth()[:4] + depth()[5:],
            depth()[:1] + depth(),
            [dict(row, bid=101) for row in depth()],
            [dict(row, ask=102) for row in depth()],
            [dict(row, ask5=float("nan")) for row in depth()],
        ):
            with self.subTest(books=books):
                scores = run_scores(books, trades()).iloc[0]
                self.assertTrue(pd.isna(scores.refill))
                self.assertAlmostEqual(scores.exhaustion, 1 / 3)

    def test_unobserved_flow_is_missing(self):
        for prints in (
            [],
            trades()[1:],
            trades()[:-1],
            trades()[:2] + trades()[3:],
            [dict(trades()[0], r=RECEIVED - 32000, t=RECEIVED - 32010), *trades()[1:]],
            [*trades()[:-1], dict(trades()[-1], t=RECEIVED)],
            [*trades()[:-1], dict(trades()[-1], side=None)],
            [*trades()[:-1], dict(trades()[-1], price=-1)],
        ):
            with self.subTest(prints=prints):
                scores = run_scores(depth(), prints).iloc[0]
                self.assertTrue(pd.isna(scores.exhaustion))
                self.assertAlmostEqual(scores.refill, 0.5)

    def test_ignore_data_at_and_after_decision_even_when_published_earlier(self):
        expected = run_scores(depth(), trades())
        for delay in [3000, 3001, 4000]:
            future = dict(trades()[-1], r=RECEIVED + delay, tradeId=5, size=10000)
            extra = dict(depth()[-1], r=RECEIVED + delay, ask5=1)
            pd.testing.assert_frame_equal(
                run_scores([*depth(), extra], [*trades(), future]), expected
            )

    def test_publication_before_boundary_classified_by_receipt(self):
        prints = trades()
        # A $100 aggressive sell arrives at the second window's lower bound.
        prints[2].update(r=RECEIVED + 1000, t=RECEIVED + 984)
        self.assertAlmostEqual(run_scores([], prints).iloc[0].exhaustion, 4 / 6)

    def test_later_messages_cannot_establish_missing_coverage(self):
        later = RECEIVED + 3100
        books = [*depth()[:-2], dict(depth()[-1], r=later)]
        prints = [*trades()[:-1], dict(trades()[-1], r=later, t=later - 200)]
        self.assertTrue(run_scores(books, prints).isna().all().all())

    def test_out_of_order_receipts_rejected(self):
        with self.assertRaisesRegex(ValueError, "receipts out of order"):
            run_scores(depth()[::-1], trades())

    def test_input_order_and_index_preserved(self):
        events = pd.DataFrame(
            {
                "received": [160000, 100000, 100000],
                "decision": [163000, 103000, 103000],
                "sign": [-1, 1, -1],
            },
            index=[7, 4, 2],
        )
        scores = run_scores(depth() + depth(160000), trades() + trades(160000), events)
        self.assertEqual(list(scores.index), [7, 4, 2])
        self.assertEqual(list(scores.refill), [0, 0.5, 0])
        self.assertEqual(list(scores.exhaustion), [0, 1 / 3, 0])

    def test_wrong_decision_time_rejected(self):
        wrong = pd.DataFrame(
            {"received": [RECEIVED], "decision": [RECEIVED + 3500], "sign": [1]}
        )
        with self.assertRaisesRegex(ValueError, "three-second"):
            run_scores([], [], wrong)
