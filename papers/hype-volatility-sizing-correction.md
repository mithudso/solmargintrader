# The sizing error that made doing almost nothing look best

A volatility adjustment applied twice made some one-minute strategies take tiny positions. In a losing market they barely traded and therefore lost the least. Correcting the error changed three selected strategies, and all three replacements performed worse on the test data.

## How the mistake changed exposure

A volatility target invests less when expected price variation rises. The calculation must account for how many observations fall in a year. One part of the analysis began adjusting automatically for the interval between prices while another continued to apply the old compensation.

On one-minute data this reduced the intended target by a factor of about 38. Strategies using that input could win a comparison by staying nearly flat while competitors paid the cost of trading.

The November 30, 2026 review replayed three studies using their original market observations. Each contained 491,712 strategy rows. In each study all 433,536 rows without the affected component stayed unchanged.

## Three different selections

| HYPE market and one-way fee | Earlier test return | Corrected test return |
| --- | ---: | ---: |
| Coinbase at 25 basis points | −0.12% | −1.23% |
| Coinbase at 60 basis points | −0.34% | −0.89% |
| Binance at 60 basis points | −0.52% | −14.79% |

The Binance example used a full week from November 20 to 27. The corrected selection, a moving-average rule with a slope filter, made 337 exits in the test segment. The original selection had traded very little. The selected ZEC rules stayed unchanged.

A cash benchmark and a record of time invested make it easier to spot this failure. A strategy that loses less by barely participating needs to show what the few trades it does make contribute.
