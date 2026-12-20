# The difference between skipping one day and one month

A SOL momentum rule excluded the latest day to avoid reacting to a short reversal. It still lost money in both periods, and its first loss slightly exceeded the loss from simply holding SOL.

## The calendar changes the question

The rule compares yesterday’s close with the close twelve daily observations ago. It holds SOL if that return is positive and cash otherwise. The two prices are eleven daily intervals apart. Applying the same numbers to monthly closes would examine a very different stretch of market history. This experiment also follows a single asset. It never ranks SOL against another coin.

## What the skipped day costs

Excluding the latest move can keep a sudden dip from interrupting a trend. It also keeps a fresh warning out of the calculation for a day. The first run required 44 fills while a passive purchase and sale required two and lost 47.72%. A clean test of the skip would compare equal-length returns ending today and yesterday, then inspect which additional trades paid for their costs.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −48.80% | 58.46% | 44 | −54.39% | −54.39% |
| Dec 29, 2025 – Nov 26, 2026 | −13.68% | 43.01% | 34 | −18.76% | −13.42% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
