# Experiment evidence register

18 December 2026 · Version 1.0.0 · Initial historical review at `5420db908534acec2d644d09c70980b69175b5a9`

**Keep the current strategies in simulation.** The strongest reason is the repeated gap between discovery and validation. Of 240 strategy lab trials, 180 had a positive median Sharpe under stress during discovery. Only four reached validation. None advanced. A separate HYPE paper trial gained 7.78%, but it completed just two round trips against a minimum of eight.

## What the archive measures

The review groups repeated runs by question and distinguishes historical selection, validation, paper observations and funded outcomes. The tables below draw on committed reports, with new counts from the stored results. No protected trial was opened, rescored or extended. The December HYPE result has separate provenance below. The December opportunity, BTC and transfer studies are cross-referenced to their own comparisons.

The inventory at /Users/mitch/dev/solmargintrader/research contains **5,072 tracked files**. The count reconciles to 3,645 frozen experiment files, 420 paper and card files, 332 structured evidence files, 154 HYPE suite files, 136 results, 150 scripts, 135 tests, 75 opportunity modules, nine lab files, six validation files, four spot-cohort files and six root files. These are file counts. Multiple artifacts can describe a single test.

- All nine ZIP archives passed member CRC checks. Both archived program variants matched their 1,822 original and 1,823 candidate files byte for byte. The snapshots are historical copies. The 420 paper files comprise 66 top-level documents, 308 strategy research files, 11 coin references, ten background documents, 22 results and three concept-suite documents. The dated synthesis and individual paper index are at /Users/mitch/dev/solmargintrader/research/RESEARCH-COMPENDIUM.md
- The eight-strategy, 13-indicator general catalogue and the 15-strategy, 11-indicator five-minute catalogue are background reading. The ten-exchange fee table is a November snapshot. None adds new return observations. The 150 scripts include common loaders, data checks, reports and monitoring code. A runner without preserved results supplies no performance estimate.
- Seven global trial ledger chains verified under /Users/mitch/dev/solmargintrader/research/json/lab/global. The three imported archive heads matched the recorded hashes. Their 6,048 GUM, 1,707 spot and 936 scalp configurations plus 240 lab trials give **8,931 recorded configurations**, including 84 unscored flat spot accounts. Their units range from reset weeks to minutes and trades. Pooling their Sharpe variances would be invalid.
- A different archive describes 22,913 configuration keys, 15,271 evaluable. The SOL trigger study evaluated 44,230 directions and horizons. These totals overlap other searches or measure different hypotheses. No defensible repository-wide count of independent bets follows. See /Users/mitch/dev/solmargintrader/research/papers/results/historical_trial_ledger_20261130.md

## Recount of strategy selection

In the archived SOL combinatorial purged cross-validation (CPCV) results, **214 of 519 configurations with positive median Sharpe had a nonpositive median compounded return** (41.2%). A rank based on a mean divided by volatility can reward a return stream that loses wealth after compounding. Each path compounds its own bar returns. The two medians may also come from different paths.

| SOL screen | Rows | Sufficient rows | Positive median Sharpe | Positive median return | Positive Sharpe with no positive median return |
|---|---:|---:|---:|---:|---:|
| Short | 357 | 339 | 13 | 13 | 0 |
| Medium | 389 | 336 | 228 | 114 | 114 |
| Long | 375 | 324 | 278 | 178 | 100 |
| Total | 1,121 | 999 | 519 | 305 | 214 |

I combined 75 singles and 1,046 combinations, excluded 122 rows flagged insufficient, and compared `median_sharpe > 0` and `median_path_return > 0` within each unique horizon and label. The counts describe recorded simulations before later cadence and cost corrections. They are dependent and include controls. For screening, require both positive net wealth growth and a comparison with a risk-matched alternative.

- /Users/mitch/dev/solmargintrader/research/results/cpcv_results.csv
- /Users/mitch/dev/solmargintrader/research/results/cpcv_combos_results.csv
- /Users/mitch/dev/solmargintrader/backtester/core/cpcv.py (line 248)

