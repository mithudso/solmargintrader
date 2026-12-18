# Which trading signals merit another test?

18 December 2026 · Version 1.0.0 · Initial review of revision `5420db908534acec2d644d09c70980b69175b5a9`

**Keep the current rules on paper.** The most useful next observation is a BTC crossover where the seven-flat-close filter and a simpler, historically fitted gap rule choose different positions. The apparent 7.36 percentage point advantage of the more complex rule comes from avoiding one losing trade. Record the next disagreement at executable prices. Keep rejected periods in cash.

The most urgent engineering issue is how the software scores evidence. A carried price can earn a scalp hit. A new parameter setting can inherit the score of a previous generation. A flat market can trip an oversold entry. Address those before using the affected rankings to steer capital.

## What this review covers

- **Rules and indicators.** [/Users/mitch/dev/solmargintrader/docs/STRATEGY-REGISTER.md](/Users/mitch/dev/solmargintrader/docs/STRATEGY-REGISTER.md) gives per-ID results for 34 registered rules in 11 families, including three leverage wrappers simulated in cash mode. It covers 25 core indicator functions, 83 opportunity outputs, compound scores and gates, trigger conditions, standalone simulators and the TradingView catalog. Only 34 of 1,148 cards are executable registry entries.
- **Experiments.** [/Users/mitch/dev/solmargintrader/docs/EXPERIMENT-REGISTER.md](/Users/mitch/dev/solmargintrader/docs/EXPERIMENT-REGISTER.md) reconciles 5,072 tracked research files by study family. It distinguishes repeated snapshots, imported sweeps, proposal-only cards, simulated results, failed trials, forecasts and forward evidence. It identifies the separate December HYPE branch. The ledger’s 8,931 configurations have different observation units. Never treat them as 8,931 independent opportunities.
- **This report** connects those inventories to the 25 opportunity hypotheses, eight follow-ups, cost and transfer tests, and the runtime systems. It adds paired checks to the historical reports. This is a review of the tracked project at the stated revision with selected new replays. It does not rerun every historical search, read protected outcomes early, or establish the installed configuration, live fills or current fees. All percentages below are cumulative scenario returns unless labeled otherwise. One basis point (bp) is 0.01 percentage point.

## How much evidence survives?

| Question | Result | Decision |
|---|---|---|
| Do the ordinary daily SOL defaults hold up across both windows? | 0 of 31 non-wrapper IDs positive in both. Three filtered names earned gains twice, but two gave identical results. All three lost that distinction when started with earlier price history. | Freeze initialization as part of the rule. Do not select a warm-up convention by return. |
| Does an indicator alone separate high from low future returns? | All 608 supported daily and 87 supported hourly simultaneous intervals covered zero. Another 451 cells lacked the observations or tails to support inference. | Use as descriptive features. Requiring incremental value against the parent signal prevents double-counting near duplicates. |
| Are discovery rankings reliable? | 214 of 519 positive median Sharpe configurations failed to produce positive median compounded returns in the archived SOL screen. Of 240 lab trials, four reached validation and none advanced. | Rank by net wealth and risk against a prespecified control. Keep failures in the search count. |
| Is a high hit rate a proxy for economic return? | Automatic scalp switching increased strong-call accuracy from 54.4% to 55.1% but reduced the average signed move from 0.90 to 0.78 bp before costs. | Count abstentions and score actual payoff separately. |
| Does the HYPE result count as confirmation? | +7.78% in the separate strict hourly readout versus −10.78% holding. Two round trips against eight required, 45 late bars of 336, matched p = 0.06655. | Preserve the inconclusive verdict. Reusing the window to lower the minimum would invalidate it. |

### Four of 68 passed the separate friction tests. All four depended on two episodes.

I joined the original 2,707 matrix rows on rule, source, asset, first and last timestamps and bar length. The 68 paths that entered each have a base exit, doubled cost, tripled cost and two delay cases. The counts positive in each case are 13, 8, 4, 14 and 16. Only seven of the original 13 were still positive after one extra bar. More positive paths after a delay can mask substantial turnover in the list of winners.

