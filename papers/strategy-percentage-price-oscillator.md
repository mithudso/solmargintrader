# Does measuring a moving-average gap in percent change the trade?

A percentage version of MACD lost 44.50% in the first SOL period and gained 39.60% in the second. Expressing the signal in comparable units across price levels changed a few decisions without resolving the sharp reversal in returns.

## Why the denominator matters

The percentage price oscillator subtracts a 26-day exponential moving average from a 12-day one and divides the gap by the slower average. A two-dollar gap means 2% when the slower average is 100 and 1% when it is 200. The rule holds SOL when the percentage exceeds its own nine-day exponential average.

## What changed on the same dates

Conventional MACD uses the gap in dollars and earned −37.01% and +41.89% over these periods. Its first run took 28 fills compared with 32 for the percentage version. Both recorded 14 in the second. Scaling each day’s gap before smoothing can shift a crossing even though both rules use identical closing prices. A fair test of comparability would apply frozen settings to other price levels and assets while keeping execution costs consistent.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −44.50% | 55.26% | 32 | −44.50% | −54.53% |
| Dec 29, 2025 – Nov 26, 2026 | +39.60% | 20.28% | 14 | +13.48% | +20.45% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
