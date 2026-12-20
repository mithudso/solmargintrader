# Five Zcash volatility rules faced a second test

At every chart interval, the Volty settings selected on the first half of the price history lost money in the second half. Updating the daily settings over time produced a gain, but holding ZEC earned much more.

## What the rule measures

Volty Expan Close places entry levels above and below the previous close using a simple average of recent true ranges. True range captures moves within a candle and gaps from the previous close. Crossing the opposite level reverses the position.

The study considered ten averaging lengths and five multipliers for each interval. The second half of each history tested the best of those 50 choices. A separate method selected again before each of five later periods using only the history available then.

| Interval | Fixed choice | Updated choice |
| --- | --- | --- |
| One minute | −99.999% | −99.999% |
| Five minutes | −71.917% | −71.997% |
| Ten minutes | −64.734% | −60.648% |
| One hour | −99.378% | −99.024% |
| One day | −75.050% | 22.688% |

## Why the daily comparison matters

Passive ZEC gained 1,783.710% over the daily comparison. The 1,203.522% daily result sometimes visible when ranking the entire history uses later outcomes to select settings.

Minute data covered 90 days through November 11, 2026. Hourly and daily histories began in March 2023, so rows cover different markets. The simulation used Binance ZEC/USDT spot prices to model both directions, charging ten basis points plus two of slippage per side and assumed hourly carry. Actual short fills and financing remain unverified.
