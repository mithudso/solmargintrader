# Why a recovery can arrive too late at 20× leverage

At twenty times exposure, 99.4% of simulated SOL paths included a liquidation. The median path lost the entire account. A favorable closing price offered little protection when an earlier move had already forced the position out.

## A narrow gap between entry and forced sale

An investor posting one dollar of collateral for every twenty dollars of exposure starts with a cushion of 5% of the position value. Maintenance margin and the closing fee reduce the modeled cushion to about 4.74% before borrow. A price drop through that level can force a sale even if the day’s closing price is higher than the entry.

## What the daily candles cannot show

The study checked finer observations when available, including hourly data on 366 days and minute data on 26. Elsewhere it relied on daily extremes. A daily low can show that the threshold was crossed while leaving the exact order and timing of events uncertain. Cutting the assumed borrow rate left the median loss at 100%. In all, 95.1% of the paths reached 10% of starting wealth or less.

## How the leverage study worked

The [SOL leverage study](https://github.com/mithudso/solmargintrader/blob/dec93ce7737689dbf5cc2ed8ed02dc7b8f8fd41d/research/papers/LEVERAGE-TIERS.md) combined pairs of test blocks from June 17, 2021 through August 4, 2026. Its 514 simulated paths across 25 strategies reuse dates, so their frequencies cannot predict an individual trader’s odds. The model used the next open, 6 basis points each way in fees, 2 in slippage and a fixed hourly long borrow charge of 0.152 basis points on position value. It assumed 0.2% maintenance margin, a 0.5% liquidation penalty and forfeiture of remaining collateral on the liquidated position. Actual rates and execution can vary.