| Screen or comparison | What survived | Decision and evidence |
|---|---|---|
| Earlier 70/30 SOL split | 595 of 953 rankable, 73 with positive test Sharpe, 47 with positive test return. The short horizon alone had 311 rows and 278 rankable. | Keep the denominator tied to this export. /Users/mitch/dev/solmargintrader/research/results/sweep_results.csv |
| Rank stability, parameter perturbations, redundancy and block geometry | Daily singles had estimated overfitting probability 0.700. Changing the block layout moved the ranks. Median Sharpe fell on all ten transfers of five SOL rules to DOGE and ZEC. OBV and OU-or-OBV kept positive median Sharpe on all three assets, yet their ZEC median returns were −22.85% and −17.87%. None of the five rules had positive median returns on both transfer assets. | Use as sensitivity evidence. /Users/mitch/dev/solmargintrader/research/results/cpcv_top5_sol_doge_zec_1d.csv:2–16 and /Users/mitch/dev/solmargintrader/research/papers/CROSS-ASSET-TRANSFER.md |
| SOL trigger mining and costed near misses | Zero survived discovery across 13,510 daily and 30,720 hourly hypotheses. The 300 saved rows per horizon set are selected misses. | Retire these trigger claims. /Users/mitch/dev/solmargintrader/research/papers/RELIABLE_SIGNALS.md |
| One-minute common window | Of 200 cells across eight assets, 129 were gross-positive and five net-positive. ZEC and HYPE were passive. VWAP reversion on ETH, SOL and DOGE supplied the only three active gains, +0.18%, +3.87% and +17.88%. | Historical leads only. One pass without validation at 6 bp fees and 2 bp slippage per fill. /Users/mitch/dev/solmargintrader/research/results/minute_sweep_x1_common.csv |
| Nine-coin hourly sweep | Decay in 54/54 asset and strategy cells. Four beat holding in walk-forward. One cleared the deflated Sharpe hurdle. Grid lost to holding on all nine. | No stable transfer. Raw grid unavailable here. /Users/mitch/dev/solmargintrader/research/papers/SWEEP-9COIN.md |
| Original versus corrected variants | 544 completed cells, same directional accuracy for all 34 rules on four datasets. Common executable scorecard 149/318 against a 50% majority baseline. Both volatility sizing fixes worsened hourly holdout returns. | Keep label, quote-age and cadence fixes separate from claims of forecasting skill. /Users/mitch/dev/solmargintrader/research/json/strategy_experiment/REPORT.md |
| Corrected hourly targeting | SMA regime, volatility target and GARCH-style target all initially showed 0.837 median Sharpe. At observed cadence these became 0.837, 0.822 and 0.790. Aggregate trade counts rose from 780 to 5,239 and 5,371 for the two overlays. | Compare resize costs against the plain rule. /Users/mitch/dev/solmargintrader/research/results/voltarget_cadence_cpcv_1h.csv |

### Strategy lab

Each study used 60 trials. A positive median is a discovery statistic. The frozen validation checks rejected every shortlisted configuration. The lab reports show no finalist or holdout result. Evidence is in /Users/mitch/dev/solmargintrader/research/json/lab

| Study | Positive stress median Sharpe | Estimated probability of overfitting | Candidates tested in validation |
|---|---:|---:|---|
| BTC daily | 50 | 0.500 | Keltner ATR 20, EMA 18, multiplier 2.32 |
| HYPE hourly | 42 | 0.857 | None |
| SOL daily | 47 | 0.500 | RSI 21 with 29.95/46.48 levels |
| SOL hourly | 41 | 0.257 | EMA 66/73 and SMA 34/166 |

## Capital, fees and portfolio construction

