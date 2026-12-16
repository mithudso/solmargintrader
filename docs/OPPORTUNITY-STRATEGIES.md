# Paper trading guide for 25 strategy hypotheses

Version 1.0.0 · Initial mapping of the proposed strategies to their executable paper rules, required inputs and tests that could invalidate them.

Start with the **comparison** in each entry. It describes the result that would argue against the idea. Freeze the comparison before examining new data. Each prior study refers to work available at revision `eb07dd1`. A study of a related rule supplies a benchmark or a warning. It cannot establish the performance of the rule implemented here.

## Reading a decision

- The rules below are specific implementations of broader proposals. Their numerical thresholds are research choices. Each heading gives the permitted **source bar duration**. The same 20-bar window covers 20 hours on hourly candles and 20 days on daily candles. Longer bars cannot reveal a shorter intrabar path.
- Supply consecutive UTC bars with positive open, high, low and close prices and positive base volume for executable replays. Split histories at gaps. Align each extra observation to when it was first knowable. A timestamp assigned retroactively to an announcement or a revised index membership can introduce future information.
- The paper rules use completed bars and default to the next open for simulated fills. A value of 1 requests exposure and 0 requests cash. A missing decision means insufficient inputs, an unsupported cadence or warm-up. The directional replay lets exposure expire on a missing decision. Report those gaps separately from genuine cash signals.
- Most targets last only while their conditions hold. The exposure function scales strategies 15 and 25. Strategies 18 and 24 require separate accounting for both legs. No rule here places an order.
- Unless otherwise specified, **relative volume** divides the current volume by the prior 20-bar median. An unusually high or low **z-score** measures distance from the previous window mean in standard deviations. The moving average is the mean of 20 closes and its slope is its five-bar percentage change. The entry rules use a simple 14-bar average of true range (ATR). A volume-weighted average of closing prices approximates volume-weighted average price (VWAP).
- For an actionable comparison include turnover, buy and sell costs, delay, idle capital and open inventory. An unavailable input prevents a conclusion. A failed comparison provides evidence against that particular rule and horizon.

The rule names, duration limits and data units are in `/Users/mitch/dev/solmargintrader/research/opportunities/signals.py:1–90`. The same module defines the shared measurements at lines 143–195 and maps binary signals to exposures at lines 642–752. Directional execution and exit behavior are in `/Users/mitch/dev/solmargintrader/research/opportunities/replay.py:104–248`.

## 1. Market regime switching · 1 hour to 1 day

Classify each bar using trend strength (ADX), moving-average slope, directional efficiency, volatility and volume. Two consecutive matching labels confirm favorable regimes. Panic, distribution and strong downtrends block exposure immediately. Take momentum in strong uptrends or expansion, a recovering dip in weak uptrends, or a close more than one standard deviation below its recent mean in a sideways market. A break above the prior 12-bar high after compression can qualify during a transition, even when the new label is uncertain.

Breadth and liquidation data add confirmation when supplied. Without breadth, the distribution test cannot fire. Without liquidations, panic uses price and volume alone. Compare switching against each fixed rule and an exposure-matched cash mix. Reject the switching explanation if simply trading less accounts for the improvement.

**Prior study.** The SOL Hurst switch ranked first of 25 on daily bars and 23rd on hourly bars by median path Sharpe. The periods differed, so this comparison cannot isolate cadence. `/Users/mitch/dev/solmargintrader/backtester/strategy_cards/hurst_regime_test.md:145–170`

## 2. Volatility compression breakout · 15 minutes to 4 hours

The prior bandwidth and normalized ATR ranks must fall below 15% and 25%. The preceding 12-bar range must fit within five prior ATRs. Enter on a close above the range with relative volume above two and a positive 20-bar BTC return. Require synchronized `btc_close`. The signal lasts up to 12 bars per trigger and can end earlier on a failed breakout, a two-ATR retreat from the five-close high or negative three-bar momentum.

**Comparison.** Remove compression alone and keep the same volume, BTC and exit conditions. Reject added value if false breaks and net losses persist. An earlier medium-horizon Bollinger breakout lost 34.9% on one test split, but its squeeze filter was disabled and the median across multiple paths was positive. `/Users/mitch/dev/solmargintrader/backtester/strategy_cards/bb_breakout.md:50–53,75,116–137`

