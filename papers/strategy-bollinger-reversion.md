# When buying below the lower band worked once

A strategy that bought unusually low SOL closes gained 76.61% in one period and lost 48.49% in the next. The stronger result also depended on trading through days when the market was hard to classify.

## The average can come down to meet the price

A close below the 20-day average by more than two population standard deviations opens a long position. The rule sells after a close above the middle band. That middle band moves. During a prolonged decline, older high prices leave the calculation and the average falls. A sale near the new average can still realize a loss.

## Which recovery trades mattered

In the first period a filter that skipped days classified as uncertain turned the gain into a 13.34% loss. Both versions recorded 16 fills, so equal activity concealed different timing. A closely related rule using sample standard deviation gained 95.76% over the same dates. Counting these as two independent successes would give too much weight to the same rebound. The next comparison needs the actual entry dates and exits that changed.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +76.61% | 27.22% | 16 | −13.34% | −28.35% |
| Dec 29, 2025 – Nov 26, 2026 | −48.49% | 51.23% | 8 | −48.49% | −48.49% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
