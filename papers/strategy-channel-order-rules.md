# Two channel breakouts with opposite results on ZEC

Two TradingView channel rules both showed gains before expenses in a ZEC price simulation. After the same assumed charges, one gained $427.88 and the other lost $311.48 on ten-minute bars.

## Where each order waits

Price Channel places stops at the high and low of the latest 20 bars once it has enough history. Channel BreakOut uses five bars and places its stops one minimum price increment outside the range. The reviewed version also lets the short order start earlier than the long one. Both ranges include the bar that just closed. Using an earlier range or assuming a fill during that same bar would change the experiment.

## Why a chart alone cannot settle the comparison

The provisional nine-rule comparison assumed a one-cent increment where needed and treated the extreme nearest the open as occurring first. For Channel BreakOut, visiting the high first on every bar changed the loss to $372.45. Visiting the low first changed it to $366.19. Those scenarios illustrate how the order of events affects a simulation. They cannot tell us the real sequence of trades.

## Limits of the ZEC comparison

The [nine-rule comparison](https://github.com/mithudso/solmargintrader/blob/dec93ce7737689dbf5cc2ed8ed02dc7b8f8fd41d/research/papers/TRADINGVIEW-NINE-COMMON-PROXY-2329.md) used Jupiter ZEC/USD reference prices from October 10 to November 8, 2026, a period already studied. It started with $100,000 and targeted $1,000 per entry. The cost scenario charged 0.10% in fees and 0.01% slippage per side. It omitted funding, margin and liquidation. Reference prices cannot verify Coinbase perpetual fills or reproduce TradingView execution.

Further reading on TradingView includes [Channel BreakOut](https://www.tradingview.com/support/solutions/43000599828-channel-breakout-strategy/) and [Price Channel](https://www.tradingview.com/support/solutions/43000601862-price-channel-strategy/).
