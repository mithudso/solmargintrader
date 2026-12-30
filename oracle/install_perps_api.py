"""Install the isolated GUM native host for exactly one Chrome extension origin."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from .gum_orders import GumError, GumOrders
from .perps_api import HOME, HOST, VERSION, PerpsOrders, _private, policy_at


def _replace(path: Path, data: bytes, mode: int):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
        os.fchmod(tmp.fileno(), mode)
    os.replace(tmp.name, path)


def archive(python: str):
    if not python.startswith("/") or any(c.isspace() for c in python):
        raise ValueError("Use an absolute Python executable without whitespace.")
    buffer = io.BytesIO()
    buffer.write(f"#!{python} -I\n".encode())
    with zipfile.ZipFile(buffer, "w") as package:
        package.writestr("__main__.py", "from oracle.perps_api import main\nmain()\n")
        package.writestr("oracle/__init__.py", "")
        for source in ("gum_orders.py", "gum_signer.py", "perps_api.py"):
            package.write(Path(__file__).with_name(source), "oracle/" + source)
    return buffer.getvalue()


def install(home, directory, policy):
    home.mkdir(exist_ok=True, parents=True, mode=0o700)
    _private(home, True)
    prior = None
    if os.path.lexists(home / "policy.json"):
        prior = policy_at(home)
        if any(prior[key] != policy[key] for key in ("origin", "owner", "account", "subaccount", "key_file")):
            raise GumError("gum_account_changed")
    directory.mkdir(exist_ok=True, parents=True)
    manifest = directory / f"{HOST}.json"
    host = home / f"perps-api-{VERSION}.pyz"
    if os.path.lexists(manifest):
        _private(manifest)
        if json.loads(manifest.read_text()).get("allowed_origins") != [policy["origin"]]:
            raise GumError("gum_invalid_origin")
    registration = {
        "name": HOST, "type": "stdio", "description": "SolMarginTrader reviewed GUM orders",
        "path": str(host), "allowed_origins": [policy["origin"]],
    }
    _replace(host, archive(sys.executable), 0o700)
    if prior != policy:
        _replace(home / "policy.json", json.dumps(policy).encode(), 0o600)
    _replace(manifest, json.dumps(registration, indent=2).encode(), 0o600)
    return host


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extension-id", required=True)
    parser.add_argument("--browser", choices=("Chrome Beta", "Chrome"), default="Chrome Beta")
    parser.add_argument("--owner", required=True, help="Public trading owner address")
    parser.add_argument("--subaccount", required=True, type=int)
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--reviewed-orders", action="store_true",
                        help="Allow a fresh, individually confirmed live session. Default is reads only.")
    args = parser.parse_args()
    if not re.fullmatch("[a-p]{32}", args.extension_id) or not args.key_file.is_absolute():
        parser.error("Supply one Chrome extension ID and an absolute signer path.")
    _private(args.key_file)
    accounts = GumOrders(args.owner, leverage=10).accounts()
    matches = [r for r in accounts if r["subaccountId"] == args.subaccount and not r["isolated"]]
    if len(matches) != 1:
        raise GumError("gum_account_missing_or_not_owned")
    policy = {
        "owner": args.owner, "account": matches[0]["pubkey"], "subaccount": args.subaccount,
        "origin": f"chrome-extension://{args.extension_id}/", "key_file": str(args.key_file),
        "reviewed_orders": args.reviewed_orders,
    }
    PerpsOrders(policy, "BNB", "1")._account()
    directory = Path.home() / "Library/Application Support/Google" / args.browser / "NativeMessagingHosts"
    host = install(HOME, directory, policy)
    print(host, "requires individual review" if args.reviewed_orders else "read only")


if __name__ == "__main__":
    main()
