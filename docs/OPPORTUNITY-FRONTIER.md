# Can market state or forecast changes improve the trading rules?

Version 1.0.1 · December 16, 2026 · Link the subsequent fee and replication checks

For updated Coinbase fees, Jupiter liquidation terms, signed SOL funding and the follow-up experiments, see [/Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md](/Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md)

**Keep the strategies on paper.** The strongest repeatable result concerns risk forecasting. Giving recent squared returns more weight improved tracking of volatility targets but reduced total return across these comparisons. The apparent SOL timing advantage depended heavily on avoiding 2022.

## 1. Market regimes

Rule 15 sets a long-only, volatility-scaled trend position. The BTC filter permits that position only when Bitcoin closes above its own 200-day moving average. Each venue uses its own BTC observations. Returns below include 27 basis points per side. Both assets and costs were chosen for comparison, and the same market years recur across venues.

| Market | Original net | Filter net | Original drawdown | Filter drawdown |
|---|---:|---:|---:|---:|
| BTC-USDT | 3.25% | 23.23% | 27.36% | 20.70% |
| ETH-USDT | 21.39% | 32.14% | 30.26% | 26.88% |
| SOL-USDT | 41.72% | 69.86% | 34.01% | 17.84% |
| ZEC-USDT | 17.50% | 9.60% | 31.25% | 27.05% |
| BTC-USD | −0.05% | 19.27% | 27.40% | 19.72% |
| ETH-USD | 26.87% | 38.12% | 28.28% | 24.74% |
| SOL-USD | 41.25% | 69.07% | 34.06% | 18.01% |
| ZEC-USD | 13.94% | 5.80% | 27.12% | 23.24% |

The alternative of accepting only the repository's strong and weak uptrends reduced total return versus the original on all eight paths. Requiring BTC strength also failed to generalize to ZEC. At 150, 200 and 250 days, across three costs and two delays, BTC filtering improved SOL versus its corresponding baseline in all 18 settings per venue. It improved ZEC in only two on Binance and one on Coinbase. These nearby settings share the same shocks.

**Why the SOL result is fragile.** The BTC filter kept SOL in cash throughout 2022. The original SOL-USDT rule lost 22.89% that year. Recompounding the remaining three calendar years gives 83.80% original and 69.86% filtered. On SOL-USD the corresponding results are 83.03% and 69.07%. This deletion diagnostic retains earlier signal history. At the original 200-day setting and fee, the filter improved returns in two of four calendar years. Removing the two best winning episodes left positive SOL returns in only 10 of 18 settings on Binance and 9 on Coinbase.

## 2. Exposure management

The exposure control scales the original weight by the fraction of original target exposure retained by the filter over the latest 180 closes. This rough control uses information available at each decision. It does not force identical portfolio risk. For the pure volatility strategy the control is its trailing mean weight.

| SOL-USDT policy | Mean invested | Net return | Max drawdown |
|---|---:|---:|---:|
| Rule 15 | 9.94% | 41.72% | 34.01% |
| 74% of original weight | 7.36% | 31.07% | 26.21% |
| 20% annualized volatility ceiling | 6.27% | 28.89% | 20.18% |
| BTC filter | 8.00% | 69.86% | 17.84% |
| Trailing exposure control for BTC filter | 7.72% | 65.09% | 15.33% |

The SOL filter's paired log-growth advantage over the control was 0.195 bp per day on Binance, with an adjusted 95% interval of [−2.510, 2.899]. Coinbase gave 0.199 [−2.479, 2.877]. Both controls had lower drawdowns. At the base cost the volatility ceiling reduced drawdown versus the original across all eight histories. On ETH and ZEC its own trailing control achieved both higher growth and lower drawdown on each venue.

The main experiment also tests a 50% weight reduction when price is below 80% of the trailing 90-day high, passive holding, pure volatility sizing and cash. None of 240 growth contrasts per venue had a positive simultaneous lower bound. Each family contains comparisons with cash, the original rule and available controls. The separate 72 BTC-filter sensitivity contrasts per venue also yielded zero positive lower bounds.

## 3. Variance forecasting and position size

Forecast the next squared daily log return or the average of the next seven squared log returns. Use the 30-day rolling mean as benchmark. Alternatives include the expanding history, the latest week, a blend of 1, 7 and 30 days, and exponential weighting with 6% on the latest observation. The loss is log forecast variance plus realized squared return divided by forecast variance. A negative paired difference favors the alternative. Variance forecasts have a floor of 1e−12.

Exponential weighting lowered average loss for all four assets at both horizons on both venues. Only one-day BTC cleared the main within-horizon correction on each venue. The upper bounds were close to zero at −0.0020 and −0.0006. An earlier BTC-USDT check initialized in 2018 and scored in 2019–2020 also favored this forecast. Its mean difference was −0.175, with a 30-day block interval [−0.316, −0.034]. Seven- and 90-day blocks retained the sign. This is a retrospective replication selected after examining the first result.

