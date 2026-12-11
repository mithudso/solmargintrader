"""Per-bar scoring of the frozen HYPE RSI forward trial, as pre-registered.

Implements, and only implements, research/papers/results/hype_forward_per_bar_scoring_2026-11-30.md.
Where this file and that note differ, the note wins and the difference is a deviation.

Run once on the finished store:

    python research/scripts/hype_study/forward_per_bar.py --home HOME [--out report.json]

It opens the trial store the way `python -m ecosystem.hype_forward status` does (the
module's own read path, one read transaction) and writes nothing into the trial's home
directory, with one inherited exception: the trial module's read path first rolls back a hot journal
left by a killed writer, exactly as `status` does. Parameters are fixed at the registered values; any other value is recorded under
`deviations` in the report. It never imports anything in a way that edits the hash-frozen
files (`ecosystem/hype_forward.py`, `backtester/core/`).

Why a null at all: an account that sits in cash through a fall beats holding without any
timing skill. The null keeps the rule's entries, its holding times and its costs, and moves
only *when* it trades, so what is left is the value of the timing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from backtester.core.engine import EngineConfig, run_backtest
from backtester.core.strategies.buy_and_hold import BuyAndHold
from backtester.core.types import CostConfig
from ecosystem import hype_forward as hf

# Registered in the pre-registration note. Changing one is a recorded deviation.
STRICT = "rsi-fill2-fee25"
HOLD = "hold-fee10"
DRAWS = 20_000
SEED = 20261127
NULL_ALPHA = 0.05
MDE_MARGIN = 0.03
BOOT_RESAMPLES = 10_000
BOOT_BLOCK = 24
BOOT_SENSITIVITY = (6, 72)
BOOT_SEED = 20261128
NW_LAG = 24
REGISTERED = {"draws": DRAWS, "seed": SEED, "boot_resamples": BOOT_RESAMPLES, "boot_block": BOOT_BLOCK,
              "nw_lag": NW_LAG, "mde_margin": MDE_MARGIN}
LABELS = ("No entries", "Exposure-matched signal", "Not established, informative",
          "Not established, uninformative", "No verdict")


class ScoringError(ValueError):
    pass


# ---------------------------------------------------------------- reading the store

def load_store(home):
    """Candles, per-account snapshot series and trial state, from one read transaction."""
    with hf.connection(home) as db:
        state = db.execute("SELECT * FROM state").fetchone()
        meta = {row[0]: json.loads(row[1]) for row in db.execute("SELECT * FROM metadata")}
        if state is None or not meta:
            raise ScoringError("incompatible_paper_store")
        candles = db.execute("SELECT bar,open,high,low,close,volume FROM candles ORDER BY bar").fetchall()
        snaps = {}
        for account in hf.ACCOUNTS:
            rows = db.execute("SELECT bar,metrics FROM snapshots WHERE account=? ORDER BY bar", (account["id"],)).fetchall()
            snaps[account["id"]] = [(int(bar), json.loads(metrics)) for bar, metrics in rows]
    arrays = {key: np.asarray([row[i] for row in candles], dtype="int64" if i == 0 else "float64")
              for i, key in enumerate(hf.FIELDS)}
    return dict(state), meta, arrays, snaps


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def account_by_id(account_id):
    return next(account for account in hf.ACCOUNTS if account["id"] == account_id)


def engine_config(account):
    return EngineConfig(interval="1h", fill_delay=account["fill_delay"], initial_capital=hf.CAPITAL,
                        costs=CostConfig(fee_bps=account["fee_bps"], slippage_bps=hf.SLIPPAGE_BPS))


def replay(account, arrays, activation):
    """Re-run one account exactly as the trial does; returns the engine result and the first sample index."""
    strategy = hf.ForwardRsi(activation) if account["kind"] == "rsi" else BuyAndHold()
    mask = arrays["ts"] >= activation if account["kind"] == "hold" else slice(None)
    window = {key: value[mask] for key, value in arrays.items()}
    result = run_backtest(strategy, window, engine_config(account), close_at_end=False)
    first = int(np.argmax(np.asarray(result.timestamps) >= activation))
    return result, first


# ---------------------------------------------------------------- per-bar returns

def replayed_totals(result):
    """Cumulative return at every bar of a replayed account, keyed by bar time."""
    equity = np.asarray(result.equity, dtype=float)
    return {int(ts): float(value / hf.CAPITAL - 1.0) for ts, value in zip(result.timestamps, equity, strict=True)}


# The trial's `_simulate` reports a flat 0.0 while a window holds fewer than 3 bars. Only the hold
# account is windowed from activation, so its first two stored snapshots are placeholders, not
# engine results (the replay shows the real -fees-and-first-bar move). They are never used.
PLACEHOLDER_WINDOW = 3


def per_bar_returns(series, sample_ts, activation, replayed, placeholder_bars=0):
    """r_t = ln((1+R_t)/(1+R_{t-1})) over the sample bars, with R_0 = 0 at activation.

    R_t is the stored snapshot's `total_return`. The trial writes one snapshot per poll, so a
    bar that was caught up after an outage (a late bar) has none; its R_t is then taken from
    the engine replay on the stored candles. The replay is checked against every snapshot that
    does exist, and the caller records the filled bars as a deviation from the note. The first
    `placeholder_bars` snapshots are the trial's 0.0 placeholders and count as missing.
    """
    ignored = {int(t) for t in sample_ts[:placeholder_bars]}
    stored = {bar: metrics["total_return"] for bar, metrics in series if bar >= activation and bar not in ignored}
    total, filled, worst = [], [], 0.0
    for ts in (int(t) for t in sample_ts):
        if ts in stored:
            worst = max(worst, abs(stored[ts] - replayed[ts]))
            total.append(stored[ts])
        else:
            filled.append(ts)
            total.append(replayed[ts])
    total = np.asarray(total, dtype="float64")
    if np.any(~np.isfinite(total)) or np.any(total <= -1.0):
        raise ScoringError("total_return_invalid")
    return np.diff(np.concatenate(([0.0], np.log1p(total)))), filled, worst


# ---------------------------------------------------------------- the null

def entries_and_holds(trades, first, n, delay):
    """Entry fill indices and holding times in bars, in sample coordinates.

    A trade whose exit never filled is held to the last bar, so its time is `n - entry`.
    The first decision is on sample bar 0 and fills `delay` bars later.
    """
    entries, holds = [], []
    for trade in trades:
        index = trade.bar_index - first
        if trade.side == "close":
            if not entries or len(holds) == len(entries):
                raise ScoringError("exit_without_entry")
            holds.append(index - entries[-1])
        else:
            if len(holds) != len(entries):
                raise ScoringError("entry_while_open")
            entries.append(index)
    if len(holds) < len(entries):
        holds.append(n - entries[-1])
    if any(e < delay or h < 1 for e, h in zip(entries, holds, strict=True)):
        raise ScoringError("entry_outside_sample")
    return entries, holds


def random_gaps(region, padded, rng):
    """Start offsets of non-overlapping runs, uniform over arrangements (stars and bars).

    Choose k of the `idle + k` slots without replacement and subtract each one's rank: that is
    a uniformly random count of idle bars before every run. Sorting k independent draws would
    not be uniform. `padded` already includes the one-bar gap every run needs after it.
    """
    k = len(padded)
    idle = region - int(padded.sum())
    if idle < 0:
        raise ScoringError("holdings_do_not_fit_in_sample")
    slots = np.sort(rng.choice(idle + k, size=k, replace=False))
    return slots - np.arange(k) + np.concatenate(([0], np.cumsum(padded)[:-1]))


def placements(holds, n, rng, delay):
    """Decision bars (enter, exit) for one random placement of the rule's holdings.

    A fill lands `delay` bars after its decision, so entry fills start at index `delay`.
    Each run occupies [u, u + h) in decision coordinates, ends no later than bar n - delay
    (the last exit that can still fill), and needs one idle bar before the next entry: the
    padded length is h + 1 and the region has n - delay + 1 slots.
    """
    order = rng.permutation(len(holds))
    shuffled = np.asarray(holds, dtype="int64")[order]
    starts = random_gaps(n - delay + 1, shuffled + 1, rng)
    return [(int(u), int(u + h)) for u, h in zip(starts, shuffled, strict=True)]


class Schedule:
    """Long on the given decision-bar intervals, flat otherwise. Same engine, same costs."""

    def __init__(self, intervals, index_of):
        self.name = "random_entry_schedule"
        self.params = {"intervals": len(intervals)}
        self._enter = {u for u, _ in intervals}
        self._exit = {x for _, x in intervals}
        self._index = index_of
        self._holding = False

    def warmup_bars(self):
        return 0

    def on_bar(self, history):
        i = self._index[history.bar().ts]
        if i in self._exit:
            self._holding = False
        if i in self._enter:
            self._holding = True
        return 1.0 if self._holding else 0.0


def schedule_log_return(account, window, intervals):
    index_of = {int(ts): i for i, ts in enumerate(window["ts"])}
    result = run_backtest(Schedule(intervals, index_of), window, engine_config(account), close_at_end=False)
    return float(np.log(np.asarray(result.equity, dtype=float)[-1] / hf.CAPITAL))


def primary_test(account, sample, entries, holds, draws, seed, observed):
    """Exposure-matched random-entry null for one account over the sample window."""
    n = len(sample["ts"])
    delay = account["fill_delay"]
    actual = [(e - delay, e - delay + h) for e, h in zip(entries, holds, strict=True)]
    identity = schedule_log_return(account, sample, actual)
    rng = np.random.default_rng(seed)
    null = np.empty(draws)
    for i in range(draws):
        null[i] = schedule_log_return(account, sample, placements(holds, n, rng, delay))
    tolerance = 1e-12 * max(1.0, abs(observed))
    p_value = (1 + int(np.sum(null >= observed - tolerance))) / (draws + 1)
    median, upper = float(np.median(null)), float(np.quantile(null, 0.95))
    return {"observed": observed, "p_value": p_value, "draws": draws, "seed": seed,
            "null_median": median, "null_q05": float(np.quantile(null, 0.05)), "null_q95": upper,
            "null_mean": float(null.mean()), "null_std": float(null.std(ddof=1)),
            "mde": upper - median, "identity": {"schedule_log_return": identity, "account_log_return": observed,
                                                "ok": bool(abs(identity - observed) <= 1e-9)}}


# ---------------------------------------------------------------- descriptive outputs

def stationary_bootstrap_mean(x, block, resamples, seed):
    """95% interval for the mean of x under the stationary bootstrap (Politis and Romano, 1994)."""
    n = len(x)
    if n < 2:
        raise ScoringError("too_few_bars")
    rng = np.random.default_rng(seed)
    restart = rng.random((resamples, n)) < 1.0 / block
    restart[:, 0] = True
    jumps = rng.integers(0, n, size=(resamples, n))
    index = np.empty((resamples, n), dtype="int64")
    index[:, 0] = jumps[:, 0]
    for t in range(1, n):
        index[:, t] = np.where(restart[:, t], jumps[:, t], (index[:, t - 1] + 1) % n)
    means = x[index].mean(axis=1)
    return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))


def newey_west_ols(y, x, lag):
    """OLS of y on a constant and x with Bartlett-weighted HAC standard errors."""
    n = len(y)
    if n <= lag + 2:
        raise ScoringError("too_few_bars")
    design = np.column_stack((np.ones(n), x))
    if np.linalg.matrix_rank(design) < 2:
        raise ScoringError("hold_returns_have_no_variance")
    bread = np.linalg.inv(design.T @ design)
    coef = bread @ design.T @ y
    u = y - design @ coef
    scores = design * u[:, None]
    meat = scores.T @ scores
    for j in range(1, lag + 1):
        gamma = scores[j:].T @ scores[:-j]
        meat += (1.0 - j / (lag + 1.0)) * (gamma + gamma.T)
    cov = bread @ meat @ bread
    se = np.sqrt(np.diag(cov))
    return coef, se


def descriptive(account_id, returns, hold_returns, replayed, first, resamples, block, lag, seed):
    r, h = returns[account_id], hold_returns
    excess = r - h
    lo, hi = stationary_bootstrap_mean(excess, block, resamples, seed)
    sensitivity = {str(b): stationary_bootstrap_mean(excess, b, resamples, seed) for b in BOOT_SENSITIVITY}
    coef, se = newey_west_ols(r, h, lag)
    exposure = np.asarray(replayed.exposure)[first:]
    return {
        "bars": len(r),
        "log_return_over_sample": float(r.sum()),
        "excess_over_hold_mean_per_bar": float(excess.mean()),
        "excess_over_hold_sum": float(excess.sum()),
        "excess_bootstrap95": [lo, hi], "excess_bootstrap95_sensitivity": {k: list(v) for k, v in sensitivity.items()},
        "alpha_per_bar": float(coef[0]), "alpha_se": float(se[0]),
        "alpha_interval95": [float(coef[0] - 1.96 * se[0]), float(coef[0] + 1.96 * se[0])],
        "alpha_over_sample": float(coef[0] * len(r)), "beta": float(coef[1]), "beta_se": float(se[1]),
        "time_in_market": float(np.mean(exposure > 0)) if len(exposure) else 0.0,
    }


def classify(status, entries, primary, strict_desc, observed, mde_margin):
    """The one label registered for the strict account."""
    if status != "completed":
        return "No verdict", f"trial status is {status}, not completed"
    if not entries:
        return "No entries", "the strict account never entered"
    if primary is None or not primary["identity"]["ok"]:
        return "No verdict", "the null's identity check failed"
    if primary["p_value"] <= NULL_ALPHA and strict_desc["alpha_interval95"][0] > 0 and observed > 0:
        return "Exposure-matched signal", "p <= 0.05, alpha interval above 0 and the account ends above cash"
    if primary["mde"] <= mde_margin:
        return "Not established, informative", "the sample could have called a 3% effect and did not"
    return "Not established, uninformative", "the sample was too thin to call a 3% effect"


# ---------------------------------------------------------------- driver

def git_state():
    """The checkout's HEAD and whether this script differs from it, for the read-out's provenance."""
    here = Path(__file__).resolve()
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=here.parent, capture_output=True, text=True,
                              timeout=10, check=True).stdout.strip()
        clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(here)], cwd=here.parent,
                               timeout=10, check=False).returncode == 0
        return head, clean
    except (OSError, subprocess.SubprocessError):
        return None, None


def score(home, *, draws=DRAWS, seed=SEED, boot_resamples=BOOT_RESAMPLES, boot_block=BOOT_BLOCK, nw_lag=NW_LAG,
          mde_margin=MDE_MARGIN):
    """Everything the note registers, for one store. Returns a JSON-ready dict."""
    used = {"draws": draws, "seed": seed, "boot_resamples": boot_resamples, "boot_block": boot_block,
            "nw_lag": nw_lag, "mde_margin": mde_margin}
    deviations = [f"parameter {k} = {v} (registered {REGISTERED[k]})" for k, v in used.items() if v != REGISTERED[k]]
    state, meta, arrays, snaps = load_store(home)
    activation = int(meta["activation"])
    sample_mask = arrays["ts"] >= activation
    sample = {key: value[sample_mask] for key, value in arrays.items()}
    n = len(sample["ts"])
    if n < 2:
        raise ScoringError("no_sample_bars")
    empty = [a["id"] for a in hf.ACCOUNTS if not snaps[a["id"]]]
    if empty:
        raise ScoringError(f"no_snapshots:{empty}")
    if any(snaps[a["id"]][-1][0] != int(sample["ts"][-1]) for a in hf.ACCOUNTS):
        raise ScoringError("last_snapshot_is_not_the_last_sample_bar")
    head, clean = git_state()
    report = hf.report(home)
    checks = {"last_snapshot_matches_status": all(
        (a["latest"] or {}).get("metrics", {}).get("total_return") == snaps[a["id"]][-1][1]["total_return"]
        for a in report["accounts"] if snaps[a["id"]])}
    if not checks["last_snapshot_matches_status"]:
        deviations.append("last snapshot differs from status for at least one account")
    replayed = {a["id"]: replay(a, arrays, activation) for a in hf.ACCOUNTS}
    totals = {a_id: replayed_totals(result) for a_id, (result, _) in replayed.items()}
    returns, filled, worst = {}, {}, 0.0
    for account in hf.ACCOUNTS:
        returns[account["id"]], filled[account["id"]], gap = per_bar_returns(
            snaps[account["id"]], sample["ts"], activation, totals[account["id"]],
            PLACEHOLDER_WINDOW - 1 if account["kind"] == "hold" else 0)
        worst = max(worst, gap)
    checks["replay_vs_snapshot_max_abs_diff"] = worst
    checks["snapshot_bars_filled_from_replay"] = {k: len(v) for k, v in filled.items() if v}
    if any(filled.values()):
        deviations.append("per-bar returns for bars without a stored snapshot were taken from the engine replay on the "
                          f"stored candles: {sorted({t for v in filled.values() for t in v})}")
        if worst > 1e-9:
            raise ScoringError(f"replay_disagrees_with_snapshots:{worst}")
    elif worst > 1e-9:
        deviations.append(f"replay differs from stored snapshots by up to {worst}")

    strict = account_by_id(STRICT)
    strict_result, first = replayed[STRICT]
    entries, holds = entries_and_holds(strict_result.trades, first, n, strict["fill_delay"])
    observed = float(np.log1p(snaps[STRICT][-1][1]["total_return"]))
    primary = None
    if entries and state["status"] == "completed":
        primary = primary_test(strict, sample, entries, holds, draws, seed, observed)
        checks["null_identity_ok"] = primary["identity"]["ok"]
    accounts = {}
    for account in hf.ACCOUNTS:
        if account["kind"] != "rsi":
            continue
        result, account_first = replayed[account["id"]]
        e, h = entries_and_holds(result.trades, account_first, n, account["fill_delay"])
        metrics = snaps[account["id"]][-1][1]
        accounts[account["id"]] = {
            "entries": len(e), "round_trips": int(sum(t.side == "close" for t in result.trades)),
            "holding_bars": h, "return_over_cash": float(metrics["total_return"]),
            "max_drawdown": float(metrics["max_drawdown"]),
            **descriptive(account["id"], returns, returns[HOLD], result, account_first, boot_resamples, boot_block,
                          nw_lag, BOOT_SEED),
        }
    label, reason = classify(state["status"], entries, primary, accounts[STRICT], observed, mde_margin)
    return {
        "schema_version": 1, "note": "research/papers/results/hype_forward_per_bar_scoring_2026-11-30.md",
        "paper_only": True,
        "provenance": {"script_sha256": file_sha256(__file__), "script_git_head": head, "script_matches_head": clean,
                       "store_sha256": file_sha256(hf._path(home)), "python": platform.python_version(),
                       "numpy": np.__version__},
        "trial": {"status": state["status"], "reason": state["reason"], "sample_bars": n,
                  "max_bars": meta["max_bars"], "late_bars": state["late_bars"], "activation": activation,
                  "last_bar": int(sample["ts"][-1]) if n else None},
        "parameters": used, "deviations": deviations, "checks": checks,
        "primary": {"account": STRICT, "entries": len(entries), "holding_bars": holds, **(primary or {})},
        "label": label, "label_reason": reason,
        "partial": state["status"] != "completed",
        "existing_read_out_unchanged": "this label never replaces or raises the trade-count read-out verdict",
        "accounts": accounts,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--home", required=True, help="the trial's home directory (opened read-only)")
    parser.add_argument("--out", help="write the JSON report here (never inside --home)")
    parser.add_argument("--draws", type=int, default=DRAWS)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)
    if args.out and Path(args.out).resolve().is_relative_to(Path(args.home).expanduser().resolve()):
        parser.error("--out must not be inside the trial's home directory")
    try:
        report = score(args.home, draws=args.draws, seed=args.seed)
        text = json.dumps(report, indent=2, sort_keys=True)
        if args.out:
            Path(args.out).write_text(text + "\n")
    except (ScoringError, ValueError, OSError, sqlite3.Error) as exc:
        print(f"forward_per_bar: {exc}", file=sys.stderr)
        return 2
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
