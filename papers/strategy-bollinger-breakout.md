# What happened after SOL closed above its upper Bollinger Band

The upper band moved higher as closing prices spread out. Even after SOL cleared that widening threshold, the breakout rule lost money in both periods. Its first loss looked small beside the decline an investor would have sat through.

## A moving threshold for a breakout

The rule averages 20 daily closes and adds twice their population standard deviation. It buys when the close clears that upper band and sells when the close falls below the central average. Both boundaries move each day. A jump in price can lift the target at the very moment a trader expects a breakout.

## The path to a small loss

The first period ended within one percentage point of the starting value, yet the account fell more than 31% from a high along the way. Eight fills leave few opportunities to distinguish a failed breakout from an unusually costly reversal. This version never required a preceding stretch of quiet trading. Testing whether a volatility squeeze helps would mean defining its duration and width in advance and comparing the same breakout dates.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −0.64% | 31.44% | 8 | −0.64% | −0.64% |
| Dec 29, 2025 – Nov 26, 2026 | −12.36% | 25.60% | 14 | −12.36% | −12.07% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
