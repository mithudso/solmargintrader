"""Single writer for the shared paper portfolio. No wallet or order transport."""

import fcntl
import json
import os
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager

from . import bars, console, forward, market, rotation, venues
from . import monitor_study as study

# The service can add status fields without changing portfolio or plan identity.
MONITOR_VERSION = "2.6.0"


@contextmanager
def owner(path):
    """Own the service across quote reads, without blocking SQLite clients."""
    fd = os.open(
        path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
    )
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def fresh(spec, snap, now):
    try:
        venues._match(spec, snap)
        market._number(snap.get("price"))
    except ValueError:
        return False
    return type(snap.get("at")) is int and 0 <= now - snap["at"] < market.MAX_AGE


def inspect_market(spec, test, snap, state, now):
    key = spec["market"]
    current = fresh(spec, snap, now)
    details = test["details"] if test else []
    leader = max(
        (d for d in details if d["trades"]), key=lambda d: d["net"], default=None
    )
    ready = bool(current and spec["tradable"] and snap["tradable"])
    row = {
        "market": key,
        "symbol": spec["symbol"],
        "venue": spec["venue"],
        "leverage": spec["leverage"],
        "tradable": ready,
        "at": snap["at"] if current else None,
        "price": snap["price"] if current else None,
        "status": spec["status"],
        "tested_at": test and test["tested_at"],
        "details": details,
        "approved": sum(d["net"] > 0 and d["trades"] > 0 for d in details),
        "tests": len(details),
        "net": leader and leader["net"],
        "leader": leader and leader["id"],
        "strategy": None,
        "signal": None,
    }
    if not ready:
        if spec["tradable"]:
            row["status"] = (
                "Quote unavailable" if not current else "Entries unavailable"
            )
        return row, None
    # Manual entries can be queued before the first strategy test finishes.
    row.update(venues._identity(spec))
    if not test:
        row["status"] = "Awaiting test data"
        return row, None
    try:
        plan, row["status"] = study.candidate(test, snap, now)
    except (ValueError, ArithmeticError):
        row["status"] = "Signal unavailable"
        return row, None
    if not plan:
        return row, None
    bar = test["rows"][-1].time
    previous = state["used"].get(key)
    if previous is None and key in study.DAILY:
        previous = state["used"].get(spec["symbol"])
    row["strategy"] = plan["id"]
    if previous is not None and previous >= bar:
        row["status"] = "Signal already used"
        return row, None
    last = state["last_exit"]
    if last and (
        snap["at"] * 1_000_000 < last["observed_us"]
        or (console.key(last) == key and last["recorded_at"] >= bar + test["interval"])
    ):
        row["status"] = "Awaiting a new signal after exit"
        return row, None
    row["signal"] = plan["side"]
    return row, plan


