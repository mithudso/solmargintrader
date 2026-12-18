# How much trading can a $2,500 Kraken spot account afford?

Version 1.1.0 · December 18, 2026 · Add historical results, the subscription comparison and 90-day fee path

**Keep these rules on paper.** None of eight initial rules or six later variations beat cash in the 716 days from January 1, 2025 through December 17, 2026. Two fast rules completed 2,147 round trips each. Buying the prior day's weakest coin made $60.08 from price changes before costs, then spent $1,936.09 in taker fees and $254.31 on modeled execution. It ended at $369.68.

## What the membership changes

Kraken+ waives transaction fees on the first $10,000 of eligible app and web Buy, Sell and Convert volume each subscription month. The excess portion is chargeable, even when a trade straddles the cap. Bid and offer differences, quoted spreads and payment processing can still cost money. Kraken quotes a 1% standard instant fee, an exception of up to $2 on small instant trades and 1.5% for custom orders. This study assumes an existing subscription, prefunded USD and no new processing cost, subscription cost, tax or yield.

Pro and API orders receive **no Kraken+ waiver**. Instant app volume does not build a Pro tier. A $2,500 deposit starts at Tier 1. The first assets-only threshold is $20,000. A fully funded first taker buy can trade only about $2,480.16 before fees, leaving even its first sale at Tier 1 if there was no earlier volume.

Pro combines qualifying USD turnover from buys and sells across the three markets. Each fill pays the rate set by earlier fills in the trailing 720 hours and the current marked value of eligible assets, whichever gives the better rate. The model credits fills in sequence, including sales before purchases at the same timestamp. It assumes immediate updates. No futures, margin, promotions, other assets or trading history are included. Futures eligibility depends on region and has no effect here.

| Tier | Trailing qualifying volume | Or eligible assets | Maker | Taker |
| --- | ---: | ---: | ---: | ---: |
| 1 | $0 | — | 0.40% | 0.80% |
| 2 | $2,500 | — | 0.30% | 0.60% |
| 3 | $10,000 | $20,000 | 0.22% | 0.38% |
| 4 | $25,000 | $50,000 | 0.20% | 0.35% |
| 5 | $50,000 | $100,000 | 0.15% | 0.30% |
| 6 | $100,000 | $200,000 | 0.12% | 0.25% |
| 7 | $250,000 | $400,000 | 0.10% | 0.22% |
| 8 | $500,000 | $600,000 | 0.08% | 0.20% |

The result file includes all 17 levels. Kraken lists the current schedule from July 9, 2026. These are hypothetical costs at the December 18 schedule across the entire history, independent of the rates charged in prior years. The three USD markets were absent from the published discount list. No personal tier was queried.

## How frequency and trade size change the bill

The next two tables **hold price flat** to isolate fees. Both legs execute in full and the sale follows the buy by an hour. Buy size is a fraction of then-current cash, constrained by fees. A 100% budget reserves fees. The maker comparison assumes every order rests and fills. Each route compounds separately. Tier and volume in the table refer to the taker account at the end of day 30. The last two columns use separate account paths.

| Trips/day | Buy budget | Taker volume | Tier | Taker fees | Taker cash left | Maker fees | App fees at 1% above cap |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 25% | $36,121.10 | 4 | $163.38 | $2,336.62 | $90.14 | $261.03 |
| 2 | 25% | $70,338.45 | 5 | $272.97 | $2,227.03 | $150.55 | $573.63 |
| 3 | 10% | $43,097.24 | 4 | $186.08 | $2,313.92 | $103.86 | $326.91 |
| 3 | 25% | $103,027.93 | 6 | $369.70 | $2,130.30 | $200.77 | $842.58 |
| 3 | 50% | $193,855.27 | 6 | $597.27 | $1,902.73 | $322.07 | $1,446.66 |
| 3 | 100% | $346,586.13 | 7 | $959.05 | $1,540.95 | $520.20 | $2,069.91 |
| 5 | 25% | $164,636.09 | 6 | $523.73 | $1,976.27 | $282.10 | $1,273.08 |

At three 25% round trips per day the first buy is $625. The app uses up the fresh allowance in eight flat round trips on day three. The remaining 82 cost 1% each way on shrinking positions. The flat app illustration ignores spreads and small-order overrides. Three trips a day for 30 days fit under $10,000 at **$55.55 per side** if ticket sizes are constant. Leave room for the sell value to change. Six fills a day is 180 fills in this example.

