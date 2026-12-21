"""Sniper v2 spot runner. Default is a single forward paper decision."""

import argparse
import json
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .engine import Blocked, Paper, Scope, WaitingForBars, tick


def adapter_for(root, scope):
    if scope.mode == "paper":
        return Paper()
    if scope.venue == "jupiter":
        from .jupiter import Jupiter

        return Jupiter(scope)
    from .kraken import Kraken

    return Kraken(root, scope)


def budget(raw):
    try:
        return Decimal(raw)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("Expected a decimal USD amount") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--venue", choices=("jupiter", "kraken"), required=True)
    parser.add_argument("--asset", default="SOL")
    parser.add_argument("--step", type=int, choices=(300, 3600, 86400), default=86400)
    parser.add_argument("--usd", type=budget, default=Decimal(10))
    parser.add_argument(
        "--exit", action="store_true", help="Only close owned units, once"
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Run once per completed interval. Paper waits through gaps in the selected market's recent history.",
    )
    parser.add_argument(
        "--control",
        choices=("btc200", "trend", "switch", "calendar"),
        help=(
            "Separate paper ledger. Calendar scales new v2 entries for BTC, "
            "ETH or SOL at --step 300 or 3600. Other controls require daily bars."
        ),
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--live",
        action="store_true",
        help="Also requires private, account-specific approval",
    )
    modes.add_argument(
        "--preview",
        action="store_true",
        help="Venue validation without a funded submission",
    )
    args = parser.parse_args()
    if args.exit and args.watch:
        parser.error("An exit is a single operation")
    root = Path.home() / ".sniper-v2"
    mode = "live" if args.live else "preview" if args.preview else "paper"
    try:
        scope = Scope(args.venue, args.asset, args.step, mode, args.usd, args.control)
        while True:
            try:
                result = tick(
                    root, scope, adapter_for(root, scope), exit_only=args.exit
                )
            except WaitingForBars as exc:
                if not args.watch or scope.mode != "paper":
                    raise
                print(f"Paper skipped this interval. {exc}", file=sys.stderr)
            else:
                print(json.dumps(result, allow_nan=False), flush=True)
                if not args.watch:
                    return 0
            time.sleep(scope.step - time.time() % scope.step + 5)
    except Blocked as exc:
        print(f"Stopped. {exc}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - redact every third-party diagnostic
        # Third-party exceptions may contain request bodies, paths or API keys.
        print(
            f"Stopped ({type(exc).__name__}). Check data, settings and pending orders.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
