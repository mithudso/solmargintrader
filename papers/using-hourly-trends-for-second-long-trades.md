# Can an hourly trend choose the side of a 30-second trade?

Selling short only when both hourly and daily prices were trending down produced a median loss of 6.04% of collateral per trade. Buying only when both slopes pointed up gave the same rounded result.

## Measuring the trend before entry

The study fitted a line to log prices over the preceding hour and day, ending at the moment of each signal. Two falling slopes meant a down market, two rising slopes meant an up market and disagreement meant mixed conditions.

The main sample covered 139 coin-days of Binance prices for SOL, BTC, ETH, ZEC and HYPE from November 1 to 28, 2026. Down markets accounted for 29.7% of seconds and up markets for 18.4%. The average move over the next 30 seconds was slightly negative in both groups.

## The cost of waiting for agreement

The simulation compared 77 strategies using the same entry delays and payout rules. Without a trend filter, the median strategy's average loss per trade was 5.63% of collateral for shorts and 6.25% for longs. All strategies lost in each market category. The analysis grouped observations by coin and day to account for related trades.

A second sample used Jupiter's Pyth reference prices. Gaps left only 7.5 usable hours per coin with both slopes available. None qualified as a down market. That sample cannot establish whether the result transfers to falling conditions on the settlement feed.
