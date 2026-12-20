# When a smaller trading range hides a higher close

A candle can stay entirely inside the previous range while closing higher. A breakout strategy and a strategy counting rising closes can therefore make different decisions from the same two bars.

## Three comparisons on one chart

Take a market with a prior high of 110, low of 90 and close of 95. The next bar opens at 96, trades between 94 and 105 and closes at 102. Its range sits inside the earlier one. Its close rises relative to both its own open and the previous close. A rule requiring several consecutive higher closes still needs more history. A rule waiting for a break above 110 has no entry yet.

## Where the order belongs

An outside bar instead reaches beyond both earlier extremes. If a buy stop and a sell stop were waiting there, the order of those touches could change the result. A daily candle does not preserve that sequence. A test would set strict rules for equal highs and lows, identify which boundaries were known before each order and account for gaps through a trigger. This example compares definitions without assuming any of them generates a profitable signal.

Further reading on TradingView includes [inside bars](https://www.tradingview.com/support/solutions/43000591665-inside-bar-strategy/) and [outside bars](https://www.tradingview.com/support/solutions/43000599887-outside-bar-strategy/).
