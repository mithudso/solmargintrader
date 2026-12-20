# Which price would a market maker actually get?

A price at the front of an order book tells us what someone is willing to quote. A market maker joining that queue needs to know how many orders are ahead and what prices tend to do just after a fill.

## Why the midpoint is only a starting point

A dealer carrying too much of an asset may want to sell more readily and buy less readily. The Avellaneda–Stoikov approach adjusts the dealer’s preferred price to reflect inventory risk. A display of bid and ask quantities can add context. An apparent surplus of bids may vanish through cancellations before a trade reaches the order.

## A test that counts the missed trades

Tick charts group market updates, and a tape shows reported activity. Neither reveals a particular order’s priority. A simulation of frequent small trades would need timestamped quotes and transactions, the exchange’s queue rules, fees and delays. It would also need to mark unsold inventory at the end. Comparing prices just after a fill with prices after an unfilled quote can reveal whether the dealer mostly receives trades when the market is moving against it. This is a proposed measurement, with no observed spread income.

Further reading on TradingView includes [a tape display](https://www.tradingview.com/script/8mVFTxPg-Tape-LucF/) and [tick charts](https://www.tradingview.com/script/ygNO2G1V-Tick-Chart/).
