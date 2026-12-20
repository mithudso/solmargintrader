# A discount to recent trading prices can get wider

Buying SOL at a 2% discount to a rolling volume-weighted price lost money in both historical periods. In the second, the account lost more than half its starting capital even before adding a market filter.

## Which trades set the reference price

The calculation averages each day’s high, low and close to get one representative price. It then weights those daily prices by reported volume over 20 days. The rule buys below 98% of that reference and sells on a recovery to it. This approximation cannot reveal how much trading actually took place at each price within a day.

## What happens when a busy day rolls off

A high-volume day can dominate the reference until it drops out of the window. The benchmark can then move toward the latest close even without a recovery in the investor’s holding. Skipping uncertain days in the first period deepened the loss from 12.38% to 46.79%. Before treating the discount as a bargain, the signal would need comparison with transaction-level prices and a record of the spread available at each decision.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −12.38% | 32.58% | 26 | −46.79% | −52.17% |
| Dec 29, 2025 – Nov 26, 2026 | −51.32% | 52.68% | 24 | −54.65% | −53.58% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
