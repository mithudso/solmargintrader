# When a quiet backtest contains no trades

A rule designed to switch between following trends and buying dips finished its second SOL window exactly flat. It never traded. Supplying earlier observations changed the result and exposed how few events supported it.

## Choosing a rule from the recent price path

The model compares the variance of five-day moves with five times the variance of daily moves over a 250-day history. It expresses that ratio on the Hurst scale. Above 0.55 the rule follows price relative to a 50-day average. Below 0.45 it buys unusually deep dips. In between it stays in cash. The ratio and its Hurst reading summarize the same information.

## A profitable replay with one fragile gain

Starting with earlier prices produced positive returns in both windows. The second gain turned into a 6.51% loss after removing its largest winning trade. In a separate replay with prior history and one more day of delay, the second result fell to −10.35%. Neither experiment tells a trader which trade to skip. Both show why a single positive pair of returns needs a new period of observation.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +1.59% | 7.15% | 8 | +1.59% | +7.56% |
| Dec 29, 2025 – Nov 26, 2026 | 0.00% | 0.00% | 0 | 0.00% | +3.80% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
