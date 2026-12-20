# Can chart shape rescue a two-candle rule?

Two promising rules for Zcash and Bitcoin lost much of their accuracy on the last part of the test. Charging 16 basis points per trade pushed both average results below zero.

## Choosing a rule before the final comparison

The study classified price patterns using the previous 48 completed candles. It examined five-, ten-, fifteen- and twenty-minute charts on Binance spot, with 64 candidates per asset.

Data were divided chronologically into 60% for training, 20% for choosing a rule and 20% for evaluation. Selection favored the higher lower bound of a statistical interval around the success rate, giving smaller samples less credit.

## Where the apparent advantage went

For ZEC, the chosen pattern predicted a rise after two falling fifteen-minute bars in a trading range. It was correct 64.06% of the time across 64 validation events. On the final 73 events it got 53.42% right, yet lost 8.26 basis points on average before costs and 24.26 after costs.

For BTC, the rule predicted another decline after two falling twenty-minute bars. Accuracy dropped from 61.95% across 113 events to 48.60% across 107. It gained 2.27 basis points before costs and lost 13.73 after.

Some observations overlap, and earlier studies had already examined this history. These results suggest testing on fresh data before placing weight on the initial accuracy figures.
