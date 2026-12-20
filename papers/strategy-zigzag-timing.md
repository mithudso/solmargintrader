# The hour a ZigZag chart knew too early

A ZEC simulation changed from a gain to a loss when the rule had to wait for an hourly candle to close. A swing looks obvious in hindsight because the chart already contains the move that confirmed it.

## Two views of the same hour

Imagine checking a ten-minute chart ten minutes into an hour. The high for the entire hour could still be ahead. A retrospective version of the RS ZigZag price-action rule made the final hourly value available at that first decision. The comparison waited for the previous completed hour. Only the second version respected what the trader could know.

## What changed when the clock was corrected

Using the same $1,000 target per entry, the ten-minute version went from +0.288% to −0.202% after assumed costs. With fifteen-minute candles the figures changed from +0.298% to −0.121%. These provisional calculations illustrate timing bias. They use a different size from the original script and have no independent numerical confirmation.

## Limits of the ZEC comparison

The [nine-rule comparison](https://github.com/mithudso/solmargintrader/blob/dec93ce7737689dbf5cc2ed8ed02dc7b8f8fd41d/research/papers/TRADINGVIEW-NINE-COMMON-PROXY-2329.md) used Jupiter ZEC/USD reference prices from October 10 to November 8, 2026, a period already studied. It started with $100,000 and targeted $1,000 per entry. The cost scenario charged 0.10% in fees and 0.01% slippage per side. It omitted funding, margin and liquidation. Reference prices cannot verify Coinbase perpetual fills or reproduce TradingView execution.

Further reading on TradingView includes [swing confirmation](https://www.tradingview.com/support/solutions/43000591664-zigzag-indicator/).
