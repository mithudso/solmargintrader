"""Prospective Kraken hourly grid comparison. Public data and paper balances only."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from . import kraken_grid_candles as feed
from . import kraken_grid_engine as engine
from . import kraken_grid_factorial as factorial
from . import kraken_grid_plan as plan
from .kraken_grid_audit import audit
from .kraken_walk_service import _checked

DEFAULT = Path.home() / ".local/share/solmargintrader/kraken-grid-paper"
VERSION = "1.0.0"
HOUR = 3600
WARMUP = 168
HOURS = 90 * 24
COINS = ("BCH", "LTC")
MODELS = ("base", "stress")
GAP = [0, 0, 0, 0, 0]


def utc(t: int) -> str:
    return datetime.fromtimestamp(t, UTC).isoformat()


def _encode(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _sha(value: object) -> str:
    return hashlib.sha256(_encode(value)).hexdigest()


def protocol(registered: int) -> dict:
    """Fix the first future boundary and the economic code, excluding presentation."""
    start = (registered // HOUR + 1) * HOUR
    end = start + HOURS * HOUR
    rows = []
    for base in factorial.cases():
        if base["window"] != "development":
            continue
        key = base["universe"], base["spacing_bp"], base["target_bp"]
        if base["strategy"] == "grid" and key not in factorial.FIXED:
            continue
        if base["strategy"] == "hold" and key[0] not in COINS:
            continue
        rows.append(
            dict(
                base,
                case_id=base["case_id"].replace("-development-", "-forward-"),
                window="forward",
                start_utc=utc(start),
                end_exclusive_utc=utc(end),
            )
        )
    if len(rows) != 29 or len({r["case_id"] for r in rows}) != 29:
        raise ValueError("incomplete forward design")
    files = [Path(__file__), engine.KERNEL] + [
        Path(__file__).with_name("kraken_" + s + ".py")
        for s in (
            "grid_candles",
            "grid_factorial",
            "grid_engine",
            "grid_audit",
            "grid_plan",
            "turnover",
        )
    ]
    return {
        "version": VERSION,
        "mode": "paper",
        "registered": registered,
        "start": start,
        "end": end,
        "seed_hours": WARMUP,
        "duration_hours": HOURS,
        "accounts": rows,
        "tiers": plan.manifest()["tiers"],
        "sources": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "decision": "At 90 days with complete data, require both models to clear cash and hold after 1% inventory discounts, drawdown at most 25%, 30 cycles and two fills per day. Individual changes must also beat the reference without extra drawdown. Combined must also dominate both individual rules. No reselection.",
    }


def _write(path: Path, raw: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def _validate_candles(bars: dict, before: int) -> None:
    if set(bars) != set(COINS):
        raise ValueError("incomplete public pairs")
    for samples in bars.values():
        if not samples:
            raise ValueError("missing market observations")
        for stamp, values in samples.items():
            if (
                stamp % HOUR
                or stamp >= before
                or len(values) != 5
                or any(type(v) is not int or v <= 0 for v in values)
            ):
                raise ValueError("invalid or unfinished candle")
            o, h, l, c, _ = values
            if not l <= min(o, c) <= max(o, c) <= h:
                raise ValueError("invalid price range")


def extend(study: dict, old: dict, bars: dict, now: int) -> dict:
    """Append only closed hours. Never silently replace an overlapping observation."""
    first = study["start"] - WARMUP * HOUR
    current = now // HOUR * HOUR
    until = min(current, study["end"])
    _validate_candles(bars, current)
    if old:
        prior = old["until"]
        if prior > until:
            raise ValueError("clock moved backwards")
        if prior < current - 720 * HOUR:
            raise ValueError("lost Kraken history beyond the public window")
    else:
        prior = first
        if current != study["start"] - HOUR:
            raise ValueError("late initial observation")
    result = {}
    for coin in COINS:
        saved = old["tape"][coin] if old else []
        if first + len(saved) * HOUR != prior:
            raise ValueError("saved hours lost alignment")
        for t, v in bars[coin].items():
            if first <= t < prior and saved[(t - first) // HOUR] != v:
                raise ValueError("Kraken revised a frozen candle")
        result[coin] = saved + [
            bars[coin].get(t, GAP) for t in range(prior, until, HOUR)
        ]
        if not old and GAP in result[coin]:
            raise ValueError("incomplete initial signal history")
    return {"until": until, "tape": result}


def _qualifies(row: dict, hold: dict, comparators: list[dict]) -> bool:
    end = row["equity_usd"] - 0.01 * row["inventory_usd"]
    benchmark = hold["equity_usd"] - 0.01 * hold["inventory_usd"]
    return (
        end > max(plan.INITIAL_USD, benchmark)
        and row["max_drawdown_pct"] <= 25
        and row["cycles"] >= 30
        and row["fills_per_day"] >= 2
        and all(
            row["equity_usd"] > r["equity_usd"]
            and row["max_drawdown_pct"] <= r["max_drawdown_pct"]
            for r in comparators
        )
    )


def comparisons(accounts: list[dict], final: bool) -> list[dict]:
    groups = []
    for coin, g, s in factorial.FIXED:
        for model in MODELS:
            peers = [
                r for r in accounts if r["model"] == model and r["universe"] == coin
            ]
            (hold,) = [r for r in peers if r["strategy"] == "hold"]
            arms = {
                r["variant"]: r
                for r in peers
                if (r["spacing_bp"], r["target_bp"]) == (g, s)
            }
            paired = factorial.interaction(arms)
            allowed = None
            if final:
                allowed = []
                for name, row in arms.items():
                    rivals = [] if name == "reference" else [arms["reference"]]
                    if name == "combined":
                        rivals += [arms["inventory"], arms["trend"]]
                    if _qualifies(row, hold, rivals):
                        allowed.append(name)
            groups.append(
                dict(
                    paired,
                    universe=coin,
                    spacing_bp=g,
                    target_bp=s,
                    model=model,
                    hold_pct=hold["return_pct"],
                    qualified=allowed,
                )
            )
    return groups


def _flat(row: dict) -> dict:
    return dict(
        row,
        equity_usd=plan.INITIAL_USD,
        cash_usd=plan.INITIAL_USD,
        inventory_usd=0,
        max_drawdown_pct=0,
        return_pct=0,
        fees_usd=0,
        fills=0,
        cycles=0,
        peak_tier=1,
        fills_per_day=0,
        markout_bp=None,
        realized_usd=0,
        unrealized_usd=0,
        turnover_usd=0,
    )


def evaluate(study: dict, data: dict, now: int) -> dict:
    """Replay the immutable prefix. No order gateway and no writes to the original walk."""
    elapsed = max(0, (data["until"] - study["start"]) // HOUR)
    missing = {coin: bars.count(GAP) for coin, bars in data["tape"].items()}
    status = "waiting" if not elapsed else "collecting"
    if elapsed == HOURS:
        status = "inconclusive" if any(missing.values()) else "complete"
    accounts = [_flat(r) for r in study["accounts"]]
    fills = ""
    verified = {}
    if elapsed:
        bars = {coin: np.asarray(data["tape"][coin], dtype=np.int64) for coin in COINS}
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            exe = engine.compile_engine(dest)
            results, files = engine.simulate(
                exe,
                engine.encode(dest, bars),
                list(COINS),
                study["accounts"],
                dest,
                warmup=WARMUP,
            )
            verified = audit(results, bars, files, warmup=WARMUP)
            fills = "".join(f.read_text(encoding="ascii") for f in files)
        accounts = []
        for r in results:
            if sum(r["tier_hours"]) != elapsed:
                raise ValueError("unexpected trading clock")
            mark = r["daily"][-1]
            r.update(
                equity_usd=mark,
                return_pct=100 * (mark / plan.INITIAL_USD - 1),
                fills_per_day=r["fills"] * 24 / elapsed,
                peak_tier=max(i + 1 for i, n in enumerate(r["tier_hours"]) if n),
                markout_bp=r["markout_bp"] if r["markout_count"] else None,
                unrealized_usd=r["inventory_usd"] - r["open_cost_usd"],
            )
            accounts.append(r)
    effects = comparisons(accounts, status == "complete")
    winners = []
    if status == "complete":
        for coin, g, s in factorial.FIXED:
            pair = [
                set(t["qualified"])
                for t in effects
                if (t["universe"], t["spacing_bp"], t["target_bp"]) == (coin, g, s)
            ]
            winners.extend(
                f"{coin}-{g}-{s}-{arm}" for arm in sorted(set.intersection(*pair))
            )
    return {
        "mode": "paper",
        "registered_utc": utc(study["registered"]),
        "start_utc": utc(study["start"]),
        "end_utc": utc(study["end"]),
        "observed_until_utc": utc(data["until"]),
        "updated_utc": utc(now),
        "hours": elapsed,
        "required_hours": HOURS,
        "status": status,
        "missing": missing,
        "accounts": accounts,
        "comparisons": effects,
        "passed_both": winners if status == "complete" else None,
        "protocol_sha256": _sha(study),
        "audit": verified,
        "fill_log": fills,
    }


def _load(path: Path) -> dict:
    obj = json.loads(path.read_bytes())
    if _sha(obj["data"]) != obj["sha256"]:
        raise ValueError("paper state digest mismatch")
    return obj["data"]


def _sealed(data: dict) -> bytes:
    return _encode({"sha256": _sha(data), "data": data})


def _observe() -> tuple[dict, int]:
    started = int(time.time())
    bars = feed.fetch()
    now = int(time.time())
    if started // HOUR != now // HOUR:
        raise ValueError("clock crossed a UTC hour, retry on next poll")
    return bars, now


def run(state: Path, action: str) -> dict:
    """Keep registration immutable. Publication follows the audited state replacement."""
    from .kraken_grid_paper_report import render

    if action not in ("init", "step", "status"):
        raise ValueError("unknown paper action")
    registration = state / "study.json"
    history = state / "paper.json"
    if action == "init":
        if state.exists() or state.is_symlink():
            raise FileExistsError("choose an unused paper directory")
        bars, now = _observe()
        study = protocol(now)
        data = extend(study, {}, bars, now)
        state.mkdir(parents=True, mode=0o700, exist_ok=False)
        _write(registration, _sealed(study))
    if (
        not _checked(state, directory=True)
        or state.stat().st_mode & 0o077
        or not _checked(registration)
    ):
        raise ValueError("missing or unsafe paper registration")
    with registration.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        study = _load(registration)
        if study != protocol(study["registered"]):
            raise ValueError("protocol changed, keep the original study frozen")
        old = _load(history) if _checked(history) else {}
        if old and old["report"]["protocol_sha256"] != _sha(study):
            raise ValueError("foreign study history")
        if action == "status":
            if not old:
                raise ValueError("initial paper state missing")
            return old["report"]
        if action == "step":
            if old and old["until"] == study["end"]:
                # A crash can occur between the two atomic replacements.
                dashboard = state / "index.html"
                output = render(old["report"]).encode("utf-8")
                if not _checked(dashboard) or dashboard.read_bytes() != output:
                    _write(dashboard, output)
                return old["report"]
            bars, now = _observe()
            data = extend(study, old, bars, now)
        if old and old["until"] == data["until"]:
            report = {**old["report"], "updated_utc": utc(now)}
        else:
            report = evaluate(study, data, now)
        html = render(report)
        _write(history, _sealed({**data, "report": report}))
        _write(state / "index.html", html.encode("utf-8"))
        return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "step", "status"))
    parser.add_argument("--state", type=Path, default=DEFAULT)
    args = parser.parse_args()
    r = run(args.state, args.action)
    print(
        json.dumps(
            {
                k: r[k]
                for k in (
                    "mode",
                    "status",
                    "registered_utc",
                    "start_utc",
                    "end_utc",
                    "observed_until_utc",
                    "hours",
                    "required_hours",
                    "missing",
                    "passed_both",
                    "protocol_sha256",
                )
            }
            | {
                "accounts": len(r["accounts"]),
                "fills": sum(a["fills"] for a in r["accounts"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
