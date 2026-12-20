# Five moving averages and 330 SOL fills

Sizing a position by agreement among five moving averages made the account trade more often than any other underlying rule in the daily SOL comparison. Both periods ended with losses.

## How a single disagreement changes the investment

The ribbon uses simple averages over 10, 20, 30, 40 and 50 days. Each shorter line above its next longer neighbor counts as one favorable pair. Three favorable pairs mean a target of three quarters of the account. A change in one comparison moves the target by a quarter even if the other three still agree.

## The same closes cast several votes

Every average includes the most recent ten closes. A single price move can influence several comparisons at once, so four favorable pairs provide less independent evidence than four different data sources might. The first period had 147 fills and the second had 183. Small adjustments can add costs even when the broader trend barely changes. A useful comparison would delay rebalancing until more than one pair changes, then measure exposure, dollars traded and the drawdown together.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −10.39% | 27.05% | 147 | −10.39% | −32.98% |
| Dec 29, 2025 – Nov 26, 2026 | −16.90% | 29.79% | 183 | −5.32% | −27.39% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
