# A 20-day high and the cost of being one day late

A simple SOL breakout produced a gain in one period and a loss in the next. Avoiding certain market conditions made both returns positive until a one-day delay erased the smaller gain.

## Two thresholds set before the close

The entry requires a close above the highest high of the previous 20 days. The exit requires a close below the lowest low of the previous ten. Both ranges exclude the current day. Including today’s high in the comparison would make a close above it impossible.

## A narrow margin for execution

The historical filter skipped sideways markets in the first period and weak uptrends in the second. That left four and nine completed trades respectively. Executing at the second open after a signal changed filtered returns to +4.33% and −4.91%. In a separate test, doubling trading charges alone changed them to +8.43% and −3.06%. Either change erased the later gain. A comparison using actual executable quotes would matter more here than another confirmation indicator.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +20.25% | 31.42% | 6 | +10.79% | +10.79% |
| Dec 29, 2025 – Nov 26, 2026 | −8.98% | 21.30% | 10 | +1.77% | −4.93% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
