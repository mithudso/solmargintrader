# When liquidation arrives before the stop

At 250 times exposure, one simulated Jupiter position faced liquidation after an adverse move of roughly 0.06% before carrying costs. A stop set 0.8% away would have come too late. The distance between those thresholds mattered more than the indicator that triggered the trade.

## A week of minute-by-minute prices

The replay used 10,080 consecutive one-minute candles per market from November 11 to November 18, 2026. The first 60% supplied signal history. The next 20% supported validation and the final 2,016 minutes formed the test period. Funding and borrowing rates were held fixed as scenarios. The 3,894 configurations shared many signals and market observations.

Each paper account started with $1,000. The comparison asked two separate questions. What happens when collateral stays constant and leverage changes the position size? What happens when the position stays roughly the same size and leverage changes the collateral backing it?

## Two ways to change leverage

With $25 of collateral, the hourly SOL rule lost 30.00% at 250 times exposure. All 12 exits were liquidations. At 50 times exposure the account lost 6.63% and none of nine exits was a liquidation. Lower leverage reduced both the position and the risk of running out of margin.

ZEC gave a cleaner comparison at a fixed $250 position. Moving from 50 to 25 times exposure widened the modeled liquidation buffer from 0.18% to 2.22%. Seven of seven exits were liquidations at the higher setting. None of six were at the lower setting. Returns changed from a 1.32% loss to a 0.75% gain.

These examples cover a short, shared window. Minute bars can hide the sequence of price changes, and future borrowing, funding and liquidation terms can differ.

[Jupiter perpetual fees](https://docs.jup.ag/user-docs/trade/perps/fees) and [liquidation rules](https://docs.jup.ag/user-docs/trade/perps/liquidation)
