# What survives realistic trading costs?

Version 1.1.0 · December 16, 2026 · Reprice Coinbase histories using Kraken Pro and Jupiter spot fees

**Keep these rules on paper.** At the observed Coinbase spot taker fee plus 2 basis points of assumed execution cost per side, 47 of 89 historical paths finished above cash, down from 73 at the prior cost. These paths reuse assets, dates and decisions. Counting wins across them cannot estimate a live success rate.

The apparent SOL timing gain depends on a few trades. A volatility forecast beats a slow benchmark but loses its advantage against recent intraday data. Neither result justifies a setting change. The older Jupiter payout calculation materially understates the losses in both paper sessions.

## How much do Kraken and Jupiter spot fees change the results?

**At entry-tier Kraken Pro fees, only one additional path finished above cash. Jupiter Ultra fees moved 28 additional paths above cash.** The rerun holds Coinbase USD candles, position targets, timing, sizing, order-book eligibility and terminal sales fixed. Each of the 89 paths matched the prior 27 and 92 bp runs before comparison. These results isolate the proportional fee change. They cannot establish performance on another venue.

| Spot schedule | Fee per side | Daily paths above cash / 72 | Other paths above cash / 17 | Total / 89 |
|---|---:|---:|---:|---:|
| Coinbase dated taker | 90 bp | 41 | 6 | 47 |
| Kraken Pro tier 1 | 80 bp | 42 | 6 | 48 |
| Kraken Pro tier 2 | 60 bp | 49 | 7 | 56 |
| Kraken Pro tier 3 | 38 bp | 59 | 7 | 66 |
| Jupiter Ultra web | 2 bp SOL, 10 bp other proxies | 67 | 8 | 75 |
| Jupiter Manual market swap | 0 bp platform commission | 68 | 8 | 76 |

The candle table adds 2 bp assumed execution per side. With 30 bp execution instead, counts fall to 38 for Coinbase, 39 for Kraken tier 1, 67 for Ultra and 71 for Manual. All 17 Kraken spot taker tiers were run independently, with no assumed volume growth. Tiers 2 and 3 have 30-day spot volume thresholds of $2,500 and $10,000. Other qualifications can change the applicable tier. At tier 1, 40 bp is the maker fee. None of these four USD pairs appeared in the 634 discounted spot pairs. The only additional positive path at tier 1 was the SOL drawdown rule, from −1.33% to +2.83%.

### Same 2022–25 BTC-filtered rule 15

| Coinbase price series | Coinbase | Kraken tier 1 | Jupiter Ultra | Jupiter Manual | Ultra without best two episodes |
|---|---:|---:|---:|---:|---:|
| BTC | −24.50% | −19.00% | +32.54% | +42.20% | −19.92% |
| ETH | +0.015% | +5.11% | +48.81% | +56.38% | −3.43% |
| SOL | +36.20% | +40.81% | +82.51% | +83.73% | +27.58% |
| ZEC | −14.79% | −11.90% | +11.22% | +14.98% | −11.97% |

These are cumulative net returns. For SOL, the trailing exposure control earned 37.12% under Kraken tier 1 and 77.09% under Ultra. The filtered SOL policy retained only 0.20% after removing the best two episodes under Kraken tier 1. Every simultaneous 95% interval for filtered growth against the original, exposure control, passive and cash included zero. Bands use the prior 1,999 paired 60-day block draws within each 16-comparison fee scenario.

### Short-term execution

| Mean bp per completed 0.1-unit round trip | Pairs | Kraken tier 1 | Ultra | Manual |
|---|---:|---:|---:|---:|
| Coinbase private ZEC day, one-second delay | 2,148 | −162.27 | −23.57 | −3.60 |
| Coinbase ZEC, sampled first days | 15,411 | −170.55 | −31.97 | −12.01 |
| Coinbase SOL, sampled first days | 58,822 | −161.06 | −6.37 | −2.37 |

Here the recorded crosses include spread. The additional 2 bp appears only in the explicit depth stress. All three primary cases lost money before platform commission. The adverse estimates retain unresolved exits.

Jupiter uses the web swap schedule. Ultra assumes SOL against a stablecoin and hypothetical established, non-staking token representations of BTC, ETH and ZEC against a stablecoin. Rates are applied to traded cash notional using the same accounting as Coinbase. The replay does not verify historical token availability, dollar parity, route liquidity, fee mint, pool charges, transaction fees, account rent, tips or gas recovery. Manual removes Jupiter commission only. The leveraged Jupiter 1000x terms do not apply to these spot tests.

