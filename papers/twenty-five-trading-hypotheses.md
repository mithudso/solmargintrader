# A field guide to testing 25 trading ideas

The most useful question about a trading rule is what else could explain its results. A strategy that waits for a favorable market may look clever simply because it holds more cash during a downturn. A fair comparison gives that extra cash its own benchmark.

## Which observations does each idea need?

The 25 hypotheses below group naturally by what an observer must know before making a decision.

| Evidence needed | Ideas to test |
| --- | --- |
| Price and volume history | Market regime switching, volatility compression breakouts, failed breakouts, statistical reversion, momentum pullbacks, volatility-adjusted trends, recovery above an anchored volume-weighted price, weekend reversals, adaptive grids |
| Synchronized prices across markets | Bitcoin leading other coins, relative strength rotation, correlation breakdown, market breadth divergence, sector rotation |
| Executable quotes and order flow | Volume absorption, cross-exchange price discovery, breakouts through thin liquidity |
| Derivatives and financing | Liquidation reversals, funding exhaustion, spot versus perpetual divergence, funding and basis capture, options volatility divergence |
| Time-stamped events | News momentum, token unlock pressure, stablecoin flows |

A chart alone cannot establish which bid survived long enough for an order to reach it. Similarly, an announcement timestamp can precede the moment traders could first read it. Using the earlier time can put future information into a simulation.

## Choose a comparison that could disprove the idea

For market regime switching, compare each fixed rule with the switch and with a portfolio that holds the same average amount of cash. For an adaptive grid, compare a fixed ladder of prices and include the current value of every unsold coin. For sector rotation, use the sector membership known on each date. For options, track quotes for the same strike and expiry on both legs.

## Keep the clock honest

Twenty bars cover twenty hours on hourly data and twenty days on daily data. Complete a bar before calculating the signal and allow the next open for a simulated fill. Split histories at gaps. Record a missing observation separately from a decision to hold cash.

A convincing test includes turnover, costs on both sides, delay, idle capital and open positions. Specifying the comparison before seeing the result makes a failure informative and keeps the next experiment focused.
