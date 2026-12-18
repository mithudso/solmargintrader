# Do maker orders rescue a $2,500 Kraken spot strategy?

Version 1.0.1 · December 18, 2026 · Offline BTC/USD, ETH/USD and SOL/USD experiments

**Keep these strategies on paper.** All five designs and fourteen active comparisons lost money in the later 716 days. None would have ended above $2,500 even if every executed taker trade had received the maker fee. An additional volatility filter nearly broke even on a much smaller number of trades. That filter came from looking at the results.

## Where the money went

Each row starts with a separate $2,500. The first window covers 2022–24. The second runs from January 1, 2025 through December 17, 2026. Both sell remaining tradable coins at the next midnight opening price less execution costs and fees. Cash earns zero. The two periods and three surviving markets have already appeared in earlier research. This is a historical comparison with no untouched validation sample.

| Rule | Earlier cash | Later gain before fees¹ | Fees | Later cash | Worst drawdown | All fees at maker rates² |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Passive entry, urgent exit | $2.58 | −$741.12 | $1,756.18 | $2.70 | 99.9% | $194.71 |
| Volatility band re-entry | $523.14 | −$210.26 | $898.51 | $1,391.23 | 55.3% | $1,556.40 |
| Inventory-adjusted sizing | $92.14 | −$927.24 | $1,438.47 | $134.30 | 94.9% | $134.64 |
| Momentum filter | $183.71 | −$939.08 | $1,360.25 | $200.67 | 92.4% | $201.19 |
| Adaptive grid | $3,248.27 | −$802.07 | $183.56 | $1,514.37 | 50.4% | $1,517.43 |
| Equal starting dollars, hold | $3,236.50 | −$1,346.47 | $25.25 | $1,128.28 | 66.8% | $1,140.91 |

¹ Sale proceeds less purchases, including assumed execution friction, before fees. Drawdown uses four-hour marks and the terminal cash value. Intrabar losses could be larger.

² Change only the fee on each recorded fill. Keep size, price, time and fee tier fixed, including forced sales. A limit that crosses can take liquidity. A post-only order can be rejected or expire. This column measures an accounting difference, never a guaranteed execution price.

The best active comparison skipped band re-entries when the 20-bar mean had fallen over the preceding six bars. It ended at $2,158.47 after only 66 fills, down 13.66%, with 15.12% drawdown. A simpler band touch earned $89.22 before $948.05 of fees. In the urgent-exit test, the matched immediate rule ended at $2.62, passive entry with an immediate exit at $2.65, and waiting indefinitely with refreshed passive exits at $4.77. Every version exhausted nearly all the cash.

## Trading volume and actual fee burden in the model

The order-book fee schedule is frozen as of December 18, 2026 and applied throughout. Kraken+ covers eligible instant transactions in the app or on the web. Pro order-book activity gets no subscription waiver. The $2,500 cash account starts at Tier 1 with no earlier volume or outside assets. The first asset-only threshold is $20,000.

| Tier | Prior 30-day turnover | Maker | Taker |
| --- | ---: | ---: | ---: |
| 1 | $0 | 0.40% | 0.80% |
| 2 | $2,500 | 0.30% | 0.60% |
| 3 | $10,000 | 0.22% | 0.38% |
| 4 | $25,000 | 0.20% | 0.35% |
| 5 | $50,000 | 0.15% | 0.30% |
| 6 | $100,000 | 0.12% | 0.25% |

The full 17-level model chooses the better tier from marked assets and the preceding 720 hours of executed buys and sales. It assumes immediate tier changes after each fill. A partial fill counts only for its executed value. An expired quote contributes zero. Fees are in USD. The cash ledger rounds fees first to five decimal places and then to four, separately from cost. The reference is /Users/mitch/dev/kraken-cli at 981418e32c40f523628d0f359af729194fe936c7, particularly /Users/mitch/dev/kraken-cli/crates/kraken-fees/src/cost.rs and /Users/mitch/dev/kraken-cli/crates/kraken-fees/src/tier.rs