The same 25% Pro taker account first paid Tier 2 on day 1, Tier 3 on day 3, Tier 4 on day 8, Tier 5 on day 15 and Tier 6 on day 30. A tier available at a checkpoint may precede the first fill that uses it. At Tier 6, two taker fills plus 0.05% execution each way require roughly 0.60% gross movement just to break even. The starting hurdle is about 1.71%. More volume can lower the rate while increasing total cost.

| Day | Trailing volume | Tier for next fill | Fees so far | Cash left |
| ---: | ---: | ---: | ---: | ---: |
| 1 | $3,735.02 | 2 | $28.64 | $2,471.36 |
| 3 | $11,093.72 | 3 | $71.45 | $2,428.55 |
| 7 | $25,513.69 | 4 | $126.25 | $2,373.75 |
| 15 | $53,433.58 | 5 | $222.26 | $2,277.74 |
| 30 | $103,027.93 | 6 | $369.70 | $2,130.30 |
| 31 | $102,484.36 | 6 | $377.68 | $2,122.32 |
| 45 | $96,116.53 | 5 | $501.61 | $1,998.39 |
| 60 | $90,033.48 | 5 | $632.15 | $1,867.85 |
| 90 | $78,681.78 | 5 | $868.19 | $1,631.81 |

## Historical prices and results

Returns are cumulative, with a terminal sale. Each window starts over with fresh cash and zero turnover. In the main test, exposure signals carry their warm-up state. A standing weekly allocation can therefore open at the start of the window. Cash returned zero. The BTC and equal-dollar passive controls each allocate 98% and hold to the end. Trend holds 95% in BTC whenever above its 60-day mean. Drawdown uses four-hour marked equity, so intrabar losses could be greater.

| Rule | 2022–24 | Later return | Later cash | Max drawdown | Fills | Fees | Highest tier paid | Next tier at end |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Shelter | +12.18% | -20.00% | $2,000.00 | 21.92% | 10 | $91.16 | 2 | 1 |
| Band | +16.05% | -21.70% | $1,957.54 | 41.85% | 410 | $869.42 | 4 | 1 |
| Breadth | +2.39% | -28.54% | $1,786.55 | 45.33% | 1,980 | $986.68 | 4 | 1 |
| Release | +13.43% | -42.39% | $1,440.37 | 60.30% | 36 | $458.64 | 2 | 1 |
| Relay | -13.44% | -48.75% | $1,281.29 | 54.09% | 32 | $404.80 | 2 | 1 |
| Recoil | -70.05% | -50.20% | $1,245.10 | 50.45% | 196 | $910.59 | 4 | 1 |
| Fade | -97.12% | -85.21% | $369.68 | 85.25% | 4,294 | $1,936.09 | 4 | 2 |
| Chase | -96.70% | -86.15% | $346.27 | 86.17% | 4,294 | $1,884.05 | 4 | 2 |
| BTC | +97.71% | -52.21% | $1,194.70 | 65.74% | 2 | $28.99 | 1 | 1 |
| Basket | +32.12% | -59.72% | $1,007.04 | 71.28% | 6 | $27.48 | 1 | 1 |
| Trend | +9.05% | -31.50% | $1,712.54 | 49.99% | 96 | $950.12 | 4 | 1 |

Shelter had only five later round trips. The 20% loss includes $402.32 of adverse movement. Wider rebalancing bands cut the fill count from 1,980 to 410 and fees from $986.68 to $869.42. Even Band's $413.14 gain at reference prices covered less than half of fees. The Fade account reached $43,107.33 of rolling turnover but finished at $6,990.21, dropping to Tier 2.

| Rule | 2025 | 2026 to Dec 17 | Continuous 2022–26 | 20 bp per side¹ | 4h later¹ | Maker rates¹ | Fixed Tier 1¹ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Shelter | -11.19% | -9.82% | -10.15% | -20.70% | -20.49% | -18.28% | -20.48% |
| Band | -16.80% | -4.84% | -6.07% | -30.97% | -18.86% | -5.45% | -37.25% |
| Breadth | -21.09% | -7.57% | -25.41% | -39.26% | -26.52% | -9.99% | -47.44% |
| Release | -33.85% | -12.90% | -34.26% | -45.39% | -38.29% | -34.85% | -44.28% |
| Relay | -23.93% | -32.63% | -55.35% | -51.24% | -49.64% | -42.81% | -50.33% |
| Recoil | -33.86% | -22.76% | -87.38% | -57.37% | -43.20% | -35.51% | -61.79% |
| Fade | -58.48% | -58.25% | -98.72% | -93.76% | -87.36% | -66.26% | -97.33% |
| Chase | -59.96% | -58.58% | -98.71% | -94.14% | -86.44% | -67.73% | -97.44% |

