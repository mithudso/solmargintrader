# Kraken forward paper walk

Version 1.0.0 · December 18, 2026 · Public BTC/USD, ETH/USD and SOL/USD

**Open the local dashboard** at /Users/mitch/.local/share/solmargintrader/kraken-forward/index.html

Each row starts with an independent $2,500. Use the cash row as a baseline. Compare a strategy with its Strict counterpart to see how much depends on assumed maker fills. All proceeds, orders and positions are simulations. The program has no exchange order interface, credentials, signing path, account access or automatic promotion to funded trading.

## Read the walk

Exit USD estimates sale proceeds using visible bids after costs. Asterisks mark coins below minimum size or beyond available depth. The estimate assigns zero to the remainder while keeping it in inventory. Open orders count unexpired resting instructions, including unfilled residuals. The drawdown uses sampled net liquidation values. Intraperiod lows can be worse.

The dashboard refreshes every minute and marks information stale after two minutes. It ranks all accounts by liquidation value. Find a strategy or coin, filter by cost model and show only strategies with fills. The one, seven and 30-day columns compare the last decision with the corresponding earlier UTC decision. Values stay blank before both observations exist. A partial launch interval outside the three-minute window cannot seed those comparisons. The model carries coins, fees and turnover forward without resets or refitting. Calendar schedules and fill assumptions are highly correlated. An early leader is weak evidence.

## Coverage

| Account family | Count | Policy |
| --- | ---: | --- |
| Passive | 20 | Five primary designs, fourteen active comparisons and equal-dollar hold |
| Turnover | 17 | Eight original rules, BTC, basket, trend, two small-ticket versions and four monthly signal rules |
| Volatile | 2 | Band and grid entries when median trailing four-hour volatility reaches 2% |
| Calendar | 28 | Volatile grid with scheduled inventory sale at 08:00 UTC on each possible day 1–28 |
| Unwind | 7 | Five passive designs and both volatile rules pause for eight hours on the 15th, then liquidate |
| Strict | 55 | A separate, more restrictive copy of every rule with passive orders |
| App | 6 | Small chase, small fade, flush, staircase, repair and catch-up using a Kraken+ quote proxy |
| Cash | 1 | Uninvested dollars with zero yield |

The 74 base rules plus comparisons give 136 accounts. Each faces its own copy of the market. Their balances cannot be summed into a portfolio. Earlier fee relabeling, execution delays, outages on past dates, no-fill bounds and calendar simulations are sensitivities. Forward execution follows newly observed events. See the two historical studies for formulas and prior selection.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-PASSIVE.md

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-TURNOVER.md

## Observation and matching

1. On first contact, seed indicators with 719 complete four-hour candles per coin, exclude the candle in progress and anchor each trade cursor. A first decision uses the current interval’s most recent completed inputs and newly observed book. Execution begins at observation time. No prior trade or price earns a return.
2. Poll about every 45 seconds, spacing individual public requests by at least one second. Validate online status, timestamps, book ordering and pair constraints. Recheck minimums and ticks at signal refresh. Use UTC four-hour slots. Later signals must arrive within three minutes of their slot. Keep the extra completed bar of lag for the turnover study.
3. Simulated immediate orders consume displayed levels once per account, with five additional basis points per side and 20 for calendar and unwind scenarios. Unavailable volume stays unfilled. Confirm simulated sales before reallocating turnover proceeds. Reserve passive bids and offers against available cash and coin balances. Reject post-only crosses.
4. A passive quote starts behind observed size at its level. Match later opposing public trades at the order price in price and submission order. At the limit, consume observed size ahead first. Beyond the visible 100 levels require a trade through the price. A through-trade assumes the better queue cleared. Share each print’s quantity among eligible slots. Strict accounts require more than 20 basis points of penetration and cap total fills at half the original quantity. Orders expire at the next decision boundary.
5. Sequence the three feeds to a common timestamp two seconds before the first trades request. Carry newer prints to the next observation. Late, missing, truncated or inconsistent data can cancel simulated quotes. Retain settled coins and resume from a new observation. Discard unobserved opportunities during sleep or disconnection. No catch-up fills. A gap can therefore understate activity.
6. Recompute each Pro fee from earlier executed USD turnover over 720 hours and eligible marked assets. The December 18 schedule starts at 0.40% maker and 0.80% taker. App simulations assume the existing subscription renews on the first UTC day each month, a $10,000 allowance, 50 basis points of additional spread, and a modeled instant fee on excess volume. They earn no Pro volume. The schedule is fixed for comparability. Personal fee terms, actual app quotes, exact queue priority and hidden liquidity remain unknown.

