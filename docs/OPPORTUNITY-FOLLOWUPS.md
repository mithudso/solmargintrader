# Which trading ideas deserve another test?

Version 1.1.0 · December 16, 2026 · Added earlier spot periods, a later oracle day and a split-day quote test

**Keep all four studies on paper.** Earlier spot data reversed both apparent timing benefits. A longer forecast replay still favored unchanged price. A five-second book signal barely changed forecast error. No protected trial was opened or amended.

## Historical cross-check

The first two comparisons use public Coinbase Exchange candles, retrieved separately from the original histories. They test the same rule numbers and thresholds on earlier periods. Prior exposure to these dates in unrelated work cannot be excluded. All returns include terminal sale, next-open execution and 27 basis points per side. Cash earns zero. Drawdown is measured on closing equity.

| Spot sample | Policy | Episodes | Net return | Max drawdown | Mean exposure |
|---|---|---:|---:|---:|---:|
| ZEC-USD hourly, 2022 | Original | 24 | −26.22% | 26.22% | 0.73% |
| ZEC-USD hourly, 2022 | Third flat close | 24 | −27.65% | 27.65% | 1.28% |
| SOL-USD daily, August 2021 through July 2023 | Original | 31 | −12.78% | 34.06% | 6.54% |
| SOL-USD daily, same period | 12-day cap | 31 | −16.58% | 35.20% | 5.67% |
| SOL-USD daily, same period | 74% of original weights | 31 | −9.15% | 26.25% | 4.84% |

Both changes also lagged at 54 and 81 bp per side. The paired 95% bands at 27 bp span −0.147 to +0.103 log bp per hour for ZEC and −1.815 to +0.595 per day for SOL, using the block procedure below across three costs per asset. These samples do not establish that either change hurts in general. The additional 48 ZEC hours generated no net benefit in this period. The SOL scale uses the earlier study’s exposure ratio (9.62/13.01 rounded), so this is a retrospective sensitivity check. It undershot the cap’s exposure. Cash beat all five policies, while passive spot lost 75.00% on ZEC and 30.91% on SOL. Candle opens are simulated fills.

**Adaptive forecast.** Keeping the first training session fixed, the separate 24-hour Jupiter archive yielded 1,165 ZEC predictions, 203 cancellations and 962 settlements. On the settled subset the 30-second mean absolute errors in bp were 6.942 unchanged, 7.137 frozen, 7.265 adaptive, 7.280 pooled and 10.098 momentum. No adaptive prediction among settled windows cleared the 54.146 bp cost threshold. Cancellations may bias this comparison. The archive was collected for prior coin research.

**Quote changes.** Reuse the inspected Coinbase book day below. Every 40 seconds, compare two consecutive snapshots. Count added bid size positively and added ask size negatively. On price improvement count the new size, on deterioration remove the old size. Divide by both snapshots’ combined best sizes. Fit a zero-intercept least-squares slope to five-second midpoint changes on 1,079 first-half observations. Exclude gaps and pairs crossing the midpoint of the day. Across 1,074 second-half observations, mean absolute error fell from 4.29954 to 4.29878 bp. A difference below 0.001 bp on one inspected day offers little reason to trade. Snapshot changes cannot distinguish trades from cancellations.

**Decision.** Deprioritize both timing changes and keep unchanged price as the forecast benchmark. Further confirmation requires disjoint sessions, measured execution and the controls below. No new forward cohort was registered.

## 1. ZEC breakout lifecycle

**Question.** Does the previously reported benefit of shifting the entire signal by two hours come from entering later, exiting later or both?

On Coinbase ZEC-USD, the May outage separates 2,210 and 4,865 hourly bars. Recompute rule 2 on each uninterrupted history with synchronized BTC data. Score next-open long or cash targets, liquidate at the end and deduct 25 bp fees plus 2 bp slippage per side. The following figures are cumulative returns. Never chain the histories across the gap.

| Policy | Feb 5 to May 8 | May 8 to Nov 26 |
|---|---:|---:|
| Original, 7 and 18 invested episodes | +21.97% | +14.91% |
| Wait two extra active closes to enter | +18.99% | +13.25% |
| Wait two extra flat closes to exit | +24.56% | +34.39% |
| Require both waits | +22.82% | +32.62% |
| Require a later retest and recovery | +11.05% | +11.49% |
| Shift the whole target series by two bars, as in the earlier study | +23.82% | +30.17% |