**Intraday check.** Repeat the one-day BTC-USDT comparison with the sum of squared five-minute log returns over each UTC day. Use the first five-minute open for the day's initial return and subsequent closes thereafter. Require all 288 positive-volume intervals. March 24, 2023 was excluded. Across 1,460 complete days exponential weighting improved average loss by 0.0855. The paired difference was −0.0855 [−0.1363, −0.0347] at 30-day blocks, and negative in every year. This is a separate outcome measure on overlapping BTC dates. Resampling treats the surviving days around the single gap as adjacent.

**Does better forecasting help an investor?** For each forecast, invest the annual risk target divided by predicted annual volatility, capped at 100%. Test 20%, 30% and 40% targets, four assets and three costs. Across all 36 paired settings on each venue exponential weighting brought monthly realized annualized volatility closer to target on average. It reduced maximum drawdown in 35 of 36 and reduced cumulative return in all 36. Its monthly tracking error was smaller in at least three of four years in each comparison. In 21 of 36 settings on each venue, tracking improved in all four years. In the remaining 15 it improved in three. Six of 36 adjusted tracking intervals per venue excluded zero, all on ETH at 20% and 30% targets across the three cost levels. The three costs use related paths. The tracking intervals resample three-month blocks from 48 months. Monthly tracking uses standard deviation of daily net returns times the square root of 365, compared with the target in absolute percentage points.

For example, at a 30% target and 27 bp per side on BTC-USDT, tracking error fell from 5.27 to 4.72 percentage points. Drawdown fell from 45.27% to 42.24%, and return fell from 78.61% to 77.52%. A risk manager could value that trade-off. No funded setting was changed.

## 4. Multiweek order books

At each UTC hour, use the last complete Binance USD-margined futures depth snapshot strictly before that hour and at most 60 seconds old. Compare total bid and ask size inside 1% and 5% of the reference price. Divide bid size minus ask size by their sum. Bid-heavy hours have imbalance of at least 0.2 and ask-heavy hours at most −0.2. Evaluate the percentage change between five-minute candle opens beginning 5 or 10 minutes later, over 5, 30 or 60 minutes. Reject windows crossing zero-volume bars. Record neutral observations, group sizes, monthly and same-day contrasts, rank correlation, and modeled long costs of 2, 5, 10 and 27 bp per side. Hourly sampling limits claims about fast signals.

In 2024, 731 of 732 depth archives were available. SOL on April 18 was unavailable. At 1% width with a five-minute delay and five-minute horizon, SOL had 8,730 valid hours and ZEC 8,754. Across 24 settings, seven had positive average modeled bid-heavy returns at 2 bp per side, all SOL. None did at 5, 10 or 27 bp. At 5% width ZEC had just four or five ask-heavy outcomes per setting. A contrast based on those counts is unstable.

Including 2023 and 2025 brings coverage to 2,186 of 2,192 asset-days. The additional missing dates were February 8 and 9, 2023 for both assets and November 13, 2023 for SOL. The archive inventory contains 2,582 verified Binance ZIPs across all studies. The two venues use different quote currencies.

| Year | SOL positive at 2 bp | ZEC positive at 2 bp | Positive at 5 bp, combined | Positive at 27 bp, combined |
|---|---:|---:|---:|---:|
| 2023 | 2/12 | 0/12 | 0/24 | 0/24 |
| 2024 | 7/12 | 0/12 | 0/24 | 0/24 |
| 2025 | 0/12 | 4/12 | 1/24 | 0/24 |

None remained positive across all three years even at 2 bp per side. At 5 bp the only positive case was ZEC in 2025, 1% width, ten-minute delay, one-hour horizon. Its 966 bid-heavy observations averaged +0.56 bp after modeled charges. None cleared 10 bp per side. SOL rank correlations between imbalance and subsequent returns were positive but small across all three years (roughly 0.002 to 0.051). Directional association alone did not cover costs.

The parallel pilots in /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-FOLLOWUPS.md version 1.2.0 ask different questions. A ZEC 30-second magnitude forecast improved by 0.375 bp in the long session and deteriorated by 0.181 bp in the short one. The daily BTC result cannot justify using that forecast. The event-level test needs sequential quotes, signed trades and receipt timing, with 14 complete evaluation days. Aggregated depth archives lack those fields. That pilot remains open.

The prices are observations, with no demonstration of receipt time, depth at execution, partial fills, funding, leverage or liquidation. These aggregates cannot answer the earlier Coinbase best-quote question or establish Jupiter execution economics.

## Scope and uncertainty

Spot results use 2021 for initialization, with Coinbase SOL starting June 20. Score daily positions from January 1, 2022 through December 31, 2025 UTC. Signals form on completed closes. The first eligible open fills a paper target, with an extra bar of delay in the sensitivity test. Debit 27, 54 or 81 bp per side on traded notional and liquidate at the terminal close. Cash earns zero. Replays use native Binance USDT and Coinbase USD quotes, without converting between them. They share calendar risk, and past studies have used overlapping dates.