| Same path in all five cases | Base % | Double % | Triple % | +1 bar % | +2 bars % | Base less top two contributions, pp |
|---|---:|---:|---:|---:|---:|---:|
| SOL daily trend, perpetual price proxy | 46.91 | 32.45 | 19.42 | 32.10 | 18.58 | −5.19 |
| ZEC daily regimes, spot | 40.04 | 30.55 | 21.69 | 85.72 | 40.64 | −14.93 |
| ZEC daily trend, spot | 22.57 | 19.91 | 17.30 | 26.14 | 37.66 | −10.83 |
| ZEC hourly compression, spot before May gap | 21.97 | 17.44 | 13.09 | 16.52 | 23.82 | −5.85 |

Base is 27 bp per side. Cost and delay vary separately. SOL spans November 2023 to November 2026 and excludes funding in this screen. ZEC daily spans February to November 2026. Its hourly sample ends May 8. Three rows share a market. Subtracting the two largest positive episode contributions keeps later dollar exposure fixed. It measures concentration, without simulating a resized account. Trend strategies can legitimately depend on large moves. These results call for independent market episodes before estimating a repeatable gain.

The only base path above zero after that subtraction was *later* hourly ZEC compression, at +0.68 pp. None survived the same subtraction with double costs. For reproduction, intersect positive `net_pct` on cases `opposite`, `cost_2x`, `cost_3x`, `delay_2` and `delay_3`. Read `without_two_best_pp` on the base rows in /Users/mitch/dev/solmargintrader/research/results/opportunity_matrix.csv

### One disagreement explains the BTC result

In 2022–25 the nine-asset Kraken basket took 16 upward crosses of the BTC 200-day mean. The durability rule projects the effect of dropping seven old closes while holding price fixed. The comparator uses only earlier crossing gaps and historical acceptance counts to choose its cutoff. Returns do not enter that fit. The equal-weight long scenarios charge 82 bp per side.

| Policy | Crossings accepted | 2022–25 | After excluding the sole disagreement | Jan–Sep 2026 |
|---|---:|---:|---:|---:|
| Accept every cross | 16 | +58.54% | — | +46.72% |
| Expanding gap | 12 | +98.95% | +106.31% | +46.72% |
| Seven flat closes | 11 | +106.31% | +106.31% | +46.72% |

I compounded the saved per-spell long returns, multiplying by one whenever a policy vetoed the trade. The one split decision was October 19, 2025. The gap was 0.8436% against a 0.4022% cutoff. The minimum projected gap was negative. The October 20–23 position lost 3.5688%. Applying that loss to 2.06313 units of wealth leaves 1.98950. The later sample had only one crossing, accepted by both. The result cannot distinguish a durable advantage from fortunate timing. The durability policy still had 51.09% maximum drawdown at observed opens.

Shorting the five vetoes earned 5.78%, below the 5.87% median of 36 retrospectively duration-matched selections. All 36 shared one July 2024 position. Removing the best short leaves +0.67%, or −2.64% under doubled financing. Keep cash as the comparator. Borrow and liquidation terms remain unknown.

Sources and exact rule definitions are in /Users/mitch/dev/solmargintrader/research/opportunities/signal_transfer.py:30–109, /Users/mitch/dev/solmargintrader/research/results/signal_transfer.json, /Users/mitch/dev/solmargintrader/docs/SIGNAL-EXPERIMENTS.md:7–36 and /Users/mitch/dev/solmargintrader/docs/SIGNAL-TRANSFER.md:7–33

## Decision register for the 25 opportunity rules

Rule numbers follow /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-STRATEGIES.md:16–168. Of 25 hypotheses, 18 received historical screens, some through proxies, and 17 produced entries. The remaining seven await inputs. Base directional results below refer to positive entered paths at 27 bp per side. Separate event and portfolio tests have their own units. See /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-RESEARCH.md:13–106 and /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-FOLLOWUPS.md:7–76

