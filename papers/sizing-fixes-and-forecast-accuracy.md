# A better position-size calculation left forecasts unchanged

Correcting two volatility calculations changed how much Solana a strategy held without changing which direction it predicted. Both corrected versions lost slightly more on the hourly test period. The November 9, 2026 comparison shows why better accounting can produce a less attractive result.

## Fix the time scale

The original calculation treated hourly observations as if they were daily when converting price variation to an annual rate. The revision inferred how often prices arrived from their timestamps. That changed exposure and generated extra adjustments, each carrying trading costs.

The study compared 34 rules on four datasets, with original and revised versions and two time segments. All 544 final evaluations completed. An earlier attempt had gaps in the hourly history. The final test used the last 1,323 of 4,410 consecutive observed hourly bars, without filling missing prices.

| Hourly SOL rule | Original return | Revised return | Directional accuracy in both versions |
| --- | ---: | ---: | ---: |
| Volatility target | −11.50% | −12.24% | 46.02% |
| Greater weight on recent volatility | −11.50% | −12.43% | 46.02% |

## Measure what could have been traded

The review also distinguished a change between closing prices from a return available after acting at the next open. A price gap can make those directions disagree.

Across comparable scorecard calls, both versions got 149 of 318 directions right, or 46.86%. Calling the most common outcome on the same active bars would have scored 50%. The forecasts covered only 11.87% of observations.

These corrections made the simulation easier to interpret. They offered no measured improvement in forecasting, and observed fills would still be needed to assess execution.
