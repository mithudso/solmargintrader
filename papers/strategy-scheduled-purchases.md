# Why ten scheduled purchases became 65 fills

Gradually increasing exposure softened two declines in SOL. The simulation adjusted a share of account wealth each day, so its result cannot tell a saver what ten equal cash purchases would have earned.

## A schedule measured in percentages

The target starts at one tenth of the account and rises by another tenth every seven days until it reaches 100%. The account already has the cash available. When SOL falls between scheduled increases, the investment can fall below its current target share. Restoring that share takes another purchase. When SOL rises, the same process can sell a little.

## The comparison a saver would need

A lump sum held through the same periods lost 47.72% and 42.70%. Delaying full exposure reduced both losses. A rising market could instead make those days in cash expensive. To isolate the effect of timing, a second test would spend equal dollar amounts on the same dates, leave each purchase untouched, and value the remaining cash consistently. Matching the dates when money actually became available would matter for a household saving from income.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −17.47% | 51.74% | 65 | −17.47% | −17.47% |
| Dec 29, 2025 – Nov 26, 2026 | −33.52% | 43.65% | 65 | −33.37% | −33.37% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
