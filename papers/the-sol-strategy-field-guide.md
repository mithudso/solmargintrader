# A field guide to the SOL strategy tests

The most consequential choice in an early SOL backtest was the date separating training from evaluation. The final training candle closed at $261.99, the highest close in the entire series.

## What the strategies try to capture

The research catalogued 42 mechanisms across ten families. The original comparison measured 16. Nine more were subsequently implemented, bringing the tested set to 25.

Several recurring ideas help explain the results.

- **Trend following** expects a sustained direction to continue. A rising market can reward simply staying invested.
- **Reversion** assumes an unusually large deviation from a typical price will shrink. A lasting change in the market can leave the old reference price behind.
- **Volume confirmation** asks whether trading activity supports a move. On-balance volume adds activity on up days and subtracts it on down days.
- **Regime selection** changes exposure or switches rules when volatility or persistence changes.

## Why the testing method changed

In the original split, only 47 of 595 rankable configurations made money in the later period. That single transition from a rising market into a decline dominated the comparison.

A subsequent evaluation paired historical blocks in different combinations, covering 1,121 configurations after removing redundant combinations. Every individual strategy had a nonpositive median risk-adjusted return at the short horizon. On daily data, the estimated probability of backtest overfitting reached 0.700 at both longer horizons.

Strategies can respond differently to a rally, a decline or a quiet month. A useful comparison shows that range of outcomes alongside the best historical score.
