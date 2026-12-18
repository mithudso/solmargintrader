# Eight paper trading experiments

Version 1.0.0 · December 18, 2026 · Initial implementation and historical replay

**Keep all eight ideas on paper.** The only result worth a new independent test is the BTC crossover filter. It avoided five losing trades on one historical sample, but most of its selections can also be described as the biggest initial gaps above the moving average. In the more recent sample it changed no trades.

## Results after costs

Percentages are cumulative changes in starting wealth, including idle cash and final liquidation. Numbers in parentheses are completed holding periods. Each comparison starts in cash. Kraken spot prices cover both columns below. The hourly rules and their controls trade SOL alone. The daily rules hold equal weights in ETH, SOL, ZEC, ADA, BCH, DOT, LINK, LTC and XRP. BTC supplies signals only.

| Test | 2022–25 | Jan–Sep 2026 | What the comparison shows |
|---|---:|---:|---|
| 1. SOL held up during BTC round trip | −20.95% (7) | No trades | Final strength alone returned −39.14% (30) and +2.97% (4). Only one matched pair across both samples. |
| 2. BTC stayed above seven simulated averages | +106.31% (11) | +46.72% (1) | Taking all crossovers returned +58.54% (16) and +46.72% (1). |
| 3. At least five of six leaders returned | +17.69% (5) | −18.02% (3) | Zero comparable rotation events. The simple six-of-nine rule took every one of these trades. |
| 4. Second selloff did less damage | −24.90% (24) | +0.33% (3) | Using only current resilience within the same event set gave +9.62% (10) and +0.33% (3). |
| 5. Defensive exit on an hourly trend | −84.82% (225) | −53.42% (50) | Original trend returned −88.61% and −53.83%. A 5% trailing stop returned −87.38% and −61.82%. |
| 6. Exit costs at two sizes | No suitable tape | No suitable tape | Tested with fixtures. Grouped depth and isolated quote days cannot supply a continuous week of size-specific executable quotes. |
| 7. Two routes with no common pool | No suitable tape | No suitable tape | Tested with fixtures. Need a time-aligned history of route labels, every pool on each path and matching reference bids. |

**8. Spot takeover.** In the separate Binance SOLUSDT 2024 sample, 59 qualifying jumps led to 42 premium compressions. Six retained enough of the perpetual gain while spot rose. They produced +6.42% before costs and **−3.55% after costs**. The simpler momentum rule picked exactly the same six events. The retreat comparator took 21 trades and lost 4.98%. These are different event counts and exposure times. The test cannot isolate a benefit from requiring the perpetual to retain its gain.

**Combination.** Of seven SOL round-trip entries, four occurred during durable BTC holding periods and none had the required recent leadership. The later sample supplied no round-trip entries. The combination thus failed to generate any opportunity even before requiring a usable exit quote. There is no combined performance estimate. Relaxing a condition after seeing these counts would create a new experiment.

## How much confidence to place in the lead

At each BTC close crossing above its 200-day mean, replace the oldest close with that day's close seven times, one observation at a time. Skip the entire period if the projected mean ever catches up to price. Sell on the first actual close back at or below the real mean. All decisions use information known by that close.

| Sensitivity on the nine-asset basket, 2022–25 | Seven flat closes | All crossovers |
|---|---:|---:|
| Next open, 82 basis points each way | +106.31% | +58.54% |
| Before costs | +177.38% | +132.26% |
| One additional day of delay | +56.47% | +11.54% |
| 110 basis points each way | +86.49% | +39.17% |
| Omit each rule's own strongest holding period | +35.56% | +4.17% |
| Maximum drawdown at observed opens | 51.09% | 54.27% |
| Share of time invested | 56.44% | 58.49% |

All eight calibration crossings in 2021 survived the test. Matching their count therefore set the simple gap buffer to zero. In a later descriptive check, 10 of the 11 accepted 2022–25 crossings were also among the 11 largest initial percentage gaps. That rank uses hindsight, so it never generates orders. The independent contribution of the rolling average remains unresolved.

The estimated difference was +658 annual log basis points with a block interval of **−410 to +2,437** after a multiple-comparison adjustment. The sample contains just 16 distinct crossover periods and one further trade in 2026. The nine assets do not create nine independent observations per crossing. A forward comparison should keep every rejected crossover, measure size-specific fills, condition on the starting gap and track the largest missed winner.

## Event rules and competing explanations

- **Round trip.** Start on a BTC hourly decline of at least 1%. Require the first return within 0.15% of the starting level in the next six hours. SOL must finish at least 0.5% higher after losing less than half the initial BTC percentage decline. Hold 24 hours. In 2022–25, 577 of 686 starts expired, one was interrupted and 108 returned. Buying all 108 lost 88.12%. Beating this high-turnover comparator while losing to cash is weak evidence. Match on initial BTC decline, elapsed time, final SOL return and prior volatility before examining the subsequent result.
- **Leadership.** Require six of nine peers above their own 20-day averages at both endpoints three days apart. Measure the intersection. Reserve seven days from each accepted event date for both groups. The planned match uses BTC trend and 20-day BTC volatility. With no three- or four-name intersections there is no estimate of the retention effect.
- **Second decline.** Consume pairs of BTC drops of at least 1% within 24 hours. Require sizes within 0.25 percentage points. SOL must fall on the first and lose at most half as much or rise on the second. Hold 12 hours. The simpler arm requires SOL to lose less than half the current BTC decline. After matching the latest BTC and SOL returns and prior volatility, 16 pairs gave a mean difference of −0.16 percentage points in 2022–25. None matched in 2026.
- **Defensive exit.** Start long when SOL's 20-hour mean exceeds the 100-hour mean. Exit early when SOL underperforms its median return from the prior 20 BTC down hours of at least 0.5% by at least one percentage point on two successive qualifying shocks in the position. Re-enter only in a new trend. Eight of 23 early exits missed rebounds in 2022–25. No first shock pairs matched within both BTC size calipers. Gross return of +508.09% became −84.82% after approximately 448 times capital in turnover. A supplementary stop selected for similar Q4 2021 invested hours was 6.5%. It lost 90.89% and 56.65%, with different realized exposure. This control was added after observing the exposure mismatch.
- **Combination.** Require a fresh round-trip signal, an active durable BTC period and a qualifying leadership reading within the last seven completed daily decisions. Require the size-sensitive liquidity check at that exact hour. Exit on two qualifying defensive failures during the holding or on the BTC exit. No entry on a missing quote. The separate comparison omits only the liquidity check.