| Rule | Result and decision |
|---|---|
| 1 Regime switching | 5/10 positive, median −7.46%. The profitable daily ZEC path relied on two episodes. Keep regime labels for attribution. |
| 2 Compression breakout | 2/4. The third-flat-close exit worsened 2022 ZEC from −26.22% to −27.65%. Requiring compression cut later 2026 ZEC from +14.91% to +0.41%. No new exit search. |
| 3 Liquidation exhaustion | Missing forced-sale labels and synchronized confirmation. Open interest also falls on voluntary exits. |
| 4 BTC lead and lag | 0/4. Six ordered Coinbase pairs lost at both delays. Reject the tested horizons. |
| 5 Relative strength | Top five earned 15.38% versus equal hold 40.02% on the 2024 survivor panel. The low-cost top-one exception requires contemporaneous membership and risk controls. |
| 6 Funding exhaustion | Two entries, −1.22% with previous settlement as proxy. Too sparse to generalize. |
| 7 Failed breakout | 0/4, median −14.28%. Retire this specification. |
| 8 Mean reversion | 0/8 on price, 1/6 after BTC adjustment. Keep residual stability as a diagnostic. |
| 9 Absorption | Needs buyer-initiated volume, impact and actual replenishment. Snapshot changes alone cannot label cancellations. |
| 10 Momentum pullback | 0/4, median −2.89%. Retire this specification. |
| 11 Spot versus perpetual | −92.34% over 404 entries. The later premium-compression variant duplicated the simpler momentum decisions. |
| 12 Cross-exchange discovery | −89.56% over 418 entries for Binance.US leading global spot. Lower costs did not reverse this. |
| 13 Liquidity vacuum | Missing synchronous spread and depth. A breakout during thin liquidity can be impossible to fill at the assumed size. |
| 14 Correlation breakdown | 0/4, median −20.43%. Treat correlation as a risk input. |
| 15 Volatility-adjusted trend | 4/6 positive. Separate holding less from timing better. The trailing exposure control weakens the timing explanation. |
| 16 Breadth | Top-five rotation rose from 15.38% to 24.85%, still below equal hold. Preserve as a comparison. |
| 17 Anchored VWAP | 1/10, median −52.72%. No retrospective anchor selection. |
| 18 Basis capture | No package among 1,097 intervals. Count zero opportunities separately from losses. Both legs need feasibility and collateral evidence. |
| 19 Weekend reversal | 0/4, median −3.17%. Calendar variation in volume does not establish direction. |
| 20 Event momentum | Missing first receipt and independently assigned sentiment. Publication times can precede availability. |
| 21 Unlock pressure | Need contemporaneous schedules and circulating supply. Avoid revised calendars. |
| 22 Stablecoin flows | Need dated wallet labels and external deposits net of internal transfers. |
| 23 Sector rotation | Top two sectors with breadth lost 2.44%. Sector labels and surviving markets were chosen retrospectively. |
| 24 Options divergence | Missing synchronized same-strike, same-expiry options and hedge prices. Index values cannot settle the proposed trade. |
| 25 Adaptive grid | 0/4, median −17.10%. Include the value of unsold inventory. This screen differs from the resting ladder. |

Seven additional measurements cover trend quality, selling exhaustion, breakout quality, crowding, participation, gross opportunity relative to costs and vote disagreement. Missing contemporaneous inputs make a reading unavailable. The eighth, signal expiration, measures a realized outcome and would leak the future as a predictor. See /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-STRATEGIES.md:170–185

Across the exit variants the median paired improvement was zero. At a 1.5× cost hurdle, 56 of 68 paths stayed in cash. At 5×, 67 did. The rolling strategy allocator gained on two of ten histories. Boosted stumps, online logistic regression, temporal convolution and a transformer all trailed their matched historical-frequency baseline on calibrated Brier score and lost money. The convolution model took only three trades. With both price barriers touched on 28 of 387 opportunities, bar data alone cannot determine the first hit. These comparisons do not support picking a model by its smallest loss.

### What the eight later experiments added

| Signal | Incremental evidence | Disposition |
|---|---|---|
| 1 BTC round trip, 4 second selloff, 5 loss of protection | On eight additional markets every candidate lost on every market in 2022–25. Portfolio returns were −22.28%, −26.29% and −93.67%. The last earned +34.43% gross with 1,792 entries. | Stop these hourly specifications. The last rule illustrates the cost of repeated entry. |
| 2 Durable crossover and rejected shorts | One decisive difference from the simple control. Shorting added financing and tail risk. | Compare against the expanding gap and cash on future signals. |
| 3 Returning leaders | No original low-retention match. Broader matching found 18 and five pairs with mean differences −0.11 and −1.12 pp. | Extra complexity has no measured benefit. |
| 6 Exit at full size, 7 routes without common pools | Historical spot depth is discontinuous. Synchronized paths with actual pool identities are absent. | Keep the existing two records incomplete. Synthetic fills test accounting only. |
| 8 Spot takeover | All 15 selections over 2023–25 matched compression plus momentum. Net at 82 bp per side was −5.25%, −3.55% and −1.62% respectively. | Remove the extra condition from consideration unless genuinely different decisions appear. |
| Combination | Zero original SOL chances. One LINK survivor across nine substitutes before liquidity screening, with no observed liquidity decision. | No combined return estimate. Leave thresholds frozen. |

