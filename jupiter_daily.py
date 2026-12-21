"""Daily ETH spot alert receiver. Defaults to status and unsigned simulation."""

import argparse
import json
import os
import subprocess
import sys
import time
import uuid

from executor.authority import TV_ETH_STRATEGY as FAMILY
from executor.config import OWNER_SOLANA, load_config
from executor.daily_spot import DailySpot
from executor.errors import ExecutorError, Refused
from executor.registry import Context
from executor.tokens import ETH_MINT, USDC_MINT, raw_to_ui
from executor.txverify import TOKEN_PROGRAM, ata_address, parse_token_account

from executor import gates, ledger
from kraken_daily import browser
from kraken_daily.__main__ import candidate
from kraken_daily.ledger import BOUNDARY_ERRORS, MAX_AGE, parse

NAME = "Jupiter ETH daily spot 1.6.2 | one $10 entry"
TITLE = "Scalping Line | Jupiter ETH daily spot v1.6.2"
SIGNAL = "ethusd-jupiter-spot-v1.6.2"
# Leave one dollar inside the hard $10 limit for fees and account creation.
# The executor enforces the all-in cap again on the exact signed simulation.
STAKE = "9"
ERRORS = (*BOUNDARY_ERRORS, ExecutorError, subprocess.SubprocessError)


def messages(layout):
    return browser.read(layout, name=NAME, title=TITLE)


def ready(ctx, *, exit_only=False):
    cfg, root = ctx.cfg, ctx.engine.root
    if (
        cfg.owner != OWNER_SOLANA
        or cfg.mode != "live"
        or cfg != load_config(create=False)
    ):
        raise Refused("Jupiter live scope changed or disarmed")
    if exit_only:
        return
    DailySpot(exit_only=False).check_gate_config(cfg)
    if (
        not gates.research_status(root, cfg, FAMILY)[0]
        or not gates.soak_status(root, cfg, FAMILY)[0]
    ):
        raise Refused("daily ETH research and simulation gates required")


def inventory(engine, pending=None):
    journal = engine.authority.journal
    # The executor checks admission once more after its own sending marker.
    # An unknown send or any different request must still stop execution.
    if journal.corrupt_lines() or any(
        not pending
        or row["state"] != "sending"
        or row["intent"].get("caller_request_id") != pending
        or row["intent"].get("strategy") != FAMILY
        for row in journal.unresolved()
    ):
        raise Refused("resolve executor history first")
    positions = ledger.positions(journal.states(), FAMILY)
    return positions.get(ETH_MINT, ledger.Position()).qty_raw


def simulate(ctx):
    """Exercise the same guarded path with no signature. Never promote an alert."""
    result = ctx.engine.swap("USDC", "ETH", STAKE, strategy=FAMILY, live=False)
    if (
        result.get("mode") != "dry-run"
        or result.get("sent") is not False
        or result.get("would_send") is not True
    ):
        raise Refused("daily simulation incomplete")
    return "simulated"


def soak_tick(ctx):
    """One scheduled unsigned check. Stop at the configured goal or any buy intent."""
    cfg, engine = ctx.cfg, ctx.engine
    if (
        cfg.mode != "dry-run"
        or cfg.owner != OWNER_SOLANA
        or cfg.mint_allowlist() != {ETH_MINT, USDC_MINT}
        or cfg != load_config(create=False)
        or (engine.root / "tv-eth-daily.buy").exists()
    ):
        raise Refused("daily simulation scope changed")
    grant = DailySpot(exit_only=False)
    grant.check_entry(cfg, engine.authority.journal)
    if gates.soak_status(engine.root, cfg, FAMILY)[0]:
        return None
    return simulate(ctx)


def balance(engine, owner):
    (account,) = engine.rpc.accounts([ata_address(owner, ETH_MINT)])
    if account is None:
        return 0
    parsed = parse_token_account(account)
    if (
        account["owner"] != TOKEN_PROGRAM
        or parsed is None
        or parsed[:2] != (ETH_MINT, owner)
    ):
        raise Refused("malformed ETH inventory")
    return parsed[2]


