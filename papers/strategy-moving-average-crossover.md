# The filter that turned four SOL fills into 28

A 20-day moving average above a 50-day average earned 7.98% in the first SOL window. Trying to avoid uncertain markets turned that result into a 21.34% loss while multiplying the number of fills by seven.

## What makes a crossover slow

The shorter average replaces an old close with a new one every day. Each replacement carries more weight than it does in the longer average. The strategy holds SOL whenever the short average sits above the long one and waits in cash otherwise. A crossover can arrive well after the first move in price.

## A new reason to trade

A separate market filter can force the account out even when the two averages stay in the same order. If the market label changes again tomorrow, the account may buy straight back in. The second window initially seemed more favorable to filtering. Yet giving the averages their full history before that window changed the filtered result from a 4.23% gain to a 28.87% loss. Starting history and repeated charges both deserve a place in any comparison.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +7.98% | 28.66% | 4 | −21.34% | −27.73% |
| Dec 29, 2025 – Nov 26, 2026 | −13.78% | 23.97% | 8 | +4.23% | −28.87% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
