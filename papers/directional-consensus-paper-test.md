# What an agreement score of 60 means

A trading panel can display a score of 60 when its eligible forecasts lean strongly upward. That number measures agreement. Reading it as a 60% probability of a gain would confuse the strength of the vote with its track record.

## Give each strategy one voice

The default screen requires at least 20 resolved predictions and 60% measured forward accuracy for a strategy. Each forecast horizon it contributes must clear the same thresholds. Expired predictions drop out.

Upward calls receive one point, flat calls zero and downward calls minus one. The calculation first averages each strategy's eligible calls across time horizons. It then averages those strategy scores with equal weight and multiplies by 100. A strategy producing four forecasts therefore has the same total influence as one producing a single eligible forecast.

When no current predictions qualify, the score is unavailable. A measured zero instead indicates that eligible votes balance out.

## Test the vote as a trading rule

The Council paper strategy considers a long entry at 60 or higher and closes a long at minus 20 or lower. A separate entry-confidence threshold defaults to 0.80 and needs at least 20 prospectively recorded one-minute outcomes. A high agreement score alone can leave the account in cash.

The simulation uses the first Coinbase minute open strictly after a decision and waits for that bar to close before confirming the fill. Missing candles stay missing. Jupiter prices provide a reference, while execution on Jupiter would require separate evidence of available prices and liquidity.
