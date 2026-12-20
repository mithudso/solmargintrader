# Why 8,691 backtests cannot share one score

Three historical searches tested 8,691 configurations. One measured weekly changes in wealth, another used minute-by-minute account values and a third scored completed trades. Pooling their risk-adjusted returns would give unlike observations the same weight.

## Reconstruct the search

The November 30, 2026 review counted every attempted configuration in the three studies, including accounts that never traded.

| Search | Configurations | With a score | Observation |
| --- | ---: | ---: | --- |
| ZEC perpetuals | 6,048 | 6,048 | One week, starting fresh |
| Coinbase ZEC spot | 1,707 | 1,623 | One minute of account value changes |
| Bitcoin and ZEC short-term trades | 936 | 936 | One completed trade |

For the perpetuals, October 14 through November 11 supplied four weekly observations per configuration. A Sharpe ratio based on four observations has little precision. The later week stayed outside the calculation. The spot study used a day of minute observations and charged 25 basis points per fill. Its 84 flat accounts contributed to the search count even though their unchanging balances had no meaningful Sharpe ratio.

## Adjust within a comparable group

A separate historical search contained 673 daily ZEC configurations, of which 661 could be scored. One trend rule had a median annualized Sharpe ratio of 0.772936 across historical test paths. Accounting for the full daily search and variation between configurations gave a Deflated Sharpe Ratio of 0.386142.

The adjustment asks how impressive the chosen result looks in light of the alternatives tried. The historical windows had already been examined, and related rules often took the same trades. Neither a large search nor a precise-looking score supplies an independent test.
