# The two prices behind a 60-day momentum bet

A SOL rule that cared only whether price was higher than 60 days earlier lost 29.35% in one period and gained 21.33% in the next. Filtering improved both results while leaving the first period underwater.

## Why an old close can trigger a trade

The strategy divides today’s close by the close 60 days ago and holds SOL when the ratio exceeds one. The comparison rolls forward each day. A sharp move two months ago can drop out of the calculation and change the signal even if today’s price barely moves. Two paths with very different drawdowns can end with the same signal.

## What the filter added

The training sample identified sideways markets and strong downtrends for exclusion in both windows. It also excluded uncertain days in the first and weak uptrends in the second. Those choices raised fill counts from 22 to 30 and from 18 to 26. The gain in the later window persisted with earlier price history, though at a smaller size. A fresh comparison would keep the exclusions fixed and measure whether the extra turnover still paid for itself.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −29.35% | 40.38% | 22 | −8.28% | −18.51% |
| Dec 29, 2025 – Nov 26, 2026 | +21.33% | 22.07% | 18 | +27.53% | +14.73% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
