"""Native helpers for the scalp window: ``scalp.sides`` and the read-only ``scalp.sniper`` paper scan.

The 1000x scalp window cannot run a program on this Mac by itself; it asks the soltui native host through the
extension's ``soltuiCall``. The first command runs ``extension/tools/scalp-sides.mjs``, the helper that exports the recorded
calls and backtests every paper strategy short-only, long-only and both ways, and returns its report
(research/papers/SHORT-ONLY-SCALP.md). The second runs the checkout's research rules on public spot bars.

Stdlib only and free of soltui imports, so the deployed native-host wrapper can load it from the checkout with
``runpy.run_path`` and ``register`` it without reinstalling soltui. ``register`` skips a name already registered: a
later install that carries this command too would otherwise crash the host on a duplicate.
"""

from __future__ import annotations

import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

NAME = "scalp.sides"
SNIPER = "scalp.sniper"
SNIPER_TIMEOUT_S = 25
SNIPER_MAX_BYTES = 64 * 1024
_SCAN_FIELDS = {"version", "asset", "step", "source", "as_of", "expires_at", "bars", "regime", "rows"}
_ROW_FIELDS = {"id", "name", "status", "reason", "weight", "net_pct", "trades"}
# The helper takes about four minutes; soltuiCall gives a long-running command fifteen.
TIMEOUT_S = 14 * 60
NODE_CANDIDATES = ("/opt/homebrew/bin/node", "/usr/local/bin/node")
HELPER = Path("extension/tools/scalp-sides.mjs")


def repo_root() -> Path:
    """The checkout to run from: the one whose extension the native host serves, else this file's own."""
    served = os.environ.get("SOLTUI_EXTENSION_DIR")
    if served and (Path(served).parent / HELPER).is_file():
        return Path(served).resolve().parent
    return Path(__file__).resolve().parent.parent


def find_node() -> str | None:
    """Node on the PATH, or at its usual Homebrew places: Chrome starts the native host with a bare PATH."""
    return shutil.which("node") or next((p for p in NODE_CANDIDATES if os.access(p, os.X_OK)), None)


def sides_command(repo: Path, node: str, python: str = sys.executable) -> list[str]:
    """argv for the helper. This interpreter is the one the export runs on: the native host's has numpy."""
    return [node, str(repo / HELPER), "--json", "--python", python]


def run_sides(error: type[Exception]) -> dict[str, Any]:
    repo, node = repo_root(), find_node()
    if node is None:
        raise error("failed", "node was not found on the PATH or in /opt/homebrew/bin or /usr/local/bin")
    if not (repo / HELPER).is_file():
        raise error("failed", f"{repo / HELPER} is missing")
    try:
        result = subprocess.run(sides_command(repo, node), capture_output=True, text=True, cwd=str(repo), timeout=TIMEOUT_S,
                                check=False)
    except subprocess.TimeoutExpired:
        raise error("timeout", f"the short-only backtest did not finish in {TIMEOUT_S // 60} min") from None
    if result.returncode != 0:
        tail = [line for line in (result.stderr or "").strip().splitlines() if line.strip()][-3:]
        raise error("failed", " | ".join(tail) or f"the helper exited {result.returncode}")
    lines = [line for line in (result.stdout or "").strip().splitlines() if line.strip()]
    try:
        report = json.loads(lines[-1])
    except (IndexError, ValueError):
        raise error("failed", "the helper printed no report") from None
    if not isinstance(report, dict) or not isinstance(report.get("sets"), list):
        raise error("failed", "the helper's report has no sets")
    return report


def _valid_v2(v: Any, asset: str, step: int, end: int) -> bool:
    # Never forward arbitrary native fields into the extension.
    if v is None:
        return True
    numbers = {"price", "rsi", "atr", "volume", "volatility", "gap", "stress"}
    flags = {"trend", "switch", "breakout", "pulse"}
    fields = {"version", "asset", "step", "as_of", "day", "btc", "breadth", "regime",
              "status", "weight", "reason", "leaders", "metrics"} | flags
    if not (isinstance(v, dict) and v.keys() == fields and v["version"] == 2
            and v["asset"] == asset and v["step"] == step and v["as_of"] == end
            and v["day"] == end // 86400 * 86400 and v["btc"] in (-1, 0, 1)
            and type(v["breadth"]) is int and 0 <= v["breadth"] <= 5
            and all(type(v[key]) is bool for key in flags)
            and all(isinstance(v[key], str) and 0 < len(v[key]) <= 256 for key in ("reason", "regime"))
            and type(v["weight"]) in (int, float) and 0 <= v["weight"] <= 1
            and v["status"] == ("long" if v["weight"] else "cash")
            and isinstance(v["metrics"], dict) and v["metrics"].keys() == numbers
            and all(type(x) in (int, float) for x in v["metrics"].values())
            and isinstance(v["leaders"], list) and len(v["leaders"]) == 5):
        return False
    seen = set()
    for row in v["leaders"]:
        if not (isinstance(row, dict) and row.keys() == {"asset", "day", "week", "month", "above"}
                and row["asset"] in ("BTC", "ETH", "SOL", "LTC", "LINK")
                and type(row["above"]) is bool
                and all(type(row[key]) in (int, float) for key in ("day", "week", "month"))):
            return False
        seen.add(row["asset"])
    return len(seen) == 5 and sum(row["above"] for row in v["leaders"]) == v["breadth"]


