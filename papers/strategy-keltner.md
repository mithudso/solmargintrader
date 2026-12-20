# What a Keltner channel sees in an overnight gap

A channel that widens after large daily moves gained 12.24% in the second SOL period after losing 14.78% in the first. Seven round trips across both periods leave a thin basis for choosing this channel over another.

## How a gap changes tomorrow’s hurdle

The strategy centers the channel on a 20-day exponential moving average. It measures each day’s range against both the high and low and the previous close, so a gap can add to the measured distance. The entry requires a close more than twice the 14-day average true range above the center. A close back below the center ends the holding.

## Why a different channel needs a fair comparison

On the same dates a Bollinger breakout lost 0.64% and 12.36%. That channel measures the spread of closing prices around a simple average. The two rules differ in both the width calculation and the center line. To attribute the second-period improvement specifically to gaps, the next comparison would give them an identical center, change only the width calculation and record which entries moved.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −14.78% | 28.33% | 8 | −14.78% | −14.78% |
| Dec 29, 2025 – Nov 26, 2026 | +12.24% | 11.48% | 6 | +13.09% | +13.09% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
