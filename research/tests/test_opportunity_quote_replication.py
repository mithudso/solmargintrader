import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import quote_replication as study

S = study.SECOND


def quotes(seconds):
    t = np.array(seconds) * S
    return pd.DataFrame(
        {
            "local_timestamp": t,
            "timestamp": t,
            "bid_price": 99.0,
            "ask_price": 101.0,
            "bid_amount": 1.0,
            "ask_amount": 1.0,
        }
    )


class QuoteReplicationTest(unittest.TestCase):
    def test_frozen_scope(self):
        keys = list(study.inventory())
        self.assertEqual(len(set(keys)), 180)
        self.assertEqual(len(set(study.funding_keys())), 72)
        self.assertEqual(sum("/trades/" in k for k in keys), 36)
        self.assertTrue(all("/01/" in k and "2026" not in k for k in keys))

    def test_archive_rejects_revisions_or_wrong_market_or_receipt_order(self):
        key = "coinbase/quotes/2023/01/01/ZEC-USD.csv.gz"
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(study, "CACHE", Path(tmp)),
        ):
            path = Path(tmp) / "tardis" / key
            path.parent.mkdir(parents=True)
            for symbol, seq in [
                ("ZEC-USD", [4, 3]),
                ("SOL-USD", [1, 2]),
                ("ZEC-USD", [0, 86400]),
            ]:
                quotes(seq).assign(symbol=symbol, exchange="coinbase").to_csv(
                    path, index=False
                )
                with self.assertRaisesRegex(ValueError, "revised"):
                    study.tape(key, "0" * 64, 0)
                with self.assertRaisesRegex(ValueError, "receipt"):
                    study.tape(key, hashlib.sha256(path.read_bytes()).hexdigest(), 0)

    def test_never_use_future_receipt_or_reuse_old_valid_quote(self):
        q = quotes([1, 2, 2, 3, 4, 5, 6])
        q.loc[1, "bid_price"] = 98
        q.loc[3, "bid_price"] = 102
        q.loc[4, "timestamp"] = 5 * S
        q.loc[5, "ask_amount"] = 0
        q.loc[6, "timestamp"] = 2 * S
        bid = study.touch(q, np.arange(7) * S)[:, 0]
        np.testing.assert_equal(bid, [np.nan, 99, 99, np.nan, np.nan, np.nan, np.nan])

    def test_signed_trade_interval_and_unknown_side(self):
        t = np.array([0, 1, 5, 6, 11]) * S
        trades = pd.DataFrame(
            {
                "timestamp": t,
                "local_timestamp": t,
                "amount": [10, 3, 1, 1, 1],
                "side": ["sell", "buy", "sell", "unknown", "sell"],
            }
        )
        np.testing.assert_allclose(
            study.signed_volume(trades, np.array([5, 6, 11, 16]) * S),
            [0.5, np.nan, -1.0, 0.0],
        )

    def test_no_double_cross_charge_and_fee_denominators(self):
        q = quotes(range(32))
        f = study.paths(q, np.array([0]), 1, 30, [])
        for futures in (False, True):
            result = study.summarize(f, [90], futures=futures)
            self.assertEqual(result["paired"], 1)
            self.assertEqual(result["continuous_pairs"], 1)
            self.assertAlmostEqual(result["break_even_fee_bp"], -100.0)
            expected = (99 * 0.991 - 101 * 1.009) / (101 if futures else 101 * 1.009)
            self.assertAlmostEqual(
                result["fees_bp"]["90"]["paired_mean_bp"], expected * 10000, places=5
            )

    def test_gap_sensitivity_and_missing_exit_accounting(self):
        q = quotes([5, 6, 36, 45, 46, 85, 86])
        q.loc[6, "ask_amount"] = 0.0999
        f = study.paths(q, np.array([5, 45, 85]) * S, 1, 30, [])
        result = study.summarize(f, [0])
        self.assertEqual(
            (result["entries"], result["paired"], result["unresolved"]), (2, 1, 1)
        )
        self.assertEqual(result["continuous_pairs"], 0)
        self.assertIsNone(result["fees_bp"]["0"]["continuous_mean_bp"])
        self.assertAlmostEqual(
            result["fees_bp"]["0"]["adverse_per_slot_bp"],
            (99 / 101 - 2) * 10000 / 3,
            places=5,
        )

    def test_funding_boundaries_inclusive(self):
        for tick in (5, 6, 20, 36, 37):
            f = study.paths(
                quotes([5, 6, 36]), np.array([5]) * S, 1, 30, np.array([tick * S])
            )
            result = study.summarize(f, [5], futures=True)
            overlap = 6 <= tick <= 36
            self.assertEqual(result["funding_overlaps"], int(overlap))
            self.assertEqual(result["paired"], int(not overlap))
            if overlap:
                self.assertEqual(
                    result["fees_bp"]["5"]["adverse_per_slot_bp"], -10000.0
                )

    def test_train_only_on_earliest_dates(self):
        x = pd.DataFrame(np.eye(3), columns=["imbalance", "change", "trades"])
        d = pd.concat(
            [
                x.assign(year=y, date=y, move=[1, 2, y - 2020])
                for y in [2023, 2024, 2025]
            ]
        )
        result = study.forecasts(d.reset_index(drop=True))
        self.assertEqual(result["train"], 3)
        self.assertEqual(
            result["years"]["2025"]["imbalance+change+trades"]["beta"], [1, 2, 3]
        )
        with self.assertRaisesRegex(ValueError, "unidentified"):
            study.forecasts(d.assign(trades=0))

    def test_change_and_future_label_are_disjoint(self):
        trades = pd.DataFrame(
            {"timestamp": [0], "local_timestamp": [0], "side": ["buy"], "amount": [1]}
        )
        q = quotes([0, 5, 35])
        q.loc[1, "bid_amount"] = 3.0
        q.loc[2, "bid_price"] = 100.0
        a = study.movements(q, trades, np.array([5 * S]))
        self.assertAlmostEqual(a.change.iloc[0], 2 / 6)
        self.assertAlmostEqual(a.imbalance.iloc[0], 0.5)
        self.assertAlmostEqual(a.move.iloc[0], 50.0)

    def test_minimum_on_both_legs_keeps_unresolved_in_denominator(self):
        f = study.paths(quotes(range(32)), np.array([0]), 1, 30, [])
        # Ask 101, bid 99. A 0.01 unit order clears $1 only on entry.
        low = study.summarize(f, [90], 0.01, minimum=1)
        self.assertEqual((low["entries"], low["paired"], low["unresolved"]), (1, 0, 1))
        self.assertEqual(study.summarize(f, [90], 0.01, minimum=5)["entries"], 0)
        self.assertEqual(study.summarize(f, [90], 0.1, minimum=5)["paired"], 1)