## Tests using timestamped market data

The quote functions take ordered UTC data frames for one market. Supply actual availability times. The caller must verify continuity and venue identity. A time written on a candle cannot establish when the observation arrived.

| Experiment | Input and decision | Comparison |
|---|---|---|
| 6. Exit curvature | At a close above the prior 24 hourly highs, compare selling one tenth of the planned size with selling the full size. Divide the price difference by midpoint. Require it at or below the 90th percentile of the preceding 168 hourly values. | Hold 24 hours. Compare all breakouts and a spread cutoff calibrated on earlier eligible breakouts to match the count. Count missing exits, skipped winners and observed exit costs. |
| 7. Pool overlap | At a new 24-hour reference bid high, wait ten seconds. Use the latest quote per label above the prior high in that window at the same sell size and currency. Require two paths with disjoint sets of known pool IDs. | Hold four hours. Give the reference and two-label controls the same delay. Separate pools can share liquidity providers. |
| 8. Premium compression | Require a perpetual gain of at least 2% in 15 minutes with rising open interest and a wider premium. At the first return to the earlier premium or below within an hour, require spot to have gained at least half the jump percentage since jump end, while the perpetual retains at least 75% of its price gain. | Hold four hours. Compare all compressions, spot momentum alone and retreat of the perpetual without sufficient spot gain. |

The execution replay samples the full-size buy and sale VWAP at specified delays with explicit fees. It reserves a common holding window even for rejected opportunities. An unfilled entry stays cash. An unpriced exit is reported separately and assigned a total loss in the conservative per-opportunity mean. Only complete size is eligible. No extrapolation from a smaller quote or partial-fill model is used.

For the Binance price screen, use five-minute spot and perpetual closes and contract open interest sampled at the start of the closing bar. Of 105,408 scheduled observations, 127 open-interest values were absent and 38 more unusable. Enter at the open five minutes after confirmation. The archive lacks receipt times. The 82 bp per side is a common stress scenario, not a claim about actual fees.

A supplementary receipt check used only the first UTC day of each month in 2023–25. It overlaps the price sample. Of 10,368 cuts, 9,317 were usable across 34 days. Compare the spot midpoint with the perpetual mark, require event and receipt ages of at most ten seconds, then test one SOL at displayed size five minutes later with a 10 bp illustrative fee per side. Three jumps led to two compressions, both retreats. No takeover qualified. A recent ticker message cannot establish the freshness of each individual field.

## Statistical and execution limits

The previously inspected periods are exploratory. Each scenario uses the same initial capital, closed bars and subsequent opens. Missing opens postpone changes while the target remains valid. Existing holdings retain their latest available mark. The main sample has 21 missing BTC hours and 23 missing SOL hours. Rebalance the nine assets equally each invested day and charge both sides of turnover. Cash earns zero. Close out at the final observed open. The delay and cost stresses each change one input at a time.

The comparison uses 20,000 draws of paired circular 28-day blocks of daily log returns, seed 287. Multiply the daily mean by 365.25 and 10,000 to report annual log basis points. Use 0.05% and 99.95% quantiles for a Bonferroni budget of 50 comparisons covering the 38 reported contrasts. Identical arms or fewer than two nonzero days have no interval. These approximate intervals do not correct for prior research, unstable regimes or the small number of independent episodes. No primary comparison or comparison to cash had a positive lower bound.

## Implementation and verification

The original definitions are in /Users/mitch/dev/solmargintrader/docs/TRADING-SIGNAL-IDEAS.md

The numerical output with inventory digests, event counts, matched diagnostics and sensitivity results is /Users/mitch/dev/solmargintrader/research/results/signal_suite.json

The quote functions and input schemas are in /Users/mitch/dev/solmargintrader/research/opportunities/market_signals.py

The full replay requires the pinned Kraken and Binance caches, the private archive and the first-day sample. The Kraken-only check omits both optional flags and explicitly lists only the sections it verified. Tests use fixtures and committed results, without network access.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -W error -m research.opportunities.signal_suite --derivatives /Users/mitch/Downloads/solmargintrader-market-archives-2026-12-16.zip --receipts /Users/mitch/Downloads/solmargintrader-historical-data-2026-12-16/microstructure/observations_5m.csv.gz --check
/Users/mitch/.venvs/solmargin-research/bin/python -W error -m unittest discover -s /Users/mitch/dev/solmargintrader/research/tests -p 'test_opportunity_*.py'
```

No order, prospective trial, runtime configuration or sealed data set was changed.
