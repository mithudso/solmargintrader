"""Network-free tests for the conditional inversion experiment."""

import hashlib
import json
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from research.opportunities import inversion_study as study
from research.opportunities import regime_inversion as sim


def bars(values):
    index = pd.date_range("2022-01-01", periods=len(values), tz="UTC")
    return pd.DataFrame(
        {
            **dict.fromkeys(
                ("open", "high", "low", "close"), np.asarray(values, float)
            ),
            "volume": 10.0,
        },
        index=index,
    )


def states(frame, side=-1):
    return pd.DataFrame({"regime": side, "gap": side}, index=frame.index)


class TrendAndSignals(unittest.TestCase):
    def test_warmup_and_symmetric_trends(self):
        for side in (1, -1):
            prices = bars(500 + side * np.arange(240)).close
            market = sim.regimes(prices)
            self.assertTrue(market.regime.iloc[:219].isna().all())
            self.assertTrue((market.regime.iloc[219:] == side).all())
            self.assertTrue((market.gap.iloc[199:] == side).all())

    def test_seven_consecutive_and_slope_required(self):
        prices = bars(1 + np.arange(240)).close
        prices.iloc[220] = 40
        market = sim.regimes(prices)
        self.assertEqual(market.gap.iloc[220], -1)
        self.assertEqual(market.regime.iloc[220:228].tolist(), [0] * 7 + [1])
        # Seven closes above the average while the average still falls.
        prices = bars([300] * 220 + [200] * 13 + [298] * 7).close
        self.assertEqual(sim.regimes(prices).iloc[-1].tolist(), [0, 1])
        self.assertEqual(sim.regimes(prices * 0 + 5).iloc[-1].tolist(), [0, 0])

    def test_invalid_btc_data(self):
        prices = bars([20, 25, 30]).close
        for bad in (
            prices.iloc[::2],
            prices.tz_localize(None),
            prices * np.nan,
            -prices,
        ):
            with self.assertRaises(ValueError):
                sim.regimes(bad)

    def test_signal_and_regime_prefixes_survive_future_moves(self):
        frame = bars(100 + np.sin(np.arange(310)))
        frame.iloc[270:, :4] *= 0.55
        before = frame.iloc[:280]
        pd.testing.assert_frame_equal(
            sim.signals(frame).iloc[:280], sim.signals(before)
        )
        pd.testing.assert_frame_equal(
            sim.regimes(frame.close).iloc[:280], sim.regimes(before.close)
        )

    def test_touch_can_differ_from_close_and_registry_replay_agrees(self):
        frame = bars(300 - np.arange(140))
        frame.iloc[120, frame.columns.get_loc("low")] = 120
        frame.iloc[130:, :4] -= 50
        target = sim.signals(frame, check=True)
        self.assertFalse(target.joint.iloc[:120].any())
        self.assertTrue(target.joint.iloc[120])
        self.assertFalse(target.close_below.iloc[120])
        self.assertTrue(target.close_below.iloc[130])
        self.assertEqual(
            target.rsi.iloc[120:128].tolist(),
            [True] * 3 + [False] + [True] * 3 + [False],
        )

    def test_zero_width_band_rejected(self):
        with self.assertRaisesRegex(ValueError, "flat"):
            sim.signals(bars([100] * 125))

    def test_native_parity_guard(self):
        frame = bars(300 - np.arange(130))
        with (
            patch.object(
                sim, "target", return_value=pd.Series(False, index=frame.index)
            ),
            self.assertRaisesRegex(ValueError, "rsi differs"),
        ):
            sim.signals(frame, check=True)

    def test_hurst_branches_and_ambiguous_band(self):
        for value, branch in (
            (0.44, "oversold"),
            (0.56, "trend"),
            (0.45, None),
            (0.55, None),
        ):
            with patch.object(
                sim.indicators, "hurst_from_variance_ratio", return_value=value
            ):
                x = np.arange(1.0, 280.0)
                if branch:
                    self.assertEqual(sim.hurst_branch(x), branch)
                else:
                    with self.assertRaises(ValueError):
                        sim.hurst_branch(x)


