# When a TradingView alert changes the trade

A chart can show a successful short position while the same sell alert leaves a spot account holding coins. That difference changes the next trade, the portfolio's exposure and the meaning of the reported return.

## What the chart simulated

A November 11, 2026 review examined TradingView's Volty Expan Close strategy on a one-minute ZEC/USD chart. It used a five-bar length and a range multiplier of one. The chart allowed long and short positions with two times leverage, zero commission and zero slippage.

The displayed report for October 25 through November 11 showed 3,738 trades, 47.89% profitable and an average trade expectancy near 0.09%. These were chart calculations. Even a fee of 0.10% on each side would exceed that average on a simple round trip before slippage.

## What a spot sale actually does

A reversal from long to short requires selling the entire long position and establishing a new short. A spot instruction that sells a fraction of available ZEC leaves a smaller long position. A subsequent purchase increases that position, while the chart may show a short being covered.

The underlying quote also matters. An aggregate chart and an individual exchange can show different prices at the same instant.

A meaningful comparison needs the same market, starting inventory, order sizes, fees and timing on both sides. The [TradingView strategy description](https://www.tradingview.com/support/solutions/43000599890-volty-expan-close-strategy/) explains the original signal mechanics.
