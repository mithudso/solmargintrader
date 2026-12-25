"""Build a private, isolated paper monitor archive from the reviewed checkout."""

import argparse
import os
import zipfile
from pathlib import Path

# Only the simulator and its public-data adapters belong in this package.
MODULES = {
    "eth_perps": "__init__ bars columns console context forward gum ledger library market monitor monitor_study paths ranking rotation selection signals sniper_daily study suite tui venues",
    "oracle_leverage": "__init__ exit50",
    "backtester": "__init__",
    "backtester/core": "__init__ indicators scorecard trigger_conditions types",
    "backtester/core/strategies": "__init__ advanced breakout buy_and_hold composite ma_crossover rsi signals textbook tiers trigger",
    "research": "__init__",
    "research/opportunities": "__init__ btc_rules daily_signals derivative_trial kraken_tv_builtins regime_inversion replay rotation_trial signals sniper sniper_market sniper_v2",
    "research/scripts": "shape_study pine_bar_emulator tradingview_pivot_reversal tradingview_sar tv_channel_breakout_intents tv_momentum_intents tv_price_channel_intents tv_single_ma tv_two_ma tv_volty_close_intents",
}
FILES = tuple(
    f"{directory}/{name}.py"
    for directory, modules in MODULES.items()
    for name in modules.split()
) + (
    "eth_perps/perps_daily.mjs",
    "extension/src/perps/portfolio-signals.js",
    "extension/src/perps/strategies.js",
    "extension/src/perps/archive-presets.js",
    "extension/package.json",
    "research/json/tradingview-card-coverage.json",
)

# The Node collector and TradingView metadata require regular files. Load
# all modules from this same private snapshot, independent of a git checkout.
MAIN = """import os, runpy, signal, sys, tempfile, zipfile

def stop(*_):
    raise SystemExit(0)

os.umask(0o077)
signal.signal(signal.SIGTERM, stop)
with tempfile.TemporaryDirectory(prefix="daily-paper-") as root:
    with zipfile.ZipFile(sys.argv[0]) as source:
        source.extractall(root)
    sys.path.insert(0,root)
    runpy.run_module("eth_perps.rotation",run_name="__main__")
"""


def build(destination):
    root = Path(__file__).resolve().parents[1]
    with zipfile.ZipFile(destination, "x") as z:
        for name in FILES:
            z.writestr(zipfile.ZipInfo(name), (root / name).read_bytes())
        z.writestr(zipfile.ZipInfo("__main__.py"), MAIN)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    os.umask(0o077)
    build(parser.parse_args().destination)
