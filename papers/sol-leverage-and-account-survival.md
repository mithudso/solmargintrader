# How often did leveraged SOL accounts survive?

At 20 times leverage, 99.4% of simulated paths included at least one liquidation. Even at twice the exposure, 15.2% of paths saw account equity drop to a tenth of its starting value or less.

## What counted as a path

The simulation used 1,875 daily SOL candles from June 17, 2021 through August 4, 2026. It tested 25 fixed strategies, combining two test periods at a time from eight historical blocks. Some combinations lacked enough earlier data to calculate their indicators. That left 514 paths per leverage tier.

| Exposure | Median return | Paths with liquidation | Paths falling to 10% of starting equity or less |
| --- | --- | --- | --- |
| 1× | −12.80% | 0.0% | 0.2% |
| 2× | −36.53% | 14.6% | 15.2% |
| 5× | −94.82% | 62.1% | 66.3% |
| 20× | −100.00% | 99.4% | 95.1% |

## What changed when costs were corrected

The rerun lowered hourly borrowing on long positions from a stress assumption of 0.8 basis points to an observed 0.152. Trading still cost six basis points per side plus two basis points of slippage. The model assumed a further adverse 50 basis points at liquidation.

Finer prices were available for only part of the history. Other days relied on daily extremes. Paths reuse periods and combine different strategies, so the percentages describe this simulation and cannot serve as independent estimates of any trader's future risk.
