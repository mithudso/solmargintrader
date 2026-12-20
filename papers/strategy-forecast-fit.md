# How a trend line can improve after the fact

A regression fitted through all visible prices can make an old turning point look predictable. The curve on today’s screen may have changed substantially since that day.

## Which prices did the model see

A line fitted to the most recent 30 closes can be saved at each close. Tomorrow’s line will differ as a new price enters and the oldest leaves. A regression using the entire displayed history also moves when the chart expands. A quadratic curve has an extra way to bend toward past observations. A channel built from the largest deviation can widen after the very event an investor hopes to anticipate.

## A test that preserves the old forecast

A useful experiment would save each prediction before the next observation, including the slope, interval width and forecast horizon. A classifier estimating the chance of a rise would also need a clear outcome definition and a check that predicted probabilities match later frequencies. Searching for past patterns that resemble today’s chart requires excluding overlapping future observations from the match. Comparing these forecasts with an unchanged-price baseline would show whether the extra flexibility earned its place. The methods alone establish no forecast accuracy.

Further reading on TradingView includes [periodic regressions](https://www.tradingview.com/script/mKEtjG7e-Periodic-Linear-Regressions-LuxAlgo/) and [quadratic regression](https://www.tradingview.com/script/uuDEajsI-Quadratic-Regression/).