The hourly transfer and premium sensitivities are in /Users/mitch/dev/solmargintrader/docs/SIGNAL-TRANSFER.md:35–89. Calendar splits and assets share shocks. A new fee assumption on an old tape supplies sensitivity evidence only.

### Costs, risk and portability

- The BTC condition improved local trend on four Kraken markets from −11.70% to +5.38% but lost 19.05% across six added markets. Holding the added basket whenever BTC exceeded its 200-day mean returned +17.15%, falling to −11.21% with another day of delay. That basket differs from the nine-asset crossover comparison. See /Users/mitch/dev/solmargintrader/docs/BTC-FILTER.md:5–33
- On fixed Coinbase paths, 47/89 were positive at the dated Coinbase taker schedule, 48 with Kraken Pro entry pricing, 75 with Ultra and 76 with Manual. Increasing assumed execution from 2 to 30 bp cut the counts to 38, 39, 67 and 71. Venue access, liquidity and fills did not transfer with the fees. The 12-day SOL cap improved one funding-adjusted proxy from +46.61% to +59.63% but worsened earlier spot from −12.78% to −16.58%. See /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md:149–251 and /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-FOLLOWUPS.md:61–76
- Exponentially weighted variance beat the monthly comparator on mean forecast loss in 27/27 asset-years. All eight main intervals against seven-day realized variance included zero. On risk tracking, growth, drawdown and turnover criteria it cleared 12/12 point comparisons against monthly variance and 0/12 against weekly realized variance. Treat it as a benchmark for risk forecasts. See /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md:276–287
- All four reconstructed short-horizon quote panels had negative mean gross changes on completed pairs. The apparent benefit from ask-heavy depth failed the follow-up split in all six asset-years at 2 bp per leg. ZEC and SOL forecast tests should retain unchanged price and simple baselines. See /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md:289–306

## How the running designs score a signal

### Findings to resolve before trusting a ranking

1. **Carried endpoints can win scalp votes.** With ticks at seconds 1, 2, 3, 4, 5, 8 and 9 at prices 100 plus the second, the actual second-bar and experiment classes gave the one-bar rate-of-change rule a three-second decayed hit count of 1 at second 5, then 1.999904 and 2.999711 at seconds 6 and 7. Those two endpoints were carried forward. The experiment skips unchanged endpoints but compares against the earlier call price. Measure observed-only eligibility alongside current results with identical signals. The direction of aggregate bias is unknown. See /Users/mitch/dev/solmargintrader/extension/src/1000x/scalp-indicators.js:46–60, /Users/mitch/dev/solmargintrader/extension/src/1000x/scalp.js:2180–2198 and /Users/mitch/dev/solmargintrader/extension/src/1000x/scalp-experiments.js:100–146
2. **An adaptive score can look like evidence for a new setting.** SolTUI retains a trial identity across parameter generations. In an in-memory case, 12 hits in 20 prior calls and a single unresolved UP from a new generation produced a score of 100, Strong Buy. Separately, 241/402 is 59.95025%, displayed as 60.0% before the floor check. Compare raw counts before rounding. Show the adaptive history and current-generation sample side by side. See /Users/mitch/dev/solmargintrader/soltui/forwardtest.py:520–523 and /Users/mitch/dev/solmargintrader/soltui/live_score.py:42–54,89–120
3. **One hit can double Oracle weight.** The weighting formula gives 100/180 a weight of 0.556 and 101/181 a weight of 1.116. A cluster of closely related indicators also receives several votes. Compare frozen production weights with a single equal weight per family on the same decisions, including abstentions. Keep confidence labels separate from probability estimates. See /Users/mitch/dev/solmargintrader/oracle/voting.py:81–120
4. **Flat bars can create trades, and delayed stops can reference a different entry.** On 140 constant bars, the default trigger made five round trips, losing 2.664% at 27 bp per side. Ordinary RSI stayed flat. For a nonzero trigger stop, compare the stop reference with the actual execution index under a gap and an extra delay. Also test signed composites with opposed inputs before interpreting them as consensus. See /Users/mitch/dev/solmargintrader/docs/STRATEGY-REGISTER.md:71–77

