# How a small change in a formula shifted a SOL return by 19 points

Buying a close two sample standard deviations below its mean gained 95.76% in one SOL period. A similar lower-band rule gained 76.61%. Both lost 48.49% in the next period.

## Where the two cutoffs part company

The strategy measures the distance between a close and the average of 20 closes in units of sample standard deviation. A reading at or below minus two can trigger a purchase. The exit comes as price recovers to the mean. A conventional Bollinger Band uses population standard deviation. With 20 observations the sample cutoff corresponds to about 2.052 population standard deviations. A close near the boundary can trigger only one rule.

## The danger of counting the same rebound twice

Both versions had 16 fills in the first period. Similar trading frequency concealed a difference of 19.15 percentage points in the rounded returns. Removing uncertain days from the sample-based rule changed the gain to a 3.63% loss. The strongest evidence would come from recording the few dates when the formulas disagree and following those decisions on new data. Their shared signals offer little independent confirmation.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +95.76% | 27.22% | 16 | −3.63% | −3.63% |
| Dec 29, 2025 – Nov 26, 2026 | −48.49% | 51.23% | 8 | −48.49% | −48.49% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