| Study | Observed limitation and decision | Evidence |
|---|---|---|
| Grid, safety-order DCA, pairs and triangular cycles | Static SOL resting ladder +32.10% versus archived hold +88.10%, then +0.83% versus +21.6% on the 94-bar holdout. Recentring changes the rule. The separate variant comparison found parity for DCA, zero spread trades and too few executed triangle cycles. L1 prices cannot prove three executable legs. | /Users/mitch/dev/solmargintrader/research/papers/GRID-REVIEW.md |
| Leverage, rotation and carry | Corrected SOL median path returns across 514 overlapping paths per tier were −12.80%, −36.53%, −94.82% and −100% at 1×, 2×, 5× and 20×. All 72 rotation reversion cases remained negative. Corrected 3× momentum made 0.95% monthly with 99.3% drawdown. Reconstructed grid control +87.62% differs from the archived +88.10%. | /Users/mitch/dev/solmargintrader/research/papers/results/borrow_fee_rerun_20261130.md |
| Cash versus margin | Of 366 scenarios, the 31 non-wrapper daily SOL comparisons include passive. At 25 bp unlevered beat 2× in 27/31 full runs but the median was −8.82%. OU gained 40.75% with 27.22% drawdown. Its two best trades exceeded total profit. Cash returns here use perpetual price proxies. | /Users/mitch/dev/solmargintrader/docs/CASH-COMPARISON.md |
| One percent per day | Neither ZEC Volty with or without a stop nor HYPE RSI met the target. Longer Volty bars, lower maker costs and daily trend checks did not establish it. ZEC 25× Volty liquidated in every tested window. The 295-day series carries missing bars forward and models funding. | /Users/mitch/dev/solmargintrader/research/papers/results/target_1pct_day_2026-11-27.md |
| Short-only fee sensitivity | Across 300 coins, Z-score median −$15.27 became +$2.26 when fees were added back. With worse fills the zero-fee median was −$9.34. Volty stayed negative even at zero fees. | /Users/mitch/dev/solmargintrader/research/papers/results/cross_chain_short_zero_fee_reread.md |
| DEX/CEX basis, yield, LP and execution | The SOL oracle basis never exceeded the 30 bp screen in the recorded sample. Nonatomic legs and transient pool prints undermine the alternative. Published APYs omit inventory and incentive risk. The Aero manager remains archived. A historical $2 Coinbase plumbing trade incurred a small loss. | /Users/mitch/dev/solmargintrader/research/papers/strategy_research/dex_cex_dislocation.md and /Users/mitch/dev/solmargintrader/research/papers/META-ANALYSIS.md |

### Deposit sizing

A fixed deposit funded every scheduled signal and ended positive most often. Doubling won more dollars in 12 of 18 matched comparisons with fixed sizing, while six paths stopped early. The conspicuous 15-minute ZEC Price Channel doubling result cleared just 67 of 106 losing streaks on the next win. Unequal exposure makes the highest dollar result an unreliable choice.

| Rule | Positive net of 18 | Stopped before all signals | Higher net dollars than fixed | Higher net per $100 deposited than fixed |
|---|---:|---:|---:|---:|
| Fixed | 16 | 0 | — | — |
| Double after loss, capped | 11 | 6 | 12 | 10 |
| Multiply by 1.5 after loss | 11 | 6 | 12 | 11 |
| Adaptive recovery | 11 | 6 | 11 | 8 |
| Double after win | 11 | 5 | 5 | 3 |
| Uncapped doubling | 9 | 12 | 7 | 9 |

The 108 rows pair by signal, leverage and cost. Six signal tapes each appear at base 1×, base 3× and stressed 3×. Early stop means fewer trades than available signals. The count includes paths with cash left but insufficient for the next deposit. These are dependent scenarios, with only two test trades for ADX. Keep fixed size as the comparison. Source at /Users/mitch/dev/solmargintrader/research/results/deposit_replay.csv

## ZEC and related perpetuals

