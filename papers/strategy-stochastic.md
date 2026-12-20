# A bounce near the bottom of the range can fail

Waiting for a small upward turn before buying a depressed SOL close produced a 34.20% gain in the first period. A 54.44% loss in the next exposed how little a local turn says about the wider decline.

## How the rule detects a turn

The stochastic oscillator locates the close between the lowest low and highest high of the last 14 days. A reading below 20 places it in the bottom fifth of that price range. The strategy also requires the reading to exceed its own three-day average. Once invested, it waits for a reading above 80 to sell.

## Why the range can mislead

As old highs drop out of the calculation, a smaller rebound can reach the upper fifth of a much lower range. A successful exit signal can therefore coexist with a sale below the entry price. The first gain also disappeared when a market filter excluded uncertain days. A test of the extra confirmation would compare the same oversold episodes with and without the requirement to rise above the three-day average.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +34.20% | 23.11% | 12 | −13.52% | −14.67% |
| Dec 29, 2025 – Nov 26, 2026 | −54.44% | 55.72% | 10 | −54.44% | −54.44% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