The full grid independently varies each wait from zero through three extra bars. With the new policy, a flat reading cancels an entry wait, renewed activity cancels an exit wait and missing signals reset to cash. A retest requires a later low at or below the pre-breakout 12-bar high and a close back above it during the same active spell. The legacy shift can fill a stale target. Two segments × 18 policies × three costs give 108 cells.

Waiting for the **third consecutive flat close** raised mean exposure from 1.49% to 2.13% and from 1.60% to 2.34%. On the later segment maximum drawdown increased from 6.08% to 7.70%. The paired average log-growth advantage was 0.095 and 0.322 bp per hour. Local simultaneous 95% intervals were [−1.204, 1.395] and [−0.362, 1.006]. None of the 102 comparisons had a positive lower bound. At double costs, skipping the best two winning episodes and recompounding left −8.29% and −1.87% for this exit.

**Next experiment.** Fix entry at the next eligible open. Compare the original exit with three consecutive flat closes. Also compare a two-hour unconditional extension and randomized extensions preserving the number of extra invested hours within each month. Record the return during the extra hours, recoveries, terminal liquidations and incremental drawdown. Reject the timing explanation if matched extensions perform equally well within the prespecified economic margin. Test on native, independently captured spot prices with a second reference and executable quotes. Leave the separate Bollinger and ensemble cohorts untouched.

## 2. ZEC order-book information

**Question.** Does visible size at the best bid and ask improve midpoint forecasts or cover the cost of crossing the book?

A hash-verified 24-hour Coinbase ZEC-USD archive starting November 12 at 04:56 UTC contains 86,352 quotes. At 40-second intervals use the first received quote within two seconds. Skip declared gaps and silent breaks longer than two seconds. Microprice moves the midpoint by half the spread times (bid size − ask size) / (bid size + ask size). Error uses the initial midpoint as denominator.

| Horizon | Matched outcomes | Midpoint MAE, bp | Microprice MAE, bp |
|---|---:|---:|---:|
| 1 second | 2,159 | 1.942 | 2.197 |
| 5 seconds | 2,155 | 4.088 | 4.177 |
| 30 seconds | 2,148 | 10.037 | 10.079 |

Model buying 0.1 ZEC across asks and selling across bids with one second of latency on each scheduled decision, at seconds 1 and 31. Require sufficient recorded quantity. With 25 bp fees and 2 bp adverse slippage per side, average completed long outcomes were −57.16 bp for imbalance ≥0.50 (466), −57.99 bp for imbalance ≤−0.50 (618) and −57.22 bp otherwise (1,064). All three were negative even before fees and added slippage. One of 2,160 blocks lacked a decision quote. Eleven exits were unresolved, including two bid-heavy events. These are conditional means. Omitting unresolved losses could bias them upward.

**Next experiment.** Collect sequential depth updates and aggressor-tagged trades with venue time, receipt time, sequence IDs, snapshot resets and outage markers. Record displayed size at 1, 5 and 10 bp from the touch. First test whether net additions and cancellations over the previous five seconds improve 30-second midpoint MAE beyond static imbalance. Then add signed trades and refill after large sales separately. Match events by spread, volatility and session. Keep trade size and delay fixed for the primary comparison. Stress latency at observed p90 and p99, scale quantity by 0.1× and 10× and bound unresolved fills adversely. No inference about forced selling without separately identified liquidation data. No simulated maker credit from touch alone.

## 3. Does per-coin learning improve predictions?

**Question.** Does updating the production Sniper model after each mature label improve on freezing the same first-session model?

Use the two archived Jupiter sessions in receipt order. Train on the first. Start the second with fresh bars and no outstanding labels. Compare on identical non-overlapping 30-second outcomes. The pooled comparator averages the five first-session coefficient vectors equally. Momentum repeats the last 30-second move. Neither comparator sees future labels. All entries below are mean absolute errors in basis points over 88 matched outcomes per asset.

