# When four confirmations added nothing to a breakout

A SOL breakout that required two supporting indicators produced the same returns and fill counts as the plain breakout in both windows. Counting both results as independent successes would exaggerate the evidence.

## Where agreement can come from

The rule buys a close above the highest high of the previous 20 days. At least two checks must agree. Price can exceed its moving average, the MACD histogram can be positive, the Relative Strength Index can exceed 50, or on-balance volume can rise above its average. A close below the prior ten-day low triggers the exit. A strong price move can satisfy several checks at once.

## A fair test of the extra work

The same market exclusions gave both versions gains of 10.79% and 1.77%. Supplying earlier prices turned the second gain into a 4.93% loss for both. Matching totals leave open whether every trade occurred on precisely the same date. The useful evidence would be a list of breakouts that the extra checks rejected and what happened afterward, with the rule frozen before the next period began.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +20.25% | 31.42% | 6 | +10.79% | +10.79% |
| Dec 29, 2025 – Nov 26, 2026 | −8.98% | 21.30% | 10 | +1.77% | −4.93% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