## 3. Liquidation exhaustion reversal · 1 minute to 1 hour

Require a loss greater than two prior standard deviations, forced long sales above the prior 60-bar 95th percentile, a drop in open interest greater than 3% and net aggressive selling. Within three bars, selling must continue with lower absolute return per estimated dollar traded. In the next three bars, require a positive return, net aggressive buying and a close above the 12-bar VWAP. Supply `liquidation_usd`, `open_interest` in dollars and buyer-initiated `buy_volume` in base units. Only a spot flow feed can test the original spot-buying condition.

**Comparison.** Match equally large declines with and without the full three-stage sequence. A sweep of estimated liquidation levels cannot substitute for recorded sales. The earlier cluster proposal required position data and warned that financing changes the levels. `/Users/mitch/dev/solmargintrader/research/papers/strategy_research/liquidation_cascade_proximity.md:22–42`

## 4. BTC-to-altcoin lead-lag · 1 minute to 1 hour

Estimate the follower's sensitivity to `btc_close` returns on the previous 60 bars. Require positive sensitivity, a positive leader move above 1.5 standard deviations and a follower residual below −1.5 standard deviations. Both standardizations use 30 prior bars. If provided, a negative `event_score` blocks the trade. The network helper can compare other ordered leader and follower pairs on one clock.

**Comparison.** Match similar leader jumps without a lag and repeat after delaying fills. A separate 24-hour oracle study saw the BTC lead hit rate fall from 59.6% to 55.0% after two seconds. All six pricing scenarios for the BTC signal had negative mean modeled payouts. That seconds-scale result warns about latency. `/Users/mitch/dev/solmargintrader/research/papers/BLITZ-15S.md:193–209`

## 5. Relative strength rotation · 4 hours to 1 day

The single-asset rule needs `strength_rank` of 1–3 and `breadth` above 50%. The panel implementation averages cross-sectional ranks for one-, seven- and 30-day momentum, weekly BTC-relative strength, risk-adjusted monthly momentum, turnover growth, turnover level and distance from a recent high. Above 50% participation, select the strongest assets with equal or inverse-volatility weights. Compare one, three and five holdings. At or below 50%, hold cash. The panel needs explicit historical `eligible` flags, prices, volumes and consistent BTC data. Use bar sizes that divide one day exactly.

**Comparison.** Test against equal weights on the same eligible universe after rebalancing and delisting costs. A fixed four-asset illustration cannot resolve survivor bias. Earlier strength rotation failed the deflated Sharpe check on both universes and trailed holding ZEC. `/Users/mitch/dev/solmargintrader/research/papers/RATIO-ROTATION.md:245–252`

## 6. Funding rate exhaustion · 1 to 8 hours

Look for negative `funding_rate` in the bottom decile of the preceding 60 bars with rising dollar `open_interest` and falling prices over three bars. Within a five-bar window including the current bar, require a reading of that buildup plus current increases in funding and price and a decline in open interest. The implemented trade is the long recovery side of the crowding hypothesis.

**Comparison.** Test whether the funding condition improves a price-and-open-interest recovery alone. Use a signed eight-hour rate known at decision time. The earlier custody model charged both sides a nonnegative borrowing fee, which cannot identify short crowding through a negative rate. `/Users/mitch/dev/solmargintrader/research/papers/strategy_research/funding_utilization_extremes.md:26–44`

## 7. Failed breakout reversal · 5 minutes to 4 hours

A bar must pierce the prior day's rolling low and close back above it with relative volume above 1.5. The next bar must test within half an ATR above that support, close up and avoid a failed high. The spot rule takes only the long side. A separate diagnostic mirrors the logic for shorts and needs its own financing and collateral assumptions.

**Comparison.** Compare the retest against buying the first recovery, charging both sides. In a related sweep of the strongest 2% of liquidity-sweep calls, none of ten assets had a positive test return at holds of one, four or 24 hours. `/Users/mitch/dev/solmargintrader/research/papers/COMPOUND-FRONTIER.md:39–43,69–71`