class Execution(unittest.TestCase):
    def setUp(self):
        self.frame = bars([45, 100, 80, 90, 110, 100, 105, 95])
        self.event = sim.Event(0, 3, -1, -1)

    def test_latch_direction_and_abstention(self):
        active = pd.Series([1, 1, 1, 0, 1, 1, 1, 0], index=self.frame.index)
        market = states(self.frame, [-1, 1, 1, 1, 0, 1, 1, 1])
        spells = sim.events(active, market)
        self.assertEqual(spells, [self.event, sim.Event(4, 7, 0, 0)])
        _, trades = sim.replay(self.frame, spells, "regime")
        self.assertEqual([t["side"] for t in trades], [-1])
        _, other = sim.replay(self.frame, spells, "sideways_long")
        self.assertEqual([t["decision"] for t in other], ["2022-01-05"])
        self.assertTrue(other[0]["forced_end"])

    def test_policies_distinguish_gap_and_sustained_trend(self):
        mixed = sim.Event(0, 1, 0, -1)
        self.assertEqual(
            [mixed.side(p) for p in sim.POLICIES], [0, 1, -1, 0, 0, 0, -1, 0, 1]
        )
        bull = sim.Event(0, 1, 1, 1)
        self.assertEqual(
            [bull.side(p) for p in sim.POLICIES], [0, 1, -1, 1, 1, 0, 1, -1, 0]
        )

    def test_long_fees_and_flat_after_exit(self):
        wealth, trades = sim.replay(self.frame, [self.event], "follow")
        final = 1.10 * (1 - 0.0082) / (1 + 0.0082)
        np.testing.assert_allclose(
            wealth, [1, 1 / 1.0082, 0.8 / 1.0082, 0.9 / 1.0082] + [final] * 4
        )
        self.assertAlmostEqual(trades[0]["net"], final - 1)
        self.assertEqual(trades[0]["days"], 3)
        self.assertFalse(trades[0]["forced_end"])

    def test_short_fixed_notional_and_cover_cost(self):
        wealth, trades = sim.replay(self.frame, [self.event], "regime")
        self.assertAlmostEqual(wealth[1], 1 - 0.0082 - 0.0002)
        self.assertAlmostEqual(wealth[2], 1.2 - 0.0082 - 7 * 0.0002)
        self.assertAlmostEqual(wealth[-1], 0.9 - 2.1 * 0.0082 - 19 * 0.0002)
        self.assertAlmostEqual(trades[0]["net"], wealth[-1] - 1)
        self.assertEqual(sim.summary(wealth, trades)["without_best"], 0)

    def test_lag_moves_both_fills(self):
        wealth, trades = sim.replay(
            self.frame, [self.event], "follow", sim.Costs(0, 0, 2)
        )
        self.assertEqual(wealth[-1], 100 / 80)
        self.assertEqual(
            (trades[0]["entry"], trades[0]["end"]), ("2022-01-03", "2022-01-06")
        )

    def test_no_terminal_round_trip(self):
        final = sim.Event(6, 8, -1, -1)
        wealth, trades = sim.replay(self.frame, [final], "regime")
        np.testing.assert_array_equal(wealth, np.ones(len(self.frame)))
        self.assertFalse(trades)

    def test_high_during_trade_exhausts_capital_and_stops_reentry(self):
        self.frame.iloc[2, 1] = 200
        wealth, trades = sim.replay(
            self.frame, [self.event, sim.Event(4, 6, 1, 1)], "regime"
        )
        self.assertEqual(len(trades), 1)
        self.assertTrue(trades[0]["exhausted"])
        np.testing.assert_array_equal(wealth[2:], np.zeros(6))
        self.assertIsNone(sim.summary(wealth, trades)["without_best"])

    def test_after_cover_high_cannot_ruin_short(self):
        self.frame.iloc[4, 1] = 240
        wealth, trades = sim.replay(self.frame, [self.event], "invert")
        self.assertGreater(wealth[-1], 0)
        self.assertFalse(trades[0]["exhausted"])

    def test_invalid_assumptions_and_overlap(self):
        for args in ((-2, 1), (20, np.nan), (0, 2, 0), (0, 2, 1.2)):
            with self.assertRaises(ValueError):
                sim.Costs(*args)
        with self.assertRaisesRegex(ValueError, "overlap"):
            sim.replay(self.frame, [self.event] * 2, "follow")
        with self.assertRaisesRegex(ValueError, "unknown policy"):
            sim.replay(self.frame, [], "bad")
        self.frame.iloc[2, 0] = 0
        with self.assertRaisesRegex(ValueError, "OHLCV"):
            sim.replay(self.frame, [self.event], "follow")