### Runtime crosswalk

| System | What it evaluates | How to interpret it |
|---|---|---|
| Oracle and ecosystem | 14 cards covering MA and EMA crosses, RSI, breakout, MACD, Bollinger reversion and breakout, Keltner, time-series momentum, stochastic, z-score, SMA regime, PPO and MA ribbon. Minute forecasts and the ten-second stream have different clocks. | Separate forecast accuracy, error versus unchanged and executable returns. The ZEC picker’s 908 groups come from 1,566 positive fee rows, a selected subset. See /Users/mitch/dev/solmargintrader/oracle/strategies.py:23–39 and /Users/mitch/dev/solmargintrader/docs/ORACLE-WINNING-STRATEGY-STREAM.md:12–26 |
| Signal Desk, Council and paper experiments | SolTUI maps 30 entries with 29 tunable. Forward horizons 1/5/10/30 minutes and paper 1/5/30 minutes. Council uses ±60 entry and opposite ±20 exit with separate confidence. | Distinct horizons, policy changes and the next observed minute matter. See /Users/mitch/dev/solmargintrader/soltui/signals.py:122, /Users/mitch/dev/solmargintrader/soltui/council.py:179–189 and /Users/mitch/dev/solmargintrader/soltui/paper_experiments.py:28 |
| Bot portfolios | Grid, DCA, SMA trend and time-series momentum in Bot Manager. Triangle availability and Council ownership differ by surface. Extension ladder exits one rung above entry. | Ladder’s 94-day holdout gained 0.83% against SOL at 21.6% with two trips. Keep passive exposure and stranded holdings visible. See /Users/mitch/dev/solmargintrader/botmanager/src/botmanager/config.py:171–183 and /Users/mitch/dev/solmargintrader/research/papers/GRID-REVIEW.md:39–50 |
| Browser Oracle and overlays | Six 1–60 minute horizons, a 22-feature binary logit and five-feature live softmax. Separate GUM marks, Sniper 30-second nonoverlapping price error and EMA, MACD, RSI, BOP, Volty, PSAR, ZigZag and z-score overlays. | Compare calibration on like-for-like outcomes. A three-way vote includes flat outcomes and has a different denominator. See /Users/mitch/dev/solmargintrader/extension/src/1000x/oracle-model.js:7–14, /Users/mitch/dev/solmargintrader/extension/src/1000x/oracle-live-model.js:2–16 and /Users/mitch/dev/solmargintrader/extension/src/1000x/sniper-forecast.js:30–80 |
| Scalp, Blitz and Sniper | 16 starting tiles. The 380 settings comprise MACD 123, EMA cross 51, PSAR 48, Supertrend 40, ROC 20, breakout 14, six groups of 12 (BOP, ZigZag, Donchian, slope, RSI, z-score), efficiency 11 and Heikin-Ashi 1. Twelve replay horizons plus 600 seconds live make 4,940 live cells. | Switching, inverse votes, shapes, crowd, Turn and Very Strong share prices. Six seeded bots, the 936-configuration search, Blitz timers and 25 Sniper hypotheses have different decision rules. Zero configurations won across all four scalp samples. See /Users/mitch/dev/solmargintrader/extension/src/1000x/scalp-experiments.js:21–71 and /Users/mitch/dev/solmargintrader/docs/JUPITER-1000X-SCALP.md:126–198 |
| Perps and ZEC | Five headline presets, 62 archived ZEC presets plus Volty. Focused five- and ten-minute screens include RSI, z-score, bands, ensembles, BOP, MACD, Volty, shape and frequency. | ZEC 25× short-only returned +6.92% over 21 days and −0.25% in the nested week using a fixed $250 target and 0.8% stop. Standalone brackets are disabled. Do not transfer the paper result. See /Users/mitch/dev/solmargintrader/research/papers/results/zec_gum_25x_5m_directions.md:11–29 and /Users/mitch/dev/solmargintrader/docs/JUPITER-ZEC-VOLTY.md:8–21 |
| Leveraged forecasts and settlement | ZEC 15-minute reversal and BTC 20-minute continuation both lost at 16 bp round trip. The joint observer, fixed/turn/target/momentum exits and synthetic auto accounts use different path and latency assumptions. | Revised payout assumptions matched 757/764 sampled settlements. Even with the forecast veto the two paper sessions lost 3.423% and 3.252% of one stake per eligible onset. Keep these exploratory. See /Users/mitch/dev/solmargintrader/docs/ORACLE-LEVERAGE.md:15–21, /Users/mitch/dev/solmargintrader/docs/ORACLE-AUTO-TRADING.md:63–95 and /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md:253–265 |

