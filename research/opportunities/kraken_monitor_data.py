"""Read public-data paper checkpoints. No collector start, refresh or trading path."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import zlib
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .kraken_walk_service import _checked

# Interpret the registration formats without importing either simulation stack.
# Changed code in one study must neither execute nor hide the other study.
WALK_SOURCES = [
    "kraken_allowance",
    "kraken_maker_study",
    "kraken_passive",
    "kraken_plus",
    "kraken_turnover",
    "kraken_walk",
    "kraken_walk_execution",
    "kraken_walk_feed",
    "kraken_walk_rules",
    "venue_repricing",
]
GRID_SOURCES = [
    "kraken_grid_audit.py",
    "kraken_grid_candles.py",
    "kraken_grid_engine.py",
    "kraken_grid_factorial.py",
    "kraken_grid_kernel.cpp",
    "kraken_grid_paper.py",
    "kraken_grid_plan.py",
    "kraken_turnover.py",
]
HOUR = 3600
WALK_TIMEOUT = 120  # kraken_walk.MAX_GAP
GRID_TIMEOUT = 35 * 60  # Two missed 15-minute polls plus a grace period.


def _panel(state: str, message: str, **values) -> dict:
    defaults = {
        "updated": None,
        "start": None,
        "end": None,
        "through": None,
        "next": None,
        "stale_after": None,
        "gaps": 0,
        "observations": 0,
        "decisions": 0,
        "skipped": 0,
        "hours": None,
        "required": None,
        "rows": [],
        "activity": [],
    }
    return {"state": state, "message": message, **defaults, **values}


def _file(directory: Path, name: str) -> Path:
    path = directory / name
    if not _checked(directory, directory=True) or not _checked(path):
        raise FileNotFoundError
    return path


def _sources(pins, names, suffix=""):
    if set(pins) != set(names):
        raise ValueError("Unexpected study inputs")
    for name in names:
        path = Path(__file__).with_name(name + suffix)
        if (
            not path.is_file()
            or hashlib.sha256(path.read_bytes()).hexdigest() != pins[name]
        ):
            raise ValueError("Study code changed")


def _sealed(path):
    record = json.loads(path.read_bytes())
    raw = json.dumps(
        record["data"], sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    digest = hashlib.sha256(raw.encode()).hexdigest()
    if digest != record["sha256"]:
        raise ValueError("Invalid grid digest")
    return record["data"], digest


def _utc(t):
    return datetime.fromtimestamp(t, UTC).isoformat()


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Invalid measure")
    return value


def _count(n: int) -> int:
    if type(n) is not int or n < 0:
        raise ValueError("Invalid counter")
    return n


def _bins(start: int, last: int) -> dict[int, int]:
    """At most 24 UTC buckets, clipped to the source's observation window."""
    end = last // HOUR
    return {t * HOUR: 0 for t in range(max(start // HOUR, end - 23), end + 1)}


def _walk_row(name, rule, profile, r, history) -> dict:
    maker, taker = _count(r["maker"]), _count(r["taker"])
    warning = "Unpriced inventory excluded from exit value." if r["unpriced"] else ""
    fields = {
        key: None if r[key] is None else _number(r[key])
        for key in (
            "tier",
            "volume",
            "maker_bp",
            "taker_bp",
            "delta_1d",
            "delta_7d",
            "delta_30d",
        )
    }
    if not r["held"].keys() <= {"BTC", "ETH", "SOL"}:
        raise ValueError("Unexpected walk holdings")
    return dict(
        id=name,
        family=rule.partition(":")[0],
        profile=profile,
        model="",
        coin=", ".join(sorted(r["held"])),
        gap=None,
        target=None,
        nav=_number(r["nav"]),
        net=_number(r["net"]),
        fees=_number(r["fees"]),
        dd=_number(r["drawdown"]),
        fills=maker + taker,
        maker=maker,
        taker=taker,
        cash=_number(r["cash"]),
        open=_count(r["resting"]),
        cycles=None,
        warning=warning,
        history=history,
        **fields,
    )


def _walk(directory: Path, now: int) -> dict:
    uri = _file(directory, "walk.sqlite3").absolute().as_uri() + "?mode=ro"
    # SQLite autocommit can otherwise mix the checkpoint and the following poll.
    with closing(sqlite3.connect(uri, uri=True, timeout=1)) as db:
        db.execute("BEGIN")
        manifest, status = db.execute(
            "SELECT manifest,status FROM walk WHERE id=1"
        ).fetchone()
        s = json.loads(zlib.decompress(status))
        m = json.loads(manifest)
        if m["schema"] != 1 or m["start_usd"] != 2500:
            raise ValueError("Unrecognized paper walk")
        _sources(m["code"], WALK_SOURCES, ".py")
        if s == {}:
            return _panel("waiting", "Waiting for the first public observation.")
        if s.get("suspended") and not s.get("at"):
            return _panel("error", "Paused before the first observation.")
        at, start = _count(s["at"]), _count(s["started"])
        if not 0 < start <= at <= now + 15:
            raise ValueError("Invalid walk clock")
        bins = _bins(start, at)
        # Each saved decision has a summary. Ordinary polls only carry a tape.
        decisions = db.execute(
            "SELECT at,summary FROM observations WHERE decision IS NOT NULL "
            "ORDER BY decision DESC LIMIT 48"
        ).fetchall()
        fills = db.execute(
            "SELECT detail FROM events WHERE kind='fill' AND observation > "
            "COALESCE((SELECT MAX(seq) FROM observations WHERE at<?), 0)",
            (min(bins),),
        ).fetchall()

    specs = m["accounts"]
    if len(specs) != 136 or s["accounts"].keys() != specs.keys():
        raise ValueError("Incomplete walk")
    for (detail,) in fills:
        hour = int(_number(json.loads(detail)["at"]) // HOUR) * HOUR
        if hour in bins:
            bins[hour] += 1
    history = {name: [] for name in specs}
    for stamp, raw in reversed(decisions):
        if not start <= _count(stamp) <= at:
            raise ValueError("Unexpected decision time")
        if stamp < at:
            decision = json.loads(zlib.decompress(raw))
            if decision["at"] != stamp or decision["accounts"].keys() != specs.keys():
                raise ValueError("Unmatched decision snapshot")
            for name in specs:
                history[name].append(
                    [stamp, _number(decision["accounts"][name]["net"])]
                )
    rows = []
    for name, (rule, profile) in specs.items():
        r = s["accounts"][name]
        if (
            profile not in ("app", "strict", "pro", "cash")
            or abs(_number(r["nav"]) - m["start_usd"] - _number(r["net"])) > 0.0001
        ):
            raise ValueError("Inconsistent account")
        history[name].append([at, r["net"]])
        rows.append(_walk_row(name, rule, profile, r, history[name]))

    state, message = "ok", "Receiving public market data."
    if s.get("suspended") or s.get("error"):
        state, message = "error", "Walk paused. Showing the last observed balances."
    elif now - at > WALK_TIMEOUT:
        state, message = "stale", "No walk update for over two minutes."
    elif s["gap"]:
        state, message = "warning", "Resuming after a gap. Open quotes were cancelled."
    elif any(row["warning"] for row in rows):
        state, message = "warning", "Some residual inventory could not be priced."
    return _panel(
        state,
        message,
        updated=at,
        start=start,
        through=int(_number(s["through"])),
        next=_count(s["next"]),
        stale_after=WALK_TIMEOUT,
        gaps=_count(s["gaps"]),
        observations=_count(s["observations"]),
        decisions=_count(s["decisions"]),
        skipped=_count(s["skipped"]),
        rows=rows,
        activity=[[h, n] for h, n in bins.items()],
    )


def _grid_row(r: dict, start: int, hours: int) -> dict:
    fills = _count(r["fills"])
    nav = _number(r["equity_usd"])
    initial = r["initial_usd"]
    # Daily marks cover 24-hour blocks from the start and any final partial block.
    daily = r.get("daily", [])
    if len(daily) != (hours + 23) // 24 or (daily and daily[-1] != nav):
        raise ValueError("Unexpected mark count")
    history = [
        [start + min(hours, 24 * i) * HOUR, _number(mark) - initial]
        for i, mark in enumerate(daily, 1)
    ]
    family = r["variant"] if r["strategy"] == "grid" else r["strategy"]
    return {
        "id": r["case_id"],
        "family": family,
        "model": r["model"],
        "coin": r["assets"],
        "profile": "",
        "gap": r["spacing_bp"],
        "target": r["target_bp"],
        "nav": nav,
        "net": nav - initial,
        "fees": _number(r["fees_usd"]),
        "dd": _number(r["max_drawdown_pct"]),
        "fills": fills,
        "maker": fills,
        "taker": 0,
        "tier": _count(r["peak_tier"]),
        "volume": _number(r["end_volume_usd"]) if hours else None,
        "cash": _number(r["cash_usd"]),
        "open": None,
        "cycles": _count(r["cycles"]),
        "warning": "Last mark is stale." if r.get("stale_end") else "",
        "history": history,
    }


def _grid_activity(rows, log, start, hours):
    bins = _bins(start, start + hours * HOUR - 1)
    counts = Counter()
    for line in log.splitlines():
        name, index, _ = line.split(maxsplit=2)
        offset = int(index)
        if not 0 <= offset < hours:
            raise ValueError("Invalid fill hour")
        counts[name] += 1
        hour = start + offset * HOUR
        if hour in bins:
            bins[hour] += 1
    if counts != Counter({r["id"]: r["fills"] for r in rows}):
        raise ValueError("Grid fill count mismatch")
    return [[h, n] for h, n in bins.items()]


def _grid(directory: Path, now: int) -> dict:
    # Read the immutable registration, then one atomic replacement of paper state.
    study, digest = _sealed(_file(directory, "study.json"))
    data, _ = _sealed(_file(directory, "paper.json"))
    s = data["report"]
    if (
        study["mode"] != "paper"
        or s["mode"] != "paper"
        or s["protocol_sha256"] != digest
    ):
        raise ValueError("Unrecognized grid study")
    _sources(study["sources"], GRID_SOURCES)
    start, end = _count(study["start"]), _count(study["end"])
    hours, required = _count(s["hours"]), study["duration_hours"]
    updated = int(datetime.fromisoformat(s["updated_utc"]).timestamp())
    through = _count(data["until"])
    if (
        required != 2160
        or start != (study["registered"] // HOUR + 1) * HOUR
        or end != start + required * HOUR
        or s["registered_utc"] != _utc(study["registered"])
        or s["updated_utc"] != _utc(updated)
        or updated < study["registered"]
        or s["start_utc"] != _utc(start)
        or s["end_utc"] != _utc(end)
        or s["observed_until_utc"] != _utc(through)
        or s["required_hours"] != required
        or updated > now + 15
        or through != min(end, updated // HOUR * HOUR)
        or hours != max(0, (through - start) // HOUR)
    ):
        raise ValueError("Grid clock mismatch")
    gaps = 0
    for coin in ("BCH", "LTC"):
        tape = data["tape"][coin]
        missing = _count(s["missing"][coin])
        if (
            len(tape) != 168 + (through - start) // HOUR
            or tape.count([0, 0, 0, 0, 0]) != missing
        ):
            raise ValueError("Unexpected tape coverage")
        gaps += missing
    final = hours == required
    status = "collecting" if hours else "waiting"
    if final:
        status = "inconclusive" if gaps else "complete"
    if status != s["status"]:
        raise ValueError("Inconsistent grid status")

    specs = {r["case_id"]: r for r in study["accounts"]}
    accounts = {r["case_id"]: r for r in s["accounts"]}
    if (
        len(specs) != 29
        or len(study["accounts"]) != 29
        or len(s["accounts"]) != 29
        or accounts.keys() != specs.keys()
    ):
        raise ValueError("Incomplete grid")
    rows = []
    for key, spec in specs.items():
        r = accounts[key]
        if (
            spec["initial_usd"] != 2500
            or spec["assets"] not in ("", "BCH", "LTC")
            or spec["variant"] not in ("reference", "inventory", "trend", "combined")
            or spec["window"] != "forward"
            or spec["strategy"] not in ("hold", "cash", "grid")
            or spec["model"] not in ("base", "stress", "none")
            or any(r[k] != value for k, value in spec.items())
        ):
            raise ValueError("Grid parameters changed")
        rows.append(_grid_row(r, start, hours))

    state, message = "ok", "Collecting completed hourly candles."
    if final:
        state, message = (
            ("warning", "Inconclusive due to missing candles.")
            if gaps
            else ("complete", "Observation window complete.")
        )
    elif now - updated > GRID_TIMEOUT:
        state, message = "stale", "No grid refresh for over 35 minutes."
    elif gaps:
        state, message = "warning", "Missing candles prevent a final decision."
    elif not hours:
        state, message = "waiting", "Waiting for the first completed hour."
    return _panel(
        state,
        message,
        updated=updated,
        start=start,
        end=end,
        through=through,
        next=None if final else start + (hours + 1) * HOUR,
        stale_after=None if final else GRID_TIMEOUT,
        gaps=gaps,
        observations=hours,
        hours=hours,
        required=required,
        rows=rows,
        activity=_grid_activity(rows, s["fill_log"], start, hours),
    )


def snapshot(root: Path, now: int) -> dict:
    """Keep a bad or missing study from hiding the other one. Never publish raw errors."""
    results = {}
    for name, directory, reader in (
        ("walk", "kraken-forward", _walk),
        ("grid", "kraken-grid-paper", _grid),
    ):
        try:
            results[name] = reader(root / directory, now)
        except FileNotFoundError:
            results[name] = _panel("unavailable", "No saved paper checkpoint.")
        except (
            OSError,
            sqlite3.Error,
            zlib.error,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            IndexError,
            OverflowError,
            RecursionError,
        ):
            results[name] = _panel("error", "Could not verify the paper checkpoint.")
    return results
