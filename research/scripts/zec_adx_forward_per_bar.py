"""Read-only, fixed-window companion to the lab's frozen ZEC daily ADX test."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from backtester.core.engine import run_backtest
from backtester.core.strategies import build
from research.lab import evaluate as ev
from research.lab import forward as fwd
from research.lab.protocol import load
from research.lab.space import make

DAYS = 365
STEP = 86_400
FREEZE = 1795996800
FREEZE_SHA256 = "6b939cf5ab9140410d1dd466ee986b60503bcf8572d8d6310576b7ded0402eed"
COST = [60.0, 0.0]
DRAWS = 2_000
SEED = 20261130
BOOT_SEED = 20261201


def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_freeze(directory):
    path = directory / fwd.FROZEN
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != FREEZE_SHA256:
        raise ValueError("input is not the registered ZEC daily ADX freeze")
    frozen = json.loads(content)
    if frozen["code"] != fwd._code_hashes():
        raise ValueError("load the exact frozen lab and engine source before scoring")
    return frozen


def changes(result, first, capital):
    equity = np.append(capital, result.equity[first:])
    if not np.all(np.isfinite(equity)) or np.any(equity <= 0):
        raise ValueError("unusable net equity curve")
    return np.diff(np.log(equity))


def schedule_result(bars, cfg, closed, open_entry):
    target = np.zeros(len(bars["ts"]))
    for entry, exit_ in closed:
        target[entry - 1:exit_ - 1] = 1.0
    if open_entry is not None:
        target[open_entry - 1:] = 1.0
    return run_backtest(ev.ScheduledExposure(target, 0), bars, cfg, close_at_end=False)


def timing_null(bars, cfg, exposure, observed, *, draws=DRAWS):
    n = len(exposure)
    held = np.abs(exposure) > 1e-12
    transitions = np.diff(np.r_[False, held, False].astype(int))
    entries, exits = np.flatnonzero(transitions == 1), np.flatnonzero(transitions == -1)
    if not entries.size:
        return None
    if entries[0] < 1:
        raise ValueError("candidate traded before its first eligible open")
    open_entry = int(entries[-1]) if exits[-1] == n else None
    closed = [(int(e), int(x)) for e, x in zip(entries, exits, strict=True) if x < n]
    replay = schedule_result(bars, cfg, closed, open_entry)
    if (not np.allclose(changes(replay, 0, cfg.initial_capital), observed, rtol=0, atol=1e-9)
            or not np.allclose(replay.exposure, exposure, rtol=0, atol=1e-9)):
        raise ValueError("reconstructed exposure and per-bar P&L do not match the frozen rule")
    if not closed:
        return None  # The only holding is anchored by its right-censored end.
    lengths = np.asarray([x - e for e, x in closed])
    stop = n if open_entry is None else open_entry
    idle = stop - 1 - int(np.sum(lengths + 1))
    if idle < 0:
        raise ValueError("closed holdings do not fit before the open or terminal bar")
    rng = np.random.default_rng(SEED)
    null = np.empty(draws)
    for i in range(draws):
        sizes = rng.permutation(lengths)
        slots = np.sort(rng.choice(idle + len(sizes), size=len(sizes), replace=False))
        starts = 1 + slots - np.arange(len(sizes)) + np.r_[0, np.cumsum(sizes + 1)[:-1]]
        result = schedule_result(bars, cfg, list(zip(starts, starts + sizes, strict=True)), open_entry)
        null[i] = changes(result, 0, cfg.initial_capital).sum()
    total = float(observed.sum())
    return {"draws": draws, "seed": SEED, "p": (1 + int(np.sum(null >= total - 1e-12))) / (draws + 1),
            "q05": float(np.quantile(null, 0.05)), "median": float(np.median(null)),
            "q95": float(np.quantile(null, 0.95)), "observed_log_return": total,
            "closed_holding_days": lengths.tolist(), "open_holding_days": n - open_entry if open_entry else 0}


def alpha_beta(returns, passive, lag=7):
    design = np.column_stack((np.ones(len(passive)), passive))
    coefs, _, rank, _ = np.linalg.lstsq(design, returns, rcond=None)
    if rank < 2:
        return None
    bread = np.linalg.inv(design.T @ design)
    scores = design * (returns - design @ coefs)[:, None]
    meat = scores.T @ scores
    for k in range(1, lag + 1):
        cross = scores[k:].T @ scores[:-k]
        meat += (1 - k / (lag + 1)) * (cross + cross.T)
    se = math.sqrt(max(0.0, float((bread @ meat @ bread)[0, 0])))
    alpha = float(coefs[0])
    return {"alpha_daily": alpha, "beta": float(coefs[1]), "lag": lag,
            "alpha_interval95": [alpha - 1.96 * se, alpha + 1.96 * se]}


def score(directory, data, *, now=None):
    frozen = read_freeze(directory)
    last = frozen["freeze_ts"] + DAYS * STEP
    if (datetime.now(UTC).timestamp() if now is None else now) < last + STEP:
        raise ValueError("registered window is still open; no scoring before 2027-12-01 00:00 UTC")
    data_sha = sha256(data)
    arrays, _ = load(data, "ZEC", "1d", end=datetime.fromtimestamp(last, UTC).date().isoformat(), run="latest")
    ts = arrays["ts"]
    first = int(np.searchsorted(ts, frozen["freeze_ts"], side="right"))
    expected = frozen["freeze_ts"] + np.arange(1, DAYS + 1) * STEP
    if not np.array_equal(ts[first:], expected):
        raise ValueError("the frozen daily calendar is incomplete or includes an out-of-window day")
    fwd._check_history(frozen, arrays, first)

    factory = make(frozen["spec"])
    warm = int(factory().warmup_bars())
    sample = {key: values[first:] for key, values in arrays.items()}
    history = {key: values[first - warm:] for key, values in arrays.items()}
    cfg = ev.config("1d", *COST)
    rule = run_backtest(factory(), history, cfg, close_at_end=False)
    log_returns = changes(rule, warm, cfg.initial_capital)
    market = run_backtest(build("buy_and_hold"), sample, cfg, close_at_end=False)
    log_hold = changes(market, 0, cfg.initial_capital)
    exposure = rule.exposure[warm:]
    realized, _ = ev.episodes_of(np.expm1(log_returns), exposure)
    recorded = {int(t): e for t, e in zip(expected, exposure, strict=True)}
    decision_path = directory / fwd.DECISIONS
    ledger = decision_path.read_bytes() if decision_path.is_file() else b""
    decisions = [json.loads(line) for line in ledger.splitlines() if line.strip()]
    seen = set()
    for row in decisions:
        ts_i = row["ts"]
        if ts_i in recorded:
            if ts_i in seen or not math.isclose(row["exposure"], recorded[ts_i], abs_tol=1e-9, rel_tol=0):
                raise ValueError("duplicate or inconsistent recorded exposure inside the scoring window")
            seen.add(ts_i)
    null = timing_null(sample, cfg, exposure, log_returns)
    fit = alpha_beta(log_returns, log_hold)
    paired = ev.paired_difference(log_returns, log_hold, block=7, draws=10_000, seed=BOOT_SEED)
    if sha256(data) != data_sha:
        raise ValueError("the candle cache changed during scoring; use a preserved copy")
    if not np.any(exposure > 1e-12):
        label = "No entries"
    elif null is not None and null["p"] <= 0.05 and fit and fit["alpha_interval95"][0] > 0 and log_returns.sum() > 0:
        label = "Exposure-matched signal in frozen replay"
    else:
        label = "Timing advantage not established"
    equity = np.append(cfg.initial_capital, rule.equity[warm:])
    drawdown = float(np.max(1 - equity / np.maximum.accumulate(equity)))
    return {"paper_only": True, "evidence": "fixed-window frozen cache replay", "bars": DAYS,
            "last_bar_utc": datetime.fromtimestamp(last, UTC).isoformat(), "recorded_exposures": len(seen),
            "fee_bps_per_side": COST[0], "slippage_bps_per_side": COST[1], "label": label,
            "closed_round_trips": len(realized), "exposure_share": float(np.mean(exposure > 1e-12)),
            "return_over_cash": float(np.expm1(log_returns.sum())), "passive_net_return": float(np.expm1(log_hold.sum())),
            "max_drawdown": drawdown, "paired_daily_log_difference": paired, "alpha_beta": fit, "timing_null": null,
            "original_gate": "companion only; original first read at 30 exits retains its own verdict",
            "provenance": {"freeze_sha256": FREEZE_SHA256, "candle_cache_sha256": data_sha,
                           "decision_ledger_sha256": hashlib.sha256(ledger).hexdigest() if ledger else None,
                           "script_sha256": sha256(Path(__file__)), "numpy": np.__version__}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-dir", type=Path, required=True)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--check", action="store_true", help="validate source and contract hashes without opening data")
    args = parser.parse_args()
    if not args.check and args.data is None:
        parser.error("--data is required when scoring")
    try:
        if args.check:
            read_freeze(args.freeze_dir)
            print("Verified ZEC ADX freeze and engine/lab source hashes.")
        else:
            print(json.dumps(score(args.freeze_dir, args.data), indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, fwd.ForwardError) as exc:
        parser.exit(1, f"ZEC daily ADX read-out: {exc}\n")


if __name__ == "__main__":
    main()
