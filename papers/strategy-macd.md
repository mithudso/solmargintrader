# How MACD gained while SOL fell

In the second historical window a MACD rule gained 41.89% while holding SOL throughout lost 42.70%. The first window tells a different story. The rule lost 37.01% and its account fell more than half from a peak.

## The gap can improve below zero

Moving average convergence divergence, or MACD, subtracts a 26-day exponential moving average from a 12-day one. The strategy buys when that gap exceeds its own nine-day exponential average. It leaves when the condition fails. A gap that moves from deeply negative to slightly negative can cross its signal line even when the fast average remains below the slow one.

## Which parts of a decline can matter

An extra filter trained to sit out strong downtrends cut the later gain to 15.41%. A broad description of the market can hide recoveries that a faster rule might catch. The totals alone cannot identify which recoveries made the difference. Comparing the entry and exit times with the dates of those exclusions would separate missed rallies from trading costs. All returns here reflect cash purchases without borrowing.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −37.01% | 50.62% | 28 | −37.01% | −53.13% |
| Dec 29, 2025 – Nov 26, 2026 | +41.89% | 20.28% | 14 | +15.41% | +22.50% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