¹ These columns change one assumption over the later 716 days. Maker substitution uses the same reference prices and assumed 5 bp friction with favorable fees. It cannot identify which passive orders would have filled or at what price. The 20 bp stress is in addition to exchange fees. All eight lost money even with maker rates. One basis point (bp) is 0.01%.

The study resampled daily log returns in paired circular 14-day blocks using 9,999 draws and Bonferroni-adjusted percentile bounds across eight rules versus cash and the basket. No lower bound exceeded zero against cash. Shelter's approximate simultaneous interval against cash ran from −10.56 to +0.76 bp per day. The bootstrap cannot undo market selection, earlier research on these dates or missing quote data. It conditions on the already realized fee paths.

## Kraken+ follow-ups

The app model assumes a 0.50% price penalty per leg unless the table states another value. Costs multiply the buy and sell prices in opposite directions. The monthly allowance resets on the first, with no other usage. The model charges standard instant fees on excess volume, with a $2 sensitivity for uncovered small orders below an assumed $200 cutoff. Every base-case app trade here stayed inside the waiver. Actual spreads, small-order quotes and renewal dates are unknown. Trade sizes use the same spot constraints for comparison.

| Rule | Trips | Pro | App 0.10% | App 0.25% | App 0.50% | App 1% | App drawdown at 0.50% | App 2022–26 at 0.50% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Small Chase | 2,147 | -43.01% | -8.43% | -19.47% | -34.92% | -57.38% | 34.96% | -65.25% |
| Small Fade | 2,147 | -42.53% | -7.66% | -18.79% | -34.38% | -57.02% | 34.42% | -66.03% |
| Flush | 12 | -13.21% | -5.38% | -7.06% | -9.78% | -14.97% | 20.69% | -35.61% |
| Staircase | 12 | -13.79% | -6.32% | -7.99% | -10.70% | -15.88% | 21.13% | -31.60% |
| Repair | 10 | -8.06% | -1.37% | -2.83% | -5.22% | -9.80% | 25.73% | -24.15% |
| Catch Up | 3 | -7.89% | -5.78% | -6.20% | -6.88% | -8.23% | 13.79% | +5.40% |

Small Fade's busiest month used $9,181.90. Its $14.42 gross price gain compares with $873.84 of spread cost across 4,294 fills. Catch-up was the only positive continuous app result (+5.40% over almost five years). It made just three later round trips, lost 6.88% and lost 10.01% with its best trip omitted. Treat this as a hypothesis that failed its later comparison. Collect timestamped two-sided quotes and new paper outcomes before reconsidering it.

## Plan fixed before computing returns

Use USD spot on BTC, ETH and SOL. Keep each alternative in its own account with $2,500 cash, no other holdings, no previous volume and no borrowing. Simulate the current fee schedule throughout. Compare with cash, BTC held, equal dollars held and a BTC trend control. The two fast rules each commit 10% three times daily. Other candidates can abstain.

| Rule | Decision every four hours unless specified |
| --- | --- |
| Chase / fade | At 00, 08 and 16 UTC buy the best / worst 24-hour return for four hours. |
| Recoil | After a 2% four-hour loss in the weakest coin, buy it at 50% weight for eight hours if BTC gained over 20 days. |
| Shelter | If BTC lost at least 3% in a day, buy the strongest positive coin at 60% for three days. |
| Release | After seven-day volatility sinks below 30-day volatility, take the strongest 20-day breakout at 95% when at least two coins exceed their 30-day means. Leave on a ten-day low. |
| Relay | Each Monday at midnight pick the 30-day leader above its 60-day mean when BTC is above its own. Switch only with an eight percentage point advantage or if the incumbent fails. Use 95%. |
| Breadth / band | For each coin above its 20-day mean, target one third of a budget rising linearly from zero at BTC 5% below its 60-day mean to 95% at 5% above. Trade deviations of $10 / six percentage points, always allowing an exit. |

