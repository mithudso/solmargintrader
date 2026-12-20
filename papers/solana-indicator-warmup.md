# Prior price history can change the winner

Three filtered Solana strategies earned positive returns in both evaluation periods. Giving each indicator its usual price history before the first decision took all three off that list. A backtest can depend on where an indicator starts calculating.

## Two windows on the same market

The December 18, 2026 review counted 31 underlying strategies, including two benchmarks, plus three versions that changed leverage. None of the underlying defaults made money in both original daily windows. A second test allowed each strategy to exclude market conditions where it had struggled during training.

Each evaluation lasted 333 days. The first ran from January 30 through December 28, 2025 and the second from December 29, 2025 through November 26, 2026. Simulated accounts started with $10,000. They used Hyperliquid perpetual prices as a cash proxy, traded at the next open and paid 0.25% fees plus 0.02% slippage per side. The study excluded funding and variable spreads.

## Give the indicator a running start

The filtered Ichimoku rule gained 8.76% in the first window and 19.37% in the second. Supplying prior prices turned the first gain into a 3.36% loss. A breakout rule and a swing confirmation rule produced identical original results. Their second-window gains of 1.77% became losses of 4.93%.

One other rule, a Hurst-based switch between trend and reversion, earned 7.56% and 3.80% with prior history. Delaying its fills by one day changed the second result to a 10.35% loss.

A fair comparison specifies in advance how much history each indicator receives and when it can first trade. Selecting the starting convention after seeing returns adds another opportunity to pick a lucky result.
