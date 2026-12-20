# Four searches, four validation attempts and no finalist

Researchers tried 60 trading rules on each of four market histories. In every search, more than half the candidates posted a positive median risk-adjusted score during development under stressed costs. Only four candidates reached the next comparison, and none passed.

## Where the search stopped

Each study divided its price history into an initial discovery period, a later validation period and a final reserve. The discovery analysis repeatedly tested combinations of historical blocks. A positive median Sharpe ratio meant the typical test path earned a positive excess return relative to its variability. It offered no guarantee that the same rule would beat holding the asset.

| Market and interval | Price bars | Positive median scores out of 60 | Validation attempts |
| --- | ---: | ---: | ---: |
| Bitcoin daily | 2,138 | 50 | 1 |
| Solana daily | 1,971 | 47 | 1 |
| Solana hourly | 23,178 | 41 | 2 |
| HYPE hourly | 4,410 | 42 | 0 |

The baseline charged six basis points in fees and two in slippage per fill. The decision used the tougher assumption of 25 basis points per fill.

## Why a high count can mislead

The search estimated how frequently a rule favored by one group of observations ranked poorly on the complementary sample. Estimates ranged from 0.257 for hourly SOL to 0.857 for hourly HYPE. Even the more favorable SOL result left both selected hourly candidates unable to pass validation.

HYPE stopped during discovery. The remaining markets stopped at validation. Keeping the final reserve untouched avoided spending a fresh comparison on strategies that had already missed the earlier requirements.