| Later rule | Maker / taker fills | Fills per day | Peak 30-day volume | Highest tier paid | Final tier for next fill | Bars holding coins |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Urgent exit | 2,030 / 310 | 3.27 | $85,983 | 5 | 1 | 32.2% |
| Band re-entry | 303 / 117 | 0.59 | $22,336 | 3 | 3 | 35.7% |
| Inventory sizing | 7,199 / 3 | 10.06 | $79,728 | 5 | 2 | 99.95% |
| Momentum | 6,704 / 3 | 9.37 | $52,264 | 5 | 2 | 99.95% |
| Grid | 243 / 3 | 0.34 | $20,281 | 3 | 1 | 99.2% |

Fills count each side separately. The urgent account first paid Tier 5 after 522 hours. Its final rolling volume fell to $189.76 as capital dwindled. The grid received a fill on just 0.63% of attempted passive orders but spent almost all the time holding coins. A favorable average short-term move after a grid fill (+12.37 basis points) coexisted with $802.07 of losses before fees.

Urgent bids that filled saw an average −24.49 basis points from that interval’s open to the next open. Missed bids saw +98.23 basis points. This is a conditional comparison, sensitive to the assumed fill rule. It illustrates how an order can save fees while missing rebounds. A second measure in the results uses the actual simulated fill price, with signs reversed for sales. Both omit observations interrupted by gaps. One basis point is 0.01%.

## Five tests and their comparisons

At each four-hour UTC decision use only completed prices. A proposal expires at the end of the interval. Keep a single USD balance across the three markets in each experiment, reserve all buys and sales before matching, and prohibit same-batch recycling. The initial per-coin budget is $750. Price changes can raise exposure afterward. There is no borrowing or short selling. The hold comparison buys approximately $750 per market once and retains the remaining dollars. Exposure differs across rules.

1. **Urgent exit.** At midnight and noon, if flat, bid 15 basis points below the last close of the weakest market over 24 hours. Offer 15 basis points above the latest close at the next decision. Switch to taking after one failed sale interval or on a 2% closing loss from entry. Compare taking both sides, taking only the exit and refreshing the passive sale.
2. **Band re-entry.** Use the prior 20 closes with population standard deviation. After a close at or below −2 standard deviations, bid 15 basis points below the new close when it returns inside the band below the mean. Freeze the mean as the target. Offer there or take when the prior close reaches it. Take at the twentieth decision after entry if still held. Compare simply touching the lower band, requiring a non-falling mean, bidding every 12 hours and buying upper-band strength for a fixed holding period.
3. **Inventory sizing.** Post bids and offers 60 basis points either side of the prior close. Around $375 of inventory, quote $125 per side. Vary size linearly toward $250 on the depleted side and zero on the other, subject to funding. Compare constant sizes, shifting both prices by up to 30 basis points, and alternating buys and sells.
4. **Momentum.** Use the inventory sizes and allow fresh bids only with a positive trailing 24-hour return. Compare unfiltered sizing, the opposite direction and a 30-basis-point quote shift in the direction of the return.
5. **Grid.** Start with three $250 slots per market. Divide the center by successively higher powers of one plus the spacing. Reset the center and the base spacing on a three-step move. Use the larger of 1% and 1.5 times the standard deviation of 20 completed four-hour returns. Widen buy spacing with holdings up to twice that step. Retain old lots and ask at least one original base step above the bid and 15 basis points above the latest close. Compare a fixed 1% grid and a resetting grid without the extra widening.

## How executions and interruptions were tested

As a proxy for post-only acceptance, the replay requires a buy limit below the first trade or a sale limit above it. It then requires an extreme strictly more than five basis points beyond the rounded limit. A touch cannot fill. The first qualifying hour gets the whole order at its limit in the baseline. Taker orders use the opening print plus five basis points of cost per side. Takers come first in a tied hour, then submission order. These are assumptions. Candles cannot reveal the bid, ask, queue position, available size or cancellation latency.

BTC limits use $0.10 ticks and ETH and SOL use $0.01. Round passive buys down and sells up. Orders require at least 0.00006 BTC, 0.002 ETH or 0.05 SOL and $0.50. Keep residual coins, combine subminimum quantities with later purchases of the same asset and exclude any unsold remainder from terminal cash. All 20 later baseline accounts finished with zero lots. An independent recalculation of the 59,418 fill rows found zero difference in rolling volume, tier, cost, fees, inventory and cash.