def _open(spec, snap, side, now, test=None, plan=None):
    if not fresh(spec, snap, now) or not spec["tradable"] or not snap["tradable"]:
        raise ValueError("market unavailable")
    p = venues.open_position(spec, side, snap)
    key = spec["market"]
    # Preserve the exit definition and venue even if the catalog changes.
    if plan and "daily" in test:
        p.update(plan=plan, spec=spec)
    else:
        if spec["venue"] == "1000x":
            # Freeze the entry terms even if the catalog refreshes mid-trade.
            spec = dict(spec, terms=snap["terms"])
        p.update(
            rules=study.rules(spec, spec.get("terms")),
            spec=spec,
            strategy=plan["id"] if plan else "Manual",
        )
    interval = (
        bars.DAY if key in study.DAILY else (60 if spec["venue"] == "1000x" else 3600)
    )
    p.update(
        market=key,
        signal_bar=test["rows"][-1].time if plan else (now // interval - 1) * interval,
    )
    if not rotation._valid_position(p):
        raise ValueError("invalid paper position")
    return p


def advance(state, manual):
    p = state["position"]
    if "rules" not in p:
        reason = rotation._update_held(state)
        return reason or ("manual" if manual else None)
    spec = p["spec"]
    snap = venues.quote(spec)
    if not fresh(spec, snap, int(time.time())):
        raise ValueError("stale mark")

    marked, reason = forward.mark_position(spec, p, snap, p["rules"])
    state["position"] = marked
    if "funding_bps" in snap and snap["funding_bps"] is None:
        state["error"] = "Funding unavailable. Using prior rate without credits."
    if manual and (spec["venue"] != "1000x" or marked["can_close"]):
        return reason or "manual"
    return reason


def pending(db):
    return db.execute(
        "SELECT id,created,payload FROM paper_actions WHERE result IS NULL"
    ).fetchone()


def control(db):
    return db.execute("SELECT auto,requested,completed FROM monitor").fetchone()


def transact(db, catalog, quotes, tests, *, allow_auto):
    """Read prices outside the write lock. Recheck authority just before commit."""
    state = rotation._load(db)
    held = state["position"]
    action = pending(db)
    params = json.loads(action["payload"]) if action else {}
    auto, generation, _ = control(db)
    now = int(time.time())
    if now < (state["checked"] or 0):
        raise ValueError("clock moved backwards")
    error = state["error"]
    state["error"] = None
    reason = entry = None
    signal_expires = None
    response = "Request expired. Review the position before trying again."
    timely = action and 0 <= now - action["created"] <= console.TTL
    manual = (
        timely
        and held
        and params["action"] == "close"
        and params["market"] == console.key(held)
        and params["opened"] == held["opened"]
    )
    if held:
        try:
            reason = advance(state, manual)
            if manual:
                response = (
                    "Closed paper position"
                    if reason
                    else "Close unavailable during the 15 second hold"
                )
        except (OSError, ValueError):
            state["error"] = "Held quote unavailable. Still watching."
            if manual:
                response = "No close. Fresh mark unavailable."
    elif timely and params["action"] == "trade":
        try:
            spec = catalog[params["market"]]
            venues._match(spec, params.get("listing"))
        except (ValueError, KeyError):
            response = "No entry. Review the current market listing and feed."
        else:
            try:
                snap = venues.quote(spec)
                entry = _open(spec, snap, params["side"], int(time.time()))
                response = "Opened paper position"
            except (OSError, ValueError, KeyError):
                response = "No entry. Market, price or size unavailable."
    elif not action and auto and allow_auto:
        candidates = []
        for key, spec in catalog.items():
            _, plan = inspect_market(spec, tests.get(key), quotes.get(key), state, now)
            if plan:
                candidates.append((plan["historical_net"], key, plan))
        for _, key, plan in sorted(candidates, reverse=True):
            spec = catalog[key]
            try:
                snap = venues.quote(spec)
                clock = int(time.time())
                _, latest = inspect_market(spec, tests[key], snap, state, clock)
                if latest != plan:
                    continue
                entry = _open(spec, snap, plan["side"], clock, tests[key], plan)
                signal_expires = entry["signal_bar"] + 2 * tests[key]["interval"]
                break
            except (ValueError, OSError):
                continue
    with db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        enabled, latest, completed = control(db)
        # A fresh quote can outlive the signal while we wait for the writer.
        if entry and (
            not 0 <= now - entry["at"] < market.MAX_AGE
            or (signal_expires is not None and now >= signal_expires)
        ):
            entry = None
            response = "Paper entry expired before commit"
            console.event(db, now, "warning", response)
        if action:
            if not 0 <= now - action["created"] <= console.TTL:
                entry = None
                if reason == "manual":
                    reason = None
                response = "Request expired. Review the position before trying again."
            elif (
                reason == "manual"
                and not 0 <= now - state["position"]["at"] < market.MAX_AGE
            ):
                # A delayed write must not fill a manual close at an expired
                # mark. Independent stops and liquidations still settle.
                reason = None
                response = "No close. Fresh mark unavailable."
            db.execute(
                "UPDATE paper_actions SET result=? WHERE id=?", (response, action["id"])
            )
            console.event(db, now, "result", response)
        elif entry and (
            not enabled
            or generation != latest
            or completed != latest
            or db.execute(
                "SELECT 1 FROM paper_actions WHERE result IS NULL LIMIT 1"
            ).fetchone()
        ):
            entry = None
        if reason:
            rotation._finish(db, state, reason, now)
        if entry:
            state["used"][entry["market"]] = entry["signal_bar"]
            state.update(position=entry, next_stall=(now // bars.DAY + 1) * bars.DAY)
            rotation._event(db, now, "entry", entry)
        if state["error"] != error:
            console.event(
                db,
                now,
                "warning" if state["error"] else "data",
                state["error"] or "Mark updates resumed",
            )
        state["checked"] = now
        rotation._equity(state, state["position"])
        db.execute("UPDATE portfolio SET data=? WHERE id=1", (rotation._json(state),))
        db.execute("UPDATE monitor SET heartbeat=?", (now,))
    return bool(reason)


class Board:
    """Run catalog, price and strategy reads independently of the held position."""

    def __init__(self, pool):
        self.pool = pool
        self.catalog = {}
        self.quotes = {}
        self.tests = {}
        self.jobs = {}
        self.due = {}
        self.waiting = set()
        self.generation = 0
        self.last_publish = 0
        self.published_variants = {}
        self.changed = True
        self.errors = {}
        self.rerun = set()
        self.force_daily = False
        self.reported_errors = {}
        self.awaiting_quotes = True

    def after_exit(self):
        # Leave still-fresh prices visible for manual controls. Auto needs a
        # new comparison that began after the previous exit was committed.
        if "quotes" in self.jobs:
            self.rerun.add("quotes")
        self.awaiting_quotes = True
        self.due["quotes"] = 0
        self.changed = True

    def submit(self, key, fn, *args):
        self.jobs[key] = self.pool.submit(fn, *args)

    def refresh(self, requested):
        self.generation = requested
        self.waiting = {"catalog"}
        if "catalog" in self.jobs:
            self.rerun.add("catalog")
        self.due["catalog"] = 0
        self.changed = True

    def open_markets(self):
        # Closed listings can still supply marks for an existing position.
        return {k for k, spec in self.catalog.items() if spec["tradable"]}

    def _catalog(self, result):
        if not result:
            raise ValueError("empty catalog")
        # A ticker can survive a change of contract or feed. A completed
        # job from the old catalog must not repopulate the replacement.
        retired = {
            key
            for key, spec in self.catalog.items()
            if key not in result
            or spec["tradable"] != result[key]["tradable"]
            or venues._identity(spec) != venues._identity(result[key])
        }
        # An intraday filter must not inherit BTC from a replaced feed.
        relist = {
            self.catalog[k]["venue"]
            for k in retired
            if self.catalog[k]["symbol"] == "BTC"
        }
        relist.update(
            result[k]["venue"]
            for k in result.keys() - self.catalog.keys()
            if result[k]["symbol"] == "BTC"
        )
        retired.update(
            k
            for k, spec in self.catalog.items()
            if spec["venue"] in relist and k not in study.DAILY
        )
        for key in retired:
            self.tests.pop(key, None)
            self.quotes.pop(key, None)
            self.errors.pop(key, None)
            self.due.pop(key, None)
            if key not in result or not result[key]["tradable"]:
                self.waiting.discard(key)
            if key in self.jobs:
                self.rerun.add(key)
        if retired and "quotes" in self.jobs:
            self.rerun.add("quotes")
        if (retired | (result.keys() - self.catalog.keys())) & study.DAILY:
            self.due["daily"] = 0
            self.force_daily = True
            if "daily" in self.jobs:
                self.rerun.add("daily")
        self.catalog = result
        if not self.open_markets() & study.DAILY:
            self.errors.pop("daily", None)
        self.due["quotes"] = 0
        if "catalog" in self.waiting:
            self.waiting = self.open_markets()
            # Keep old prices visible, but only rank the refreshed universe
            # after a quote round has started and finished for that catalog.
            self.awaiting_quotes = True
            # A refresh must include a new evaluation even when another
            # scheduled evaluation was already in flight.
            self.rerun.update(self.jobs)
            for key in result:
                self.due[key] = 0
            self.due["daily"] = 0

    def _finish(self, key, future, now):
        result = future.result()
        if key == "catalog":
            self._catalog(result)
            self.due[key] = now + 300
        elif key == "quotes":
            self.quotes = result
            self.awaiting_quotes = False
            self.due[key] = now + 4
        elif key == "daily":
            active = self.open_markets() & study.DAILY
            for name in study.DAILY:
                if name in result and name in active:
                    self.tests[name] = result[name]
                else:
                    self.tests.pop(name, None)
            retry = bool(active - result.keys())
            self.due[key] = min(
                now + (60 if retry else 1200), (now // bars.DAY + 1) * bars.DAY
            )
        else:
            self.tests[key] = result
            step = result["interval"]
            self.due[key] = max(now + 3, (result["rows"][-1].time + 2 * step) + 1)
            if result.get("btc_missing"):
                self.due[key] = min(self.due[key], now + 30)

    def update(self, db):
        now = int(time.time())
        _, requested, completed = control(db)
        if requested > self.generation and not self.waiting:
            self.refresh(requested)
        for key, f in list(self.jobs.items()):
            if not f.done():
                continue
            del self.jobs[key]
            if key in self.rerun:
                self.rerun.remove(key)
                self.due[key] = 0
                continue
            try:
                self._finish(key, f, now)
                self.errors.pop(key, None)
            except (
                ValueError,
                OSError,
                LookupError,
                TypeError,
                RuntimeError,
                ArithmeticError,
                ImportError,
                subprocess.SubprocessError,
            ) as exc:
                # Data providers and strategy plug-ins must not interrupt exits.
                self.errors[key] = type(exc).__name__
                self.due[key] = now + (5 if key == "quotes" else 30)
                if key not in ("catalog", "quotes", "daily"):
                    self.tests.pop(key, None)
                if key == "catalog" and not self.catalog:
                    continue
                if key == "catalog" and "catalog" in self.waiting:
                    self._catalog(self.catalog)
                if key == "daily":
                    for name in study.DAILY:
                        self.tests.pop(name, None)
            if key == "daily":
                self.waiting.difference_update(study.DAILY)
            else:
                self.waiting.discard(key)
            self.changed = True
        if now >= self.due.get("catalog", 0) and "catalog" not in self.jobs:
            self.submit("catalog", venues.catalog)
        if (
            self.catalog
            and now >= self.due.get("quotes", 0)
            and "quotes" not in self.jobs
        ):
            self.submit("quotes", venues.quotes, self.catalog)
        if (
            self.open_markets() & study.DAILY
            and "daily" not in self.jobs
            and now >= self.due.get("daily", 0)
        ):
            self.submit(
                "daily",
                study.daily,
                self.force_daily or bool(self.waiting & study.DAILY),
            )
            self.force_daily = False
        # One shared tape per venue and refresh. Queue the producer before
        # consumers so workers can always make progress, even in a small pool.
        peers = {}
        for key, spec in self.catalog.items():
            if (
                spec["tradable"]
                and key not in study.DAILY
                and key not in self.jobs
                and now >= self.due.get(key, 0)
            ):
                venue = spec["venue"]
                btc = self.catalog.get(f"{venue}:BTC")
                if btc and btc["tradable"]:
                    if venue not in peers:
                        peers[venue] = self.pool.submit(venues.history, btc)
                    self.submit(key, study.intraday, spec, peers[venue])
                else:
                    self.submit(key, study.intraday, spec)
        if self.changed or now - self.last_publish >= 10:
            self.publish(db, now, completed)
        return (
            not self.waiting
            and not self.awaiting_quotes
            and requested == self.generation
            and bool(self.quotes)
        )

    def publish(self, db, now, completed):
        state = rotation._load(db)
        rows = []
        batch = forward.Batch(self.published_variants)
        for k, spec in sorted(self.catalog.items()):
            row, _ = inspect_market(
                spec, self.tests.get(k), self.quotes.get(k), state, now
            )
            if spec["tradable"] and (
                k in self.errors or ("daily" in self.errors and k in study.DAILY)
            ):
                row["status"] = "Test data unavailable · retrying"
            elif (
                k in study.DAILY
                and k not in self.tests
                and k not in self.waiting
                and row["tradable"]
            ):
                row["status"] = "Daily inputs unavailable · retrying"
            if row["status"] == "Updating venue terms":
                name = "daily" if k in study.DAILY else k
                self.due[name] = min(self.due.get(name, 0), now + 10)
            snap = self.quotes.get(k) if row["at"] is not None else None
            if k in self.tests:
                study.attach_plans(row, spec, self.tests[k], snap, now)
            batch.observe(db, row, spec, self.tests.get(k), snap, now)
            rows.append(row)
        if self.waiting:
            progress = (
                "Discovering markets"
                if "catalog" in self.waiting
                else f"Updating tests · {len(self.waiting)} markets remaining"
            )
        else:
            inactive = Counter(
                spec["status"] for spec in self.catalog.values() if not spec["tradable"]
            )
            total = len(rows) - sum(inactive.values())
            progress = f"{sum(r['tests'] for r in rows)} tests · {sum(r['approved'] for r in rows)} profitable · {sum(bool(r['tests']) for r in rows)}/{total} markets tested"
            for status, count in sorted(inactive.items()):
                progress += f" · {count} {status}"
        missing = sum(bool(t.get("btc_missing")) for t in self.tests.values())
        if missing:
            progress += f" · waiting for BTC history on {missing} markets"
        if self.errors:
            progress += f" · retrying {len(self.errors)} data reads"
        progress = batch.summary() + " · " + progress
        # This service owns the portfolio. Encode the large result and scan
        # before locking out controls, then commit both snapshots together.
        state["markets"] = [r["market"] for r in rows]
        state["scan"] = {
            "at": now,
            "reason": progress,
            "markets": [
                {k: v for k, v in row.items() if k != "details"} for row in rows
            ],
        }
        markets = rotation._json(rows)
        portfolio = rotation._json(state)
        with db:
            db.execute("BEGIN IMMEDIATE")
            batch.commit(db)
            if self.reported_errors != self.errors:
                summary = ", ".join(
                    f"{k} ({e})" for k, e in sorted(self.errors.items())
                )
                console.event(
                    db,
                    now,
                    "data",
                    "Retrying " + summary if summary else "Public data reads recovered",
                )
            if not self.waiting and completed < self.generation:
                completed = self.generation
                console.event(db, now, "tests", progress)
            db.execute(
                "UPDATE monitor SET markets=?,progress=?,completed=?,heartbeat=?",
                (markets, progress, completed, now),
            )
            db.execute("UPDATE portfolio SET data=? WHERE id=1", (portfolio,))
        # Cache only after a successful commit. A failed publication must
        # retry both the histories and the corresponding fills together.
        self.published_variants = {
            k: t["variants"] for k, t in self.tests.items() if t.get("variants")
        }
        self.reported_errors = self.errors.copy()
        self.changed = False
        self.last_publish = now


def serve(path):
    with owner(path), closing(console.connect(path, True)) as db:
        with db:
            rotation._load(db)
            console.setup(db, MONITOR_VERSION)
            console.event(
                db,
                int(time.time()),
                "start",
                f"Jupiter paper monitor {MONITOR_VERSION}",
            )
        with ThreadPoolExecutor(max_workers=8, thread_name_prefix="paper") as pool:
            board = Board(pool)
            while True:
                ready = board.update(db)
                if transact(
                    db, board.catalog, board.quotes, board.tests, allow_auto=ready
                ):
                    board.after_exit()
                time.sleep(1)
