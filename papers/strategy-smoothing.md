# What a moving average remembers after a price spike

A one-day jump can change a moving average twice. It moves the line when it enters the window and can move it again when it leaves, even if today’s close barely changes.

## Follow one unusual close

Imagine ten closes at 100. Replacing one with 120 lifts the ten-day simple average to 102. If the other closes stay at 100, that average falls back to 100 as the spike leaves the window. An exponential average gives the jump a weight that fades with time. A median can remain at 100 throughout. Weighted averages, Hull smoothing and repeated smoothing alter the response again.

## How to compare several lines fairly

A ribbon of moving averages can look convincing when every line points up. Yet all of them may be reacting to the same jump. A useful comparison would feed each method the same isolated spike, steady rise and abrupt reversal, then measure the delay before each changes direction. It would also specify how the earliest values are initialized. Only a separate price test with trading rules and costs could show whether a faster response paid for extra turnover. The example illustrates memory in the calculation.

Further reading on TradingView includes [moving average methods](https://www.tradingview.com/chart/AAPL/GJPxVOub-Education-Excerpt-SMA-LWMA-GMA-TMA-EMA/) and [a median-based oscillator](https://www.tradingview.com/script/odyzZlzU-Median-Convergence-Divergence/).