def _valid_scan(report: Any, asset: str, step: int) -> bool:
    # A close that rolls over during evaluation must never grant a fresh bar.
    end = int(time.time()) // step * step
    if not (
        isinstance(report, dict) and report.keys() in (_SCAN_FIELDS, _SCAN_FIELDS | {"v2"})
        and _valid_v2(report.get("v2"), asset, step, end)
        and all(type(report.get(k)) is int for k in ("version", "step", "as_of", "expires_at", "bars"))
        and report["version"] == 1 and report["asset"] == asset and report["step"] == step
        and report["as_of"] == end and report["expires_at"] == end + step
        and report["source"] == "Coinbase spot" and 100 <= report["bars"] <= 1500
        and isinstance(report["regime"], str)
        and isinstance(report["rows"], list) and len(report["rows"]) == 25
    ):
        return False
    for index, row in enumerate(report["rows"], 1):
        if not (isinstance(row, dict) and row.keys() == _ROW_FIELDS
                and type(row["id"]) is int and row["id"] == index
                and isinstance(row["name"], str) and row["name"]
                and row["status"] in ("long", "cash", "unavailable")):
            return False
    return True


def run_sniper(error: type[Exception], params: dict[str, Any]) -> dict[str, Any]:
    """Only fixed public spot symbols and intervals can be passed to the research interpreter."""
    asset, step = params.get("asset"), params.get("step")
    if not isinstance(asset, str) or not re.fullmatch(r"[A-Z][A-Z0-9]{0,11}", asset):
        raise error("bad_params", "Use an uppercase asset symbol such as SOL")
    if type(step) is not int or step not in (300, 3600, 86400):
        raise error("bad_params", "Choose a 300, 3600 or 86400 second interval")
    root = repo_root()
    if not (root / "research/opportunities/sniper.py").is_file():
        raise error("failed", "The Sniper research module is missing from this checkout")
    argv = [sys.executable, "-E", "-s", "-m", "research.opportunities.sniper",
            "--asset", asset, "--step", str(step)]
    try:
        # Keep stdout off the Chrome pipe. Bound the read before allocating a JSON object.
        with tempfile.TemporaryFile() as out:
            result = subprocess.run(argv, cwd=str(root), stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.DEVNULL, timeout=SNIPER_TIMEOUT_S, check=False)
            out.seek(0)
            raw = out.read(SNIPER_MAX_BYTES + 1)
    except subprocess.TimeoutExpired:
        raise error("timeout", "Sniper could not refresh spot data in time") from None
    except OSError:
        raise error("failed", "The Sniper research process could not run") from None
    # The scan subprocess reserves exit 3 for insufficient consecutive bars.
    # Forward a stable code only. Never surface provider output or stderr.
    if result.returncode == 3:
        raise error("insufficient_history", "Sniper requires 100 consecutive completed spot bars")
    if result.returncode:
        raise error("failed", "Sniper could not evaluate the latest closed Coinbase spot bars")
    try:
        report = json.loads(raw) if len(raw) <= SNIPER_MAX_BYTES else None
        # json.loads accepts NaN, Infinity and floats overflowing to inf by default.
        json.dumps(report, allow_nan=False)
    except (ValueError, RecursionError):
        report = None
    if not _valid_scan(report, asset, step):
        raise error("failed", "The Sniper scan was incomplete, mismatched or out of date")
    return report


def register(commands: Any) -> bool:
    """A wrapper can supply either command missing from the installed registry."""
    added = False
    if NAME not in commands.COMMANDS:
        @commands.command(NAME, "Backtest every scalp paper strategy short-only, long-only and both ways on the "
                          "recordings, and report which side did better (extension/tools/scalp-sides.mjs; about 4 min).",
                          read_only=False, long_running=True)
        def scalp_sides(_ctx: Any, _params: dict[str, Any]) -> Any:
            return run_sides(commands.CommandError)

        added = True

    if SNIPER not in commands.COMMANDS and hasattr(commands, "P"):
        @commands.command(SNIPER, "Evaluate paper strategies on closed Coinbase USD spot bars for Scalp.",
                          (commands.P("asset", "string", "Uppercase base asset, e.g. SOL", required=True),
                           commands.P("step", "number", "Bar length in seconds (300, 3600 or 86400)", required=True)),
                          read_only=True, long_running=True)
        def scalp_sniper(_ctx: Any, params: dict[str, Any]) -> Any:
            return run_sniper(commands.CommandError, params)

        added = True

    if "paper.monitor" not in commands.COMMANDS and hasattr(commands, "P"):
        @commands.command("paper.monitor", "Inspect or control the local Jupiter paper monitor.",
                          (commands.P("request", "json", "Paper status or confirmed action.", required=True),),
                          read_only=False)
        def paper_monitor(_ctx: Any, params: dict[str, Any]) -> Any:
            try:
                api = runpy.run_path(str(repo_root() / "eth_perps" / "console.py"))
                try:
                    return api["request"](params["request"])
                except api["Refusal"] as exc:
                    raise commands.CommandError("paper_monitor", str(exc)) from None
            except OSError:
                raise commands.CommandError("paper_monitor", "Local paper monitor unavailable.") from None

        added = True

    return added