| Experiment line | Result and disposition | Evidence |
|---|---|---|
| Two-bar reversal, excursions and transfers | Down after two up bars occurred 19/24 times in one 10-minute ZEC sample. BTC shared the result that day. Over 30 KuCoin days the comparison ranged from 35.2% to 53.9% across four coins. Gross excursions omit costs. Discard the one-day probability. | /Users/mitch/dev/solmargintrader/research/papers/CROSSCOIN-REVERSAL-PATTERNS.md |
| Shapes, second turn, multi-timeframe and Exit50 | ZEC shape validation 64.06% became 53.42% and −24.26 bp on test. Of 427 five-minute short setups, 202 got direction right and 121 survived the barrier. Added context raised survival by one. Exit50 test mean ROE was −9.8% on ZEC and −7.1% on BTC. Reject both exits as profit mechanisms. | /Users/mitch/dev/solmargintrader/research/papers/REVERSAL-SHAPES.md and /Users/mitch/dev/solmargintrader/research/papers/EXIT50-REVERSAL.md |
| Granular, expanded and cycle screens | One day, 827 spot templates plus 50 Volty settings, expanded to 1,707 spot templates and 85,312 rows, only 38,664 with enough history to complete. The leading 10-minute result at 25 bp relied on two fills. No Holm survivor among 200 expanded cycle tests or 50 separate cycle tests. | /Users/mitch/dev/solmargintrader/research/papers/ZEC-EXPANDED-STRATEGIES.md and /Users/mitch/dev/solmargintrader/research/papers/ZEC-CYCLE-VALIDATION.md |
| Five-minute mean-reversion ensemble | RSI, z-score and Bollinger gained 2.49% at 10 bp and lost 0.56% at 60 bp in 104 test bars. Z-score alone gained 3.92% at the lower fee. Two overlapping distance indicators and 13 partial or full sells in under nine hours cannot validate diversification. | /Users/mitch/dev/solmargintrader/research/papers/ZEC-5M-MEAN-REVERSION.md |
| Ensemble search and meta-analysis | Across 1,652 configurations the BB40/2.5 hourly leader gained 282.64% against 266.52% passive on its reserved test. On different examined history with 90 bp taker fees it gained 4.53% versus 129.64% passive and 62.14% scaled. Neither comparison isolates fees alone. | /Users/mitch/dev/solmargintrader/research/papers/docs/ZEC-ENSEMBLE-STUDY.md and /Users/mitch/dev/solmargintrader/research/papers/META-ANALYSIS.md |
| Volty fixed, rolling and chart settings | All five fixed winners from 250 configurations lost on the second half. Daily rolling selection gained 22.69% against much larger passive gains. The chart setting fell from +391.87% gross to −99.99% modeled net. Keep the alert out of execution. | /Users/mitch/dev/solmargintrader/research/papers/docs/VOLTY-PREDICTIVE-CHECKS.md |
| GUM 5/10 minutes | Four validation picks from 5,056 cases all lost on test. 25× beat 50× at equal notional in 1,190/1,264 cases. The old RSI exit above 100 could never trigger. Two apparent leaders shared a single long hold. | /Users/mitch/dev/solmargintrader/research/papers/results/zec_gum_5m_10m_replay.md |
| GUM 25× five-minute brackets and direction | Across 108 signals and 56 brackets, Volty alone, with z-score and RSI, and with RSI lost 2.79%, 3.46% and 3.00% respectively in the added week. Short-only gained 6.92% over 21 falling-market days but lost 0.25% in the last week. Avoid leverage or side promotion. | /Users/mitch/dev/solmargintrader/research/papers/results/zec_gum_25x_5m_walk_forward.md and /Users/mitch/dev/solmargintrader/research/papers/results/zec_gum_25x_5m_directions.md |
| TradingView proxies | Only strict Pivot Reversal and Price Channel were positive at both 10m and 15m under modeled costs. Momentum, SAR and two averages changed sign. Single MA, Channel Breakout, Volty and causal ZigZag lost at both. Exclude the future-leaking ZigZag result. Venue, intrabar path and source parity remain unresolved. | /Users/mitch/dev/solmargintrader/research/papers/TRADINGVIEW-NINE-COMMON-PROXY-2329.md |