## 8. Statistical mean reversion · 1 hour to 1 day

Fit a first-order autoregression on 90 prior pairs of log prices. Require persistence between zero and one, a lagged-level slope statistic below −2.9 and low directional efficiency. Enter as price crosses below −1.5 estimated equilibrium standard deviations. Exit on recovery to equilibrium, instability, excessive trend efficiency or expiry at twice the estimated half-life. A separate variant uses a BTC-adjusted spread with a lagged 60-bar hedge ratio. The stability screen alone cannot prove stationarity.

**Comparison.** Remove the largest winners and repeat on other assets and regimes. In an earlier daily SOL cash proxy, two of ten trades accounted for more than the entire gain. The other eight lost $331.14 at their original sizes. `/Users/mitch/dev/solmargintrader/docs/CASH-COMPARISON.md:46–50` A separate test of the strongest 2% of Ornstein–Uhlenbeck (OU) reversion signals had negative median returns across ten coins at all three holding periods. `/Users/mitch/dev/solmargintrader/research/papers/COMPOUND-FRONTIER.md:39–43,72–74`

## 9. Volume absorption · 1 to 15 minutes

Use buyer-initiated `buy_volume` and observed `bid_refill` in base units. On a flat or falling bar, require negative signed flow below its prior 40-bar tenth percentile, impact below its prior 40-bar lower quartile and replenishment above its prior 20-bar median. A positive next bar confirms the candidate. Impact divides absolute return by estimated dollar volume, the product of close and volume. This version uses replenishment directly and omits the proposed cumulative-volume divergence test.

**Comparison.** Test heavy selling with and without refill and impact filters. Price bars alone cannot distinguish passive replenishment from low activity. Following taker imbalance directly lost under the earlier five-coin Blitz payout model at both tested delays. That study tested following flow, while this rule looks for an interrupted decline. `/Users/mitch/dev/solmargintrader/research/papers/BLITZ-15S.md:113–128`

## 10. Momentum pullback · 5 minutes to 4 hours

The original overview began at 15 minutes. This version accepts five-minute bars for the proposed buying confirmation. Require a positive slope in the prior completed day's 50-day exponential average, a four-hour high rising by more than any fall in the low, a recent declining price and volume window, stabilizing lows and a recovery above the 12-bar VWAP with above-median volume. The shorter windows approximate one hour and 15 minutes in whole source bars. On coarse bars the shortest observable period is one bar.

**Comparison.** Compare with the same trend filter alone and with immediate breakout entry. A separate Fibonacci retracement smoke test lost 44.81% in training and 23.27% in testing. Higher-timeframe trend alone had positive median test returns in a different ten-asset study. Neither study isolates the new pullback trigger. `/Users/mitch/dev/solmargintrader/backtester/strategy_cards/fib_retracement.md:61–63` and `/Users/mitch/dev/solmargintrader/research/papers/COMPOUND-FRONTIER.md:39–50`

## 11. Spot-perpetual divergence · 1 minute to 1 hour

With synchronized `spot_close` and `perp_close`, standardize the perpetual premium against 40 prior bars. Select a long exposure in the replayed asset when the premium falls below −1.5 standard deviations, spot rises and the perpetual lags. This directional rule assumes that the spot move persists. The premium could also normalize through a fall in spot.

**Comparison.** Measure against all rising spot bars and identify which leg closed the gap. Using the same perpetual candles to proxy both accounts, as in the earlier cash comparison, cannot test this divergence. `/Users/mitch/dev/solmargintrader/docs/CASH-COMPARISON.md:7–9`

## 12. Cross-exchange price discovery · 1 second to 5 minutes

The candidate venue must be rising and its log price relative to the local asset must exceed the prior 40-bar mean by more than two standard deviations. Use synchronized `venue_close` in matched units. The directional replay buys locally. It assumes no simultaneous sale on the other venue.

**Comparison.** Delay the leader feed and replay against executable local quotes. In one capture a Coinbase top-of-book move predicted the next three seconds of the oracle with 62.0% accuracy, falling to 53.6% after a two-second wait. That oracle comparison cannot establish synchronized two-exchange fills. `/Users/mitch/dev/solmargintrader/research/papers/SCALP-1S-STUDY.md:23`

