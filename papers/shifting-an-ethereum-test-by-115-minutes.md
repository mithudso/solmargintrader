# What changed when an Ethereum test moved by 115 minutes?

Two nearly identical weeks of ETH trading produced different returns and, on one interval, a different winning rule. The comparison shows how sensitive a short backtest can be to its starting minute.

## Same exchange, slightly different weeks

Both studies used 10,080 consecutive one-minute Binance ETH/USDT candles from November 10 to November 17, 2026. One began and ended at 17:13 UTC. The second used 19:08 UTC. Almost all observations overlapped.

Each study selected from 1,707 spot templates using completed candles and next-open entries. The first 60% supplied training observations, the next 20% chose among rules with at least ten validation exits, and the last 20% tested those choices.

At ten basis points commission plus two for execution per fill, final returns were as follows.

| Signal interval | Earlier week | Later week |
| --- | --- | --- |
| One minute | −2.97% | −3.62% |
| Five minutes | −2.94% | −2.40% |
| Ten minutes | −2.25% | −2.25% |
| One hour | 0.20% | 0.33% |

## Equal returns can hide different trades

The ten-minute selections yielded the same rounded return. The earlier test recorded one exit using an unfiltered rule. The later one recorded thirteen using a cycle filter.

Neither study found a predictive correlation that cleared its adjustment for multiple tests. Moving a boundary demonstrates sensitivity to sampling. The overlapping weeks provide little independent confirmation of the small hourly gains.
