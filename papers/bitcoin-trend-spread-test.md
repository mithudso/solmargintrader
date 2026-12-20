# Should a Bitcoin trend clear its trading costs before entry?

A price just above a moving average can trigger a purchase even when the gap is smaller than the cost of buying and selling. A Bitcoin paper study compares that simple trigger with one that waits for a wider gap. The gap determines when a trade qualifies. Its size says little about the profit that might follow.

## The same quote for both accounts

The first rule holds BTC when the latest completed Coinbase hourly close exceeds the average of the preceding 24 closes. The second measures how far above the average the close sits and requires that distance to exceed four costs and allowances.

- Two observed taker fees for a purchase and sale.
- The full current difference between bid and ask.
- One basis point of assumed price impact on each side.
- An extra ten basis points of margin for uncertainty.

Both rules return to cash when their own conditions fail. The $25 paper pilot uses the same timing limits, displayed size and market increments for each account, alongside cash and passive holding controls.

## Why a second exchange matters

A Bitstamp quote provides a separate check on the Coinbase price. It must already have arrived when the Coinbase observation is recorded. Both books must be fresh, and a fee change stops the paired comparison. Even then, observing the best displayed price cannot establish that a real order would have filled.

The initial window runs from one hour to one day. It tests whether the observations and accounting are usable. A longer comparison would need a fixed economic threshold, sample size and drawdown limit before any claim about profitability.

[Coinbase market data documentation](https://docs.cdp.coinbase.com/coinbase-app/advanced-trade-apis/rest-api)

[Bitstamp market data documentation](https://www.bitstamp.net/api/)
