"""Small paired fixtures isolate timing and denominator assumptions."""

import unittest

import pandas as pd

from research.paper_validation import paired as p


def event(sec, at=1000, **updates):
    decision = at + 125 + 1000 * sec
    return dict(
        {
            "period": "historical",
            "symbol": "BTC",
            "at": at,
            "received": at + 125,
            "sign": 1,
            "bp": 4.2,
            "observation": sec,
            "decision": decision,
            "decision_at": decision - 1,
            "entry_at": decision + 2000,
            "eligible_close_at": decision + 17000,
            "close_at": decision + 19000,
            "remaining_sec": 1.2,
            "retracedBefore": False,
            "censored": False,
            "touch_even": True,
            "bust": 0,
            "early_bust": 0,
            "pred_early_bust": 0.2,
            "mean_early_bust": 0.35,
            "active_mean": 22,
            "active_median": 30,
            "pred_remaining_sec": 12,
            "mean_remaining_sec": 15,
            "withoutBest": -5,
            "pred_joint": -3,
            "net": 4.0,
            "net_fast": 6.0,
            "net_slip": -2.0,
            "net_slow": 0.0,
            **{"keep_" + name: name in ("all", "remaining_sec") for name in p.SCREENS},
        },
        **updates,
    )


class TestPaired(unittest.TestCase):
    def test_cutoff_and_exchange_rounding(self):
        at = pd.Series([p.CUT - 60_001, p.CUT - 60_000, p.CUT - 1, p.CUT])
        groups = p.fresh_windows(at)
        self.assertEqual([int(mask.sum()) for mask in groups.values()], [1, 2, 1])
        self.assertTrue((sum(groups.values()) == 1).all())
        self.assertTrue(groups["prospective"].iloc[-1])
        self.assertEqual(len(p.match([event(s, bp=3 - 1e-12) for s in (3, 6)])[0]), 1)

    def test_exact_key_and_missing_clock(self):
        a, b, audit = p.match(
            [
                event(3),
                event(6),
                event(3, 90000),
                event(6, 90000, sign=-1),
                event(6, 180000),
            ]
        )
        self.assertEqual([len(a), len(b)], [1, 1])
        self.assertEqual(audit["3"]["unmatched"], 1)
        self.assertEqual(audit["6"]["unmatched"], 2)
        for patch in (
            {"bp": 4.1},
            {"received": 1124, "decision": 7124, "decision_at": 7123},
        ):
            self.assertEqual(len(p.match([event(3), event(6, **patch)])[0]), 0)

    def test_bad_inputs_fail_closed(self):
        for bad in (
            {"decision_at": 4125},
            {"entry_at": 6124},
            {"close_at": 23124},
            {"keep_joint": True},
            {"pred_joint": float("nan")},
            {"bust": 1},
            {"retracedBefore": True},
            {"censored": True},
            {"keep_all": "True"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                p.match([event(3, **bad), event(6)])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            p.match([event(3), event(3), event(6)])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            p.report([event(3), event(6)])

    def test_outcome_never_selects_the_rule(self):
        a = pd.DataFrame([event(3)])
        # A mark received exactly on the clock has not been seen yet.
        b = pd.DataFrame(
            [
                event(
                    3, remaining_sec=0, net=-100, bust=1, early_bust=1, touch_even=False
                )
            ]
        )
        self.assertEqual(
            {k: v.tolist() for k, v in p.select(a).items()},
            {k: v.tolist() for k, v in p.select(b).items()},
        )
        self.assertEqual(p.clock(b)["hits_at_cutoff"], 1)
        self.assertTrue(p.select(b)["unresolved"].iloc[0])
        self.assertEqual(p.clock(b)["positive_wait_diagnostic"]["n"], 0)

    def test_exact_horizon_is_distinct_from_no_hit(self):
        d = pd.DataFrame(
            [
                event(3, remaining_sec=30),
                event(3, remaining_sec=30, censored=True),
                event(3, remaining_sec=0, retracedBefore=True),
            ]
        )
        summary = p.clock(d)
        self.assertEqual(summary["wait_unresolved"]["n"], 2)
        self.assertEqual(summary["wait_unresolved"]["capped_misses"], 1)
        self.assertEqual(summary["hits_at_cutoff"], 0)
        self.assertEqual(summary["wait_unresolved"]["pred_remaining_sec"]["mse"], 324)

    def test_missing_trades_and_outliers(self):
        df = pd.DataFrame(
            [
                event(3, net=n, keep_rank=i != 1)
                for i, n in enumerate([100, 20, -10, 40])
            ]
        )
        x = p.clock(df)["policies"]
        self.assertIsNone(x["joint"]["per_trade"])
        self.assertEqual(x["joint"]["per_signal"], 0)
        self.assertEqual(x["rank"]["per_signal"], 32.5)
        self.assertEqual(x["rank"]["without_two"], -10)
        self.assertEqual(x["all"]["without_two"], 5)

    def test_match_before_evaluating_differences(self):
        a, b, _ = p.match(
            [event(6, net=2), event(3), event(3, 90000), event(6, 90000, net=8)]
        )
        self.assertEqual(p.cohort(a, b)["six_minus_three"], 1)
        with self.assertRaisesRegex(ValueError, "Unmatched"):
            p.cohort(a, b.iloc[::-1])

    def test_block_weighting_and_determinism(self):
        at = pd.Series([5, 6, 7, 8, p.HOUR])
        delta = pd.Series([2] * 5)
        r = p.block_sensitivity(at, delta, 1)
        self.assertEqual(r, p.block_sensitivity(at, delta, 1))
        self.assertEqual(r["interval"], [2, 2])
        self.assertIsNone(p.block_sensitivity(at, delta, 4))