class Comparisons(unittest.TestCase):
    def setUp(self):
        self.frame = bars([100, 110, 100, 90, 80, 70, 80, 85, 95, 100])
        self.target = pd.Series([1, 1, 1, 0, 1, 1, 1, 0, 0, 0], index=self.frame.index)
        self.market = states(self.frame)

    def evaluate(self, side=-1):
        return study.evaluate(
            self.frame,
            self.target,
            states(self.frame, side),
            "2022-01-02",
            "2022-01-10",
            detail=True,
        )

    def test_exclude_carry_in_and_price_both_directions_together(self):
        record, paths = self.evaluate()
        (trade,) = record["events"]
        self.assertEqual(trade["decision"], "2022-01-05")
        self.assertEqual(trade["entry"], "2022-01-06")
        self.assertEqual(trade["end"], "2022-01-09")
        for key in ("follow", "invert"):
            self.assertAlmostEqual(trade[key], paths[key][-1] - 1)
        np.testing.assert_array_equal(paths["regime"], paths["invert"])
        np.testing.assert_array_equal(paths["cash"], np.ones(9))

    def test_mismatch_unknown_or_invalid_state_rejected(self):
        for t, m in (
            (self.target.iloc[1:], self.market),
            (self.target * 2, self.market),
            (self.target, self.market.iloc[2:]),
            (self.target, self.market * np.nan),
        ):
            with self.assertRaises(ValueError):
                study.evaluate(self.frame, t, m, "2022-01-02", "2022-01-10")

    def test_mismatched_independent_accounting_is_fatal(self):
        with (
            patch.object(study.rejected_shorts, "short", return_value={"net": 0.2}),
            self.assertRaisesRegex(ValueError, "short accounting"),
        ):
            self.evaluate()

    def test_all_scenarios_retained_and_weighted_by_initial_equity(self):
        left, right = self.evaluate(1), self.evaluate(-1)
        book = study.portfolio({"A": left, "B": right})
        for p in ("follow", "invert", "regime"):
            for scenario in ("net", "gross", "stress", "lower", "delayed"):
                expected = sum(x[0]["policies"][p][scenario] for x in (left, right)) / 2
                self.assertAlmostEqual(book["policies"][p][scenario], expected)
        self.assertEqual(book["policies"]["regime"]["profitable_assets"], 1)

    def test_shared_entry_omitted_only_for_traded_sides(self):
        selected = {str(side): self.evaluate(side)[0] for side in (-1, 0, 1)}
        dates = study.shared_entries(selected)
        self.assertEqual(set(dates), {"2022-01-06"})
        self.assertEqual(dates["2022-01-06"], {"-1": 0, "1": 0})
        selected["1"]["policies"]["regime"]["exhausted"] = True
        self.assertIsNone(study.shared_entries(selected))

    def test_intervals_resample_paired_calendar_and_ties_do_not_claim_evidence(self):
        curve = np.exp(np.linspace(0, 0.1, 61))
        result = study.contrast(
            {
                "regime": curve,
                "cash": np.ones(61),
                "follow": np.zeros(61),
                "invert": curve,
            }
        )
        self.assertIsNone(result["follow"])
        self.assertIsNone(result["invert"]["block_interval_annual_log_bp"])
        self.assertAlmostEqual(result["cash"]["annual_log_bp"], 1000 * 365.25 / 61)
        self.assertEqual(len(result["cash"]["block_interval_annual_log_bp"]), 2)


class ArchivedStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(study.OUTPUT.read_bytes())

    def test_source_and_cost_fingerprints(self):
        self.assertEqual(
            self.report["input_manifest_sha256"],
            {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (study.kraken_data.SOURCES, study.btc_filter.SOURCES)
            },
        )
        self.assertEqual(
            self.report["extension"]["input_manifest_sha256"],
            hashlib.sha256(study.kraken_plus.OUTPUT.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            self.report["costs"], {k: vars(v) for k, v in study.SCENARIOS.items()}
        )

    def test_ledger_reconstructs_selected_wealth(self):
        rows = list(self.report["earlier"].values())
        rows.extend(self.report["extension"][s] for s in ("joint", "hurst"))
        for panel in self.report["periods"].values():
            rows.extend(panel["selected"].values())
        for row in rows:
            for policy in sim.POLICIES:
                sides = []
                for trade in row["events"]:
                    side = sim.Event(0, 1, trade["regime"], trade["gap"]).side(policy)
                    if side:
                        sides.append(trade["follow" if side == 1 else "invert"])
                result = row["policies"][policy]
                self.assertEqual(result["trades"], len(sides))
                self.assertAlmostEqual(
                    result["net"], np.prod(1 + np.asarray(sides)) - 1, places=6
                )

    def test_comparison_family_and_transfer_breadth(self):
        count = ties = 0
        for panel in self.report["periods"].values():
            self.assertEqual(
                set(panel["selected"]), {a + "_" + s for a, s in study.SELECTED}
            )
            for book in panel["transfer"].values():
                self.assertEqual(len(set(book["assets"])), 8)
                self.assertFalse(set(book["assets"]) & {"ETH", "LINK"})
                for p in sim.POLICIES:
                    self.assertAlmostEqual(
                        book["policies"][p]["net"],
                        np.mean([r[p] for r in book["by_asset"].values()]),
                        places=7,
                    )
            for row in (*panel["selected"].values(), *panel["transfer"].values()):
                for difference in row["versus"].values():
                    count += 1
                    interval = difference["block_interval_annual_log_bp"]
                    if interval is None:
                        self.assertEqual(difference["cumulative_pp"], 0)
                        ties += 1
                    else:
                        self.assertLessEqual(interval[0], 0)
                        self.assertGreaterEqual(interval[1], 0)
        self.assertEqual((count, ties), (30, 4))

    def test_recent_common_shock_and_later_losses(self):
        recent = self.report["periods"]["2026-01-01"]
        omitted = recent["net_without_shared_entry"]["2026-06-03"]
        self.assertEqual(set(omitted), set(recent["selected"]))
        for name, row in recent["selected"].items():
            strategy = row["policies"]["regime"]
            self.assertEqual(strategy["shorts"], strategy["trades"])
            self.assertEqual(strategy["net"], row["policies"]["invert"]["net"])
            self.assertAlmostEqual(omitted[name], strategy["without_best"])
        for rule in ("joint", "hurst"):
            self.assertLess(
                self.report["extension"][rule]["policies"]["regime"]["net"], 0
            )
