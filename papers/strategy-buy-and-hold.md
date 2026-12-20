# The SOL benchmark that traded only twice

Buying SOL and waiting lost more than 40% in each of two historical windows. A strategy could beat this benchmark simply by holding some cash. Ending with more money than it started with required a higher standard.

## What a passive comparison buys

Each window starts with fresh capital. The model buys at the first eligible open, remains invested and sells at the final close. The two fills represent one round trip. The separate starting balances matter because the second window measures a new investment after the decline in the first. Adding the percentage losses would overstate what happened to a continuously invested account.

## How a benchmark can turn into a strategy

The filter learned to skip weak uptrends in the second window. Applying that choice to a passive investment turned two fills into 22 and deepened the loss. A meaningful comparison keeps the passive holding intact, shows cash separately and asks how much of the decline an active rule avoided through smaller exposure. Only then can an investor ask what choosing particular days contributed.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −47.72% | 55.94% | 2 | −47.72% | −47.72% |
| Dec 29, 2025 – Nov 26, 2026 | −42.70% | 57.64% | 2 | −43.91% | −43.91% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
