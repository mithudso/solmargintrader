# A rising market can cancel a momentum order

The default TradingView Momentum rule can withdraw a buy order even while price rises. It requires the advance over twelve bars to be getting larger, then waits for a separate price threshold before buying.

## Why a positive move can fail the second test

Subtract the close twelve bars ago from the latest close. Now compare that difference with the one calculated a bar earlier. Suppose price rises from 110 to 111 while the two older comparison prices move from 100 to 103. Momentum falls from ten to eight. The market is higher, yet the long order loses its second condition.

## What happens to a pending order

When both momentum and its change are positive, the rule places or updates a buy stop one price increment above the latest high. Both negative values allow a sell stop one increment below the low. A failed condition cancels the corresponding order. Fourteen closes provide the first complete pair of readings at the default length. The actual minimum increment, how the market crossed the stop and the price available after a gap would all matter to a return calculation. The formula alone supplies none of those fills.

Further reading on TradingView includes [the Momentum strategy](https://www.tradingview.com/support/solutions/43000599883-momentum-strategy/).
