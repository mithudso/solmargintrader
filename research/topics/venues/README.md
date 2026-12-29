# Venues and costs

[All research](../../README.md)

Choose a venue first when the question depends on fees, fill assumptions or market access. For performance by coin, see [asset studies](../assets/README.md).

## Kraken

### Spot fees and passive orders

- [Turnover and fees](../../../docs/KRAKEN-TURNOVER.md) compares trade frequency, order size and membership costs. The [passive maker study](../../../docs/KRAKEN-PASSIVE.md) tests five spot rules, their controls, interruptions and a monthly exit on a $2,500 cash account.
- [TradingView replay](../../../docs/KRAKEN-TRADINGVIEW.md) explains which strategies could be translated and how fills were charged. See [source rules and proxies](../tradingview-scripts/README.md#source-rules-and-proxies) before comparing results.
- [Forward walk](../../../docs/KRAKEN-FORWARD.md) follows the spot studies on public market data with separate paper accounts.

### Maker grids

| Stage | What to look for |
| --- | --- |
| [Design](../../../docs/KRAKEN-MAKER-GRID.md) | Planned comparisons and order behavior |
| [Historical replay](../../../docs/KRAKEN-GRID-RESULTS.md) | Of 6,986 accounts, only one setting passed development. It lost money in the later baseline after marking inventory. |
| [Six follow-ups](../../../docs/KRAKEN-GRID-FOLLOWUPS.md) | Paired fee, reserve, risk and cross-market tests across 38,626 accounts. No configuration passed both windows. |
| [Matched comparison](../../../docs/KRAKEN-GRID-CONFIRMATION.md) | Trend filtering and inventory sizing, separately and together, across 16,942 historical accounts. A separate 90-day study follows 29 paper accounts. |
| [Monitor](../../../docs/KRAKEN-MONITOR.md) | Collector health, fills and P&L for 165 paper accounts across both studies |

The local dashboard opens at `/Users/mitch/.local/share/solmargintrader/kraken-monitor/index.html` when the monitor has generated it. The [study code](../../opportunities/) includes the [grid replay](../../opportunities/kraken_grid_replay.py), [fill audit](../../opportunities/kraken_grid_audit.py) and [paper tracker](../../opportunities/kraken_grid_paper.py).

## Coinbase

- [Coinbase One spot economics](../../papers/COINBASE-ONE-SPOT.md) and [grid review](../../papers/GRID-REVIEW.md) account for trading costs.
- [Top 50 grid cycles](../../papers/COINBASE50-GRID-CYCLES.md) links grid selection to price patterns. See the [summary](../../json/results/coinbase50_20261111_summary.json) and [report manifest](../../json/results/coinbase50_20261111_report_manifest.json).
- [Shape-aware spot](../../papers/SHAPE-AWARE-SPOT.md) covers completed bars. The [observed spot cohort](../../../docs/OBSERVED-SPOT-COHORT.md) includes Coinbase and Bitstamp.

## Jupiter and other perpetuals

The daily entry study compares waiting within 1% of the signal close with entering immediately or skipping the signal. It covers BNB and seven other markets.

https://github.com/mithudso/solmargintrader/blob/master/research/papers/DAILY-ENTRY-WAIT.md

- [Experiment costs](../../papers/docs/JUPITER-EXPERIMENT-COSTS.md), [leverage economics](../../papers/LEVERAGE-ECONOMICS.md) and [SOL leverage tiers](../../papers/LEVERAGE-TIERS.md) explain the assumptions. Check the later [borrow-fee correction](../../papers/results/borrow_fee_rerun_20261130.md) and [paired tables](../../json/borrow-fee-rerun-20261130/).
- [Jupiter paper execution](../../../docs/JUPITER-PERPS-PAPER.md) connects to the [ZEC GUM replays](../assets/README.md#zec) and the [one-second studies](../signals/README.md#seconds).
- [Cross-chain short costs](../../papers/results/cross_chain_short_zero_fee_reread.md) revisits zero-fee claims. The [fee inputs](../../json/exchangefees.json) are dated research assumptions.