## 13. Liquidity vacuum breakout · 1 second to 15 minutes

Measure `ask_depth` as the dollar value of offers within ten basis points. Require a close above the previous 20 highs, depth below its prior 40-bar twentieth percentile and `spread_bps` no wider than its prior 20-bar median. A thin offer may ease an upward move or make entry prohibitively expensive.

**Comparison.** Charge the cost of consuming actual depth at each order size and compare with an ordinary breakout. A related ZEC diagnostic covered only 55 eligible decisions from a previously examined Coinbase day. It cannot establish Jupiter fills. `/Users/mitch/dev/solmargintrader/research/papers/EXIT50-REVERSAL.md:140–144`

## 14. Correlation breakdown · 15 minutes to 4 hours

Require a prior 40-bar return correlation above 0.6, a current log price ratio more than two standard deviations below its 40-bar history and a rising `peer_close`. The rule buys the laggard alone. It screens for a ratio dislocation after high correlation, without requiring the measured correlation itself to fall.

**Comparison.** Compare catch-up against an unconditioned dip and track persistent breaks separately. A related top-2% pairs-spread test produced median returns of −44.2%, −42.3% and −38.5% across ten assets for one-, four- and 24-hour holds. `/Users/mitch/dev/solmargintrader/research/papers/COMPOUND-FRONTIER.md:39–43,78–80`

## 15. Volatility-adjusted trend following · 4 hours to 1 day

Buy above a rising average when the 20-bar return standard deviation stays below its previous 60-bar 90th percentile. Scale exposure toward 30% annualized volatility using the actual interval and a 365-day year. Cap exposure at 100%. A volatility estimate close to zero does not justify leverage.

**Comparison.** Hold the trend rule fixed and test whether tail risk improves enough to cover resizing costs. A corrected hourly SOL study showed a median 22.6% return against 25.9% for the simple gate. The fraction of positive paths improved from 67% to 76% at about 6.7 times as many trades. It covered one rising period. `/Users/mitch/dev/solmargintrader/backtester/strategy_cards/voltarget.md:115–134`

## 16. Market breadth divergence · 1 hour to 1 day

Require BTC to decline over five bars while `breadth` increases by more than ten percentage points and exceeds 50%. Supply point-in-time participation and aligned `btc_close`. The panel helper computes participation on four-hour to daily bars that divide a day. Finer feeds require their own observed breadth.

**Comparison.** Compare against falling BTC alone, then repeat with delisted and illiquid members retained in the original denominator where appropriate. An earlier Coinbase study had complete 116-day 15-minute histories for only 17 of 50 directional assets. Its survivor panel cannot validate a broad-market signal. `/Users/mitch/dev/solmargintrader/research/papers/COINBASE50-GRID-CYCLES.md:3–11`

## 17. Anchored VWAP recovery · 5 minutes to 1 day

The implementation extends the proposed four-hour upper limit to daily bars. Buy when the close crosses above the cumulative volume-weighted close. If supplied, `anchor` equals 1 at an event and 0 otherwise. Missing flags invalidate that sequence until a new explicit anchor. Without this column the first observation and each low at or below the prior 20-bar minimum start a new sequence. A bar-close average cannot recover individual trade prices.

**Comparison.** Test automatic anchors against prespecified event anchors and ordinary rolling VWAP. Avoid choosing the most attractive historical low after seeing the recovery. The earlier anchored VWAP card defines an indicator only. `/Users/mitch/dev/solmargintrader/research/papers/strategy_research/tv_builtin_anchored_vwap.md:25–34` In a different VWAP reversion test, none of ten assets had positive test returns at any of the three holding periods. That test did not isolate anchor selection. `/Users/mitch/dev/solmargintrader/research/papers/COMPOUND-FRONTIER.md:39–43,66–68`

## 18. Funding and basis capture · 8 hours to 30 days