## Cross-market evidence and data quality

| Study | Test result and interpretation | Evidence |
|---|---|---|
| HYPE price structure and patterns | Two-year hold gained 389.4% at a cost of 68% worst decline. Daily active methods trailed. Hourly Bollinger gained 106.8% at 6 bp but depended on a rally. Swing levels failed random-level controls. One Binance week favored ATR trend, while the 31-day decline favored RSI and Keltner. | /Users/mitch/dev/solmargintrader/research/papers/HYPE-STRATEGIES-PATTERNS-LEVELS.md |
| HYPE and ZEC suite corrections | Coinbase gaps cut 31 days to about 46 and 70 hours. All selected HYPE policies lost on the longer 294-day test. Hourly RSI lacked the minimum ten validation exits. Corrected volatility sizing worsened three one-minute picks across three reanalyses. Treat the additional 31-day Binance ZIP as pre-correction. | /Users/mitch/dev/solmargintrader/research/papers/results/hype_suite_20261127.md and /Users/mitch/dev/solmargintrader/research/papers/results/voltarget_rerun_20261130.md |
| ETH and native pairs | Binance ETH one week showed no corrected final correlations. Selected hourly results ran from +0.20% at 10 bp to −0.80% at 60 bp. Shifting the end from 17:13 to 19:08 UTC gave +0.33% and −1.11% respectively. Coinbase tested 3/6 and 4/15 combinations in separate overlapping batches. The USD pairs shared sample periods. The added ETH, Coinbase and HYPE archives contain 79, 338 and 81 members. | /Users/mitch/dev/solmargintrader/research/json/eth-week-20261117/report.md and /Users/mitch/dev/solmargintrader/research/README.md |
| Grid cycles, time and shape | Only 17 of 51 Coinbase products had all 116 days. At zero commission plus 2 bp, all five gates lost 0.48% against +1.19% unfiltered. The separate hourly shape router beat holding on six of eight assets at 2 bp, lost on all at 25 bp. No reliable timing lift. | /Users/mitch/dev/solmargintrader/research/papers/COINBASE50-GRID-CYCLES.md and /Users/mitch/dev/solmargintrader/research/papers/SHAPE-AWARE-SPOT.md |
| Gaps, news and market inputs | Trades occurred in 26 of 31 sampled Coinbase candle gaps. Flat fills can erase risk. Among 61 coin and article events the one-hour market-relative average was +0.006 percentage points, interval −0.065 to +0.084. The publication clock cannot establish receipt time. | /Users/mitch/dev/solmargintrader/research/papers/CANDLE-GAP-AUDIT.md and /Users/mitch/dev/solmargintrader/research/papers/NEWS-EVENT-STUDY.md |
| Observed BTC spot pair | Plain 24-hour trend versus a cost-buffered entry on Coinbase with Bitstamp as a timed check. A feed, fee and recovery pilot alone cannot establish returns. No continuous historical quote and effective-fee series was shown. | /Users/mitch/dev/solmargintrader/docs/OBSERVED-SPOT-COHORT.md |

## Seconds to five minutes

