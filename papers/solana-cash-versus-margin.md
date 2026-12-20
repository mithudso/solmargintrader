# What changed when Solana strategies stopped borrowing?

Removing leverage reduced the median peak loss from 87.87% to 59.25% in a daily Solana replay. Most strategies still lost money. Even at the cheaper of two cash trading rates, only 14 of 31 rules made a profit.

## Hold the price history constant

The December 15, 2026 study used 1,109 daily Hyperliquid perpetual candles from November 14, 2023 through November 26, 2026. A perpetual is a derivative that tracks an asset without a fixed expiry. Using those prices for the cash side allowed a direct comparison but left real spot pricing and execution differences unmeasured.

Both versions either held a long position or stayed flat, acting at the following open. The comparison included buy and hold and counted three duplicate versions of the same indicator only through the underlying rule. The leveraged simulation checked daily highs and lows for liquidation risk.

| Account and trading cost | Median cumulative return | Profitable rules | Median maximum drawdown |
| --- | ---: | ---: | ---: |
| Cash at 0.25% | −8.82% | 12 of 31 | 59.25% |
| Cash at 0.06% | −4.19% | 14 of 31 | 57.51% |
| Twice the exposure at 0.06% | −45.31% | 8 of 31 | 87.87% |

## The cost of staying invested

Cash at the higher rate beat the leveraged version in 27 of 31 full replays and 21 of 31 over the last 30% of the sample. Buying and holding gained 24.19% in cash and lost 37.75% with double exposure.

One mean-reversion rule gained 21.5% in the first segment and 15.81% in the second, with a 27.22% full-period drawdown. It stood out after many comparisons. Testing it on new spot quotes would address both the selection problem and the use of derivative prices.