| Asset | Online | Frozen per coin | Frozen pooled | Momentum | Unchanged |
|---|---:|---:|---:|---:|---:|
| BTC | 2.428 | 2.307 | 2.271 | 3.218 | 2.161 |
| ETH | 2.727 | 2.730 | 2.716 | 3.742 | 2.531 |
| HYPE | 5.409 | 5.422 | 5.327 | 7.723 | 5.197 |
| SOL | 2.756 | 2.841 | 2.697 | 3.932 | 2.584 |
| ZEC | 7.974 | 7.997 | 7.966 | 10.695 | 7.505 |

ZEC had 85 settled training examples. The next session produced 89 predictions, one still pending at the end. Adaptation improved MAE by 0.023 bp versus frozen ZEC and missed unchanged by 0.469 bp. Direction matched 40 of 88 outcomes. The earlier 173-window result mixed both sessions. This comparison scores only session two, which was already inspected.

As a feasibility screen, one hypothetical long round trip per positive ZEC prediction lost 54.28 bp on average across 54 accepted windows at 27 bp per side. No prediction exceeded the 54.146 bp break-even move. Zero qualifying trades give no estimate of profit per trade. Oracle prices are reference values. This scenario does not model Jupiter leverage, fills or liquidation.

**Next experiment.** Freeze the training cutoff and model version. Compare online versus frozen, pooled and unchanged on fresh sessions. Retain every issued prediction including canceled and unanswered ones. Add synchronized book features only after establishing their receipt time. Test volatility forecasts separately from direction. Compare Sniper control A with an otherwise identical paper clone filtered by the forecast, plus random vetoes at the same acceptance rate. Measure outcomes per eligible window including abstentions, then per completed trade. Require measured venue-specific costs and timing before interpreting P&L. Stop if no comparator advantage survives or coverage is too sparse to identify it.

## 4. SOL holding duration

**Question.** Can a maximum holding period reduce drawdown without sacrificing net growth?

Compare rule 15 with limits of 5, 8, 10, 12, 15, 20 and 30 daily bars. The ordinary exit remains active. After reaching a limit, stay flat until the original signal resets. Evaluate three cost settings on all six daily histories, including two different HYPE datasets, for 144 paths. The original SOL series uses perpetual prices as a cash proxy with no funding. It has 1,109 bars and 36 episodes.

| SOL policy | Net return | Max drawdown | Worst rolling year | Recompounded without top two |
|---|---:|---:|---:|---:|
| Original, 27 bp per side | 46.91% | 22.93% | -21.33% | -3.76% |
| 12 days, 27 bp per side | 56.44% | 14.90% | -4.46% | 10.26% |
| Original, 54 bp per side | 32.45% | 25.91% | -24.74% | -12.46% |
| 12 days, 54 bp per side | 41.58% | 17.20% | -7.92% | 0.65% |
| Original, 81 bp per side | 19.42% | 28.76% | -27.99% | -20.37% |
| 12 days, 81 bp per side | 28.14% | 19.43% | -11.79% | -8.12% |

At 27 bp per side the 12-day gain over the original averaged 0.567 log bp per day with a local simultaneous 95% interval of [−3.429, 4.564]. No capped comparison across the six histories had a positive lower bound. SOL mean exposure fell from 13.01% to 9.62%. A lower drawdown could follow simply from spending less time invested.

**Next experiment.** Test the 12-day limit in a separate Coinbase SOL-USD cohort with its own identifier. Match the original rule, cash, passive SOL and a lower-exposure control scaled only from trailing information. Decompose net returns by holding age, including liquidation charges. Require an improvement in net growth and no increase in drawdown for a trading advantage. If only drawdown improves, test a separately registered risk-management claim. Do not amend, inspect interim results from or consume the 365-day trial ending December 17, 2027.

## Interpretation and confirmation protocol

These tests reuse inspected data. Weekly blocks for hourly ZEC and 60-day blocks for daily histories preserve short-range dependence. Each of 1,999 circular draws resamples the same dates across all paired comparisons in one history. Use the 95th percentile of the maximum absolute deviation from the observed mean as a common interval radius. Pair each policy with its original at identical costs. The resulting bands account for the local comparisons only. They assume approximate stationarity and can be unreliable with few blocks. No independent replications are implied by overlapping assets, horizons or costs.

The older concentration measure subtracts the two largest positive contributions in dollars at their original scale. The new measure replaces the two highest positive episode return factors with one and compounds the rest. For example at double costs the SOL 12-day result has −0.83 percentage points remaining by subtraction and +0.65% by recompounding. Both use hindsight. Neither is an implementable filter.

