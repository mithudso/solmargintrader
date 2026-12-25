"""Independent forward paper tests. Reuse the board's validated observations.

The monitor owns the only writer. Build changes before taking its SQLite
write lock and publish fills and the resulting display in one commit.
"""

import hashlib
import json

from . import bars, console, ledger, market, venues


def _encode(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def mark_position(spec, position, snap, rules):
    """Match the shared paper account's observed exits, including Classic holds."""
    limits = dict(rules)
    classic = spec["venue"] == "1000x"
    if classic:
        limits["hold"] = min(
            limits["hold"], position["max_hold_s"], snap["terms"]["max_hold_s"]
        )
        limits["earliest_us"] = position["opened_us"] + venues.HOLD_US

    def mark(p, quote):
        return venues.mark(spec, p, quote)

    marked, reason = ledger._advance(position, snap, None, mark=mark, **limits)
    if classic:
        marked["max_hold_s"] = min(position["max_hold_s"], marked["max_hold_s"])
    return marked, reason


def _lost(position, record, daily_bar):
    """The original direction can have disappeared and returned during downtime."""
    if not position["on_flat"] or not record or daily_bar <= position["signal_bar"]:
        return False
    current = record.get("current")
    since = record.get("since")
    direction = 1 if position["side"] == "long" else -1
    return current in (-1, 0, 1) and (
        current != direction
        or (type(since) is int and position["signal_bar"] < since <= daily_bar)
    )


def _variants(plans, histories):
    """Private paper plan copies. No synthetic id goes into a live detail."""
    for name, base in list(plans.items()):
        history = histories.get(name)
        if not history:
            continue
        for variant in console.VARIANTS:
            settings = history[variant]
            scale = settings["scale"]
            plans[console.paper_key(name, variant)] = dict(
                base,
                eligible=base["eligible"] and settings["passes"],
                stop=base["stop"] * scale,
                target=base["target"] * scale,
                variant=variant,
                source=settings["source"],
            )


class Batch:
    """One position per listing and strategy, independent of Auto and its balance."""

    def __init__(self, published=None):
        self.published = published or {}
        self.changes = []
        self.exits = []
        self.replays = []
        self.experiments = 0
        self.tracked = self.open = self.closed = self.waiting = 0

    def observe(self, db, row, spec, test, snap, now):
        listing = _encode(venues._identity(spec))
        saved = {
            r["strategy"]: r
            for r in db.execute(
                "SELECT * FROM forward_tests WHERE listing=?", (listing,)
            )
        }
        details = {d["id"]: d for d in row["details"]}
        plans = {k: d["live"] for k, d in details.items() if "live" in d}
        base_count = len(plans)
        if test and test.get("variants"):
            row["published_at"] = now
            row["context"] = test.get("context")
            if test.get("btc_missing"):
                row["btc_missing"] = True
            _variants(plans, test["variants"])
            if self.published.get(row["market"]) is not test["variants"]:
                self.replays.append(
                    (
                        row["market"],
                        listing,
                        test["tested_at"],
                        _encode(test["variants"]),
                    )
                )
        self.experiments += len(plans) - base_count
        self.tracked += len(plans)
        row["parallel"] = True
        # A failed replay, a paused listing or a change of leader must never
        # prevent a previously recorded position from being marked.
        # Timestamps have whole-second precision. A quote in the same
        # second could precede the decision. Wait for an unambiguously later mark.
        ready = snap is not None and test is not None and test["tested_at"] < snap["at"]
        records = {}
        daily_bar = -1
        if ready and "daily" in test:
            end = test["rows"][-1].time + bars.DAY
            if end == now // bars.DAY * bars.DAY and snap["at"] >= end:
                records = {r["id"]: r for r in test["daily"]["strategies"]}
                daily_bar = end - bars.DAY
        try:
            observed = market._check_samples(snap) if snap is not None else None
        except (ValueError, KeyError, TypeError, ArithmeticError):
            observed = None
            ready = False
        for name in sorted(saved.keys() | plans.keys()):
            old = saved.get(name)
            plan = plans.get(name)
            detail = details.get(name)
            count = old["closed"] if old else 0
            net = old["net"] if old else 0.0
            used = old["used"] if old else 0
            held = bool(old and old["position"])
            try:
                if held:
                    p = json.loads(old["position"])
                    if observed is None or observed < p["observed_us"]:
                        self.waiting += 1
                    elif observed > p["observed_us"]:
                        p, reason = mark_position(spec, p, snap, p["rules"])
                        if not reason and _lost(
                            p, records.get(name.rpartition("|")[-1]), daily_bar
                        ):
                            reason = "signal"
                        if reason:
                            self.exits.append(
                                (
                                    listing,
                                    name,
                                    p["signal_bar"],
                                    now,
                                    reason,
                                    _encode(p),
                                )
                            )
                            count += 1
                            net += p["net_usd"]
                            # Only a signal closing after this observation can re-enter.
                            used = now
                            p = None
                        self.changes.append(
                            (listing, name, used, _encode(p) if p else None, count, net)
                        )
                elif (
                    ready
                    and plan
                    and plan["eligible"]
                    and plan["bar"] + plan["interval"] > used
                ):
                    # No profit, portfolio, or ranking filter on the comparison.
                    # The latest closed bar, terms, basis and signal were checked
                    # by attach_plans. The venue still verifies actual fillability.
                    p = venues.open_position(spec, plan["side"], snap)
                    p.update(
                        plan_id=plan["planId"],
                        signal_bar=plan["bar"],
                        on_flat=plan["on_flat"],
                        rules={key: plan[key] for key in ("stop", "target", "hold")},
                    )
                    if "variant" in plan:
                        identity = [plan["planId"], name, plan["source"], p["rules"]]
                        p.update(
                            source=plan["source"],
                            variant=plan["variant"],
                            plan_id=hashlib.sha256(
                                _encode(identity).encode()
                            ).hexdigest()[:32],
                        )
                    used = plan["bar"] + plan["interval"]
                    self.changes.append((listing, name, used, _encode(p), count, net))
                else:
                    p = None
                if p:
                    self.open += 1
                    if detail is not None and observed == p["observed_us"]:
                        detail["open_net"] = p["net_usd"]
            except (ValueError, KeyError, TypeError, ArithmeticError):
                # Missing funding, lot restrictions and unusable marks are not fills.
                self.waiting += 1
                self.open += int(held)
            self.closed += count
            if detail is not None and count:
                detail.update(paper_trades=count, paper_net=net)

    def summary(self):
        text = (
            f"Forward · {self.tracked} plans · {self.open} open · {self.closed} settled"
        )
        if self.experiments:
            text += f" · {self.experiments} context tests included"
        if self.waiting:
            text += f" · {self.waiting} awaiting valid prices or terms"
        return text

    def commit(self, db):
        db.executemany(
            """INSERT INTO paper_replays(market,listing,tested,data) VALUES(?,?,?,?)
               ON CONFLICT(market) DO UPDATE SET listing=excluded.listing,
               tested=excluded.tested, data=excluded.data""",
            self.replays,
        )
        db.executemany(
            """INSERT INTO forward_tests(listing,strategy,used,position,closed,net)
               VALUES(?,?,?,?,?,?) ON CONFLICT(listing,strategy) DO UPDATE SET
               used=excluded.used,position=excluded.position,closed=excluded.closed,net=excluded.net""",
            self.changes,
        )
        db.executemany(
            """INSERT INTO forward_exits(listing,strategy,signal_bar,recorded_at,reason,trade)
               VALUES(?,?,?,?,?,?)""",
            self.exits,
        )
