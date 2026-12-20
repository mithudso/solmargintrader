# How Bitcoin can gain an unspent output without gaining a user

A Bitcoin payment can consume one existing output and create two more. The number of spendable pieces goes up even if both parties have used Bitcoin for years.

## What happens to the change

Imagine spending an output worth one bitcoin to pay 0.3 bitcoin. If the network fee is 0.001 bitcoin, 0.699 bitcoin can return as change. The transaction consumes one old output and creates a payment output and a change output. The count rises by one. A wallet combining several small outputs into a single larger one can produce the opposite change without anyone selling bitcoin.

## Why count, total and median can disagree

The total value of newly created outputs includes change. Their mean value divides that total by the number created. The median identifies the middle value and can fall when a wallet creates many small payments. Spent outputs have their own distribution. A comparison over time should use the same block boundaries and distinguish coin quantities from values translated into dollars. Without evidence about which outputs belong to the same owner, these statistics cannot establish new demand or forecast the price.

Further reading on TradingView includes [unspent outputs](https://www.tradingview.com/support/solutions/43000778563-total-utxos/) and [median output value](https://www.tradingview.com/support/solutions/43000778567-median-utxo-value-created/).
