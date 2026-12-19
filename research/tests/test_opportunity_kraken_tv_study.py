"""Offline contracts for the Kraken TradingView study and its fee diagnostic."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import numpy as np
import pandas as pd

from research.opportunities import (
    kraken_tv_batch as batch,
)
from research.opportunities import (
    kraken_tv_data as data,
)
from research.opportunities import (
    kraken_tv_fees as fees,
)
from research.opportunities import (
    kraken_tv_intraday as intraday,
)
from research.opportunities import (
    kraken_tv_pyne as pyne,
)
from research.opportunities import (
    kraken_tv_study as study,
)
from research.opportunities import (
    kraken_tv_summary as summary,
)


class Contracts(TestCase):
    def test_top_rule_uses_both_development_models_on_all_markets(self):
        rows = [
            (key, coin, model, "development", 1, value)
            for key, value in (("A", 20), ("B", 10), ("C", 50))
            for coin in fees.TERMS
            for model in ("maker", "stress")
        ]
        frame = pd.DataFrame(
            rows, columns=["id", "coin", "model", "window", "eligible", "ret_pct"]
        )
        frame.loc[(frame.id == "A") & (frame.model == "stress"), "ret_pct"] = 1
        frame.loc[(frame.id == "C") & (frame.coin == "BTC"), "eligible"] = 0
        later = frame.assign(
            window="evaluation", ret_pct=frame.id.map({"A": 200, "B": -90, "C": 100})
        )
        self.assertEqual(
            summary.rank_development(pd.concat([frame, later])).to_dict(),
            {"B": 10, "A": 1},
        )

    def test_one_observation_and_missing_day(self):
        values = np.zeros((24, 5))
        values[2] = [101, 110, 100, 105, 100000000]
        values[7] = [106, 115, 99, 104, 200000000]
        np.testing.assert_array_equal(
            data.aggregate(values, 10), [[10.1, 11.5, 9.9, 10.4, 3]]
        )
        with self.assertRaises(ValueError):
            data.aggregate(np.zeros((24, 5)), 10)

    def test_intraday_uses_observed_trades_and_utc_resets(self):
        t = data.START
        rows = [
            [t + 60, 1, 3, 1, 2, 2],
            [t + 120, 2, 5, 2, 4, 7],
            [t + 86400 - 60, 4, 5, 3, 5, 1],
            [t + 86400, 4, 5, 3, 4, 1],
            [t + 2 * 86400, 9, 9, 9, 9, 4],
        ]
        out = []
        intraday.aggregate(rows, {14: out.append}, 2)
        self.assertEqual(
            out,
            [
                [t, 1, 5, 1, 4, 9],
                [t + 85680, 4, 5, 3, 5, 1],
                [t + 86400, 4, 5, 3, 4, 1],
            ],
        )
        with self.assertRaises(ValueError):
            intraday.aggregate([rows[1], rows[0]], {}, 2)

    def test_must_have_exact_market_and_tf(self):
        key = ("file.py", "BTC", 123)

        def check(symbol, tf, minute=False):
            return batch.available(
                key, {"reason": f"symbol='{symbol}', timeframe='{tf}'"}, minute
            )

        self.assertTrue(check("KRAKEN:BTCUSD", "1W"))
        self.assertTrue(check("KRAKEN:BTCUSD", "5", True))
        self.assertFalse(check("KRAKEN:BTCUSD", "5"))
        self.assertFalse(check("INDEX:BTCUSD", "1D"))
        self.assertFalse(check("KRAKEN:ETHUSD", "1D"))
        self.assertFalse(check("KRAKEN:BTCUSD", "2S", True))
        self.assertEqual(
            pyne.TICKS,
            {c: len(t.tick_usd.split(".")[1]) for c, t in fees.TERMS.items()},
        )

    def test_event_pair_and_priority(self):
        p = pyne.Plots()
        positions = [
            p.update({"Buy": a, "Sell": b})
            for a, b in [(0, 0), (1, 0), (np.nan, 0), (1, 1)]
        ]
        self.assertEqual(positions, [False, True, True, False])
        self.assertIn("Sell", p.rule)

    def test_plot_selection_is_online_and_not_retroactive(self):
        p = pyne.Plots()
        x = [p.update({"constant": 1, "trend": i, "other": -i}) for i in range(21)]
        self.assertEqual(x, [False] * 19 + [True] * 2)
        self.assertEqual(p.line, "trend")
        self.assertFalse(p.update({"trend": float("nan")}))
        self.assertFalse(p.update({"trend": 25}))
        self.assertFalse(p.update({"other": 30}))

    def test_source_change_and_lookahead_flags(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            s = root / "scripts"
            s.mkdir()
            f = s / "strategy_example_12345678.py"
            f.write_text(
                "@script.strategy('My example',calc_on_order_fills=True)\ndef main():\n return lookahead_on\n"
            )
            self.assertEqual(
                study.description(f),
                ("My example", ["calc_on_order_fills", "lookahead_on"]),
            )
            with self.assertRaises(ValueError):
                batch.check(root)

    def test_replacement_requires_actual_missing_feed(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            r = {"file": "a", "coin": "BTC", "length": 3, "target": "010"}
            for sub in ["signals", "signals_secondary"]:
                (root / sub).mkdir()
                (root / sub / "0.jsonl").write_text(json.dumps(r))
            with self.assertRaises(ValueError):
                study.chart_rows(root, "signals", 3, ["BTC"])
            r.pop("target")
            r["reason"] = "ValueError No OHLCV data"
            (root / "signals" / "0.jsonl").write_text(json.dumps(r))
            self.assertEqual(
                study.chart_rows(root, "signals", 3, ["BTC"])["a", "BTC"]["target"],
                "010",
            )

    def test_retry_census_and_no_success_replacement(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            key = {"file": "a", "coin": "BTC", "length": 3}
            for sub in ("signals", "signals_minutes", "signals_retry"):
                (root / sub).mkdir()
            missing = dict(
                key, reason="No OHLCV data (symbol='KRAKEN:BTCUSD', timeframe='3')"
            )
            timed = dict(key, reason="Isolated worker exited with status 14")
            success = dict(key, target="010", rule="a")
            (root / "signals/0.jsonl").write_text(json.dumps(missing))
            minutes = root / "signals_minutes/0.jsonl"
            minutes.write_text(json.dumps(timed))
            with self.assertRaisesRegex(ValueError, "retry jobs"):
                study.check_finished(root)
            (root / "signals_retry/0.jsonl").write_text(json.dumps(success))
            study.check_finished(root)
            self.assertEqual(
                study.chart_rows(root, "signals", 3, ["BTC"])["a", "BTC"], success
            )
            self.assertIn("900-second", study.exclusion(timed["reason"]))
            minutes.write_text(json.dumps(success))
            with self.assertRaisesRegex(ValueError, "ineligible retry"):
                study.chart_rows(root, "signals", 3, ["BTC"])
            with self.assertRaisesRegex(ValueError, "retry jobs"):
                study.check_finished(root)

    def test_fee_replay_keeps_adverse_execution_and_rejections(self):
        bars = np.array([[100, 104, 96, 100, 60000]] * 14)
        target = np.array([1, 0] * 7)
        for model in study.MODELS:
            paid = fees.simulate("BTC", bars, target, data.START, model)
            free = fees.simulate(
                "BTC", bars, target, data.START, model, waive_explicit_fees=True
            )
            self.assertGreater(paid["fees"], 0)
            self.assertEqual(free["fees"], 0)
            self.assertGreater(free["equity"], paid["equity"])
            self.assertAlmostEqual(
                paid["gross_pct"] - paid["ret_pct"], paid["fees"] / 25
            )
            if model in ("app", "taker"):
                self.assertLess(free["equity"], 2500)
        bars[1:, 0] = 96
        missed = fees.simulate(
            "BTC", bars, target, data.START, "maker", waive_explicit_fees=True
        )
        self.assertGreater(missed["rejects"], 0)
        self.assertEqual(missed["fills"], 0)

    def test_fresh_accounts_and_comparison_balance(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            rows = []
            accounts = []
            for coin in ("BTC", "ETH"):
                local = [
                    {
                        "id": "example",
                        "kind": "strategy",
                        "target": "10" * (study.DAYS // 2),
                        "title": "Example",
                        "coin": coin,
                        "basis": "community",
                        "rule": "test",
                        "flag": "lookahead_on" if coin == "BTC" else "",
                    }
                ]
                rows.extend(local)
                bars = np.array([[100, 104, 96, 100, 60000]] * study.DAYS)
                runs = study.evaluate((coin, bars, local))
                for a in runs:
                    if a["model"] == "maker":
                        self.assertLess(a["limit_at_taker_pct"], a["ret_pct"])
                    if a["model"] == "taker":
                        self.assertIsNone(a["limit_at_taker_pct"])
                self.assertEqual(len(runs), 8)
                if coin == "BTC":
                    self.assertFalse(any(r["eligible"] for r in runs))
                accounts.extend(runs)
            study.save(root / "coverage.csv", rows, study.NAMES)
            study.save(root / "accounts.csv", accounts, list(accounts[0]))
            result = summary.summarize(root)
            self.assertEqual(result["accounts"], 16)
            self.assertEqual(result["breadth_pass"], 0)
            study.save(root / "accounts.csv", accounts[:-1], list(accounts[0]))
            with self.assertRaises(ValueError):
                summary.summarize(root)
            accounts[0]["model"] = "unsupported"
            study.save(root / "accounts.csv", accounts, list(accounts[0]))
            with self.assertRaises(ValueError):
                summary.summarize(root)

    def test_csv_and_bad_targets(self):
        with TemporaryDirectory() as temp:
            p = Path(temp) / "sample.csv"
            study.save(p, [{"title": "  =1+1", "value": -4.2}], ["title", "value"])
            with p.open() as f:
                self.assertEqual(list(csv.reader(f))[-1], ["'  =1+1", "-4.2"])
        for obj in (
            {},
            {"target": "1"},
            {"target": "x" * study.DAYS},
            {"reason": "conflict", "target": "0" * study.DAYS},
        ):
            with self.assertRaises(ValueError):
                study.validate(obj)