### Proposed next phase, pending independent data

1. **Register before collection.** Pin the candidate and control source hashes, native instrument and currency, quote source, fee schedule, spread and fill model, eligible times, outage handling, fixed start and end, training cutoff and one primary contrast per project. Record signals before outcomes. Use separate, disjoint confirmation cohorts. No private capture or forward ledger is part of this repository change.
2. **Set the minimum useful effect.** Proposed planning targets are 2 percentage points of extra net annualized log growth for the two portfolio studies and a reduction of 0.25 bp in paired 30-second MAE for each forecast study. For adaptive learning require improvement over both frozen and unchanged. Use the weaker of the two improvements. These targets are choices for future registration. No retrospective pass is awarded.
3. **Size the test.** Use development data to simulate calendar blocks, preserving concurrent assets and paired controls. Plan for 80% power to distinguish twice the minimum effect from the minimum at one-sided family error 5%. Use 0.05/4 for conservative planning, then Holm correction across the four primary tests. Require at least 30 completed round trips for trading comparisons and enough independent blocks for the power target. A single order-book day and two short sessions cannot estimate cross-day variability. Collect a separate multiweek pilot covering weekdays, weekends and shocks before fixing sample sizes. Never extend a failed cohort to reach significance.
4. **Decide once.** If the adjusted lower confidence bound exceeds the minimum, replicate in a second disjoint cohort. If the adjusted upper bound lies below the minimum, reject a worthwhile advantage for that implementation. Otherwise report inconclusive. Test profitability separately against cash, passive holding, risk-matched exposure and randomized timing after fees, measured delays, rejected orders and stressed execution. Apply the existing search ledger, overfitting and deflated Sharpe gates before any promotion. An improved forecast alone cannot qualify a trading rule.
5. **Stop or redesign.** Unresolved gaps, inconsistent clocks, revised history and missing fees block an execution claim. Keep skipped decisions and unfinished positions in the denominator or bound their impact. A new feature or threshold starts a new experiment with a new evaluation window. No branch of this runner changes a trading setting.

## Reproduction

Use the project research environment with Python 3.13, NumPy 2.5.5, pandas 3.1.2 and Node 22 or newer. The following commands assume the standard checkout.

```sh
cd /Users/mitch/dev/solmargintrader
python3 -m research.opportunities.followups
python3 -m research.opportunities.followups --check
python3 -m unittest discover -s /Users/mitch/dev/solmargintrader/research/tests -p 'test_opportunity_*.py'
node --test /Users/mitch/dev/solmargintrader/research/opportunities/adaptive_study.test.mjs
```

The first command emits JSON to standard output. The second compares the entire regenerated result, including source digests, to /Users/mitch/dev/solmargintrader/research/results/opportunity_followups.json. The private depth archive defaults on this host to /Users/mitch/.local/state/solmargintrader/zec-granular-backtests-20261113/attempt-03. Supply its verified copy with `--depth` if stored elsewhere. Without that directory the first command emits the available studies and a missing-depth status, then exits nonzero. Full verification requires the exact archive. A hash mismatch stops replay. No network, trading account, model service or live feed is required.

The underlying rules and historical baselines are documented in /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-RESEARCH.md. For independent quote replay and trial-design requirements see /Users/mitch/dev/solmargintrader/docs/CRYPTO-STRATEGY-VALIDATION.md and /Users/mitch/dev/solmargintrader/docs/STRATEGY-LAB.md.

## Reproduce the historical cross-check

From /Users/mitch/dev/solmargintrader with the environment above, run the following commands. The first reads public candles and rejects missing bars. A changed source digest means the reproduction needs review. The other two require the private depth archive above and /Users/mitch/.local/share/solmargintrader/research/scalp-1s-coins-20261128/ticks.jsonl.gz respectively.

```sh
set -o pipefail
python3 -m research.opportunities.spot_check | cmp - /Users/mitch/dev/solmargintrader/research/results/spot_check.json
python3 -m research.opportunities.flow_check | cmp - /Users/mitch/dev/solmargintrader/research/results/flow_check.json
node /Users/mitch/dev/solmargintrader/research/opportunities/day_check.mjs | cmp - /Users/mitch/dev/solmargintrader/research/results/day_check.json
```
