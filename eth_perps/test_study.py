"""Paper profitability and entry selection regression tests."""

import unittest
from unittest.mock import patch

from eth_perps import bars, ranking, selection, signals, study, suite
from eth_perps.test_paths import day, terms
from eth_perps.test_ranking import fixture


def example(name="core.example", profit=100, active=True):
    later = {"n": 4, "net": 12, "stress": 6}
    plan = {
        "side": "long",
        "entry": study.ENTRIES[2],
        "stop": 0.015,
        "target": 0.03,
        "days": 3,
        "on_flat": True,
        "active": active,
        "evidence": signals._summary([(5, 3)] * 30),
        "train": {"net": profit, "stress": 20, "drawdown": 1},
        "history": {"n": 30, "net": profit, "stress": 19, "drawdown": 1},
        "validation": later,
        "audit": later,
    }
    return {
        "id": name,
        "approved": True,
        "best": plan,
        "reason": "Passed",
    }


def result(*rows):
    return {
        "strategies": rows,
        "approved": [r["id"] for r in rows if r["approved"]],
        "unique": len(rows),
        "trials": 100,
    }


class StudyTests(unittest.TestCase):
    def test_no_same_bar_or_repeated_trigger(self):
        targets = [0] * 31 + [1, 1, 1, 0, 1]
        votes = [0] * 31 + [2, 3, 4, 4, 3]
        out = study.triggers(targets, 1, votes, [True] * len(targets))
        self.assertEqual(out, [[32, 36], [36], [33, 36], [34], [33, 36]])
        self.assertFalse(any(study.triggers(targets, -1, votes, [True] * len(targets))))

    def test_reversed_breakout_at_open(self):
        rows = [day(i) for i in range(34)]
        features = {1: ([4] * 34, [True] * 34, [101] * 34)}
        starts = study._starts(
            study.paths.Replay(rows, terms()), [1] * 34, features, 1, False
        )
        self.assertEqual(starts[0], [32])
        self.assertEqual(starts[4], [])

    def test_losing_final_window_does_not_veto_positive_total(self):
        n = 300
        target = [int(i % 2 == 1) for i in range(n)]
        catalog = {
            "a": {"title": "A", "rule": "odd", "target": target},
            "b": {"title": "B", "rule": "odd", "target": target},
            "c": {"title": "C", "rule": "no data", "reason": "unavailable"},
        }

        def run(win):
            rows = [
                day(i, high=130) if win or i < n * 0.8 else day(i, low=90)
                for i in range(n)
            ]
            with patch.object(
                ranking,
                "_strength",
                return_value={
                    "confirmations": 4,
                    "breakout_atr": 1,
                    "breakout_level": 90,
                },
            ):
                return study.evaluate("ZEC", rows, terms(), catalog)

        a, b = run(True), run(False)
        self.assertEqual(a["unique"], 1)
        self.assertEqual(a["strategies"][1]["alias"], "a")
        self.assertEqual(a["strategies"][0]["since"], day(n - 1).time)
        self.assertEqual(a["approved"], ["a"])
        self.assertEqual(b["approved"], ["a"])
        left, right = (x["strategies"][0]["best"] for x in (a, b))
        self.assertGreater(right["history"]["net"], 0)
        self.assertGreater(left["audit"]["net"], 0)
        self.assertLess(right["audit"]["net"], 0)
        self.assertEqual(selection.signal(a, terms())["plan"]["id"], "a")
        self.assertTrue(selection.signal(b, terms())["qualified"])

    def test_split_purges_open_position_and_end(self):
        path = study.paths.Replay([day(i) for i in range(8)], terms())
        rule = (0.04, 0.12, 4, False)
        self.assertFalse(study._slice(path, 1, [1], [None] * 9, rule, 0, 5))
        self.assertEqual(
            len(study._slice(path, 1, [1, 2, 7], [None] * 9, rule, 0, 8)), 1
        )

    def test_candidate_uses_history_and_current_signal_only(self):
        watch = example("inactive", 6000, False)
        a, b = example("alpha", 200), example("beta", 100)
        b["best"]["history"]["net"] = 5000
        b["best"]["train"]["net"] = -10
        b["best"]["audit"] = {"n": 0, "net": 0, "stress": 0}
        decision = selection.signal(result(watch, a, b), terms())
        self.assertEqual(decision["plan"]["id"], "beta")
        self.assertEqual(decision["plan"]["historical_net"], 5000)
        self.assertEqual(decision["study"]["historical"], "inactive")
        self.assertFalse(selection.signal(result(watch), terms())["qualified"])
        self.assertNotIn("training_net", decision["plan"])

    def test_no_profitable_closes_cannot_enter_even_with_stale_approval(self):
        for count, net in (
            (0, 12),
            (1, 0),
            (1, -1),
            (1, float("nan")),
            (2, float("inf")),
        ):
            row = example()
            row["best"]["history"].update(n=count, net=net)
            self.assertFalse(selection.signal(result(row), terms())["qualified"])

    def test_loss_and_incomplete_trade_have_no_approval(self):
        n = 120
        rows = [day(i, low=92) for i in range(n)]
        defs = {
            name: {
                "title": name,
                "rule": "one long",
                "target": [int(i == start) for i in range(n)],
            }
            for name, start in (("loss", 80), ("pending", n - 1))
        }
        measured = study.evaluate("ZEC", rows, terms(), defs)
        loss, pending = measured["strategies"]
        self.assertLess(loss["best"]["history"]["net"], 0)
        self.assertIsNone(pending["best"])
        self.assertEqual(measured["approved"], [])
        self.assertFalse(selection.signal(measured, terms())["qualified"])

    def test_single_profitable_trade_approves_even_when_cost_stress_loses(self):
        n = 150
        rows = [day(i, high=101.8) for i in range(n)]
        # A single late signal, one 1.8% up move then a signal exit.
        rows[125] = day(125, 101.8, 101.8, 101.8)
        target = [int(i in (123, n - 1)) for i in range(n)]
        catalog = {"a": {"title": "A", "rule": "one trade", "target": target}}
        measured = study.evaluate("ZEC", rows, terms(), catalog)
        self.assertEqual(measured["approved"], ["a"])
        best = measured["strategies"][0]["best"]
        self.assertEqual(best["entry"], study.ENTRIES[0])
        self.assertEqual(best["history"]["n"], 1)
        self.assertEqual(best["train"]["n"], 0)
        self.assertGreater(best["history"]["net"], 0)
        self.assertLess(best["history"]["stress"], 0)
        self.assertIsNone(best["evidence"]["stress_se"])
        self.assertTrue(selection.signal(measured, terms())["qualified"])

    def test_votes_apply_only_to_the_specific_entry_condition(self):
        from eth_perps.test_market import START

        _, rows, _, snap = fixture("BTC", side="short", volume=5)
        a = example()
        a["best"]["evidence"] = signals._summary([(1, -1)])
        with patch.object(selection.time, "time", return_value=START):
            for k in (1, 2, 3, 4, 0):
                a["best"]["entry"] = study.ENTRIES[k]
                signal = selection.signal(result(a), snap, rows)
                self.assertEqual(signal["qualified"], k == 0)
        _, rows, _, snap = fixture("BTC", volume=5)
        with patch.object(selection.time, "time", return_value=START):
            a["best"]["entry"] = study.ENTRIES[3]
            self.assertFalse(selection.signal(result(a), snap, rows)["qualified"])
            a["best"]["entry"] = study.ENTRIES[2]
            self.assertTrue(selection.signal(result(a), snap, rows)["qualified"])

    def test_one_unavailable_peer_blocks_all_new_entries(self):
        with patch.object(suite, "measure") as measure:
            partial = {s: [day(1)] for s in ranking.SYMBOLS + bars.PEERS[:-1]}
            self.assertFalse(selection._studies(partial))
            measure.assert_not_called()

    def test_change_in_terms_only_reprices_affected_coin(self):
        from eth_perps.test_market import START

        data = {s: [day(0)] for s in ranking.SYMBOLS + bars.PEERS}
        quotes = {s: fixture(s)[3] for s in ranking.SYMBOLS}
        with (
            patch.object(selection, "_last", None),
            patch.object(selection.time, "time", return_value=START),
            patch.object(suite, "quotes", return_value=quotes),
            patch.object(suite, "measure", side_effect=lambda *args: {}) as price,
        ):
            selection._studies(data)
            self.assertEqual(price.call_count, 8)
            quotes["HYPE"]["price"] *= 1.01
            selection._studies(data)
            self.assertEqual(price.call_count, 8)
            quotes["HYPE"]["funding_bps"] += 0.2
            selection._studies(data)
            self.assertEqual(price.call_count, 9)
            self.assertEqual(price.call_args.args[0], "HYPE")

    def test_reverse_at_mark_allows_lower_ranked_nonbreakout(self):
        from eth_perps.test_market import START

        _, rows, _, q = fixture("ZEC", distance=0.5)
        q["price"] = rows[-1].close - 1
        first = example("rotation.breakout", 200)
        second = example("core.macd", 150)
        with patch.object(selection.time, "time", return_value=START):
            out = selection.signal(result(first, second), q, rows)
        self.assertEqual(out["plan"]["id"], "core.macd")

    def test_funding_revision_reprices_before_final_quote(self):
        from eth_perps.test_market import START

        data = {s: [day(0)] for s in ranking.SYMBOLS + bars.PEERS}
        original = {s: fixture(s)[3] for s in ranking.SYMBOLS}
        changed = {**original, "JUP": dict(original["JUP"], funding_bps=0.5)}
        for final, available in ((changed, True), (original, False)):
            with (
                patch.object(selection, "_last", None),
                patch.object(selection.time, "time", return_value=START),
                patch.object(suite, "history", return_value=data),
                patch.object(suite, "quotes", side_effect=[original, changed, final]),
                patch.object(
                    suite, "measure", side_effect=lambda *args: result()
                ) as price,
            ):
                _, _, decisions = selection.panel()
                self.assertEqual(price.call_count, 9)
                self.assertEqual("JUP" in decisions, available)

    def test_breakout_direction_available_before_original_study_boundary(self):
        rows = [day(i, 100 + i, 99 + i, 100 + i) for i in range(180)]
        directions = []
        signals.evaluate(
            "ZEC", rows, taker_bps=3.5, funding_bps=0, directions=directions
        )
        self.assertEqual(len(directions), len(rows))
        self.assertTrue(all(v == 1 for v in directions[119:]))
        self.assertFalse(any(directions[:100]))

    def test_negative_or_wrongly_sized_plans_cannot_be_restored(self):
        p = selection.signal(result(example()), terms())["plan"]
        for changes in (
            {"stop": 0.2},
            {"days": 30},
            {"side": "short"},
            {"historical_net": -1},
            {"historical_net": float("inf")},
            {"training_net": 5},
            {"on_flat": 1},
        ):
            self.assertFalse(selection.valid_plan({**p, **changes}, "long"))

    def test_held_rule_loses_permission_on_first_cash_close(self):
        data = {s: [day(1)] for s in ranking.SYMBOLS + bars.PEERS}
        p = {
            "symbol": "ZEC",
            "opened": bars.START,
            "side": "long",
            "plan": selection.signal(result(example()), terms())["plan"],
        }
        with (
            patch.object(suite, "history", return_value=data),
            patch.object(suite, "collect") as collect,
        ):
            collect.return_value = {p["plan"]["id"]: {"target": [0]}}
            self.assertTrue(selection.lost_signal(p, bars.CUT))
            data["ZEC"] = [day(1), day(2), day(3)]
            collect.return_value = {p["plan"]["id"]: {"target": [1, 0, 1]}}
            self.assertTrue(selection.lost_signal(p, bars.CUT))
            p["opened"] = data["ZEC"][2].time
            self.assertFalse(selection.lost_signal(p, bars.CUT))
            collect.return_value = {}
            with self.assertRaises(ValueError):
                selection.lost_signal(p, bars.CUT)

    def test_complete_market_ranking_by_qualified_net(self):
        from eth_perps.test_market import START

        candidates = []
        for symbol in ranking.SYMBOLS:
            _, rows, _, q = fixture(symbol, distance=2 if symbol == "ETH" else 0.5)
            signal = selection.signal(
                result(example(profit=200 if symbol == "NEAR" else 100)), q
            )
            candidates.append(
                ranking.assess(
                    symbol,
                    rows,
                    dict(signal, symbol=symbol, time=rows[-1].time),
                    q,
                    START,
                )
            )
        self.assertEqual(ranking.choose(candidates)[0]["symbol"], "NEAR")
        # A tie between two approved markets must not discard both signals.
        for row in candidates:
            row["plan"]["historical_net"] = 100
            row["breakout_atr"] = 1
            row["confirmations"] = 3
        for panel in (candidates, candidates[::-1]):
            self.assertEqual(ranking.choose(panel)[0]["symbol"], max(ranking.SYMBOLS))
