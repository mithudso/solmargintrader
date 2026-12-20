# What doubling exposure cost in a SOL simulation

At twice the account value in market exposure, the median simulated path lost 36.53%. The same set of strategies at one times exposure lost 12.80% at the median. Borrowing cost mattered even at the lower settings.

## The price of carrying a position

A long position pays borrow on its market value. With $1,000 of collateral supporting $2,000 in SOL exposure, a fixed charge of 0.152 basis points per hour comes to about $0.73 in a day if the value stays constant. Maintaining that exposure through a quiet market still uses up collateral. At the previous assumption of 0.8 basis points per hour, the median loss at twice exposure reached 62.55%.

## What a lower borrowing charge changed

The lower charge improved the median by 26.02 percentage points. Even then, 14.6% of paths included a liquidation and 15.2% reached one tenth of starting wealth or less. Repeated ordinary losses can deplete an account too. A decision about leverage needs the full sequence of equity values, including what happened while each trade was still open.

## How the leverage study worked

The [SOL leverage study](https://github.com/mithudso/solmargintrader/blob/dec93ce7737689dbf5cc2ed8ed02dc7b8f8fd41d/research/papers/LEVERAGE-TIERS.md) combined pairs of test blocks from June 17, 2021 through August 4, 2026. Its 514 simulated paths across 25 strategies reuse dates, so their frequencies cannot predict an individual trader’s odds. The model used the next open, 6 basis points each way in fees, 2 in slippage and a fixed hourly long borrow charge of 0.152 basis points on position value. It assumed 0.2% maintenance margin, a 0.5% liquidation penalty and forfeiture of remaining collateral on the liquidated position. Actual rates and execution can vary.
