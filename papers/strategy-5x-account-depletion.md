# How a 5× SOL position can leave little room to recover

At five times exposure, two thirds of simulated paths fell to 10% of starting wealth or less. The median path ended down 94.82%. Recovering from a loss that deep takes much more than an equally large percentage gain.

## The arithmetic of a shrinking balance

A 90% decline turns $1,000 into $100. The remaining balance needs a 900% gain to get back to the start. At five times exposure the account initially supplies only one dollar of collateral for every five dollars at risk. A decline approaching one fifth of the entry price can consume that collateral, with fees and margin requirements reducing the available room further.

## Two ways to measure damage

The model liquidated at least one position in 62.1% of paths. The share that reached 10% of initial equity or less was higher at 66.3%. Those measures ask different questions. A sequence of closed losses can erode the account without a single forced sale. At twice exposure the corresponding depletion share was 15.2%. Both comparisons pool many underlying signals and reuse parts of the same SOL history.

## How the leverage study worked

The [SOL leverage study](https://github.com/mithudso/solmargintrader/blob/dec93ce7737689dbf5cc2ed8ed02dc7b8f8fd41d/research/papers/LEVERAGE-TIERS.md) combined pairs of test blocks from June 17, 2021 through August 4, 2026. Its 514 simulated paths across 25 strategies reuse dates, so their frequencies cannot predict an individual trader’s odds. The model used the next open, 6 basis points each way in fees, 2 in slippage and a fixed hourly long borrow charge of 0.152 basis points on position value. It assumed 0.2% maintenance margin, a 0.5% liquidation penalty and forfeiture of remaining collateral on the liquidated position. Actual rates and execution can vary.
