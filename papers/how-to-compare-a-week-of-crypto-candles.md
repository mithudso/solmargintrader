# What a week of crypto candles can tell us

Comparing ether and bitcoin against a common dollar price answers a different question from trading ether directly for bitcoin. A weekly study needs to decide which market it is measuring before it ranks any strategy.

## Start with the actual trading pair

ETH/USD, ETH/USDT and ETH/BTC settle in different units. Their prices can come from different exchanges with different order books. A comparison between ETH/USDT and BTC/USDT returns describes their relative movement. It supplies no evidence of a fill on ETH/BTC.

The weekly design keeps each venue and quote currency separate. Results stay in the original quote unit unless an explicit conversion supports a dollar comparison.

## Keeping the final days useful

The first 60% of the week supplies training observations. The next 20% selects policies, with at least ten completed exits needed for the ranking. The final 20% evaluates those choices without changing their order.

For a prediction made at a minute's close, only information available by that close can enter the calculation. Outcomes that cross a period boundary are removed. The correlation tests use nonoverlapping observations and account for looking across many features and forecast lengths.

## The limits of seven days

A week can expose missing prices, excessive turnover and differences between strategies facing the same market. It cannot supply a long history of changing regimes. Spot candles alone also cannot show which price a leveraged venue used for liquidation. Those questions need different evidence.