Intervals use 1,999 synchronized circular block draws with seed 20261216. Center each bootstrap mean, divide by its bootstrap standard deviation and take the 95th percentile of the largest absolute standardized deviation across the family. Use 60-day blocks for growth, 30 days for variance loss and three months for tracking. Post-selection sensitivity checks vary the variance smoothing weight over 3%, 6%, 12% and blocks over 7, 30, 90 days. Each venue, endpoint, horizon and sensitivity run has its own comparison family. No global correction covers the full history of strategy searches. Monthly sample sizes are small, and block resampling assumes sufficient stability. Depth estimates are descriptive.

## What remains unresolved

These are the limits of the empirical work. The shared research service was unavailable during this run. No library-wide novelty score, independent literature gate, or saturation verdict is assigned here.

| Research question | Evidence in this study | Remaining test |
|---|---|---|
| Does a BTC filter generalize across assets? | Two venues, four assets, three moving averages. ZEC disagrees. | Test a separate downturn and recovery with fixed thresholds. |
| Is SOL's return premium timing skill? | The advantage reverses when 2022 is omitted. The control has lower drawdown. | Compare prospective synchronized exposure and placebo schedules. |
| Does simply reducing exposure help? | The fixed 74% multiplier and volatility ceiling reduced drawdown. | Compare at the same realized risk with cost and turnover limits fixed in advance. |
| Does the variance ranking replicate? | Two spot venues and an earlier BTC period. | Replicate the BTC intraday check outside its inspected dates and on other coins. |
| Does forecast improvement pay? | Better target tracking traded off against lower cumulative growth. | Specify an explicit risk objective and test it prospectively. |
| Is depth pressure stable after costs? | Separate widths, delays, years and thresholds. | Verify the intended venue with synchronized touch quotes and receipt times. |
| Can the result transfer to the existing product? | Spot simulations and futures price observations only. | Require a separate paper cohort with native costs, rejected orders, funding where relevant and independent replication. |

The candidate map for resumption spans five areas. The listed topics are leads for library comparison, with no claim of novelty.

| Area | Concepts |
|---|---|
| Parent disciplines | Conditional asset returns, portfolio risk, time-series forecasting, market microstructure, statistical inference |
| Related approaches | Moving-average filters, trend following, passive exposure, volatility targeting, cash allocation |
| Specific tests | Drawdown scaling, exponential variance weighting, volatility ceilings, depth imbalance, delayed price changes |
| Cross-disciplinary checks | Calendar dependence, transaction costs, forecast loss, exposure matching, multiple comparisons |
| Remaining questions | Structural breaks, intraday variance proxies, timing placebos, receipt-time latency, cross-venue execution |

The regime and exposure tests concern historical policy performance. They leave the separate SOL 365-day trial and all protected ZEC studies sealed. No result qualifies a trading rule or changes a trading default.

## Reproduction and data lineage

The archive inventories pair each Binance object key with its SHA-256 digest. A null entry records HTTP 404 for the object or checksum. The first acquisition checks the provider checksum. Later runs verify against the pinned inventory. Coinbase records each response URL, response digest and normalized frame digest. The reference runner refetches pages, so source revisions can cause a comparison to fail. Raw archive caches stay local. The public data sources are

https://data.binance.vision/data/

https://api.exchange.coinbase.com/products/BTC-USD/candles

For the other Coinbase pairs, the exact URLs and parameters are recorded in /Users/mitch/dev/solmargintrader/research/results/frontier_reference.json

Use the existing Python research environment. The first three commands after setup download the Binance inputs on a cold cache. A successful comparison emits no differences.

```sh
cd /Users/mitch/dev/solmargintrader
set -eo pipefail
python3 -m research.opportunities.market_archive | cmp - /Users/mitch/dev/solmargintrader/research/results/frontier_sources.json
python3 -m research.opportunities.frontier_replication --fetch | cmp - /Users/mitch/dev/solmargintrader/research/results/frontier_extra_sources.json
python3 -m research.opportunities.frontier_realized --fetch | cmp - /Users/mitch/dev/solmargintrader/research/results/frontier_intraday_sources.json
python3 -m research.opportunities.frontier_realized | cmp - /Users/mitch/dev/solmargintrader/research/results/frontier_realized.json
python3 -m research.opportunities.frontier | cmp - /Users/mitch/dev/solmargintrader/research/results/frontier.json
python3 -m research.opportunities.frontier_reference | cmp - /Users/mitch/dev/solmargintrader/research/results/frontier_reference.json
python3 -m research.opportunities.frontier_replication | cmp - /Users/mitch/dev/solmargintrader/research/results/frontier_replication.json
python3 -m unittest discover -s /Users/mitch/dev/solmargintrader/research/tests -p 'test_opportunity_*.py'
```

The main policy keys contain policy and one-way cost. Sensitivity keys contain asset, bar delay, cost and moving-average days. Allocation keys contain asset, volatility target percentage, one-way cost and method. Book keys contain depth width percentage, delay minutes and horizon minutes. Each confidence triple gives estimate, lower bound and upper bound.
