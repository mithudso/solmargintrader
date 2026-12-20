# What 9,433 trades cost a Zcash volatility strategy

With all trading expenses removed, a one-minute volatility rule gained 391.866% in simulation. Restoring a fee of 3.5 basis points per side, slippage and a small borrowing charge turned that result into a 99.985% loss.

## Holding the settings fixed

The study evaluated the Volty Expan Close rule using a five-bar average of true range and a multiplier of one. The price bands determine when the strategy changes direction. The settings were fixed before comparing costs.

The test covered 64,800 one-minute Binance ZEC/USDT bars ending November 11, 2026 at 01:26 UTC. Both the free and costed runs closed 9,433 trades. The costed run added two basis points of adverse slippage per side and assumed 0.1 basis points of carry per hour. Passive spot lost 38.086% under the comparison assumptions.

## What if the candle hides the sequence?

In 128 candles the price touched both entry levels. The opening, high, low and closing prices cannot determine which came first. Repeating the simulation with the high first produced a 99.986% loss. Putting the low first lost 99.987%. Adding one bar of delay also left almost no equity.

The history had already been examined. Short positions and financing were simulated using spot prices. The experiment shows how sensitive frequent reversals were to costs without establishing what a specific venue would actually have filled.
