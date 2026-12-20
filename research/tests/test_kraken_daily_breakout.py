"""Synthetic checks for the ETH/USD paper-only daily breakout replay."""

import unittest
from dataclasses import replace
from datetime import timedelta

from research.opportunities import kraken_daily_breakout as sim


def candle(index, o=10000, h=10100, low=9900, c=10000):
    return sim.Bar(sim.stamp(sim.START) + index * sim.DAY, o, h, low, c)


def run_trade(days, signals):
    rule = sim.Rule()
    return sim.simulate(
        days,
        {d.ts: [d] for d in days},
        signals,
        rule,
        end=sim.START + timedelta(days=len(days) - 1),
    )


class DailyBreakoutTests(unittest.TestCase):
    def test_closed_breakout_uses_only_prior_range(self):
        days = [candle(i) for i in range(99)] + [
            candle(99, 10000, 11000, 9900, 10900),
            candle(100),
        ]
        signals = sim.breakouts(days, sim.oscillator(days), 20)
        self.assertEqual(signals, [(99, 1)])
        days[-1] = candle(100, 5000, 6000, 4500, 5500)
        self.assertEqual(sim.breakouts(days, sim.oscillator(days), 20), signals)
        days[98] = candle(98, 10000, 10900)
        self.assertEqual(sim.breakouts(days, sim.oscillator(days), 20), [])

    def test_warmup_and_strict_tick_rounding(self):
        self.assertEqual(sim.oscillator([candle(i) for i in range(99)]), [0] * 99)
        self.assertEqual(sim.ticks(10150, 3), 305)
        self.assertAlmostEqual(sim.Rule().target, 18.4)

    def test_gap_into_entry_anchors_distances_to_signal(self):
        # A 3% stop is 300 cents from the fill even after a gap to $120.
        entry = candle(1, 12000, 12200, 11600, 11800)
        rows = run_trade([candle(0), entry, candle(2)], [(0, 1), (1, -1)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            (rows[0].price, rows[0].final, rows[0].reason), (12000, 11700, "stop")
        )

    def test_both_touched_and_gap(self):
        b = candle(1, 10000, 12000, 9600, 10000)
        self.assertEqual(sim.bracket(b, 1, 9700, 11840), ("stop", 9700))
        self.assertEqual(sim.bracket(b, -1, 10300, 9700), ("target", 9700))
        self.assertEqual(
            sim.bracket(candle(1, 9400, 10000, 9300, 9700), 1, 9700, 11840),
            ("stop_gap", 9400),
        )

    def test_time_exit_waits_for_next_open_and_blocks_exit_bar(self):
        days = [candle(i) for i in range(27)]
        rows = run_trade(days, [(0, 1), (2, 1), (25, -1)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            (rows[0].reason, rows[0].exit, rows[0].rolls), ("time", days[25].ts, 144)
        )
        r = sim.account(rows, sim.MODELS["kraken"])[0]
        self.assertAlmostEqual(r["fees"], 3.2)
        self.assertAlmostEqual(r["funding"], 7.25)
        self.assertAlmostEqual(r["slip"], 0.2)
        self.assertAlmostEqual(r["net"], -10.65)

    def test_cutoff_and_short_financing(self):
        bars = [candle(i) for i in range(4)]
        bars[-1] = candle(3, 10000, 13000, 9000, 12000)
        t = sim.simulate(
            bars,
            {d.ts: [d] for d in bars},
            [(0, -1)],
            sim.Rule(),
            end=sim.START + timedelta(days=1),
        )
        self.assertEqual((t[0].reason, t[0].rolls), ("open", 5))
        result, _ = sim.account(t, sim.MODELS["kraken"])
        self.assertEqual(result["closed"], 0)
        self.assertAlmostEqual(result["funding"], 0.24)
        self.assertAlmostEqual(result["fees"], 1.6)
        self.assertAlmostEqual(sim.account(t, sim.MODELS["pine"])[0]["net"], -0.97434)

    def test_sell_target_can_be_maker_and_short_stop_is_taker(self):
        t = run_trade([candle(0), candle(1, 10000, 11900, 9900, 11000)], [(0, 1)])
        stats, _ = sim.account(t, sim.MODELS["resting_target"])
        self.assertAlmostEqual(stats["fees"], 1.6 + 236.8 * 0.004)
        short = run_trade([candle(0), candle(1, 10000, 10400, 9900, 10100)], [(0, -1)])
        self.assertAlmostEqual(
            sim.account(short, sim.MODELS["resting_target"])[0]["fees"], 406 * 0.008
        )

    def test_prior_volume_only_and_expiry(self):
        t = run_trade([candle(0), candle(1, 10000, 10100, 9600, 9700)], [(0, 1)])[0]
        trials = [
            replace(t, entry=t.entry + i * sim.DAY, exit=t.exit + i * sim.DAY)
            for i in (0, 1, 33)
        ]
        _, rows = sim.account(trials, sim.MODELS["kraken"], order=1400, initial=2500)
        self.assertEqual(
            [(r["entry_tier"], r["exit_tier"]) for r in rows], [(1, 1), (2, 2), (1, 1)]
        )

    def test_four_hour_trigger_and_missing_slot(self):
        a = candle(0)
        b = candle(1, 10000, 10100, 9600, 9700)
        sub = [candle(1), b._replace(ts=b.ts + sim.SLOT * 2)]
        t = sim.simulate([a, b], {b.ts: sub}, [(0, 1)], sim.Rule())[0]
        self.assertEqual((t.final, t.rolls, t.missing_slots), (9700, 2, 1))

    def test_missing_or_different_data_fails(self):
        with self.assertRaises(ValueError):
            sim.merge({1: candle(1)}, {1: candle(2)})
        with self.assertRaises(ValueError):
            sim.compress([candle(1), candle(1)], sim.DAY)
        with self.assertRaises(ValueError):
            sim.cents("0.001")