The dated fee sources are

- https://www.kraken.com/pro/fees
- https://support.kraken.com/articles/cross-platform-fee-tier-changes
- https://docs.jup.ag/user-docs/trade/spot/ultra-mode.md
- https://docs.jup.ag/user-docs/trade/spot/fees.md

The comparison uses the existing private Coinbase capture and 72 cached Coinbase quote days described below. It refetches public candles and checks the prior hashes. Results for each policy, all 17 Kraken tiers, execution sensitivities and paired intervals are in /Users/mitch/dev/solmargintrader/research/results/venue_repricing.json

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.venue_repricing --check
```

## What the fee checks established

A basis point (bp) is 0.01%. Unless stated otherwise, charges below apply to **each side** on its own traded notional. A spot purchase at the ask and sale at the bid returns (bid / ask) × (1 − fee) / (1 + fee) − 1 on cash spent. A linear perpetual returns (bid / ask − 1) − fee × (1 + bid / ask) per entry notional before funding. A negative break-even fee means crossing the book lost money even at zero commission.

| Input | Evidence on December 16, 2026 | Treatment |
|---|---|---|
| Coinbase spot | Two authenticated SPOT tier reads at 21:03:55 and 21:13:12 UTC both returned 0.009 or 90 bp. The read checks special commission and tax flags. | Reprice at 90 plus 0, 2, 5, 10 and 30 bp. Also test 0, the old 25+2, and 120+2. Only the dated rate is observed. Historical account tiers are unknown. |
| Coinbase minimum | Both public USD product records showed 1 USD minimum market funds and 0.00000001 base increments. | Apply 1 and 5 quote-unit minimums separately to both legs as sensitivity checks. Historical eligibility remains unknown. |
| Binance | The November 7 fee inventory lists 10 bp regular spot. Current public fee pages returned HTTP 202 with empty bodies. | Treat all Binance charges as scenarios, including 2, 5 and 10 bp on futures. No maker credit, discounts or claim about account eligibility. |
| Hyperliquid SOL | Published perpetual tier zero taker 0.045% or 4.5 bp. Retrieved 26,615 public hourly rates across 1,109 days. | Add 2 or 10 bp assumed execution. Apply signed payments to open long units. The oracle price remains a proxy. |
| Jupiter 1000x | Current documents specify a 1 bp close fee, 4 bp liquidation buffer, progressive win fees and 10× cap. | Compare integer settlements and first-observed barrier crossings against historical code. No chain, swap, rent or delayed payout estimates in this replay. |

### Coinbase spot repricing

Use the same pinned candles, previous-close decisions, next-open execution, terminal sale and cash earning zero. The table shows total 2022–25 returns for rule 15 conditioned on BTC closing above its 200-day moving average. The final column replaces the two largest positive episode factors with one and recompounds.

| Market | 27 bp | 90 bp | 92 bp | 95 bp | Break-even one-way charge | 92 bp without best two |
|---|---:|---:|---:|---:|---:|---:|
| BTC | +19.27% | −23.43% | −24.50% | −26.08% | 52.05 bp | −52.67% |
| ETH | +38.12% | +1.01% | +0.015% | −1.46% | 92.03 bp | −33.23% |
| SOL | +69.07% | +37.11% | +36.20% | +34.85% | 184.90 bp | −2.86% |
| ZEC | +5.80% | −14.22% | −14.79% | −15.63% | 43.93 bp | −31.27% |

All 16 paired intervals for the filter at 92 bp include zero. Charging the fee on the slipped fill instead of adding the two rates changes net results by at most 0.00023 percentage points. The choice of fee matters much more than that approximation.

At 92 bp the 12-day SOL cap lost 27.85% on August 2021–July 2023 spot, versus 24.69% lost by the original. The ZEC compression condition lost 22.82% in 2022 versus 45.99% lost by the original. Extending ZEC exits to the third flat hour earned 13.73% and 6.35% on the two 2026 segments, below passive returns of 123.38% and 17.47%. Removing the best two episodes on the second segment turns 6.35% into −13.11%.

### Do 2 bp cover execution?

On the private November 2026 Coinbase day, walk the book for 0.01, 0.1 and 1 ZEC with 0, 1 and 5 seconds of modeled delay. For the 0.1 ZEC, one-second case, 2,148 of 2,160 slots paired, one lacked a decision and 11 exits were unresolved. Crossing averaged 1.864 bp on buys and 1.810 on sells, exceeding 2 bp on 36.0% and 34.9%. At 1 ZEC both means exceeded 2 bp. Including midpoint movement, 90th percentile shortfalls were 5.506 and 4.576 bp. Sampling at the first later quote produced average waits around 1.5 seconds. This measures quote sampling only.

All nine gross means were negative. The primary round trip averaged −3.597 bp gross and −181.927 bp after the 90 bp fee. Assigning a full loss to every unresolved exit gives −231.842 bp per scheduled slot. The displayed prices already include spread and depth. Adding another 2 bp on each side is a separate stress.

### SOL perpetual funding

The historical Hyperliquid comparison covers November 14, 2023 through November 26, 2026. It reprices each hourly payment using the daily open, with a separate adverse high/low price check. Positive rates debit longs, negative rates credit them. The missing August 15, 2024 13:00 UTC hour was flat in every policy. Reject gaps on held hours. A midnight payment before rebalancing changes the original result from +46.61% to +46.63%. The adverse price case gives +46.05%.

| Policy | 6.5 bp without funding | 6.5 bp with funding | 27 bp with funding |
|---|---:|---:|---:|
| Original | +58.92% | +46.61% | +35.52% |
| 12-day cap | +68.75% | +59.63% | +47.98% |
| Trailing 60-day scale | +35.10% | +27.30% | +18.97% |
| Fixed 74% scale | +42.14% | +33.89% | +26.30% |

The previous original result of +46.91% omitted funding and assumed 27 bp. Its proximity to +46.61% is accidental. Lower fees and funding offset one another. These are unlevered price proxies with no observed oracle marks, actual fills or liquidation model.

### Jupiter settlement and forecast veto

The legacy 0.2 bp close charge implied 9.8 bp of adverse room at 1,000×. A 1 bp close charge alone leaves 9 bp. The documented 4 bp buffer reduces that to 5 bp. The buffer determines eligibility for liquidation and is never charged again on a solvent close. The 0.2 bp deadband remains distinct. Current win fee brackets charge 3%, 4%, 5% and 6% with thresholds at 3, 5 and 7 times margin. The adjusted profit cap was reduced from 25× to 10×.

On a convenience sample from 24 public position owners, the revised calculation matched 757 of 764 settlements. All 473 labeled liquidations crossed the revised trigger at the observed exit price. Of 291 other closes, 284 matched the revised calculation and the remaining seven matched the legacy calculation. The capture omits wallet identifiers and cannot establish individual fee dates. The existing live verifier still reports disagreements on recent settlements. This study changes no production calculation.

| ZEC veto clone | Old assumptions | Revised fees, no buffer | Revised fees and buffer | Control A, revised | Random veto mean, revised |
|---|---:|---:|---:|---:|---:|
| Short session | −0.061% | −0.763% | −3.423% | −3.952% | −3.785% |
| Later day | −1.558% | −2.223% | −3.252% | −4.255% | −3.654% |

These are noncompounded percentages of a 10 JupUSD stake per eligible onset. Skips earn zero. Unresolved intents lose one stake. Liquidation is assumed immediate on the first observed crossing. Of 99 direction-matched random masks, 41 and 14 respectively did at least as well as the veto. Even a relative improvement leaves losses in both sessions.

## Do the signals generalize?

### Timing and risk

The earlier Binance daily histories span October 2018–December 2020 for BTC and ETH, calendar 2020 for BTC, ETH and ZEC, and May–December 2021 for all four coins. These periods overlap. Across five costs (12, 27, 54, 81 and 92 bp), the BTC filter trailed rule 15 in all 45 earlier comparisons. None of 130 filtered growth differences across the four windows cleared a positive simultaneous lower bound within its window.

At 12 bp on 2022–25 SOL, the filter gained 78.56%, the original 52.58% and a trailing 180-day exposure control 73.42%. Matching realized volatility at 14.62% under a 12× annual turnover ceiling changes the three returns to 71.73%, 41.41% and 73.42%. A fixed multiplier disappears when scaled to the same risk as the original. Volatility ceilings helped BTC and SOL at equal risk and hurt ETH and ZEC. These hindsight comparisons diagnose exposure effects. They cannot set future weights.

Rotate the entire BTC mask through each possible calendar offset, keeping the same phase across assets. Compare each shifted policy to the original scaled to the same average target. For SOL, 191 of 1,460 shifts matched or beat actual timing in 2022–25, as did 143 of 244 shifts in 2021. These are descriptive ranks with dependent schedules.

### Forecasts and a predeclared economic objective

Compare a 6% exponentially weighted moving average (EWMA) of squared daily log returns to the trailing 30-day mean. Use five-minute realized variance for scoring. Lower QLIKE loss is better. On 324 months of intraday archives across four assets, EWMA had lower mean loss in all 27 asset-years. The largest standardized bootstrap deviation across 40 contrasts sets simultaneous 95% bands, using 1,999 calendar block draws and 30-day primary blocks. Recheck 7 and 90 days and exclude sparse samples below 95% coverage. Only earlier BTC and ETH and later SOL retain strictly favorable bands throughout.

| Earlier period | Matched days | EWMA minus monthly QLIKE | 30-day block interval |
|---|---:|---:|---:|
| BTC 2018–21 | 1,429 | −0.0931 | [−0.1580, −0.0282] |
| ETH 2018–21 | 1,429 | −0.0651 | [−0.1065, −0.0237] |
| SOL 2021 | 359 | −0.0623 | [−0.1289, +0.0043] |
| ZEC 2020–21 | 687 | −0.0762 | [−0.1450, −0.0075], sparse |

Against mean realized variance over the preceding seven complete days, all eight primary intervals include zero. For a 30% annual risk target, require a 0.25 percentage point reduction in mean monthly absolute tracking error, at most 200 bp annual log growth sacrifice, no worse drawdown, at most 12× annual turnover and 95% weekly coverage. Apply each comparison at 12, 27 and 92 bp. During 2022–25 the EWMA met the point criteria in 12 of 12 comparisons with monthly variance and zero of 12 with weekly realized variance. None cleared both simultaneous lower bounds. Weekly ZEC coverage was only 41.2%, with a monthly fallback elsewhere.

### Reconstructed quotes and depth

Sample **only the first UTC date of each month** from 2023–25. The 180 Tardis objects comprise 144 reconstructed best-quote days and 36 Coinbase ZEC trade days. These dates do not measure continuous monthly performance. Every 40 seconds starting five seconds after midnight, use the last received quote at or before the decision, entry at +1 second and exit at +31 seconds. Require positive uncrossed prices, positive sizes, exchange time no later than receipt, age at most two seconds, and enough size at each simulated fill. Never carry across dates. The sensitivity labeled continuous excludes paired paths with any receipt silence over two seconds.

| 0.1 units, 77,760 slots each | Fresh decisions | Pairs | Unresolved after entry | Half-spread over 2 bp | Mean gross bp | Mean net bp |
|---|---:|---:|---:|---:|---:|---:|
| Coinbase ZEC | 37,383 | 15,411 | 12,800 | 84.12% | −12.01 | −190.19 at 90 bp |
| Coinbase SOL | 73,684 | 58,822 | 8,025 | 26.53% | −2.37 | −180.72 at 90 bp |
| Binance ZEC perpetual | 71,455 | 62,312 | 5,399 | 15.49% | −3.02 | −13.02 at 5 bp |
| Binance SOL perpetual | 77,709 | 77,653 | 26 | 0.02% | −0.41 | −10.41 at 5 bp |

Means condition on completed pairs before minimum-order screening. With a 1 USD floor on both legs, Coinbase SOL retains 57,390 pairs at −180.53 bp and ZEC retains all 15,411. Only 2,628 ZEC pairs remain under the continuous-receipt sensitivity, averaging −189.47 bp. Missing quotes may represent a quiet market or an outage. Count unresolved entries as full losses in the adverse scenario, with no trade at skipped decisions. On futures this is a stress per entry notional, with no leverage assumption. No qualifying pair crossed a funding event in the 72 archived rate months. Neither receipt time nor displayed size proves an actual fill or order latency.

Train zero-intercept regressions on 3,335 matched Coinbase ZEC observations in 2023. Use static imbalance, the change in best quotes over five seconds, and signed aggressor volume fraction over the same interval. Score the 30-second midpoint change. The full model lost to unchanged in 2024 (7.920 vs 7.875 bp MAE on 3,674 outcomes) and improved by only 0.005 bp in 2025 (15.119 vs 15.124 on 8,967). It improved on just two of twelve 2025 dates. No cancellation or refill labels can be inferred from these snapshots.

For the Binance hourly test, take the last complete aggregated observation strictly before the hour within 60 seconds, with 1% depth imbalance at least +0.2 or at most −0.2. Depth has exchange time only. Match the reconstructed quotes by receipt at +301 and +601 seconds. Bid-heavy longs lost 12.30 bp gross on ZEC and 4.07 on SOL. Ask-heavy longs gained 43.06 bp on 15 ZEC pairs and 10.98 bp on 21 SOL pairs. Removing the two best observations put SOL below zero at 5 bp per leg.

That unexpected sign motivated a second test on days 2 through month-end. Use five-minute candle opens at +5 and +10 minutes and non-signal controls in the same calendar month and UTC hour. Across 776 SOL and 306 ZEC signals, the gross means were −0.285 and −5.458 bp. All six asset-years lost money at 2 bp per leg. The calendar split failed to confirm the effect. The second test changes the price source and reuses inspected dates.

## Forward tests and stopping point

The development evidence supports stopping this parameter search. Every apparent trading gain above has a failed cost, calendar, concentration or comparator check. Two separate evaluators preserve questions that historical data cannot settle.

- **Paper transfer.** Two 672-hour ZEC panels spanning January 1–28 and March 1–28, 2028 score control A and a clone requiring an active agreeing forecast. Submit only within the allowed forecast or control window. Reconcile separate decision, cost and outcome records. Count empty slots, vetoes, rejected attempts, chain charges, forced closes and unresolved losses. Require confirmed opening times and measure the 15-second minimum for manual closes from opening. Check zero funding, the close fee and progressive win fees against the dated terms above. Recheck the venue rules independently before interpreting future results. Changed rules require a new contract. Each cohort requires at least 30 completions per arm, 30 vetoes, no unresolved outcomes and positive adjusted lower bounds on clone net and paired gain. Use 4,999 resamples of 14 paired two-day blocks. Earliest read is March 30, 2028 UTC. Hash checks cannot authenticate observers.
- **Volatility targeting.** After a full 2028 warm-up, score January 2029 through December 2032 on the fixed four Binance spot markets against both controls. The evaluator refuses early reads and requires all 480 archive entries and matching code. The objective above was chosen for this experiment. Its historical comparison is developmental.

These windows avoid the protected 2027 trial. No collector, account action, registration, promotion or live setting change was made. Both forward tests lack future observations. The sequential book study still requires labeled events, gap resets and measured delays. No further historical threshold search substitutes for those inputs.

**Library status remains open.** Discovery returned HTTP 502 at the configured research service. The broad and narrow semantic and keyword census, scored and unscored frontier, outstanding work and leases, MongoDB checkpoint, exact evidence submission, successive quiet rounds and trusted finalization remain pending. Reconcile existing run IDs and accepted work before resuming. This repository records empirical tests only. No formal saturation or publication is claimed.

## Reproduction and sources

The first command verifies the public archive inventories and all nine historical outputs. It uses public data services and the private captures at /Users/mitch/.local/state/solmargintrader/zec-granular-backtests-20261113/attempt-03 and /Users/mitch/.local/share/solmargintrader/research/scalp-1s-coins-20261128/ticks.jsonl.gz

The raw market cache stays under /Users/mitch/.cache/solmargintrader/opportunity-frontier

```sh
cd /Users/mitch/dev/solmargintrader
set -eo pipefail
PYTHON=/Users/mitch/.venvs/solmargin-research/bin/python bash /Users/mitch/dev/solmargintrader/research/opportunities/check_replications.sh --fetch
/Users/mitch/.venvs/solmargin-research/bin/python -m research.opportunities.transfer_trial --contract
/Users/mitch/.venvs/solmargin-research/bin/python -m unittest discover -s /Users/mitch/dev/solmargintrader/research/tests -p 'test_opportunity_*.py'
node --test /Users/mitch/dev/solmargintrader/research/opportunities/*.test.mjs /Users/mitch/dev/solmargintrader/extension/test/1000x-payout-real.test.js
```

The source inventories and historical outputs reside in /Users/mitch/dev/solmargintrader/research/results

The public history rerun uses frozen fee inputs. It does not read a private account or refresh public wallet histories. A changed source, missing private capture or output mismatch fails the full check. Tardis hashes pin the received bytes. Binance ZIPs additionally have provider checksums. Public product and documentation references follow.

- https://api.exchange.coinbase.com/products/ZEC-USD
- https://api.exchange.coinbase.com/products/SOL-USD
- https://data.binance.vision/data/
- https://www.binance.com/en/fee/schedule
- https://www.binance.com/en/fee/futureFee
- https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees.md
- https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding.md
- https://docs.jup.ag/user-docs/trade/1000x/profit-and-fees.md
- https://docs.jup.ag/user-docs/trade/1000x/trading.md
- https://docs.tardis.dev/downloadable-csv-files/api.md
- https://docs.tardis.dev/downloadable-csv-files/data-types.md