Sniper’s 25 control-A variants take a fresh strong UP only when the chosen Coinbase spot rule permits a long. Four rules have sufficient SOL inputs at five minutes, ten at one hour and seven at one day, subject to gaps and warm-up. The copies use a simulated Jupiter payoff. Neither a spot return nor a favorable spot vote proves that payoff. See /Users/mitch/dev/solmargintrader/docs/JUPITER-1000X-SCALP.md:151–184

In the seven-day perps replay, the illustrated SOL, ETH and BTC cases at 250× liquidated on 12/12, 13/13 and 14/14 exits. At 50× the five-minute ZEC example liquidated on 7/7. A nominal stop beyond the liquidation threshold cannot protect the account. See /Users/mitch/dev/solmargintrader/docs/JUPITER-PERPS-PAPER.md:52–60

The website exposes paper definitions. Portfolio display, quote-only routing, manual execution and data storage supply no additional strategy validation. The retired Aero liquidity project remains excluded from active selection. No daemon was started and no risk, forecast, strategy or trading setting changed.


### Other strategy proposals

The yield survey ranks cash-and-carry, isolated credit, pegged pools, cross-venue funding arbitrage, hedged concentrated liquidity, liquid staking and restaking, protocol staking, recursive loops and liquidation strategies. Its annualized ranges cannot be compared directly with realized wealth in these experiments. Assess basis and funding on both legs, credit with loss and withdrawal constraints, pools with adverse inventory selection and rebalancing, and staking with the underlying asset risk. The survey contains no comparable prospective execution record for those rankings. Retain these as background only. See /Users/mitch/dev/solmargintrader/profitable-crypto-strategies-analysis.md:193–209

## What the research changes about the next test

The full-suite review selected three methods from a 25-candidate map. The original 11 records comprised nine completed topics and two with missing execution evidence. Eleven other ideas scored below 3.2. The three new studies scored 4.80, 4.70 and 4.65 for dependent rule selection, sparse paired comparison and execution shortfall. Scores rank research priorities only. All 25 new atomic assertions have explicit passages in 15 distinct snapshots and passed independent review. Each assertion retains low confidence because it cites one underlying source. Several papers share authors. The methods below apply that evidence to this repository. They make no forecast of future profit.

### 1. Count the search before selecting a winner

White’s Reality Check asks whether the best model in a search has predictive superiority over a benchmark. Sullivan, Timmermann and White evaluated the full technical-rule universe they searched. Romano and Wolf’s stepwise procedure accounts for joint dependence and controls familywise error asymptotically. That qualification matters with small samples. A holdout score alone cannot recover an unrecorded trial count.

For this project, retain every variant, rejection, unscored rule and parameter generation in its original search family. Flag identical decision paths and compare distinct variants on common timestamps. When comparing many variants, resample the vector of paired net returns jointly across rules in calendar blocks and include every tried comparison in the adjustment. Reserve a later untouched cohort. Do not treat 380 related indicator settings as independent votes or give a rule tested across multiple exits the same evidentiary weight as a single prespecified comparison.

- https://www.econometricsociety.org/publications/econometrica/2000/09/01/reality-check-data-snooping
- https://ideas.repec.org/a/bla/jfinan/v54y1999i5p1647-1691.html
- https://www.econometricsociety.org/publications/econometrica/2005/07/01/stepwise-multiple-testing-formalized-data-snooping
- https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
- https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf

