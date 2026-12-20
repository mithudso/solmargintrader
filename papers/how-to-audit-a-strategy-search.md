# Before tuning a trading strategy, audit the test

An optimizer can make a flawed simulation look better by finding the settings most sensitive to the flaw. The first useful question is whether a result would survive a change in dates, costs or market data.

## Two statistics that answer different questions

A SOL comparison of 25 individual strategies estimated the probability of backtest overfitting at 0.700 on both daily horizons. The test asks whether training winners tend to rank poorly on later or complementary periods. In the study's noise comparison, that figure was 0.500.

The deflated Sharpe ratio asks a separate question about a particular result. How impressive is its risk-adjusted return after allowing for the number and variability of alternatives searched?

In a comparison spanning SOL, DOGE and ZEC, a SOL rule scored 0.699 against a search benchmark of 0.886. Its deflated Sharpe score was 0.416. These statistics come from different groups of trials and cannot be substituted for one another.

## Checks that come before another search

1. Rebuild each signal using only prices available at the decision time.
2. Verify which instrument each price column represents and how missing observations were handled.
3. Charge for every change in position, including the final exit.
4. Compare passive and active accounts over identical dates.
5. Keep a record of every setting tried, including duplicates and failures.

In a separate check, changing one parameter at a time by 10% reversed the sign of the median Sharpe ratio in 21 of 110 medium-horizon comparisons. The short horizon had just one reversal in 111 changes. That apparent stability needs context. All 25 individual short-horizon rules started with a nonpositive median Sharpe ratio.