def trade(ctx, layout, raw, *, started):
    stamp, side, price = parse(raw, strategy=SIGNAL)
    if not started < stamp <= time.time() <= stamp + MAX_AGE:
        return "ignored"
    engine = ctx.engine
    sell = side == "sell"
    ready(ctx, exit_only=sell)
    engine.reconcile()
    owned = inventory(engine)
    if sell != (owned > 0):
        return "ignored"
    # A write-once reservation survives crashes, stale reads and duplicate alerts.
    # The executor independently serializes all clients and journals the signature.
    root = engine.root
    entry = root / "tv-eth-daily.buy"
    if sell:
        baseline = int(entry.read_text())
        if baseline < 0:
            raise Refused("missing pre-entry inventory")
    else:
        baseline = balance(engine, ctx.cfg.owner)
    request = str(uuid.uuid4())
    path = root / ("tv-eth-daily.sell" if sell else "tv-eth-daily.buy")
    try:
        with path.open("x") as f:
            f.write(str(baseline) if not sell else request)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        return "reserved"

    def admit():
        ready(ctx, exit_only=sell)
        if (
            not stamp <= time.time() <= stamp + MAX_AGE
            or inventory(engine, request) != owned
        ):
            raise Refused("stale or changed spot signal")
        if not sell and (root / "KILL").exists():
            raise Refused("stopped")
        current = balance(engine, ctx.cfg.owner)
        if current < baseline + owned or (not sell and current != baseline):
            raise Refused("pre-existing ETH inventory would be spent")
        if candidate(messages(layout), time.time(), strategy=SIGNAL) != raw:
            raise Refused("daily fill no longer current")

    receipt = engine.swap(
        "ETH" if sell else "USDC",
        "USDC" if sell else "ETH",
        str(raw_to_ui(owned, 8)) if sell else STAKE,
        strategy=FAMILY,
        live=True,
        exit_only=sell,
        reason=f"{SIGNAL} {side} confirmed TradingView fill {stamp}, reference USD {price}",
        request_id=request,
        admission=admit,
        caller_context={
            "event": "close_long" if sell else "open_long",
            "signal_time": stamp,
            "signal_usd": format(price, "f"),
        },
    )
    if (
        receipt.get("request_id") != request
        or receipt.get("sent") is not True
        or receipt.get("post_verify_ok") is not True
        or receipt.get("strategy") != FAMILY
        or not receipt.get("signature")
        or (sell and receipt.get("in_raw") != owned)
        or (
            not sell
            and (type(receipt.get("out_raw")) is not int or receipt["out_raw"] <= 0)
        )
        or inventory(engine) != (0 if sell else receipt.get("out_raw"))
    ):
        raise Refused("reconcile Jupiter receipt before further action")
    print(
        json.dumps({"confirmed": side, "signature": receipt["signature"]}), flush=True
    )
    return "closed" if sell else "holding"


def read_signals(layout):
    """Retry only chart reads. Never catch a trade or simulation failure here."""
    unavailable = False
    while True:
        try:
            raw = candidate(messages(layout), time.time(), strategy=SIGNAL)
        except ERRORS:
            if not unavailable:
                print("Chart unavailable. No signal accepted.", flush=True)
            unavailable = True
        else:
            if unavailable:
                print("Chart available again.", flush=True)
            unavailable = False
            yield raw
        time.sleep(5)


def observe(layout):
    """Track chart availability and signal transitions without accessing a wallet."""
    last = None
    print("Jupiter alert observer started. Trading disabled.", flush=True)
    for raw in read_signals(layout):
        state = parse(raw, strategy=SIGNAL)[:2] if raw else ()
        if state != last:
            last = state
            print(
                json.dumps({"checked": int(time.time()), "signal": state or None}),
                flush=True,
            )


def watch(ctx, layout, live):
    started = time.time()
    if live:
        ready(ctx, exit_only=inventory(ctx.engine) > 0)
    last = None
    for raw in read_signals(layout):
        if raw and raw != last:
            last = raw
            if live:
                result = trade(ctx, layout, raw, started=started)
                if result == "closed":
                    return
            else:
                stamp, side, _ = parse(raw, strategy=SIGNAL)
                result = (
                    simulate(ctx) if side == "buy" and stamp > started else "ignored"
                )
            print(result, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "operation",
        choices=("status", "check", "observe", "simulate", "soak-tick", "watch"),
        nargs="?",
        default="status",
    )
    parser.add_argument("--layout")
    parser.add_argument("--live-one-entry", action="store_true")
    args = parser.parse_args()
    if args.operation in {"check", "watch", "observe"} and not args.layout:
        parser.error("the Jupiter layout id is required")
    if args.live_one_entry and args.operation != "watch":
        parser.error("live flag requires watch")
    os.umask(0o077)
    if args.operation == "observe":
        return observe(args.layout)
    ctx = Context.load()
    if args.operation == "simulate":
        print(simulate(ctx))
    elif args.operation == "soak-tick":
        if soak_tick(ctx):
            print(json.dumps({"simulated": int(time.time()), "sent": False}))
    elif args.operation == "watch":
        watch(ctx, args.layout, args.live_one_entry)
    else:
        cfg, engine = ctx.cfg, ctx.engine
        result = {
            "strategy": FAMILY,
            "mode": cfg.mode,
            "tokens_allowed": {ETH_MINT, USDC_MINT} <= cfg.mint_allowlist(),
            "wallet_registered": engine.authority.policy_path.is_file(),
            "research_passed": gates.research_status(engine.root, cfg, FAMILY)[0],
            "soak_passed": gates.soak_status(engine.root, cfg, FAMILY)[0],
            "soak": gates.soak_status(engine.root, cfg, FAMILY)[1],
            "entry_reserved": (engine.root / "tv-eth-daily.buy").exists(),
        }
        if args.operation == "check":
            result["fresh_signal"] = bool(
                candidate(messages(args.layout), time.time(), strategy=SIGNAL)
            )
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except ERRORS:
        sys.exit(
            "Stopped. Check the Jupiter layout, wallet, gates and executor journal. Reconcile before another action."
        )
