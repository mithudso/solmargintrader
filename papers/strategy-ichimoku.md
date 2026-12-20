# Why the strongest SOL cloud result depended on two trades

Skipping sideways days gave an Ichimoku strategy gains in two periods. Removing the best completed trade from each period turned both results negative. Eleven trades carried the original comparison.

## Which cloud was visible at the time

The cloud has two boundaries. One averages the midpoints of 9-day and 26-day ranges. The other takes the midpoint of a 52-day range. The chart projects those values 26 days forward. To decide today, the rule uses the boundaries calculated 26 days ago and holds SOL only above both. That timing keeps future prices out of the decision.

## How much the winners mattered

The filtered rule made six round trips in the first period and five in the second. Without each period’s largest gain the returns were −2.19% and −11.32%. That calculation measures concentration. A trader could never know in advance which trade would be the largest. Supplying earlier prices also reversed the first gain. Applying the same sideways exclusion to Bitcoin and Ether failed to improve both periods on either asset.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −12.20% | 29.80% | 14 | +8.76% | −3.36% |
| Dec 29, 2025 – Nov 26, 2026 | +14.64% | 20.69% | 12 | +19.37% | +19.37% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