https://www.kraken.com/pro/fees

https://www.kraken.com/app/kraken-plus

https://docs.kraken.com/api-reference/market-data/get-recent-trades

## Check the walk from any directory

On the study Mac, the dedicated research interpreter can find the stable checkout from other directories, including /Users/mitch/dev/kraken-cli

```sh
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk status
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk verify
```

If Python reports `ModuleNotFoundError: No module named 'research'`, it failed to locate the package before contacting the ledger. The LaunchAgent has its own working directory. Check it independently with the command below, which also works with a rebuilt environment containing the dependencies.

```sh
PYTHONPATH=/Users/mitch/dev/solmargintrader /Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk_service status
```

The environment’s persistent registration is a single text line containing `/Users/mitch/dev/solmargintrader` in /Users/mitch/.venvs/solmargin-research/lib/python3.15/site-packages/solmargin-research.pth

After replacing the virtual environment, use the following once to restore the registration. It locates the installed Python version’s package directory, checks the stable source and leaves an existing registration untouched. No shell profile change or service restart is needed.

```sh
/Users/mitch/.venvs/solmargin-research/bin/python -I - <<'PY'
from pathlib import Path
import sysconfig

root = Path("/Users/mitch/dev/solmargintrader")
if not (root / "research/opportunities/kraken_walk.py").is_file():
    raise SystemExit("Missing stable paper walk checkout")
target = Path(sysconfig.get_path("purelib")) / "solmargin-research.pth"
if not target.exists():
    with target.open("x", encoding="utf-8") as out:
        print(root, file=out)
if target.read_text(encoding="utf-8").splitlines() != [str(root)]:
    raise SystemExit(f"Review existing registration at {target}")
PY
/Users/mitch/.venvs/solmargin-research/bin/python -I -m research.opportunities.kraken_walk verify
```

## Manage the Mac background job

Run from the stable checkout with the existing research environment. Install starts the user LaunchAgent immediately. It restarts after a crash and runs at login while enabled. The Mac must be awake and the user logged in to observe markets. The program does not prevent sleep. There is no fixed end date.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk_service install
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk_service status
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk status --account calendar:15
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk events --account passive:inventory --limit 10
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk verify
```

Status includes the process ID. The walk’s status command exits unsuccessfully when stale or suspended. Add `--json` for machine-readable output. Verify reconciles simulated fills, fees, balances and volume with the checkpoint. It also reports the observation time and any suspension. The dashboard and the observation timestamp show market-data freshness independently of process health.

To pause across logins, resume or remove the job, respectively, use the corresponding command below. All three preserve the walk.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk_service stop
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk_service start
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_walk_service uninstall
```

The job definition is /Users/mitch/Library/LaunchAgents/io.skaas.solmargintrader.kraken-forward.plist

The SQLite ledger is /Users/mitch/.local/share/solmargintrader/kraken-forward/walk.sqlite3

Each committed observation binds positions, open orders, costs, policy state, cursors and the trade buffer in one transaction. The event journal and decision snapshots persist. Ordinary intermediate samples roll off after seven days and failure messages after 30 days. Startup checks the strategy, feed, cost and execution code hashes and numerical library versions. A changed protocol cannot silently continue this record. Restore the matching version to resume it or use a fresh, separate directory for a different protocol. Keep the original evidence.

Startup errors go to /Users/mitch/.local/share/solmargintrader/kraken-forward/launchd.stderr.log

## Verify offline

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -W error::ResourceWarning -m unittest discover -s research/tests -p 'test_opportunity_kraken_walk*.py'
```

Tests exercise all rule families, signal timing, public-only routing, fee transitions, cancellations, trade budgets, paired fill models, restart, daily comparisons, single ownership, transaction rollback and LaunchAgent controls. The live walk maintains an exclusive writer lock. Read-only status, events and verification can run alongside it.
