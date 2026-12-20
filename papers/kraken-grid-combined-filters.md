# Do two grid risk controls work better together?

Combining a weekly trend filter with inventory-based sizing cut the median peak drawdown from 48.66% to 35.98% in one historical replay. The typical account still lost 20.26%. No combined setting stayed profitable and beat both individual rules across all four scenarios.

## Run the same grid four ways

The December 19, 2026 Kraken study compared the original grid, each control alone and both together. Each version used the same markets and clock. The later baseline ran from January 2025 through September 2026 with 1,056 settings per version.

| Grid rule | Profitable settings | Median return | Median fees |
| --- | ---: | ---: | ---: |
| Original | 71 | −26.07% | $188.56 |
| Weekly filter | 148 | −24.54% | $156.65 |
| Inventory sizing | 66 | −20.26% | $153.44 |
| Both | 128 | −20.26% | $132.35 |

The weekly filter alone produced the most profitable accounts. Combining the controls reduced fees further, while the median return matched sizing alone.

## What did the combination add?

For each setting, the study measured how much extra return the trend filter added when sizing was enabled, then subtracted the improvement it made without sizing. The median difference was just 0.08 percentage points in the later baseline and minus 0.04 points under stricter execution.

Only 19 combined settings averaged at least two fills a day in the later baseline. All lost money. The stress model produced no combined accounts at that pace. Even that measure counts partial fills, so it overstates how often a full purchase and sale took place.
