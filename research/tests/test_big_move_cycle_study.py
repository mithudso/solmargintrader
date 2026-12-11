"""The big-move cycle study: no look-ahead, the yardstick and slope arithmetic, the loaders and the command, the payout
and its busts, the baselines and their intervals (calibrated on memoryless walks), and that a planted cycle and a
planted slope lag are found."""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import math
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

from research import big_move_cycle_study as C

EPOCH = 1_795_000_000


def walk(n: int, seed: int, sigma: float = 1e-4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.log(100.0) + np.concatenate([[0.0], np.cumsum(rng.normal(0, sigma, n - 1))])


def bursty(n: int, seed: int) -> np.ndarray:
    """No memory in direction, but the noise jumps between calm and busy spells, so the 30 minute yardstick lags and
    big moves are common, as in real markets."""
    rng = np.random.default_rng(seed)
    level = np.repeat(rng.choice([0.5e-4, 1e-4, 3e-4], size=n // 600 + 1), 600)[: n - 1]
    steps = rng.standard_t(3, n - 1) / math.sqrt(3) * level
    return np.log(100.0) + np.concatenate([[0.0], np.cumsum(steps)])


def stretch(lp: np.ndarray) -> dict:
    return {"time": np.arange(len(lp)) + EPOCH, "lp": lp, "hi": lp.copy(), "lo": lp.copy(), "printed": np.ones(len(lp), dtype=bool)}


def report(lp: np.ndarray, seed: int = 1) -> dict:
    return C.summarise(C.collect({"SOL": [stretch(lp)]}, 3600), np.random.default_rng(seed))


def row(rep: dict, w: int = 30, k: float = 4.0, regime: str = "any") -> dict:
    return next(r for r in rep["events"] if r["coin"] == "all" and (r["w"], r["k"]) == (w, k) and r["regime"] == regime)


def covers_zero(x) -> bool:
    return x[1] <= 0 <= x[2]


class Yardstick(unittest.TestCase):
    def test_sigma_is_the_std_of_the_returns_ending_at_each_second(self):
        lp = walk(4000, 1)
        sigma = C.sigma_ending(lp, 1800)
        for i in (1800, 2500, 3999):
            self.assertAlmostEqual(sigma[i], np.std(np.diff(lp)[i - 1800 : i]), places=12)
        self.assertTrue(np.isnan(sigma[1799]))

    def test_nonzero_counts_the_returns_that_moved(self):
        lp = np.zeros(2000)
        lp[1500:] = 1e-5
        count = C.nonzero_ending(lp, 1800)
        self.assertEqual(count[1800], 1)
        self.assertEqual(count[1799], -1)

    def test_no_reading_at_t_uses_a_later_price(self):
        lp = walk(30_000, 2)
        lp[25_000:] += 0.004  # a 40 sigma jump at 25,000
        st = stretch(lp)
        sigma, ratio = C.sigma_ending(lp), C.sigma_ending(lp) / C.sigma_ending(lp, C.LONG_S)
        z = C.move_z(lp, sigma, 30)
        at = C.find_events(z, 4.0, len(lp), C.usable(lp, C.nonzero_ending(lp), st["printed"], 30))
        self.assertIn(25_000, at)
        before = C._readings(st, lp, at, z, sigma, ratio, 30, 3600)
        later = lp.copy()
        later[25_001:] += np.random.default_rng(3).normal(0, 0.01, len(lp) - 25_001)
        sigma2 = C.sigma_ending(later)
        ratio2 = sigma2 / C.sigma_ending(later, C.LONG_S)
        z2 = C.move_z(later, sigma2, 30)
        np.testing.assert_array_equal(z[:25_001], z2[:25_001])
        keep = at <= 25_000
        after = C._readings(stretch(later), later, at[keep], z2, sigma2, ratio2, 30, 3600)
        for key in ("absz", "scale", "ratio", "moves", "blocks"):
            np.testing.assert_array_equal(before[key][keep], after[key], key)
        at2 = C.find_events(z2, 4.0, len(later), C.usable(later, C.nonzero_ending(later), st["printed"], 30))
        self.assertEqual(list(at2[at2 <= 25_000]), list(at[keep]))

    def test_the_yardstick_ends_where_the_move_begins(self):
        lp = walk(4000, 4)
        lp[3000:] += 0.01
        sigma = C.sigma_ending(lp)
        z = C.move_z(lp, sigma, 30)
        self.assertAlmostEqual(z[3000], (lp[3000] - lp[2970]) / (sigma[2970] * math.sqrt(30)))

    def test_only_the_onset_of_a_run_counts_and_events_keep_apart(self):
        z = np.zeros(3000)
        z[500:900] = 5.0
        self.assertEqual(list(C.find_events(z, 4.0, 3000)), [500])
        z = np.zeros(2000)
        z[[30, 100, 150, 300, 1950]] = 5.0
        self.assertEqual(list(C.find_events(z, 4.0, 2000, skip=180, before=60, after=180)), [100, 300])

    def test_a_frozen_market_a_tiny_move_and_a_filled_move_are_not_big_moves(self):
        lp = np.full(3000, math.log(100.0))
        lp[2500:] += 1e-6  # 0.01 bp in a market that has not moved for 30 minutes: z would be huge
        z = C.move_z(lp, C.sigma_ending(lp), 30)
        printed = np.ones(3000, dtype=bool)
        self.assertEqual(len(C.find_events(z, 4.0, 3000, C.usable(lp, C.nonzero_ending(lp), printed, 30), after=0)), 0)
        lp = walk(4000, 5, sigma=1e-6)  # a busy but tiny market: a 4 sigma move is still under 3 bp
        lp[3000:] += 2e-5
        z = C.move_z(lp, C.sigma_ending(lp), 30)
        self.assertGreater(abs(z[3000]), 4)
        self.assertNotIn(3000, C.find_events(z, 4.0, 4000, C.usable(lp, C.nonzero_ending(lp), np.ones(4000, dtype=bool), 30), after=0))
        lp = walk(4000, 6)
        lp[3000:] += 0.004
        printed = np.ones(4000, dtype=bool)
        printed[2975:3000] = False  # 25 of the move's 30 seconds had no trade: one print after a quiet spell
        z = C.move_z(lp, C.sigma_ending(lp), 30)
        self.assertNotIn(3000, C.find_events(z, 4.0, 4000, C.usable(lp, C.nonzero_ending(lp), printed, 30), after=0))

    def test_printed_share_counts_the_window_ending_at_t(self):
        printed = np.ones(100, dtype=bool)
        printed[71:80] = False
        self.assertAlmostEqual(C.printed_share(printed, np.array([80]), 10)[0], 0.1)
        self.assertAlmostEqual(C.printed_share(printed, np.array([60]), 10)[0], 1.0)


class Loaders(unittest.TestCase):
    def test_ticks_become_seconds_with_their_high_low_print_flag_and_millisecond_order(self):
        base = EPOCH * 1000
        # Out of file order inside the first second: the last price by time is 99.
        ms = [base + 800, base + 0, base + 400] + [base + 1000 * s for s in range(2, 2300)] + [base + 1000 * 2400]
        prices = [99.0, 100.0, 101.0] + [100.0] * 2298 + [100.0]
        out = C.tick_stretches(ms, prices)
        self.assertEqual(len(out), 1)  # the tick 100 s after the last one is past the gap and too short to keep
        st = out[0]
        self.assertAlmostEqual(math.exp(st["lp"][0]), 99.0)
        self.assertAlmostEqual(math.exp(st["hi"][0]), 101.0)
        self.assertAlmostEqual(math.exp(st["lo"][0]), 99.0)
        self.assertFalse(st["printed"][1])
        self.assertTrue(st["printed"][2])
        self.assertEqual(st["hi"][1], st["lp"][1])

    def test_a_broken_hour_file_keeps_what_was_read_and_bad_rows_are_dropped(self):
        with tempfile.TemporaryDirectory() as root:
            day = Path(root, "SOL", "oracle", "2026-11-29")
            day.mkdir(parents=True)
            rows = [{"a": "SOL", "p": 100.0 + i * 1e-3, "e": EPOCH * 1000 + 1000 * i} for i in range(2300)]
            bad = [{"a": "BTC", "p": 5.0, "e": EPOCH * 1000 + 500}, {"a": "SOL", "p": 0, "e": EPOCH * 1000 + 600},
                   {"a": "SOL", "p": None, "e": EPOCH * 1000 + 700}]
            with gzip.open(day / "SOL-oracle-20261129T00.jsonl.gz", "wt") as fh:
                fh.write("\n".join(json.dumps(r) for r in rows + bad) + "\nnull\n[1, 2]\n")
            whole = gzip.compress(b'{"a": "SOL", "p": 1, "e": 1}\n' * 50)
            (day / "SOL-oracle-20261129T01.jsonl.gz").write_bytes(whole[: len(whole) // 2])
            skipped: list[str] = []
            out = C.oracle_stretches(root, "SOL", skipped)
            self.assertEqual(len(skipped), 1)
            self.assertTrue(skipped[0].endswith("T01.jsonl.gz"))
            self.assertEqual(len(out), 1)
            self.assertAlmostEqual(math.exp(out[0]["lp"][0]), 100.0)  # no BTC price, no zero, no null in it

    def test_clip_keeps_only_the_hours_asked_for(self):
        st = stretch(walk(10_000, 6))
        part = C.clip([st], EPOCH + 1000, EPOCH + 9000)[0]
        self.assertEqual(part["time"][0], EPOCH + 1000)
        self.assertEqual(len(part["lp"]), 8000)
        self.assertEqual(C.clip([st], EPOCH, EPOCH + 100), [])


class Command(unittest.TestCase):
    def _archive(self, root: Path, lp: np.ndarray) -> None:
        for stream, fields in (("oracle", lambda t, p: {"a": "SOL", "p": p, "e": t}), ("coinbase-trades", lambda t, p: {"t": t, "price": p})):
            day = root / "SOL" / stream / "2026-11-29"
            day.mkdir(parents=True)
            with gzip.open(day / f"SOL-{stream}-20261129T00.jsonl.gz", "wt") as fh:
                for i, x in enumerate(lp):
                    fh.write(json.dumps(fields(EPOCH * 1000 + 1000 * i, float(math.exp(x)))) + "\n")

    def _binance(self, folder: Path, lp: np.ndarray) -> None:
        text = io.StringIO()
        for i, x in enumerate(lp):
            p = math.exp(x)
            text.write(f"{(EPOCH + i) * 1000},{p},{p},{p},{p},1,{(EPOCH + i) * 1000 + 999},{p},3,0.5,{p / 2},0\n")
        with zipfile.ZipFile(folder / "SOLUSDT-1s-2026-11-29.zip", "w") as z:
            z.writestr("SOLUSDT-1s-2026-11-29.csv", text.getvalue())

    def test_the_command_writes_valid_json_and_fails_when_a_source_gives_nothing(self):
        lp = bursty(12_000, 21)
        with tempfile.TemporaryDirectory() as tmp:
            root, folder, out = Path(tmp, "archive"), Path(tmp, "binance"), Path(tmp, "out")
            folder.mkdir()
            self._archive(root, lp)
            self._binance(folder, lp)
            quiet = contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())
            with quiet[0], quiet[1]:
                self.assertEqual(C.main(["--archive", str(root), "--binance", str(folder), "--out", str(out)]), 0)
            names = sorted(p.name for p in out.glob("*.json"))
            self.assertEqual(names, ["binance.json", "coinbase-same-hours.json", "oracle-first-half.json", "oracle-same-hours.json",
                                     "oracle-second-half.json", "oracle.json"])
            for path in out.glob("*.json"):
                json.loads(path.read_text(), parse_constant=lambda name, p=path: self.fail(f"{p.name} holds {name}"))
            empty = Path(tmp, "empty")
            empty.mkdir()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(C.main(["--archive", str(root), "--binance", str(empty), "--out", str(out)]), 1)


class Slopes(unittest.TestCase):
    def test_ols_slope_matches_a_least_squares_fit(self):
        lp = walk(200, 5)
        slope = C.ols_slope(lp, 10)
        self.assertAlmostEqual(slope[50], np.polyfit(np.arange(10), lp[41:51], 1)[0], places=14)
        self.assertTrue(np.isnan(slope[8]))

    def test_slope_unit_is_the_random_walk_spread_of_the_slope(self):
        rng = np.random.default_rng(6)
        paths = np.cumsum(rng.normal(0, 1, (20000, 30)), axis=1)
        slopes = np.polyfit(np.arange(30), paths.T, 1)[0]
        self.assertAlmostEqual(np.std(slopes) / C.slope_unit(30), 1.0, delta=0.03)

    def test_moments_give_the_correlation_and_the_follow_through(self):
        rng = np.random.default_rng(7)
        x = rng.normal(0, 2, 5000)
        y = 0.5 * x + rng.normal(0, 1, 5000)
        _, m = C.merge_moments([C.block_moments(x, y, np.arange(5000) // 100)])
        out = C.boot_moments(m, np.random.default_rng(8), reps=200)
        self.assertAlmostEqual(out["corr"][0], np.corrcoef(x, y)[0, 1], places=10)
        self.assertLess(out["corr"][1], out["corr"][0])
        big = np.abs(x) >= C.BIG_TREND_Z
        self.assertAlmostEqual(out["after_big_trend"]["mean_now_z_signed"][0], float(np.mean(np.sign(x[big]) * y[big])), places=10)
        _, few = C.merge_moments([C.block_moments(x, y, np.arange(5000) // 1000)])
        self.assertTrue(math.isnan(C.boot_moments(few, np.random.default_rng(8), reps=50)["corr"][1]), "five blocks give no interval")

    def test_a_planted_slope_lag_is_found_at_its_lag_only_and_counted_once(self):
        rng = np.random.default_rng(13)
        e = rng.normal(0, 1e-4, 120_000)
        steps = e.copy()
        steps[30:] += 0.8 * e[:-30]  # each step echoes the step 30 s earlier
        lp = np.log(100.0) + np.concatenate([[0.0], np.cumsum(steps)])
        rep = report(lp, 14)
        pair = {(r["now_s"], r["then_s"], r["lag_s"]): r for r in rep["slopes"] if r["coin"] == "all"}
        self.assertGreater(pair[(10, 10, 30)]["corr"][1], 0.2)
        far = {x["lag_s"]: x["corr"][0] for x in rep["correlogram"]["10s_vs_10s"]}
        self.assertLess(abs(far[90]), 0.05)
        counts = {key: r["samples"] for key, r in pair.items()}
        self.assertLess(max(counts.values()) / min(counts.values()), 1.01, f"a pair counted twice: {counts}")


class Trades(unittest.TestCase):
    def test_a_trade_is_paid_on_the_1000x_payout_and_busts_inside_a_second(self):
        lp = np.log(100 * (1 + np.concatenate([np.zeros(100), np.linspace(0, 0.001, 101)])))
        st = stretch(lp)
        got = C.trade_results(st, np.array([98]), np.array([1.0]), +1, 2, 15, 500)
        favour = math.exp(lp[115] - lp[100]) - 1
        self.assertAlmostEqual(got[0], float(C.B.blitz_net_pct(np.array([favour]), np.array([0.0]), 500)[0]))
        against = C.trade_results(st, np.array([98]), np.array([1.0]), -1, 2, 15, 500)
        self.assertAlmostEqual(against[0], float(C.B.blitz_net_pct(np.array([-favour]), np.array([favour]), 500)[0]))
        self.assertAlmostEqual(C.trade_results(st, np.array([98]), np.array([-1.0]), -1, 2, 15, 500)[0], got[0])
        # A 30 bp dip inside one second, closes untouched: a long busts at 500x (19.8 bp), a short does not.
        dip = dict(st, lo=st["lo"].copy())
        dip["lo"][108] = lp[100] + math.log(1 - 0.003)
        self.assertEqual(C.trade_results(dip, np.array([98]), np.array([1.0]), +1, 2, 15, 500)[0], -100.0)
        self.assertGreater(C.trade_results(dip, np.array([98]), np.array([-1.0]), +1, 2, 15, 500)[0], -100.0)
        spike = dict(st, hi=st["hi"].copy())
        spike["hi"][108] = lp[100] + math.log(1 + 0.003)
        self.assertEqual(C.trade_results(spike, np.array([98]), np.array([-1.0]), +1, 2, 15, 500)[0], -100.0)

    def test_each_trade_is_filled_when_and_on_the_side_it_says(self):
        lp = np.log(100 * (1 + np.linspace(0, 0.004, 400)))  # rising 0.1 bp a second
        out = C._trades(stretch(lp), np.array([100]), np.array([1.0]))
        self.assertAlmostEqual(out["ride from the event|15|500"][0], C.trade_results(stretch(lp), np.array([100]), np.array([1.0]), +1, 2, 15, 500)[0])
        rising = C.trade_results(stretch(lp), np.array([100]), np.array([1.0]), +1, 20, 15, 500)[0]
        self.assertAlmostEqual(out["ride into the overshoot|15|500"][0], rising)
        self.assertAlmostEqual(out["fade the reversal|30|1000"][0], C.trade_results(stretch(lp), np.array([100]), np.array([1.0]), -1, 32, 30, 1000)[0])
        self.assertLess(out["fade the reversal|15|500"][0], 0)  # against a rising price
        self.assertEqual(len(out), 12)


class Baselines(unittest.TestCase):
    def test_momentum_that_grows_with_the_move_is_taken_out_by_the_linear_baseline(self):
        # Each step leans on the last 30 s: momentum proportional to any move, big or small, with nothing special
        # about big ones.
        n = 200_000
        e = bursty(n, 18)
        r = np.diff(e)
        steps = r.copy()
        c = np.concatenate([[0.0], np.cumsum(steps)])
        for i in range(30, n - 1):
            steps[i] += 0.01 * (c[i] - c[i - 30])
            c[i + 1] = c[i] + steps[i]
        lp = np.log(100.0) + c
        rep = report(lp, 19)
        primary = row(rep)
        self.assertGreater(primary["E"]["vs_ordinary"][1], 0, "the ordinary baseline sees the momentum as an effect")
        self.assertTrue(covers_zero(primary["E"]["vs_linear_momentum"]), primary["E"]["vs_linear_momentum"])

    def _misses(self, runs: int, make) -> dict[str, int]:
        misses: dict[str, int] = {}
        for seed in range(runs):
            primary = row(C.summarise(C.collect(make(seed), 3600), np.random.default_rng(200 + seed)))
            stats = {f"{name} {base}": primary[name][base] for name in ("E", "O", "R") for base in ("vs_ordinary", "vs_linear_momentum")}
            stats["cycle"] = primary["cycle"]["share_vs_control"]
            for key, value in stats.items():
                self.assertFalse(math.isnan(value[1]), key)
                misses[key] = misses.get(key, 0) + (not covers_zero(value))
        return misses

    def test_the_intervals_are_calibrated_on_memoryless_walks(self):
        # 60 walks with no memory, half of them two coins of unequal length pooled: a 95% interval should miss zero
        # about one time in twenty for each statistic. (On 360 more walks a review measured 6.5% overall, up to 8%.)
        def make(seed):
            coins = {"SOL": [stretch(bursty(100_000, 100 + seed))]}
            if seed % 2:
                coins["BTC"] = [stretch(bursty(70_000, 500 + seed))]
            return coins

        runs = 60
        misses = self._misses(runs, make)
        for key, n in misses.items():
            self.assertLessEqual(n / runs, 0.15, f"{key}: {n} of {runs} intervals missed zero")
        self.assertLessEqual(sum(misses.values()) / (runs * len(misses)), 0.10, misses)

    def test_a_slow_drift_shared_by_coins_is_the_known_weak_spot(self):
        # An hourly drift and common shocks across two coins: events agree with the drift more often the bigger they
        # are, which the ordinary baseline does not take out (the docstring and the paper say so). Guard that it
        # stays the size it was measured at, not that it is zero.
        def make(seed):
            rng = np.random.default_rng(900 + seed)
            n = 90_000
            drift = np.repeat(rng.normal(0, 2e-6, n // 3600 + 1), 3600)[: n - 1]
            common = rng.standard_t(3, n - 1) / math.sqrt(3) * 0.7e-4
            coins = {}
            for name in ("SOL", "BTC"):
                own = rng.standard_t(3, n - 1) / math.sqrt(3) * np.repeat(rng.choice([0.5e-4, 1e-4, 3e-4], n // 600 + 1), 600)[: n - 1]
                coins[name] = [stretch(np.log(100.0) + np.concatenate([[0.0], np.cumsum(drift + common + own)]))]
            return coins

        runs = 16
        misses = self._misses(runs, make)
        self.assertLessEqual(sum(misses.values()) / (runs * len(misses)), 0.15, misses)

    def test_busy_calm_and_unclassified_add_up_to_all_events(self):
        rep = report(bursty(120_000, 31), 32)
        everything = row(rep)
        parts = [r for r in rep["events"] if r["coin"] == "all" and (r["w"], r["k"]) == C.PRIMARY and r["regime"] in ("busy", "calm")]
        self.assertTrue(parts)
        counted = sum(r["events"] + r["events_without_baseline"] for r in parts) + parts[0]["unclassified_events"]
        self.assertEqual(counted, everything["events"] + everything["events_without_baseline"])


class PlantedCycle(unittest.TestCase):
    def test_the_study_finds_a_planted_overshoot_and_reversal(self):
        rng = np.random.default_rng(9)
        n, sigma = 80_000, 1e-4
        steps = rng.normal(0, sigma, n - 1)
        # 1,900 s apart, so no jump sits inside the next one's 1,800 s yardstick.
        for t0 in range(3000, n - 400, 1900):
            way = rng.choice([-1.0, 1.0])
            steps[t0 - 1] += way * 30 * sigma  # the jump lands at t0
            steps[t0 + 20 : t0 + 30] += way * 0.0006 / 10  # 6 bp more the same way 20 to 30 s later
            steps[t0 + 30 : t0 + 90] -= way * 0.0012 / 60  # then 12 bp back over the next minute
        lp = np.log(100.0) + np.concatenate([[0.0], np.cumsum(steps)])
        primary = row(report(lp, 10))
        for base in ("vs_ordinary", "vs_linear_momentum"):
            self.assertGreater(primary["O"][base][1], 2.0, base)  # the whole interval above +2 bp
            self.assertLess(primary["R"][base][2], -5.0, base)
        self.assertGreater(primary["cycle"]["share"], 0.8)
        self.assertGreater(primary["cycle"]["share_vs_control"][1], 0.3, "O > 0 then R < 0 far more often than at ordinary times")


class Pooling(unittest.TestCase):
    def test_coins_are_compared_with_their_own_baseline_and_pooled_by_events(self):
        rng = np.random.default_rng(41)
        blocks = np.arange(40)

        def coin(level, n_events):
            return ({"v": level + rng.normal(0, 0.1, n_events), "blocks": rng.choice(blocks, n_events), "absz": np.ones(n_events), "scale": np.ones(n_events)},
                    {"v": level + rng.normal(0, 0.1, 2000), "blocks": rng.choice(blocks, 2000), "absz": np.ones(2000), "scale": np.ones(2000)})

        (e1, c1), (e2, c2) = coin(5.0, 300), coin(-5.0, 900)
        got = C.joint_residual([e1, e2], [c1, c2], rng, reps=300)
        self.assertLess(abs(got[0]), 0.05)
        self.assertTrue(covers_zero(got))
        # Pooling without the coins' own baselines would read the coin mix as an effect.
        naive = np.r_[e1["v"], e2["v"]].mean() - np.r_[c1["v"], c2["v"]].mean()
        self.assertGreater(abs(naive), 2.0)

    def test_a_coin_with_events_but_no_baseline_is_left_out_and_counted(self):
        base = report(bursty(120_000, 42), 43)
        data = C.collect({"SOL": [stretch(bursty(120_000, 42))], "BTC": [stretch(bursty(120_000, 44))]}, 3600)
        per_ev = {c: data["events"][(c, 30, 4.0)] for c in ("SOL", "BTC")}
        per_ct = {"SOL": data["control"][("SOL", 30)]}
        got = C.describe(per_ev, per_ct, "all", 30, 4.0, "any", np.random.default_rng(43))
        self.assertEqual(got["events_without_baseline"], len(per_ev["BTC"]["blocks"]))
        self.assertEqual(got["events"], row(base)["events"])
        self.assertAlmostEqual(got["O"]["vs_ordinary"][0], row(base)["O"]["vs_ordinary"][0])

    def test_intervals_need_twenty_blocks_everywhere(self):
        rng = np.random.default_rng(45)
        few = np.arange(300) % 10
        v = rng.normal(0, 1, 300)
        item = {"v": v, "blocks": few, "absz": np.ones(300), "scale": np.ones(300)}
        self.assertTrue(math.isnan(C.block_boot_mean(v, few, rng)[1]))
        self.assertTrue(math.isnan(C.joint_residual([item], [item], rng)[1]))
        windows = {"o": v, "r": v, "blocks": few}
        self.assertTrue(math.isnan(C.joint_cycle([windows], [windows], rng)["share_vs_control"][1]))


class Coverage(unittest.TestCase):
    def test_same_hours_are_the_seconds_both_sources_cover(self):
        a = [stretch(walk(10_000, 51))]
        b = [dict(stretch(walk(4000, 52)), time=np.arange(4000) + EPOCH + 2000), dict(stretch(walk(3000, 53)), time=np.arange(3000) + EPOCH + 8000)]
        self.assertEqual(C.covered(a, b), [(EPOCH + 2000, EPOCH + 6000), (EPOCH + 8000, EPOCH + 10_000)])
        parts = C.clip_to(a, C.covered(a, b))
        self.assertEqual([len(x["lp"]) for x in parts], [4000])  # the 2,000 s piece is too short to keep

    def test_ordinary_times_and_slopes_skip_seconds_without_prints(self):
        lp = bursty(60_000, 54)
        st = stretch(lp)
        st["printed"][20_000:40_000:2] = False  # half the seconds of this stretch had no print
        st["printed"][20_000:40_000:3] = False
        data = C.collect({"SOL": [st]}, 3600)
        times = data["control"][("SOL", 30)]["time"] - EPOCH
        self.assertTrue(len(times))
        # No ordinary second inside the thin stretch, whose prints cover a third of each window.
        self.assertEqual(int(((times >= 20_100) & (times < 40_000)).sum()), 0)
        self.assertGreater(int(((times >= 40_100) | (times < 20_000)).sum()), 100)
        full = C.collect({"SOL": [stretch(lp)]}, 3600)
        self.assertLess(C.merge_moments(data["slopes"][("SOL", 10, 10, 30)])[1][0].sum(), C.merge_moments(full["slopes"][("SOL", 10, 10, 30)])[1][0].sum() * 0.8)

    def test_the_command_fails_when_the_oracle_gives_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(C.main(["--archive", tmp, "--out", str(Path(tmp, "out"))]), 1)


class CycleAndTrades(unittest.TestCase):
    def test_a_different_coin_mix_is_not_read_as_a_cycle(self):
        rng = np.random.default_rng(61)

        def coin(p_cycle, n, blocks=40):
            both = rng.random(n) < p_cycle  # O up and then R down; otherwise O down and R up
            o, r = np.where(both, 1.0, -1.0), np.where(both, -1.0, 1.0)
            return {"o": o, "r": r, "blocks": rng.integers(0, blocks, n)}

        # Within each coin events and ordinary times share one law; only the mix of coins differs (25/75 vs 50/50).
        events = [coin(0.4, 250), coin(0.1, 750)]
        controls = [coin(0.4, 2000), coin(0.1, 2000)]
        got = C.joint_cycle(events, controls, rng, reps=500)
        self.assertTrue(covers_zero(got["share_vs_control"]), got["share_vs_control"])
        naive = got["share"] - got["control_share"]
        self.assertLess(naive, -0.05, "pooling the coins together would have read the mix as a cycle")

    def test_resamples_that_cannot_be_fitted_give_no_interval(self):
        rng = np.random.default_rng(62)
        events = {"v": rng.normal(0, 1, 400), "blocks": np.arange(400) % 40, "absz": np.ones(400), "scale": np.ones(400)}
        lonely = {"v": rng.normal(0, 1, 50), "blocks": np.zeros(50, dtype=int), "absz": np.ones(50), "scale": np.ones(50)}
        got = C.joint_residual([events], [lonely], rng, reps=300)
        self.assertFalse(math.isnan(got[0]))
        self.assertTrue(math.isnan(got[1]), "a control in one block of forty leaves most resamples without a baseline")

    def test_trade_rows_compare_with_trades_at_ordinary_times(self):
        data = C.collect({"SOL": [stretch(bursty(120_000, 63))]}, 3600)
        ev, ct = data["events"][("SOL", 30, 4.0)], data["control"][("SOL", 30)]
        rows = C.trade_rows({"SOL": ev}, {"SOL": ct}, 30, 4.0, np.random.default_rng(64))
        first = rows[0]
        key = f"{first['trade']}|{first['hold_s']}|{first['leverage']}"
        self.assertAlmostEqual(first["vs_ordinary_times"][0], float(ev["trades"][key].mean() - ct["trades"][key].mean()))
        self.assertEqual(first["events"], len(ev["blocks"]))
        self.assertEqual(first["events_without_baseline"], 0)

    def test_busy_and_calm_select_on_the_noise_ratio(self):
        rep = report(bursty(160_000, 65), 66)
        data = C.collect({"SOL": [stretch(bursty(160_000, 65))]}, 3600)
        ratio = data["events"][("SOL", 30, 4.0)]["ratio"]
        busy = next((r for r in rep["events"] if r["coin"] == "all" and (r["w"], r["k"]) == (30, 4.0) and r["regime"] == "busy"), None)
        calm = next(r for r in rep["events"] if r["coin"] == "all" and (r["w"], r["k"]) == (30, 4.0) and r["regime"] == "calm")
        with np.errstate(invalid="ignore"):
            self.assertEqual(calm["events"], int((ratio < C.BUSY_RATIO).sum()))
            self.assertEqual(busy["events"] if busy else 0, int((ratio >= C.BUSY_RATIO).sum()) if (ratio >= C.BUSY_RATIO).sum() >= 5 else 0)

    def test_slope_and_ordinary_readings_use_no_later_price(self):
        lp = bursty(40_000, 67)
        later = lp.copy()
        later[30_000:] += np.random.default_rng(68).normal(0, 0.01, len(lp) - 30_000)
        a, b = C.collect({"SOL": [stretch(lp)]}, 3600), C.collect({"SOL": [stretch(later)]}, 3600)
        cut = (EPOCH + 30_000 - 400) // 3600  # blocks that end well before the change (lags reach back 211 s)
        for key in a["slopes"]:
            ka, ma = C.merge_moments(a["slopes"][key])
            kb, mb = C.merge_moments(b["slopes"][key])
            early = ka < cut
            np.testing.assert_allclose(ma[:, early], mb[:, np.isin(kb, ka[early])], err_msg=str(key))
        ca, cb = a["control"][("SOL", 30)], b["control"][("SOL", 30)]
        before = ca["time"] < EPOCH + 30_000
        for field in ("absz", "scale", "ratio", "moves"):
            np.testing.assert_array_equal(ca[field][before], cb[field][: before.sum()], field)
