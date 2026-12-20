# Missing candles can hide real trading

A blank minute in a price chart can look like a quiet market. Of 31 sampled stretches missing from a local Coinbase history, 26 contained trades.

## Comparing the chart with the tape

The audit compared one-minute candles with individual transactions from July 6 to August 6, 2026. A gap could span several consecutive minutes. The unit counted here is the gap, so a ten-minute hole counts once.

| Asset | Sampled gaps | Gaps with trades |
| --- | --- | --- |
| SOL | 5 | 4 |
| BTC | 1 | 1 |
| ETH | 1 | 1 |
| DOGE | 12 | 11 |
| ZEC | 12 | 9 |

Even a populated candle could lose information. At 01:37 UTC on July 6, a DOGE candle showed volume of 112.9 while individual trades summed to 11,630.4.

## How far the evidence reaches

The full DOGE history had 3,739 gaps covering 4,260 minutes. ZEC had 987 gaps covering 1,062 minutes. Twelve samples per asset leave wide uncertainty about how many minutes were lost.

The audit repaired one gap each for DOGE and ZEC. Other gaps remain unclassified. Carrying forward the previous price and assigning zero volume would create artificial periods of calm wherever trades actually occurred. That can distort volatility estimates and the apparent timing of a signal.
