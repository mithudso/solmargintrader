# Can a half-life put a deadline on a SOL rebound?

A rule that limited how long it waited for prices to recover earned 15.81% in its second period. The entire gain came from one round trip. The estimate that set the deadline needs more evidence than that trade can give.

## A clock for a price gap

The model uses 250 observations to estimate how long a deviation might take to shrink by half. A slow or missing tendency to return can rule out a trade. When the estimate passes that screen, a close at least two sample standard deviations below the 20-day mean can trigger a purchase. The position ends on recovery or when the holding time exceeds two and a half estimated half-lives.

## Why an estimate can go stale

A permanent shift in the market can move the average itself. A short estimated half-life in earlier prices cannot establish that the old level will remain relevant. The long history requirement also leaves few eligible days when a test starts from scratch. Comparing identical entry signals with and without the holding deadline on later data would isolate how much protection the clock actually provides.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −14.58% | 27.22% | 6 | −14.58% | −2.96% |
| Dec 29, 2025 – Nov 26, 2026 | +15.81% | 0.26% | 2 | +15.81% | +15.81% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