Require a positive perpetual premium and one expected eight-hour funding payment on the short leg large enough to exceed package costs and borrowing, measured against gross opening exposure. Supply `spot_close`, `perp_close`, `funding_rate`, `roundtrip_cost` and `borrow_cost`. The paper package buys one spot unit and shorts one linear perpetual at the next `spot_open` and `perp_open`. Close both at the end of that bar and credit only signed `realized_funding` actually earned over the interval. A longer interval does not multiply the forecast.

**Comparison.** Include both legs, spread widening, financing and missed fills. The model omits intrabar liquidation and collateral constraints. A prior rotation study explained why signed settlements and two-sided borrow charges answer different questions. `/Users/mitch/dev/solmargintrader/research/papers/RATIO-ROTATION.md:226–243`

## 19. Weekend liquidity reversal · 15 minutes to 4 hours

On a UTC Saturday or Sunday bar, require the previous close below −2 standard deviations of the prior 20 closes and previous relative volume under 0.8. Enter on a positive current return. Volume serves as the liquidity proxy. The rule does not observe order-book depth.

**Comparison.** Match low-volume weekday declines of similar size and stress weekend spreads. In a separate 300-test time-of-day family, volatility and volume had adjusted results but no directional test survived. The clock study did not isolate weekends. `/Users/mitch/dev/solmargintrader/research/papers/COINBASE50-GRID-CYCLES.md:9`

## 20. Event-driven momentum · 1 minute to 1 day

Require a verified `event_score` above 0.5 on a scale from −1 to 1, positive current return and relative volume over 1.5. Reserve zero for confirmed absence of an event. A missing news feed supplies no score. Label events at first availability and keep the labeling independent of subsequent price changes.

**Comparison.** Compare against equivalent price and volume moves without news, delaying entry to the observed delivery time. In 61 reviewed coin/article events the mean one-hour market-relative response was +0.006 percentage points with a pointwise 95% interval of −0.065 to +0.084. The 43 archive-sourced timestamps had a median first-seen delay of 40.31 minutes. No directional sentiment was inferred there. `/Users/mitch/dev/solmargintrader/research/papers/NEWS-EVENT-STUDY.md:8–12,31–51`

## 21. Token unlock pressure · 1 to 30 days

Hold a rising-average asset only while known unlocks over the next seven days total less than 1% of circulating supply. Supply `unlock_fraction` from archived schedules and supply estimates available at the decision time. This is a long-entry filter. It does not sell short into unlocks. A bar longer than the event window can miss schedule changes.

**Comparison.** Measure foregone gains as well as avoided losses against the same trend rule without exclusions. A reconstructed calendar using later revisions invalidates the test. The earlier event specification identifies the timing problem and contains no unlock-specific performance result. `/Users/mitch/dev/solmargintrader/research/papers/strategy_research/event_driven.md:5–13,35–39`

## 22. Stablecoin flow momentum · 4 hours to 1 day

Enter on a positive price change when net exchange inflow in dollars, `stablecoin_flow`, exceeds its previous 30-bar mean by more than one standard deviation. The score treats unusual inflow relative to recent history as informative. It can qualify when the absolute flow is still negative.

**Comparison.** Remove known internal and bridge transfers and apply wallet labels as they existed then. Reject the interpretation if custodial reshuffling explains the result. The local flow proposal documents incomplete wallet coverage and attribution risk. `/Users/mitch/dev/solmargintrader/research/papers/strategy_research/exchange_net_flow.md:25–44`

## 23. Sector rotation · 4 hours to 1 day

The single-asset rule selects `sector_rank` of 1 or 2 when `breadth` exceeds 50%. For portfolio tests, `rotation_weights` with sector grouping ranks sectors by the mean strength score of eligible members. Set `top=2` to match the single-asset screen. Divide capital equally among selected sectors, then equally or by inverse volatility within each one. Require dated `sector` labels and the membership panel from strategy 5.

**Comparison.** Compare with asset-level rotation, keeping the candidate universe and costs fixed. Today's sector labels create hindsight bias. The older reference describes an ETF indicator without a measured crypto portfolio. `/Users/mitch/dev/solmargintrader/research/papers/strategy_research/tv_7jm5ebze_yelober_sector_rotation_detector.md:12–13,23–37`