| Study | Why it matters | Evidence |
|---|---|---|
| One-second tiles, slopes, shapes and shadow | Sixteen readings and 380 settings showed weak short-lived continuation. A five-second entry left about 0.1–0.3 bp at 30 seconds. Pattern persistence disappeared by a minute. The product payoff depends on size and path as well as side. | /Users/mitch/dev/solmargintrader/research/papers/SCALP-1S-STUDY.md and /Users/mitch/dev/solmargintrader/research/papers/SIGNAL-SHADOW.md |
| Entries, exits, cooldowns, swing and side | Of 936 paper configurations, zero averaged gains across all four samples. The study called 559 clear losers using its two base segments. The screen includes hypothetical 100×. Restricting side by hourly and daily slope failed across 77 strategies. | /Users/mitch/dev/solmargintrader/research/papers/SCALP-PAPER-BACKTEST.md and /Users/mitch/dev/solmargintrader/research/papers/SHORT-ONLY-REGIMES.md |
| Big moves, lag, cycles and Blitz | No 30-second exchange response gap or dependable reversal. Across 5,208 events the extra 20–30 second move was −0.20 bp versus ordinary times. Blitz direction accuracy fell from 59–67% at zero delay to about 50% at five seconds. Size rank correlations of 0.28–0.44 warrant a risk metric only. | /Users/mitch/dev/solmargintrader/research/papers/BIG-MOVE-CYCLE.md and /Users/mitch/dev/solmargintrader/research/papers/BLITZ-15S.md |
| Five-minute scorecard and frontier | Ten of 1,420 configurations showed positive test returns with weak hit-rate evidence. The duplicate export adds no trials. All 300 in the later 5× screen lost. The separate 1,250-case frontier found strongest 2% higher-timeframe trend calls held one hour positive on 8/10 assets, median test Sharpe 0.57. A related 48-hour skip-momentum setting reached 0.75, but direct tuning of skip momentum gave −0.61. The related search covered 1,227 settings per coin including tuning. | /Users/mitch/dev/solmargintrader/docs/COMPOUND-5M-PAPER.md and /Users/mitch/dev/solmargintrader/docs/COMPOUND-5M.md and /Users/mitch/dev/solmargintrader/research/papers/COMPOUND-FRONTIER.md |
| Seven-day perps and methodological studies | 3,894 rows on a common seven-day window. The small 25× and 50× gains involved six to nine exits. Every exit in the three illustrated 250× SOL, ETH and BTC cases liquidated. The five-minute perps, nonlinear lead-lag and ultra-short macro studies describe methods without adding trading observations. | /Users/mitch/dev/solmargintrader/docs/JUPITER-PERPS-PAPER.md and /Users/mitch/dev/solmargintrader/research/papers/NONLINEAR-LEAD-LAG-CHILDREN.md |

## December extensions

| Study | Decision | Evidence |
|---|---|---|
| Original 25 rules, allocation, exits, indicators and trade selectors | 18 historical screens, 17 with entries. Of 68 directional replays, 13 gained after base costs. Removing the top two contributions left one positive, and none under doubled costs. All 608 simultaneous daily intervals covered zero. Four calibrated classifiers trailed matched historical win frequencies. | /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-RESEARCH.md |
| ZEC exits, depth, adaptation and SOL holding | Earlier histories reversed both timing benefits. Longer ZEC forecasts still trailed unchanged price. A 74% fixed exposure control beat the adaptive SOL overlay on return and drawdown in the proxy sample. | /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-FOLLOWUPS.md |
| Regimes, risk sizing, variance and depth | Exponential weighting improved tracking in 36/36 settings per venue but lowered return in all 36. Only six adjusted intervals per venue excluded zero, all ETH. No bid-heavy case stayed positive at 2 bp each way across three years. Evaluate risk against a risk objective. | /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-FRONTIER.md |
| Fees, funding, settlement, native Kraken and BTC controls | Fee substitution on Coinbase isolates assumptions. With native Kraken prices BTC-filtered trend gained 5.38% on the original four assets and lost 19.05% on six additional markets. The simpler BTC exposure rule also changed sign after a one-day delay. | /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md |
| Eight experiments, combined entry and transfer | SOL round trip, second selloff and defensive exits failed on added markets. Leadership repeated a simpler filter. Exit size and independent pools lacked tape. Spot takeover repeated momentum entries. The combined rule had zero opportunities. | /Users/mitch/dev/solmargintrader/docs/SIGNAL-EXPERIMENTS.md and /Users/mitch/dev/solmargintrader/docs/SIGNAL-TRANSFER.md |
| BTC durability and reverse trades | Seven hypothetical flat closes disagreed with the expanding initial-gap rule on only one historical cross. Five rejected periods returned +5.78% short, +0.67% without the best. No rejection in the later panel. Keep rejected periods in cash. | /Users/mitch/dev/solmargintrader/docs/REJECTED-SHORTS.md and /Users/mitch/dev/solmargintrader/docs/SIGNAL-TRANSFER.md |

