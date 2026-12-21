"""Local macOS monitor. Credentials stay with the Kraken CLI."""

import argparse
import json
import os
import subprocess
import sys
import time

from . import VERSION, browser, ledger
from .venue import HOME, Venue, require

STATE = HOME / ".local/share/solmargintrader/kraken-daily/spot.sqlite3"
MONITOR_ERRORS = (*ledger.BOUNDARY_ERRORS, subprocess.SubprocessError)


def candidate(messages, now, *, strategy=ledger.STRATEGY):
    """Never catch up on a buy if the strategy already closed it."""
    events = {}
    for raw in messages:
        try:
            sent, side, price = ledger.parse(raw, strategy=strategy)
        except (ValueError, OverflowError, OSError, RecursionError):
            continue
        if now - ledger.MAX_AGE <= sent <= now:
            events[sent, side, price] = raw
    if not events:
        return None
    latest = max(key[0] for key in events)
    current = [msg for key, msg in events.items() if key[0] == latest]
    return current[0] if len(current) == 1 else None


def check(layout):
    messages = browser.read(layout)
    return {
        "version": VERSION,
        "source": "TradingView Alert Log",
        "fresh_signal": bool(candidate(messages, time.time())),
    }


def run_once(path, layout, *, factory=Venue):
    current = ledger.status(path)
    if current["state"] not in ("ready", "holding") or current["stopped"]:
        return current["state"]
    require(current["layout"] == layout, "wrong layout")
    raw = candidate(browser.read(layout), time.time())
    if raw:
        return ledger.process(path, layout, raw, factory=factory)
    return "waiting"


def monitor(path, layout):
    """One watcher per chart. Log state changes only. Never log alert bodies."""
    previous = None
    while True:
        try:
            result = run_once(path, layout)
        except MONITOR_ERRORS:
            result = "unavailable"
        if result != previous:
            print(result, flush=True)
            previous = result
        if result in {
            "disarmed",
            "unfilled",
            "reconcile",
            "residual",
            "closed",
            "blocked",
            "checking",
        }:
            return
        time.sleep(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation",
        choices=["status", "stop", "check", "arm", "watch"],
        nargs="?",
        default="status",
    )
    parser.add_argument("--layout")
    parser.add_argument("--one-10-usd-spot-entry", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    if args.operation in ("check", "arm", "watch") and not args.layout:
        parser.error("provide the dedicated TradingView layout id")
    if args.operation == "stop":
        STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        (STATE.parent / "KILL").touch(mode=0o600)
    if args.operation == "check":
        print(json.dumps(check(args.layout)))
        return
    if args.operation == "arm":
        if not args.one_10_usd_spot_entry:
            parser.error("explicit one-entry confirmation required")
        require(not check(args.layout)["fresh_signal"], "wait for fresh alert to clear")
        ledger.arm(STATE, args.layout, Venue())
    if args.operation == "watch":
        return monitor(STATE, args.layout)
    print(json.dumps(ledger.status(STATE)))


if __name__ == "__main__":
    try:
        main()
    except MONITOR_ERRORS:
        sys.exit(
            "Stopped. Check Chrome Beta, the dedicated layout and its Alert Log, Kraken sign-in and local state."
        )
