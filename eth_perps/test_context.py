"""Causal paper comparisons with deterministic prices and venue terms."""

import math
import statistics
import unittest
from unittest.mock import patch

from eth_perps import bars, context, paths, ranking, selection, study, suite
from eth_perps.test_market import START
from eth_perps.test_paths import day, terms
from eth_perps.test_ranking import fixture


def rising(i):
    return day(i, i + 100, i + 99, i + 101)


class ContextTests(unittest.TestCase):
    def test_direction_and_volatility_use_only_completed_signal_prefix(self):
        rows = [rising(i) for i in range(80)]
        frames = context.frames(rows, rows, bars.DAY, False)
        self.assertIsNone(frames[46].shape)
        self.assertEqual(frames[47].shape, "trend_up")
        self.assertIsNone(frames[24].ratio)
        returns = [math.log(rows[i].close / rows[i - 1].close) for i in range(40, 65)]
        self.assertAlmostEqual(
            frames[64].ratio,
            statistics.pstdev(returns[-5:]) / statistics.pstdev(returns[:-5]),
        )
        changed = rows[:65] + [day(65, 50, 49, 200)]
        self.assertEqual(
            context.frames(changed, changed, bars.DAY, False)[:65], frames[:65]
        )

    def test_bitcoin_return_ends_a_full_bar_before_signal(self):
        rows = [rising(i) for i in range(70)]
        # At t, the last closed BTC bar has reversed. Use t-2 to t-1.
        btc = rows[-3:-1] + [day(69)]
        frame = context.frames(rows, btc, bars.DAY, False)[-1]
        self.assertTrue(frame.filters(1)["btc"])
        self.assertFalse(frame.filters(-1)["btc"])
        for partial in (btc[:1] + btc[2:], btc[1:], [], [day(67), day(68)]):
            f = context.frames(rows, partial, bars.DAY, False)[-1]
            self.assertFalse(f.filters(1)["btc"] or f.filters(-1)["btc"])
        self.assertTrue(context.frames(rows, [], bars.DAY, True)[-1].filters(-1)["btc"])

    def test_gaps_restart_warmup_and_zero_variance_cannot_set_brackets(self):
        rows = [rising(i) for i in range(100) if i != 50]
        frames = context.frames(rows, [], bars.DAY, False)
        self.assertIsNone(frames[50].ratio)
        self.assertIsNone(frames[96].shape)
        self.assertEqual(frames[97].shape, "trend_up")
        cold = context.compare(
            frames[:97], [49, 95], "long", lambda s, _: (0, len(s), 0)
        )
        self.assertTrue(all(not r["passes"] for r in cold.values()))
        self.assertEqual(cold["original"]["trades"], 1)
        flat = context.frames([day(i) for i in range(50)], [], bars.DAY, False)
        self.assertIsNone(flat[-1].ratio)
        self.assertIsNone(flat[-1].scale())

    def test_two_of_three_and_directional_geometry(self):
        for name in ("bowl", "trend_up", "v_rebound"):
            frame = context.Frame(name, 1.5, -1, False)
            self.assertTrue(frame.filters(1)["consensus"])
            self.assertTrue(frame.filters(-1)["consensus"])
            self.assertFalse(frame.filters(-1)["shape"])
        for name in ("cap", "trend_down", "inverted_v"):
            frame = context.Frame(name, 1.51, -1, False)
            self.assertFalse(frame.filters(1)["consensus"])
            self.assertTrue(frame.filters(-1)["consensus"])
        for name in ("compression", "range"):
            frame = context.Frame(name, 0.25, None, False)
            for sign in (1, -1):
                self.assertTrue(frame.filters(sign)["consensus"])

    def test_replay_selects_combinations_on_signal_closes_and_scales_once(self):
        frames = [context.Frame(None, 1, 1, False)] * 47 + [
            context.Frame("bowl", 2, 1, False),
            context.Frame("range", 0.2, -1, False),
            context.Frame("cap", 1, 1, False),
            context.Frame("cap", 0.7, 1, False),
        ]
        values = {48: 5, 49: -2, 50: -1}

        def replay(starts, scales):
            if scales is not None:
                self.assertEqual(scales, {48: 1.5, 49: 0.5, 50: 1})
            return sum(values[i] for i in starts), len(starts), int(48 in starts)

        result = context.compare(frames, [47, 48, 49, 50, 51], "long", replay)
        self.assertEqual(result["original"]["net"], 2)
        self.assertEqual(result["consensus"]["net"], 2)
        self.assertEqual(result["adaptive"]["source"], "shape+btc")
        self.assertEqual(result["adaptive"]["net"], 5)
        self.assertFalse(result["adaptive"]["passes"])
        self.assertEqual(result["vol_exits"]["scale"], 0.7)

    def test_exit_experiment_scales_both_distances_with_venue_costs(self):
        rows = [day(0), day(1, low=99, high=104), day(2, low=97, high=102)]
        path = paths.Replay(rows, terms())
        rule = (0.04, 0.06, 3, False)
        full = study._slice(path, 1, [1, 2], [], rule, 0, 3)
        self.assertFalse(full)
        scaled = study._slice(path, 1, [1, 2], [], rule, 0, 3, scales={1: 0.5, 2: 0.5})
        self.assertEqual([t[3] for t in scaled], ["target", "stop"])
        for i, result in enumerate(scaled, 1):
            self.assertEqual(result, path.trade(1, i, 0.02, 0.03, 3))
        self.assertLess(scaled[0][1], 3)
        self.assertLess(scaled[1][1], -2)

    def test_daily_study_preserves_plan_and_unmatched_history(self):
        rows = [day(i, high=130) for i in range(120)]
        data = {"ZEC": rows, "BTC": [rising(i) for i in range(120)]}
        catalog = {
            name: {"title": name, "rule": "test", "target": [i % 2 for i in range(120)]}
            for name in ("a", "b")
        }
        with patch.object(suite, "collect", return_value=catalog):
            original = suite.measure("ZEC", data, terms())
            compared = suite.measure("ZEC", data, terms(), contexts=True)
        variants = compared["strategies"][0].pop("variants")
        self.assertIn("Prior BTC up", compared.pop("context"))
        self.assertEqual(original, compared)
        self.assertEqual(variants["adaptive"]["source"], "original")
        self.assertEqual(variants["original"]["trades"], 36)
        self.assertEqual(variants["original"]["net"], variants["btc"]["net"])
        self.assertGreater(original["strategies"][0]["best"]["history"]["n"], 36)

    def test_cache_is_scoped_to_context_mode(self):
        data = {s: [day(0)] for s in ranking.SYMBOLS + bars.PEERS}
        quotes = {s: fixture(s)[3] for s in ranking.SYMBOLS}
        with (
            patch.object(selection, "_last", None),
            patch.object(selection.time, "time", return_value=START),
            patch.object(suite, "measure", side_effect=lambda *a, **kw: kw) as measure,
        ):
            selection._studies(data, quotes)
            for _ in range(2):
                results = selection._studies(data, quotes, contexts=True)
                self.assertTrue(results["ZEC"]["contexts"])
            self.assertEqual(measure.call_count, len(ranking.SYMBOLS) * 2)
