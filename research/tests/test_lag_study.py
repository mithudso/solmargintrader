"""The lag study must find a planted effect, and must find nothing in noise."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

from research.scripts import lag_study as ls


def random_walk(n: int, seed: int, sd: float = 1e-4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(rng.normal(0, sd, n)))


class TrailingMoveTests(unittest.TestCase):
    def test_move_at_t_ignores_everything_after_t(self) -> None:
        p = random_walk(6000, 1)
        _, _, z = ls.trailing_move(p)
        q = p.copy()
        q[4000:] *= 1.5  # a different future
        _, _, z2 = ls.trailing_move(q)
        np.testing.assert_array_equal(z[:4000], z2[:4000])

    def test_noise_scale_excludes_the_current_second(self) -> None:
        r = np.zeros(2000)
        r[1900] = 1.0
        sig = ls.rolling_sigma(r, 1800)
        self.assertEqual(sig[1900], 0.0)
        self.assertGreater(sig[1901], 0.0)


class EventTests(unittest.TestCase):
    def test_a_random_walk_is_not_corrected_after_big_moves(self) -> None:
        tab, _, _, _ = ls.event_table(random_walk(400_000, 2), ks=(3,))
        v = tab[3]
        self.assertGreater(v["n"], 100)
        share_corrected = float((v["fwd"][30] < 0).mean())
        self.assertAlmostEqual(share_corrected, 0.5, delta=0.08)

    def test_planted_correction_is_found(self) -> None:
        # Every 600 s a 40 bp jump up, then half of it handed back over the next 30 s.
        rng = np.random.default_rng(3)
        r = rng.normal(0, 1e-4, 60_000)
        for t in range(2000, 58_000, 600):
            r[t] += 4e-3
            r[t + 1 : t + 31] -= 2e-3 / 30
        tab, _, _, _ = ls.event_table(100 * np.exp(np.cumsum(r)), ks=(4,))
        self.assertLess(tab[4]["fwd"][60].mean(), 0)
        self.assertGreater(float((tab[4]["fwd"][60] < 0).mean()), 0.9)

    def test_events_do_not_overlap(self) -> None:
        picks = ls.pick_events(
            np.array([5, 6, 7, 130, 200, 260, 400]), lock=120, limit=10_000
        )
        self.assertEqual(list(picks), [5, 130, 260, 400])
        self.assertTrue(np.all(np.diff(picks) >= 120))


class LagTests(unittest.TestCase):
    def test_a_planted_gap_shows_at_that_lag_only(self) -> None:
        rng = np.random.default_rng(4)
        move = np.abs(rng.normal(size=20_000))
        volume = np.concatenate([np.zeros(4), move[:-4]]) + rng.normal(0, 0.5, 20_000)
        got = ls.lagged(ls.zscore(volume), ls.zscore(move), range(8))
        self.assertEqual(int(np.argmax(got)), 4)
        self.assertGreater(got[4], 0.5)
        self.assertLess(abs(got[1]), 0.05)

    def test_detrend_removes_a_slow_regime(self) -> None:
        x = np.linspace(0, 50, 2000) + np.random.default_rng(5).normal(0, 1, 2000)
        self.assertLess(abs(float(ls.detrend(x)[200:-200].mean())), 0.2)


class BaselineTests(unittest.TestCase):
    def test_pullbacks_at_random_times_are_not_zero(self) -> None:
        # The point of the baseline: a walk wanders against any direction.
        p = random_walk(30_000, 6)
        b = ls.baseline_deepest(np.log(p), 5e-4, n=2000)
        self.assertGreater(float(np.median(b)), 0.1)


def write_rows(root: Path, coin: str, stream: str, rows: list, tail: str = "") -> None:
    folder = root / coin / stream / "2026-11-28"
    folder.mkdir(parents=True)
    text = "".join(json.dumps(r) + "\n" for r in rows) + tail
    (folder / f"{coin}-{stream}-20261128T17.jsonl").write_text(text)


class LoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_oracle_skips_holes_and_a_half_written_last_line(self) -> None:
        base = 1_795_885_518_000
        rows = [
            {"a": "SOL", "p": 70.0, "e": base},
            {"a": "SOL", "p": None, "e": base + 1000},  # the venue sent no price
            {
                "a": "SOL",
                "p": 0,
                "e": base + 2000,
            },  # a log of zero would poison every move
            {"a": "SOL", "p": 71.0, "e": None},
            {"a": "BTC", "p": 5.0, "e": base},
            {"a": "SOL", "p": 72.0, "e": base + 4000},
        ]
        write_rows(self.root, "SOL", "oracle", rows, tail='{"a":"SOL","p":73')
        grid, p = ls.oracle_1s(str(self.root), "SOL")
        self.assertEqual(len(grid), 5)
        self.assertEqual(list(p), [70.0, 70.0, 70.0, 70.0, 72.0])

    def test_coinbase_volume_ignores_rows_with_a_hole(self) -> None:
        rows = [
            {"t": 1_000_000, "price": 10.0, "size": 2.0},
            {"t": None, "price": 10.0, "size": 2.0},
            {"t": 1_000_500, "price": 10.0, "size": None},
        ]
        write_rows(self.root, "SOL", "coinbase-trades", rows)
        vol, n = ls.coinbase_volume_1s(str(self.root), "SOL", np.arange(1000, 1003))
        self.assertEqual(n, 1)
        self.assertEqual(list(vol), [20.0, 0.0, 0.0])

    def test_1000x_series_reads_rows_the_fill_job_added_out_of_order(self) -> None:
        t0 = 1_795_885_500
        oracle = [
            {"a": "SOL", "p": 70 + (i % 7) * 0.01, "e": (t0 + i) * 1000}
            for i in range(400)
        ]
        market = [
            {"r": (t0 + 15 * k) * 1000, "totalVolume": 1000.0 * k} for k in range(24)
        ]
        market.insert(3, market.pop(20))  # a gap-fill row sitting among earlier ones
        market.append({"r": (t0 + 400) * 1000, "totalVolume": None})
        write_rows(self.root, "SOL", "oracle", oracle)
        write_rows(self.root, "SOL", "1000x-market", market)
        got = ls.thousand_x_series(str(self.root), "SOL", 15)
        self.assertIsNotNone(got)
        self.assertGreater(got["n"], 15)
        # every bin saw the counter rise by 1000, so the standardised series carries no signal
        self.assertTrue(np.allclose(got["v"], 0))

    def test_1000x_series_is_none_without_data(self) -> None:
        self.assertIsNone(ls.thousand_x_series(str(self.root), "SOL", 15))

    def test_binance_reads_both_timestamp_units_and_warns_about_a_missing_day(
        self,
    ) -> None:
        def day(name: str, start_s: int, unit: int, seconds: int) -> None:
            lines = [
                f"{(start_s + i) * unit},1,1,1,{100 + i},1,0,{10 + i},1,0,{4 + i},0"
                for i in range(seconds)
            ]
            with zipfile.ZipFile(self.root / name, "w") as z:
                z.writestr(name.replace(".zip", ".csv"), "\n".join(lines) + "\n")

        day("SOLUSDT-1s-2024-01-01.zip", 1_700_000_000, 1000, 5)
        day("SOLUSDT-1s-2026-01-03.zip", 1_700_010_000, 1_000_000, 5)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            grid, close, qv, sv = ls.binance_1s(str(self.root), "SOLUSDT")
        self.assertEqual(int(grid[0]), 1_700_000_000)
        self.assertEqual(int(grid[-1]), 1_700_010_004)
        self.assertEqual(close[0], 100.0)
        self.assertEqual(close[6], 104.0)  # the missing stretch carries the last price
        self.assertEqual(qv[6], 0.0)
        self.assertEqual(sv[0], 2 * 4 - 10)
        self.assertIn("no candles for", err.getvalue())
        self.assertIsNone(ls.binance_1s(str(self.root), "BTCUSDT"))

    def test_gum_command_survives_rows_with_holes(self) -> None:
        rows = [
            {
                "t": 1_000_000 + i * 20_000,
                "price": 70.0,
                "size": 0.08,
                "accounts": ["a", "b"],
            }
            for i in range(5)
        ]
        rows.append({"t": 1_200_000, "price": None, "size": 0.08, "accounts": None})
        rows.append({"t": 1_220_000, "price": 70.0, "size": 0.08})
        write_rows(self.root, "SOL", "gum-trades", rows)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ls.main(["gum", "--archive", str(self.root)])
        self.assertIn("6 trades", out.getvalue())
        self.assertIn("gap median 20.0s", out.getvalue())

    def test_a_missing_folder_is_refused_before_any_work(self) -> None:
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            ls.main(["gum", "--archive", str(self.root / "nowhere")])


if __name__ == "__main__":
    unittest.main()