## 24. Options volatility divergence · 1 to 30 days

The implemented direction **buys volatility** when annualized 20-bar log-return volatility exceeds 1.2 times positive annual `implied_vol`. Buy a straddle at `straddle_ask_open`, hedge its initial `straddle_delta_open` with the opposite spot exposure, then sell the identical contract at `straddle_bid_close`. Require matched `spot_open`, `spot_close`, `roundtrip_cost` excluding the already quoted option spread and `borrow_cost`. The hedge remains fixed within the bar.

**Comparison.** Use tradable quotes and match expiry and strike throughout the interval. A high trailing volatility reading can precede calm trading and premium loss. The earlier proposal considered selling expensive implied volatility, the opposite direction. Its rationale cannot establish the long-straddle outcome. `/Users/mitch/dev/solmargintrader/research/papers/strategy_research/implied_vs_realised_vol.md:23–43`

## 25. Adaptive grid trading · 5 minutes to 4 hours

Use a three-step inventory target when 20-bar directional efficiency is below 0.3 and ADX below 20. Each whole ATR below the average adds one-third of capital up to full exposure. The replay adjusts at a subsequent open. It never credits a resting limit fill merely because the candle touched a price.

**Comparison.** Mark unsold inventory and compare with cash, exposure-matched holding and a fixed staircase. A fixed-step SOL staircase lost 38.9% on 100 test trades in the medium setting across one adverse regime transition. `/Users/mitch/dev/solmargintrader/backtester/strategy_cards/grid.md:68–83` A different static resting ladder earned 32.10% versus 88.10% for holding SOL. It spent 93.1% of closes outside its bounds and lost 34.92% in its worst independent period. These outcomes explain the need to measure idle cash and inventory. `/Users/mitch/dev/solmargintrader/research/papers/GRID-REVIEW.md:7–33`

## Eight additional diagnostics

The first seven are available at decision time only when their inputs are known. The eighth describes realized outcomes and must stay out of the entry feature set. Composite factors use equal weights after clipping to the unit interval. The opportunity-to-cost ratio has no such bound. None of the scores is a probability of profit.

| Diagnostic | Measurement | Inputs beyond the asset's own bars |
|---|---|---|
| Trend quality | Efficiency, trend fit, relative volume, participation, distance from highs and volatility stability | `breadth` |
| Selling exhaustion | Heavy selling with low impact, falling open interest, liquidations, lower wick, replenishment and rebound | `buy_volume`, `open_interest`, `liquidation_usd`, `bid_refill` |
| Breakout quality | Compression history, distance above range, volume, closing location, thin offers and BTC confirmation | `ask_depth`, `btc_close` |
| Crowding | Funding, open-interest growth, premium, price acceleration and forced sales relative to open interest | `funding_rate`, `open_interest`, `spot_close`, `perp_close`, `liquidation_usd` |
| Participation | Mean share above 20- and 50-day averages, at a new weekly high, ahead of BTC, growing turnover and positive daily return | Supplied `breadth` or synchronized `eligible`, close, volume and `btc_close` panel |
| Opportunity to cost | Estimated gross edge divided by positive round-trip friction in matching units and over the same horizon | Walk-forward `expected_edge` and `roundtrip_cost` |
| Disagreement | One minus the absolute mean of six signed votes. Correlated votes can still agree by construction | `breadth`, `buy_volume`, `funding_rate`, `btc_close` |
| Signal expiration | Net change from next open to realization close at 1, 5, 15 and 30 minutes, 1 and 4 hours and 1 day where the bars divide the horizon | Aligned entry flags and `roundtrip_cost` known at decision time |

The score and outcome definitions are in `/Users/mitch/dev/solmargintrader/research/opportunities/signals.py:253–339`. The same module implements the hedged accounting at lines 755–787 and the panel logic at lines 790–919. For the derivative archive study, the previous settlement substitutes for an unknown next funding quote, and an hourly mark approximates the settlement price. Keep this proxy separate from any claim about realized execution. `/Users/mitch/dev/solmargintrader/research/opportunities/derivative_trial.py:1–13`
