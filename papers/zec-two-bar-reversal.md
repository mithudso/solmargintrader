# Do two rising candles predict a Zcash reversal?

Zcash fell after two rising ten-minute candles in 19 of 24 cases. The mirror image was weaker. After two falling candles, the next candle rose in 16 of 29 cases.

## One day of Coinbase trades

Oraclebot Research reconstructed candles from 134,746 Coinbase ZEC/USD trades captured over 24 hours beginning November 12, 2026 at about 04:56 UTC. Each trade was assigned to a candle by its arrival time. A candle rose when its last trade price exceeded its first.

Of 143 complete ten-minute intervals, eight overlapped possible gaps. That left 135 valid candles, comprising 62 rises, 72 declines and one flat outcome.

## How the streak was counted

The main comparison counted every rolling pair. A sequence of three rises can contribute two overlapping pairs. The candle immediately following each eligible pair produced these outcomes.

| Previous two candles | Next up | Next down | Next flat |
| --- | --- | --- | --- |
| Both up | 5 | 19 | 0 |
| Both down | 16 | 12 | 1 |

The 79.2% reversal rate after two rises stands against a general down rate of 53.3% across the valid candles. The two groups have different eligibility rules. A formal test of predictive skill would need a comparable set of control candles.

Counting only the start of a new streak changed the results. A decline followed two rises in 14 of 19 cases, while a rise followed two declines in six of 13.

## What the odds leave out

The large number of individual trades yielded very few independent ten-minute setups. The study also examined other intervals on the same day. Prices could move sharply against a position before closing in the expected direction, and neither loss size nor trading costs enters a candle count.

The [November 14 working paper](https://oraclebot.io/papers/zec-two-bar-reversal.pdf) gives the sensitivity tests and full definitions.
