#!/usr/bin/env python3
"""Run the checkout's shared, offline SolTUI spot simulator."""

import sys
from pathlib import Path


def main() -> int:
    # Resolve the installed symlink before locating the repository. A detached
    # skill must never pick up an unrelated SolTUI from the working directory.
    skill = Path(__file__).resolve().parent.parent
    root = skill.parent.parent
    if not all(
        (root / path).is_file()
        for path in ("soltui/coin_fit.py", "backtester/core/coinfit.py")
    ):
        print(
            "coin-fit requires the solmargintrader checkout. Install the skill "
            "by symlink or retain its repository layout.",
            file=sys.stderr,
        )
        return 2

    sys.path.insert(0, str(root))
    try:
        from soltui.coin_fit import cli_main
    except ModuleNotFoundError as exc:
        if exc.name not in {"numpy", "pandas"}:
            raise
        print(
            f"coin-fit needs {exc.name}. Use the SolTUI Python environment "
            "with NumPy and pandas installed.",
            file=sys.stderr,
        )
        return 2

    return cli_main()


if __name__ == "__main__":
    raise SystemExit(main())
