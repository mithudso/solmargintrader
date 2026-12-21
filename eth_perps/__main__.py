"""Local observer. Only the named TradingView log and public quotes are inputs."""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from kraken_daily import browser

from . import ledger, market

DB = Path.home() / ".local/share/solmargintrader/eth-perps-paper/paper.db"
READ_ERRORS = (OSError, ValueError, subprocess.SubprocessError)


def read_chart(state):
    return browser.read(state["layout"], name=ledger.NAME, title=ledger.TITLE)


def poll(path):
    state = ledger.status(path)
    if state["phase"] == "closed":
        return state
    try:
        messages = read_chart(state)
    except READ_ERRORS:
        messages = None
    snap = None
    if ledger.needs_quote(state, messages, int(time.time())):
        try:
            snap = market.snapshot()
        except READ_ERRORS:
            # Matching exits must persist even when a quote is unavailable.
            pass
    return ledger.step(path, messages, snap, int(time.time()))


def monitor(path):
    last = None
    while True:
        state = poll(path)
        health = (state["phase"], state["chart_ok"], state["market_status"])
        if last != health:
            print(
                int(time.time()),
                "paper",
                health[0],
                "chart_ok",
                health[1],
                health[2],
                flush=True,
            )
            last = health
        if state["phase"] == "closed":
            return
        time.sleep(5)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("init").add_argument("--layout", required=True)
    for name in ("monitor", "status", "check"):
        commands.add_parser(name)
    args = parser.parse_args()
    if args.action == "monitor":
        monitor(DB)
        return
    if args.action == "init":
        ledger.initialize(DB, args.layout, int(time.time()))
    state = ledger.status(DB)
    if args.action == "check":
        count = len(read_chart(state))
        snap = market.snapshot()
        state = {
            "mode": "paper",
            "version": state["version"],
            "chart_ok": True,
            "named_log_rows": count,
            "price": snap["price"],
            "at": snap["at"],
            "long": market.open_position("long", snap)["net_usd"],
            "short": market.open_position("short", snap)["net_usd"],
        }
    print(json.dumps(state, allow_nan=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (*READ_ERRORS, sqlite3.Error, LookupError, TypeError) as exc:
        sys.exit(
            f"Paper observer stopped ({type(exc).__name__}). Check the chart, quotes and ledger."
        )
