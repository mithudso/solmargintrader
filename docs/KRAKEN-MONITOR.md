# Kraken paper test monitor

Version 1.1.0 · December 19, 2026

Open the monitor in a browser on the study Mac.

/Users/mitch/.local/share/solmargintrader/kraken-monitor/index.html

The monitor reads the two local Kraken paper studies. The forward walk has 136 independent accounts, including the strict execution and Kraken+ comparisons. The grid study has 29 accounts, including controls. Each starts with $2,500. The counts describe simulations and do not represent a single portfolio. Historical sweeps do not enter the monitor.

## Understand a strategy

Each row starts with a short description. **Hide descriptions** switches to the compact table. Select any row to see how the strategy picks coins, enters, sizes and exits trades, when it checks prices, how fills are simulated and why the account is being tested. On smaller screens, use **Strategy** and **Performance** to switch views. Search includes account IDs and the text of the rules. Try `turnover:basket`, `168 consecutive` or `monthly sale`.

**Last recorded position** shows the saved state at the displayed time. The walk distinguishes coins held, unfilled orders and target weights. A target can differ from what filled. A missing target means the collector did not retain one. The grid shows the marked inventory value and latest available close. Trend and combined grids also compare that close with the 168-hour average when all observations are available. Meeting this condition does not guarantee a bid or fill.

For example, the turnover basket targets 98% split equally across BTC, ETH and SOL. The passive hold targets $750 in each coin. Both let weights drift after initial purchases. The grid instead fixes its coin, spacing and markup at registration. It tests the same settings under both fill models. Its **Pass criteria** apply only at the end of the complete 90-day study.

## Read the results

- Check the status of each collector, the last poll and the next decision or candle close. Expand **Collection details** to see the observation boundaries. Open a study name to see its existing report.
- Choose a study and **P&L** to see the high, median and low net results across that study at each sample. Different accounts can set the high or low at different times. The lines connect sampled values. The walk uses up to 48 decision snapshots and the latest observation. The grid uses daily marks and the latest partial day. A single point means only one observation is available.
- Choose **Fills** for up to 24 hourly buckets, each labeled by its UTC start. Zero means there were no recorded executions in that bucket. Sleep or gaps can reduce coverage. The walk can include partial hours. The grid uses closed hours. Chart samples respond to pointer movement and the left and right arrow keys.
- The account filters affect the table. Choosing a single study also selects it on the chart. Search by account ID, strategy family, model or held asset. Try `turnover:basket`. Select a row for the account history, fees, drawdown, maker and taker fills, and volume. An em dash indicates unavailable or inapplicable data. A partial execution counts as one fill.
- The walk estimates sale proceeds after costs, excluding unpriced residuals. Its tier is current. The grid includes marked inventory and reports the highest tier reached. These values use different measurement rules. Early results and correlated accounts are insufficient evidence for funding.

## Freshness and isolation

The private monitor job publishes a snapshot about every 30 seconds while logged in. Each visible tab checks for a new local snapshot every 30 seconds. **Auto 30s** controls only that tab. The refresh button rereads the local snapshot. Neither operation polls Kraken. Dates and chart times use UTC.

| Signal | Interpretation |
| --- | --- |
| Running | The forward collector process is active. Its public-data polling interval is about 45 seconds. |
| Scheduled | The hourly grid job last succeeded and is idle between 15-minute polls. |
| Past gaps | The walk encountered a data interruption earlier. Look at the current status and age for present health. |
| Stale data | Last walk update exceeds two minutes or last grid poll exceeds 35 minutes. Completed grid data stops aging. |
| Refresh needed | The monitor snapshot is older than 90 seconds, the clock disagrees or a refresh failed. Check the tab switch and monitor timer. |
| Unavailable or paused | Check the affected collector and its original report. Missing or unverifiable records never generate placeholder balances. |

The reader uses a read-only SQLite transaction for the walk. It checks the grid registration and snapshot digests, the pinned simulation sources, rosters and observation times. It keeps the two error states independent. It reads only local files and service status. There is no HTTP server, credential lookup, order interface, collector restart or automatic promotion. Keep the generated dashboard beside its private data file.

/Users/mitch/.local/share/solmargintrader/kraken-monitor/snapshot.js

## Local commands

Check the installed timer. Between refreshes, a loaded timer with exit code zero is healthy.

```sh
cd /Users/mitch/dev/solmargintrader && /Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_monitor_service status
```

Build the first snapshot and install the timer, or safely recheck the existing installation.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_monitor refresh &&
/Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_monitor_service install
```

Remove the monitor timer alone. This preserves the dashboard, both collectors and their ledgers.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m research.opportunities.kraken_monitor_service uninstall
```

The unit tests use temporary data and mocked service controls. The optional browser test requires local Playwright, Chrome and a populated monitor with both studies available.

```sh
cd /Users/mitch/dev/solmargintrader && /Users/mitch/.venvs/solmargin-research/bin/python -E -s -B -m unittest discover -s research/tests -p 'test_opportunity_kraken_monitor*.py' -q
cd /Users/mitch/dev/solmargintrader && node /Users/mitch/dev/solmargintrader/research/tests/kraken_monitor_browser.cjs /Users/mitch/.local/share/solmargintrader/kraken-monitor/index.html
```

## Study definitions

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-FORWARD.md

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-GRID-CONFIRMATION.md
