# When a correct reversal call still gets liquidated

Zcash fell as predicted in 202 of 427 five-minute tests after two rising candles. In 81 of those correct calls, an earlier price increase would already have liquidated the modeled short position.

## The order of events

The study used 41,680 complete minutes of Jupiter reference prices for each of BTC and ZEC. The first decision followed two completed rising bars. A second, separate decision to go long became eligible only after the third bar had closed down.

At 1,000 times leverage, reserving the assumed closing fee left room for an adverse move of 9.8 basis points, or 0.098%. Touching that level at any time counted as liquidation. Positions otherwise stayed open until the target bar closed.

| Five-minute decision | Correct direction | Correct and survived |
| --- | --- | --- |
| ZEC short | 202 of 427 | 121 of 427 |
| ZEC subsequent long | 101 of 202 | 69 of 202 |
| BTC short | 216 of 402 | 206 of 402 |
| BTC subsequent long | 110 of 215 | 105 of 215 |

## Reading the gap

The large difference between the two ZEC short counts captures the cost of ignoring the path within a candle. BTC showed a much smaller gap over the same interval.

These counts include flat outcomes and failures. The historical price feed cannot certify every update used for settlement. Actual fills, fees and the venue's nonlinear payout remain separate questions.
