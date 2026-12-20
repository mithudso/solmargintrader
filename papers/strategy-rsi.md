# How long can SOL stay oversold?

Buying when the Relative Strength Index fell below 30 lost money in both historical windows. Even a recovery strong enough to trigger a sale could leave the purchase underwater.

## What a recovery above 50 means

Wilder’s 14-day Relative Strength Index (RSI) compares smoothed gains with smoothed losses. The rule enters below 30 and waits for a reading above 50 to exit. Crossing that midpoint means recent smoothed gains now outweigh recent smoothed losses. It says nothing about whether SOL has recovered to the purchase price. A modest bounce after a prolonged decline can satisfy the condition.

## Few chances to recover

The initial simulations completed just two and three round trips. Allowing the calculation to see earlier prices changed the first period from a large loss to a small gain. The second period still lost over a third. A useful next measurement would track the largest decline while each position remained open and the time until the exit signal. Those figures would show what waiting for the midpoint cost on individual trades.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −40.93% | 43.46% | 4 | −40.93% | +0.61% |
| Dec 29, 2025 – Nov 26, 2026 | −33.21% | 37.24% | 6 | −33.21% | −36.22% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