### 2. Measure the decisions that actually differ

Use the whole basket on one crossing as the paired event. Keep ties in the wealth comparison, and report separately how many events had unequal outcomes. The paired sign test excludes ties and discards magnitude. If exactly one nonzero difference favors a rule, a fair sign under the null gives a one-sided probability of 1/2. Even five independent wins out of five would give a two-sided probability of 2/32 = 0.0625. This illustrates resolution under a simple null. It does not establish an adequate sample size or a valid test after selection.

Common shocks and overlapping exposures can make apparently separate comparisons dependent. Group trades exposed to the same shock, preserve time ordering and check concentration by episode. A method assuming independence across clusters requires a reason to believe that assumption. Compare wealth differences directly. For a separate Sharpe comparison, Ledoit and Wolf suggest a studentized time-series bootstrap interval for the difference.

- https://www.itl.nist.gov/div898/software/dataplot/refman1/auxillar/signtest.htm
- https://arxiv.org/pdf/2205.03285
- https://ideas.repec.org/a/eee/empfin/v15y2008i5p850-859.html
- https://arch.readthedocs.io/en/latest/bootstrap/timeseries-bootstraps.html

### 3. Account for missed trades as well as expensive trades

Implementation shortfall compares paper wealth at the decision price with actual portfolio wealth. Attribute the difference to delay, execution and missed quantity. A paper experiment can estimate these effects but must label them simulated. Record venue and receipt times separately, the decision midpoint, the first available bid and ask after processing delay, executable depth at the requested size, order type, quantity, residual, commissions, financing and any missed or ambiguous outcome. Price the residual at the same terminal horizon as the benchmark.

Kraken’s level-two feed aggregates quantities by price. It cannot establish an individual order’s place in the queue by itself. Albers and coauthors found a negative relationship between maker fill likelihood and subsequent returns in their Binance Bitcoin perpetual experiment. Their continuous-quoting experiment used minimum-sized orders over one week. A fixed fill probability would lose this dependence. This finding supplies no numerical execution haircut for Jupiter, Kraken or larger orders.

- https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/trade-strategy-execution
- https://docs.kraken.com/api/docs/websocket-v2/book
- https://arxiv.org/pdf/2502.18625
- https://arxiv.org/abs/2108.09750

## Proposed decision protocol

1. **Freeze before the next cross.** Use the nine-asset definitions already tested, seven flat closes, the expanding earlier-gap comparison, all crosses, and cash. Freeze initial history, eligibility, inclusion of delistings, rebalancing, price clock and costs. Preserve the registered studies separately. This proposal creates no new trial.
2. **Measure net wealth on every event.** Use a common starting balance and clock. Capture full-size and one-tenth-size quotes on both sides. A missed entry remains cash. Keep unresolved exits visible with the existing conservative loss scenario. Record the opportunity cost of every skipped or partial trade and report the fraction of opportunities that actually differ.
3. **Set the stopping rule without looking at returns.** Predeclare the smallest net benefit that pays for incremental execution uncertainty, the drawdown budget and the decision horizon. Size the cohort for that benefit using disjoint development episodes and a conservative disagreement rate. If power cannot be supported, call the study descriptive. Do not repeatedly check for significance or count simultaneous assets as replications.
4. **Decide once on new data.** Compare paired net growth with the gap rule, all crosses and cash. Require an adjusted lower bound above the prespecified economic minimum, drawdown within budget, no unresolved execution records and a second independent cohort. If the result depends on one event, history initialization or a single price assumption, retain the simpler control. Even a pass warrants a separate execution review.

Existing prospective dates, protections and the distinction between simulated and funded results remain in force. In particular, the registered SOL study runs into December 2027. The two ZEC transfer panels in 2028 and volatility objective in 2029–32 cannot be decided from this history. See /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md:308–315

## Verification boundary

The review reproduced 68 default/filter rows and 996 daily indicator cells byte for byte, recomputed the path and crossover comparisons above, inspected the hourly table, and reproduced the original signal suite, four short panels and the signal transfer results. The opportunity suite ran 344 tests with one skip. The archived global trial chains and ZIPs were checked separately. A successful fixture, a forecast hit and a realized net trade answer different questions. The independent literature review covers methods. It does not validate the project’s simulation outputs as real trades.
