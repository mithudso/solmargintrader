"""The scalp window's short-only versus long-only backtest, as the soltui command ``scalp.sides``.

The 1000x scalp window cannot run a program on this Mac by itself; it asks the soltui native host through the
extension's ``soltuiCall``. This command runs ``extension/tools/scalp-sides.mjs``, the helper that exports the recorded
calls and backtests every paper strategy short-only, long-only and both ways, and returns its report
(research/papers/SHORT-ONLY-SCALP.md).

Stdlib only and free of soltui imports, so the deployed native-host wrapper can load it from the checkout with
``runpy.run_path`` and ``register`` it without reinstalling soltui. ``register`` skips a name already registered: a
later install that carries this command too would otherwise crash the host on a duplicate.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

NAME = "scalp.sides"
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


def register(commands: Any) -> bool:
    """Add ``scalp.sides`` to a soltui ``commands`` module. Returns False when it is already there."""
    if NAME in commands.COMMANDS:
        return False

    @commands.command(NAME, "Backtest every scalp paper strategy short-only, long-only and both ways on the "
                      "recordings, and report which side did better (extension/tools/scalp-sides.mjs; about 4 min).",
                      read_only=False, long_running=True)
    def scalp_sides(_ctx: Any, _params: dict[str, Any]) -> Any:
        return run_sides(commands.CommandError)

    return True
