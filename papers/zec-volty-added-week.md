# Three winning ZEC setups met a losing week

The three highest-ranked entries in a search of 6,048 ZEC perpetual configurations all lost money in the following scoring week. None reached liquidation. Ordinary gains, losses and trading costs were enough to reverse the ranking period's profits.

## How the finalists were chosen

The study paired 108 five-minute signals with 56 combinations of profit targets and stop distances. Each simulated account started with $1,000 and targeted $250 of exposure at 25 times leverage on Jupiter's GUM market.

Four one-week periods from October 14 through November 11, 2026 supplied the ranking. Each week started with a fresh balance. A configuration needed at least 24 exits in total, at least three per week, no modeled liquidations and no refused entries. Of 2,787 eligible rows, 87 gained during development.

All three finalists used the Volty volatility rule with a ten-bar lookback and a 1.5 multiplier. None used a fixed profit target.

| Entry confirmation | Stop distance | Sum of four weekly returns | November 11–18 return |
| --- | ---: | ---: | ---: |
| None | 0.8% | 2.63% | −2.79% |
| Z-score and relative strength | 1.2% | 1.49% | −3.46% |
| Relative strength alone | 0.8% | 1.36% | −3.00% |

## A different window gives a different answer

A continuous account from October 28 through November 18 earned 4.75% on the unfiltered version. That window includes two development weeks and the additional scoring week. It cannot serve as an independent confirmation.

The model charged 3.5 basis points in taker fees, two in slippage and one cent per side, plus observed hourly funding. Minute trade candles supplied approximate fill prices. The added week had appeared in an earlier study, which further limits claims of independent validation.