## Forward and funded evidence

**HYPE RSI has a recorded result outside the reviewed default branch.** The 60-setting walk-forward showed little benefit from refitting. The later 336-hour frozen Binance trial had 45 late bars. The strict account spent 38 hours invested and made +7.78% versus −10.78% passive. The 20,000 matched schedules gave one-sided p = 0.06655. The minimum detectable log return of 0.11002 exceeded the 0.03 margin. The two completed round trips fell below eight. Keep the registered verdict **inconclusive**.

I read the scored record at separate commit `d84675960e6f4acc13d96affcd71f5e83d60d3d7`. The pinned script digest matched /Users/mitch/dev/solmargintrader/research/scripts/hype_study/forward_per_bar.py. This checks the score record and script identity. I did not inspect the private trial store. The report comes from the separate branch only.

https://github.com/mithudso/solmargintrader/blob/d84675960e6f4acc13d96affcd71f5e83d60d3d7/research/papers/results/hype_forward_per_bar_readout_2026-12-11.json

Other tests retain their own calendars. The scoring plans document the states below. This review did not poll running services.

| Cohort | State and decision | Evidence |
|---|---|---|
| META Coinbase | 15 common snapshot hours including one pre-activation. A changed source candle blocked the cohort. Only descriptive results are possible. | /Users/mitch/dev/solmargintrader/research/papers/results/meta_forward_per_bar_scoring_2026-11-30.md |
| Ten ZEC hourly ensembles | All ten blocked after missed bars, with 285 eligible forecast rows per account. Do not reconstruct a valid forward window from this prefix. | /Users/mitch/dev/solmargintrader/research/papers/results/zec_ensembles_per_bar_scoring_2026-11-30.md |
| Six Volty reference accounts | Five missed decision windows. Only the daily account remained eligible for an exploratory 180-day read ending 12 May 2027 UTC if uninterrupted. Separate funded GUM pilot loss reported after two round trips, without a public journal reconciliation. | /Users/mitch/dev/solmargintrader/research/papers/results/volty_forward_per_bar_scoring_2026-11-30.md and /Users/mitch/dev/solmargintrader/research/RESEARCH-COMPENDIUM.md |
| ZEC daily ADX 14/25 | Archived deflated Sharpe probability 0.386142 with 673 configurations, 661 scored. Preserve its existing 30-exit protocol and separate calendar companion ending 1 December 2027 UTC. | /Users/mitch/dev/solmargintrader/research/papers/results/zec_adx_lab_per_bar_scoring_2026-11-30.md |
| SOL daily volatility-adjusted trend | Registered paper rule 15 has its own terminal mark on 17 December 2027 UTC. Later variants leave this registration untouched. | /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-RESEARCH.md |

## Outstanding research plan

The nine workstreams in /Users/mitch/dev/solmargintrader/research/RESEARCH-PLAN.json remain a plan. W0 covers preserved forward evidence. W1 and W6 need effective fees, financing, depth, fills, adverse selection and order latency. W2 needs compatible trial counts and valid prospective tests. W3 and W4 separate risk sizing from timing and regime transfer. W5 preserves the preregistered weak leads. W7 tests forecast calibration. W8 routes twelve outside questions listed in /Users/mitch/dev/solmargintrader/research/OUTSIDE-RESEARCH-TOPICS.md

Prioritize comparisons where enough decisions could actually differ. For BTC, count opposite decisions between durability and a past-only gap threshold before interpreting returns. For sizing, test volatility tracking against a fixed risk-matched allocation and report forgone growth. For execution, retain failures and unavailable size alongside successful fills. Define the minimum worthwhile effect, sample and stopping rule before collecting new observations. New W2 claims share the planned 5% online false-discovery budget. Historical results and pre-existing cohorts keep their original treatment.
