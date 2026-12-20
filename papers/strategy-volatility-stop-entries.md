# The ZEC volatility rule whose five early winners all lost later

Choosing the best volatility breakout from the first half of the price history failed on five different timeframes. Every selected setting lost on the second half, including the one chosen from daily bars.

## A pair of stops set at the close

TradingView’s Volty Expan Close places orders above and below the closing price. By default each sits three quarters of the five-bar simple average of true range away. The next bar can cross either stop. The independent simulation allowed an opposite stop to reverse the position. If a gap crossed a stop, the model used the opening price. A candle that touched both stops leaves the true sequence uncertain.

## A different result for a different selection rule

The ZEC study tested 50 combinations on each interval. Daily Binance ZEC/USDT data covered March 25, 2023 through November 10, 2026. The fixed daily winner lost 75.05% in the later half. Reselecting settings five times using only earlier observations gained 22.69%, while passive ZEC gained 1,783.71% across those test dates. The simulator charged 0.10% fees and 0.02% slippage per side plus synthetic carry of 0.1 basis points per hour. Spot candles cannot establish actual short availability, financing or broker fills.

Further reading on TradingView includes [Volty Expan Close](https://www.tradingview.com/support/solutions/43000599890-volty-expan-close-strategy/).