| Later cash | Urgent | Band | Inventory | Momentum | Grid |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | $2.70 | $1,391.23 | $134.30 | $200.67 | $1,514.37 |
| Any move strictly through | $9.19 | $1,469.25 | $207.60 | $321.46 | $1,523.87 |
| 20 bp through, half filled | $71.21 | $1,769.79 | $244.89 | $375.35 | $2,089.36 |
| Four hours late | $645.17 | $2,119.96 | $275.38 | $457.96 | $1,504.79 |
| Half of urgent sales, 20 bp cost | $31.38 | $1,284.50 | $134.12 | $200.41 | $1,513.23 |
| Both event windows | $2.69 | $1,391.16 | $132.59 | $197.02 | $1,514.37 |
| Eight hours offline monthly | $2.83 | $1,429.19 | $135.74 | $201.70 | $1,413.93 |
| Same monthly gap, sell on return at 20 bp | $2.80 | $1,271.04 | $111.45 | $187.12 | $1,216.81 |
| No maker ever fills | $2,500 | $2,500 | $2,500 | $2,500 | $2,500 |

The half-sale scenario applies to in-window taker sales. The final cash calculation still sells all tradable inventory at the scenario’s cost. The delayed version retains the signal from four hours earlier. Smaller losses on fewer fills can simply reflect avoiding risk.

Hourly Kraken candles drive matching through September 30, 2026. Later data provide one four-hour candle per decision. The 249 overlapping four-hour price bars matched in each market. Coarser data reduce timing precision. The three later intervals with unavailable opening trades suspend new risk. Missing closes can carry forward for indicators. When trading is suppressed, preserve holdings and freeze the last mark. Allow one fresh interval for reconciliation, except when a stress explicitly assumes balances are confirmed at the first available sale. Synthetic monthly gaps start at 00:00 UTC on the 15th. A separate test drops all three prices by 50% after simultaneous partial buys.

- **October 30, 2026.** Kraken reported problems with connectivity and order submission from about 02:43 to 03:43 UTC. The exercise suppresses the entire 00:00–04:00 interval. Matching and individual order outcomes are unknown.
- **December 17, 2026.** During scheduled work Kraken reported cancel-only and then post-only recovery. Online matching resumed at 08:21:15 UTC. The exercise suppresses 08:00–12:00 UTC. The later maintenance-complete notice is a different timestamp.

Kraken distinguishes maintenance, cancel-only and post-only states. Its cancellation timer can cancel outstanding orders when the engine returns. A lost connection alone cannot release reserved inventory. The separate recovery tests require online status, complete unique fills, final order states, cumulative quantities and a matching balance before reuse. An ordinary account should explicitly request trade history with `snap_trades=true`. The schema and prose disagree about the default. The latest 50 fills can omit older events. A master subscription with `users=all` has no snapshot. Tests cover a truncated 60-fill sequence, duplicates, conflicting quantities, partial cancellation and gaps. These fixtures test a safety rule. The historical replay has no account-level order events.

## What looked promising after inspecting the data

There are 19 active rules plus buy-and-hold in each of two periods, giving 40 baseline runs. Eight stress cases for each of five strategies add 40 more. The two diagnostics below add 20 volatility-filter runs and 84 calendar runs, bringing the total to 184 simulations. Treat those extra runs as a search for failure modes. They reuse the same prices.

First, the grid and the band rule earned $215.53 and $232.27 during the 330 of 4,296 later bars where the median of the three trailing 20-return volatilities reached 2%. These marked changes include previously held coins. To separate the entry decision, the follow-up allowed new buys only when that lagged volatility reached 2%, while keeping exits unchanged. The grid ended at $2,257.43. The band rule finished at **$2,497.75** after 36 maker fills and 20 taker fills. It gained $185.31 before $187.56 in fees. Changing only the fee labels would show **$2,544.59**. Half-sized fills and a 20-basis-point penetration requirement reduced actual simulated cash to $2,468.19. Its baseline drawdown was 16.20%.

Second, only the filtered grid with a forced sale after each monthly interruption made money among those later filter scenarios. It finished at $2,611.60. To isolate the sale, remove the artificial interruption, keep the volatility filter, liquidate available inventory at 08:00 UTC once a month and resume quoting the next interval. Charge 20 basis points of taker execution cost plus the prevailing fee. Try all 28 dates that exist in every month, with no best-date selection.

