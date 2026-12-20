# Buying short rebounds during a Zcash selloff

A five-minute spot strategy grew a simulated $10,000 account to $10,248.71 while buying and holding ZEC left $9,499.66. The test lasted just eight hours and forty minutes, and increasing commission turned the gain into a loss.

## How the three votes worked

The strategy could hold Zcash and dollars without borrowing. Three indicators each controlled a third of the account after a warm-up of 20 completed five-minute candles.

- The 14-period relative strength index entered below 30 and exited above 50.
- A standardized distance from the 20-close average entered at or below −2 and exited at or above zero.
- A Bollinger band rule entered below the lower band, two standard deviations from the average, and exited above the middle line.

The last two indicators measure similar price stretches. The distance rule used sample standard deviation, while the band used population standard deviation. Their votes can differ without providing independent information.

The account adjusted at the next opening price. Price movement could require rebalancing even with the same number of votes.

## What the test cost

The Coinbase ZEC/USD data contained gaps. The longest continuous segment supplied 521 complete five-minute candles. The final 104 ran from 11:05 to just before 19:45 UTC on November 12, 2026.

| Commission per fill | Account return | Worst decline |
| --- | --- | --- |
| 0.10% | 2.49% | 1.32% |
| 0.15% | 2.18% | 1.37% |
| 0.25% | 1.56% | 1.47% |
| 0.60% | −0.56% | 1.81% |

Each row kept the rule fixed and added 0.02% for execution per fill. The lowest-cost scenario involved 28 fills, including 13 sales. At the highest fee, simply holding cash beat both alternatives.

The strategy emerged from a broad search. This brief historical sample contains no observations of actual order fills, partial execution or delays. Repeated selloffs without quick rebounds could produce a very different outcome.
