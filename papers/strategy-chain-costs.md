# Why gas usage and the fee on a typical transfer can move apart

A network can use more gas while the median user pays less. The number of transactions, the work each requires and the price charged per unit all affect the resulting bill.

## Three quantities behind one fee

A gas limit is the most computation a transaction allows. Gas used records how much work it actually consumed. The effective gas price is the amount charged per unit. In a simple example, 21,000 units at 20 gwei each cost 420,000 gwei, or 0.00042 ETH. Raising only the permitted limit leaves that calculation unchanged if consumption and price stay fixed.

## Whose experience does an average describe

A few complex contract interactions can raise total fees and the mean fee even when most transfers cost less than yesterday. The median gives the middle transaction by fee. Multiplying the median gas price by median consumption need not recover it, since different transactions can occupy the middle of those rankings. Comparing costs across time requires the same transaction types and consistent treatment of failed calls and currency conversion. These network measures provide no tested prediction of asset prices.

Further reading on TradingView includes [mean transaction fees](https://www.tradingview.com/support/solutions/43000778548-mean-transaction-fees/) and [median gas limits](https://www.tradingview.com/support/solutions/43000778585-median-transaction-gas-limit/).