Use completed close signals with a whole extra bar before execution. Charge taker fees and five basis points execution per side. Stress with 20 basis points, another four hours of delay, and a favorable maker fee substitution. Start each window flat. Choose one candidate on 2022–24 by cumulative return minus absolute maximum drawdown. Evaluate all eight unchanged from January 2025 through December 17, 2026. Report the two evaluation years separately and a continuous path. These markets and dates have appeared in prior studies. This is a retrospective test. No sealed or forward trial is opened.

The discovery score selected Shelter before the later simulation. It returned 12.18% with an 18.31% drawdown. The comparison stays fixed even if another rule looks better later.

## Separate exploratory plan after the first screen

Test the membership directly. Month means a renewal on the first at midnight UTC. Compare the existing fast rules at a reduced 2% per entry (initially $50) and four slower rules capped at one signal per calendar month. Model manual buys and sells with a 0.50% one-way spread penalty, also 0.10%, 0.25% and 1%. Pair each with the existing Pro model. Do not infer a trading API waiver or an observed spread. The four slower rules aim for 50% exposure.

- Flush buys the worst 24-hour performer for three days after BTC falls at least 4%, the median falls at least 6% and the worst falls at least 8%.
- Staircase uses the same event and changes its target in thirds every eight hours, starting its three sales after three days.
- Repair buys the weakest seven-day coin for five days after all three are at least 10% off their respective 14-day closing highs and all three regain ground over 24 hours.
- Catch-up buys the most depressed of ETH or SOL for ten days if BTC clears its preceding 30-day closing high, that coin is still at least 10% below its own high and has gained over 24 hours.

All six are reported regardless of return. These rules were designed after the earlier results. Historical positives can justify collecting quotes, with no evidence of future profitability.

## Evidence and reproduction

Kraken hourly OHLCVT archive prices were aggregated into four-hour UTC bars from October 2021 for warm-up through September 30, 2026. For each market, all four prices matched Kraken's public four-hour feed on 249 overlapping bars. Volumes differed and are unused. The public series extends the test to the December 18 midnight liquidation open. The incomplete candle was discarded. Prior closes can maintain indicator history across missing bars. There were two empty four-hour bars for BTC and three each for ETH and SOL. The simulator waits for all three markets to have a print before changing positions. Scheduled exits can therefore be delayed.

Timestamps label bar starts, and orders use first-trade price proxies. The first recorded hourly trade occurred two hours late for a fast entry on January 25, 2025. Requiring an opening-hour print wherever hourly history exists changed Chase from $346.27 to $346.49 and Fade from $369.68 to $367.94. Other primary balances were unchanged. Historical candles lack queue position, depth, latency, partial fills and executable app quotes. Historical eligibility of the current minimums and market set is unknown.

The reference checkout was /Users/mitch/dev/kraken-cli at revision 981418e32c40f523628d0f359af729194fe936c7. The eligibility inputs in /Users/mitch/dev/kraken-cli/crates/kraken-fees/src/tier.rs and independent cost and fee rounding in /Users/mitch/dev/kraken-cli/crates/kraken-fees/src/cost.rs informed the model. Fees round first at five decimals, then at four. The CLI's paper workspace stores fee settings, so the offline replay recalculates after every fill. Fractional sizing can differ below one cent from exact decimal sizing. No account was queried and no orders were submitted.

The study uses an immutable local evidence bundle. The result records per-member hashes and the bundle SHA-256. Rolling public endpoints change. A fresh download cannot reproduce the original snapshot. The public repository includes summary results and synthetic regression tests. The original evidence and evaluation fills stay on the study machine.

- https://www.kraken.com/pro/fees
- https://support.kraken.com/articles/cross-platform-fee-tier-changes
- https://www.kraken.com/app/kraken-plus
- https://www.kraken.com/app/fees
- https://support.kraken.com/articles/kraken-faq-subscription-service-overview
- https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data
- https://api.kraken.com/0/public/AssetPairs?pair=XBTUSD,ETHUSD,SOLUSD
- https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=240
- https://api.kraken.com/0/public/OHLC?pair=ETHUSD&interval=240
- https://api.kraken.com/0/public/OHLC?pair=SOLUSD&interval=240

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.kraken_turnover /Users/mitch/Downloads/Kraken-turnover-2026-12-18.zip --check
/Users/mitch/.venvs/solmargin-research/bin/python -m unittest research.tests.test_opportunity_kraken_turnover
```

The optional --ledger and --report arguments each take a new output path. The report includes a fee calculator and the study tables. The CSV includes all 11,356 later primary and control fills. The saved numerical results are in /Users/mitch/dev/solmargintrader/research/results/kraken_turnover.json