| Scheduled monthly sales | Profitable dates | Lowest cash | Median cash | Highest cash | Day 15 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2022–24, 5 bp penetration, full size | 28/28 | $2,558.61 | $2,770.09 | $3,015.10 | $2,757.83 |
| Later, 5 bp penetration, full size | 25/28 | $2,407.46 | $2,591.66 | $2,690.05 | $2,634.81 |
| Later, 20 bp penetration, half size | 7/28 | $2,356.49 | $2,465.05 | $2,529.94 | $2,502.53 |

On day 15, the later full-size rule paid $179.91 over 205 fills, with an 11.38% drawdown. That is only 0.29 fills per day. The more restrictive version earned $2.53 total over 716 days. The 28 schedules are correlated variations on one history. The fraction profitable cannot be read as a probability of profit. This is the most useful forward paper candidate if the objective is to measure queue sensitivity. It does not support frequent live trading.

## Reliability and reproduction

The baseline analysis resamples the 20 daily dollar-change series together in 2,000 circular moving-block draws of 14 days. The largest absolute standardized deviation across those paths and five paired comparisons sets a simultaneous 95% exploratory band. All five paired differences include zero. For instance, widening the resetting grid gained $53.18 versus resetting alone, with an interval from −$649.23 to +$755.59. These are descriptive intervals on realized paths. They can extend beyond physically possible losses. They neither recompute fee tiers inside resamples nor adjust for prior selection of assets, dates or the two later diagnostics.

The next useful test would freeze the day-15 schedule and compare the two filtered rules against cash on new data. Log timestamped public quotes, trades, spread, visible depth ahead, simulated order arrivals, cancel acknowledgments, residual quantities and availability. Enforce a shared budget if combining rules. Require evidence that profits survive conservative fills, fees and terminal sales on an untouched period. Actual queue priority and private order outcomes remain unknown. These experiments involved no account access, signed orders, live funds or leverage.

The immutable source bundle is /Users/mitch/Downloads/Kraken-turnover-2026-12-18.zip with SHA-256 42139d5a1b9c5f435fd0d0cbd1b125cd4e8d47a7183524e88f0831c79b6da496. A later public API response will differ. Raw market snapshots and per-fill data stay off the public repository. The verified evaluation ledger is /Users/mitch/Downloads/Kraken-maker-replay-2026-12-18.csv with SHA-256 6c6810947dd99b2a0d89f708339fc76a38afb1c83b3f6cd875205623f0f466da. Use the optional `--ledger` with a new path to reproduce it. It covers the 20 later baseline accounts. Hours are offsets from January 1, 2025 UTC. Quantities are hundred-millionths of one coin. Cost, fees and cash use ten-thousandths of a dollar. Volume is in USD.

The machine-readable results include per-market quantities, fee tiers, fill rates, monthly changes, breakdowns by weekday, UTC hour and prior volatility, and the complete sensitivity series. Within each partition the amounts sum to the net result. Terminal liquidation belongs to the last interval. Exposure counts end-of-interval observations before liquidation.

https://github.com/mithudso/solmargintrader/blob/master/research/results/kraken_maker_study.json

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_maker_study /Users/mitch/Downloads/Kraken-turnover-2026-12-18.zip --check
/Users/mitch/.venvs/solmargin-research/bin/python -m unittest research.tests.test_opportunity_kraken_passive
```

The offline tests can run without the private archive. The full replay checks the archive and reproduces every saved result or stops on a difference.

## Sources

The earlier turnover study covers the archive, allowance and fee assumptions.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-TURNOVER.md

https://www.kraken.com/pro/fees

https://www.kraken.com/app/kraken-plus

https://support.kraken.com/articles/360000526126-what-are-maker-and-taker-fees-

https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data

https://api.kraken.com/0/public/AssetPairs?pair=XBTUSD,ETHUSD,SOLUSD

https://docs.kraken.com/exchange/api-reference/spot-websocket-v2/status.md

https://support.kraken.com/articles/360055614211-what-are-the-possible-trading-modes-

https://docs.kraken.com/exchange/api-reference/spot-websocket-v2/cancel_after.md

https://docs.kraken.com/exchange/api-reference/spot-websocket-v2/executions

https://status.kraken.com/api/v2/incidents/zkqc9db292h5.json

https://status.kraken.com/api/v2/scheduled-maintenances/nx04ngqpkq8t.json
