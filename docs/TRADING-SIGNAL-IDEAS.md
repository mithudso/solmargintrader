# Eight trading ideas to test on paper

Version 1.0.0 · December 17, 2026 · Initial brainstorm

**Start with the BTC round trip.** BTC can end a session exactly where it began while SOL keeps a gain. The order of the moves may tell us whether SOL held up during weakness or merely followed the last bounce. This gives us a way to challenge a familiar relative strength signal using just hourly closes.

These are untested variations. The numbers below are starting rules chosen for clarity. The ranking weighs data needs and how easily a simpler explanation can be tested. No historical return is attributed to any of the eight ideas.

## Three experiments with ordinary closes

### 1. What did SOL keep when BTC came back?

Use synchronized hourly closes. Start at the first BTC hourly drop of at least 1%. Mark the BTC and SOL closes immediately before the drop. Take the first subsequent hourly close within 0.15% of the BTC starting price, expiring after six hours. Skip new starts until the event expires or its 24-hour evaluation window ends, even for rejected trades.

- At that return, require SOL to be at least 0.5% above its start and to have fallen by less than half the BTC percentage loss in the initial hour. Buy SOL on paper at the next available ask and exit after 24 hours.
- **Worked example** using normalized prices. BTC goes 100 → 98 → 100. SOL goes 100 → 99.4 → 101. The first leg cost SOL 0.6% against BTC's 2%, so SOL qualifies. A second SOL path of 100 → 97 → 101 has identical final strength but fails.
- **Control** for final SOL gain, BTC drop, elapsed time and prior volatility. Compare those two types of paths and an unconditional buy after a completed BTC round trip. If initial resilience adds nothing beyond final strength, discard it. Report how many shocks never returned. The decision is only available after the return.

### 2. Could a flat price cancel the BTC buy signal?

At the first daily BTC close above its 200-day simple moving average after a close at or below it, make a copy of the trailing 200 closes. Drop the oldest value and append today's price, seven times. Record the smallest gap between today's price and the seven simulated averages.

- If the gap ever reaches zero or turns negative, skip that entire BTC holding period in the paper variant. Otherwise buy the same equal-weight non-BTC basket as the control and exit when BTC closes at or below its actual average. Use next available fills for both decisions.
- For example, with BTC at 100 and its mean at 99.8, replacing seven old closes of 90 with 100 moves the mean to 100.15. The signal can reverse with zero price loss. This is a sensitivity check using known data.
- **Control** against taking every crossover and against a plain entry buffer with similar participation calibrated on earlier data. Compare missed upside as well as avoided whipsaws. Drop the idea if the current gap alone explains the result.

### 3. Are the same coins still leading?

Fix the panel in advance at ETH, SOL, ZEC, ADA, BCH, DOT, LINK, LTC and XRP. Skip incomplete dates. Each day form the set closing above its own 20-day average. Count how many members from three days ago remain in today's set. Six above then and six above now can mean three to six returning names.

- When both counts are six, test buying the equal-weight nine-coin basket for seven days if at least five names stayed. Take the first eligible date and wait seven days before resampling either group.
- **Control** against three or four returning names at the same counts, matching BTC trend and market volatility. If turnover performs better, the proposed persistence signal fails. Treat a rotation strategy as a new hypothesis. If comparable dates are rare, report insufficient evidence.

## Two ideas for entries and exits

| Idea | Measurement and paper decision | What could explain it away? |
|---|---|---|
| 4. A second selloff does less damage | On the second BTC hourly fall of at least 1% within 24 hours, require the two drop sizes to be within 0.25 percentage points. SOL lost ground on the first and now loses at most half as much or rises. Buy SOL after that second close for 12 hours. | Compare with matching only the latest BTC and SOL returns and prior volatility. If the first shock adds nothing, use the simpler rule. |
| 5. Sell when protection disappears | During an existing paper SOL trend trade, measure the median SOL return in the prior 20 BTC down hours of 0.5% or more. Exit early if SOL underperforms that median by at least one percentage point on two successive qualifying shocks. No re-entry until a fresh trend trade. | Bigger BTC falls could do this mechanically. Compare within similar BTC shock sizes, against a trailing stop at similar exposure, and against the original exit. Count rebounds forgone. |

## Three ideas that need timestamped market data

These require fresh observations or an archive with receipt times. Candle closes cannot supply these inputs.

| Idea | Measurement and paper decision | Decisive comparison |
|---|---|---|
| 6. Can the whole position get out? | At a SOL breakout above the prior 24 hourly highs, price a hypothetical sale at the planned quantity and at one tenth of it. Track the extra percentage discount for the larger sale versus the prevailing midpoint. Skip the entry if that gap exceeds its trailing seven-day 90th percentile. Hold accepted trades 24 hours. | Compare to a spread-only filter with the same skip rate. Measure actual exit costs and skipped winners. A steep bid curve now may recover before exit. |
| 7. Do separate pools agree? | For a new 24-hour SOL high, count confirming on-chain routes that share no underlying pools. Require two pool-disjoint routes above the prior 24-hour high of a common reference bid at the same sell size and in the same quote currency within ten seconds. Enter after confirmation for four hours. | Compare with two route labels at the same delay and size. Shared pools can duplicate a quote. Unknown pool identity means abstain. Distinct pools can still share market makers. |
| 8. Does spot take over from leverage? | After a perpetual price jumps 2% in 15 minutes with rising open interest, wait up to one hour for its premium over spot to return to the pre-jump level or below. Buy spot for four hours only if spot rose by at least half the original perp percentage jump since the jump ended and the perp retained at least three quarters of its gain. | Compare to the same premium compression driven by a perp retreat, and to spot momentum alone at the same decision time. Check whether any move remains after confirmation. |

## How to tell whether an idea earns its complexity

1. Freeze the universe, venue, input arrival times, thresholds, position size, independent event rule and primary comparison before scoring. Log every variant. Treat previously inspected periods as exploratory. Leave sealed trials alone.
2. Use closed bars and only data received by the decision. Simulate long spot or cash. Execute after measured delay at size on the ask for buys and bid for sales. Include fees and impact once. Keep partial fills, missed trades and missing observations visible. A next-bar price proxy can screen an idea but cannot establish fill quality.
3. Score paired net portfolio returns on the same capital and calendar, including idle cash. Also show trade count, turnover, drawdown, time invested and the largest missed winner. Compare with cash. Group related events across assets, resample time blocks, account for multiple comparisons and repeat without the strongest episode. Reserve fresh observations for confirmation.
4. Prioritize ideas 1 and 2 separately. Idea 1 tests path information across shorter events. Idea 2 diagnoses a specific daily rule with few independent observations. The prior Kraken study had only 16 BTC holding periods in 2022–25. Omitting the most influential one changed the added basket's cumulative result from +17.15% to −27.35%. A filter that simply gets lucky on that episode deserves no promotion.

## Project context

- /Users/mitch/dev/solmargintrader/docs/BTC-FILTER.md lines 56–65 and 75–100 cover episode sensitivity, delays and peer confirmation.
- /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-STRATEGIES.md lines 170–180 describe the existing participation and breakout diagnostics.
