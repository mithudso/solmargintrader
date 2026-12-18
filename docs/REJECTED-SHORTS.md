# Shorting rejected BTC crossovers

Version 1.0.0 · December 18, 2026 · Post hoc extension of the eight paper tests

**Keep cash as the default.** All five rejected baskets fell, yet one short lost money after costs. Most of the simulated gain came from the November 2025 trade. We tested this after seeing those five losses. The result is a reason to log future rejections, with no evidence yet that the advantage will repeat.

## What could be known at entry

Whenever BTC crossed above its 200-day average, we tested whether seven hypothetical closes at the same price would allow the average to catch up. If so, we shorted the nine-coin basket at the next daily open. We covered after BTC actually closed back at or below its average, again at the next open. Every rejection counted. We used no future losers list.

Each short starts with aggregate notional equal to the portfolio's current capital. Each coin gets one ninth by dollar value. Units stay fixed until cover. Sale proceeds cannot fund another position. The daily long strategy still uses equal-weight rebalancing on accepted periods. In the switching strategy the two sets of trades never overlap.

| 2022–25, Kraken spot prices | Cumulative return | Maximum drawdown at daily opens |
|---|---:|---:|
| Cash | 0% | 0% |
| Long on durable crossings, cash on rejections | +106.31% | 51.09% |
| Short rejected crossings only | +5.78% | 13.59% |
| Long on durable crossings, short on rejections | +118.23% | 50.81% |
| Short from each new BTC cross below the average until recovery | −63.98% | 70.01% |

Shorting every upward crossover instead would have exhausted the model's equity by December 24, 2023. A real venue could liquidate much sooner. The short-only result compounds on top of long wealth, so 5.78% adds 11.92 percentage points to the combined return.

## The five trades

| Short entry UTC | Cover UTC | Basket price change | Short after modeled costs |
|---|---|---:|---:|
| 2024-07-14 | 2024-08-04 | −4.70% | +0.56% |
| 2025-03-13 | 2025-03-14 | −2.43% | +0.67% |
| 2025-03-15 | 2025-03-17 | −1.30% | −0.59% |
| 2025-10-20 | 2025-10-23 | −2.04% | +0.03% |
| 2025-11-01 | 2025-11-04 | −7.04% | +5.07% |

During the 21-day trade the basket rose 11.79% against the short at one daily open. The five positions together accrued 180 four-hour rolls across 30 invested days. No further rejection occurred from January through September 2026. The earlier nine-asset calibration period from June 17 through December 2021 also had none. A separate ETH/ZEC comparison from January 13, 2018 through June 16, 2021 found one rejection in May 2021, worth +11.95% under the model. It has a different asset universe.

## Costs and failure cases

Let R be the mean of cover price divided by entry price across the assets. With trading cost c and financing rate f in fractions, the modeled short return is `1 − R − c × (1 + R) − f × (1 + completed four-hour periods)`. This charges trading costs on each leg's actual notional. Financing uses the opening dollar value for simplicity. The venue charges based on the extension of margin. The exact historical conversion path and rates are unknown.

| Short-only scenario | Five-trade return |
|---|---:|
| No costs | +18.65% |
| 82 basis points per side, no financing | +9.69% |
| Same trading cost, 2 bp to open and 2 bp every four hours | +5.78% |
| Same base case excluding the strongest trade | +0.67% |
| Double financing to 4 bp per charge | +1.93% |
| Double financing and exclude the strongest trade | −2.64% |
| 110 bp per side with base financing | +2.93% |
| Base costs and one additional day of delay on both legs | +11.43% |

The delay result uses the same five episodes. Choosing the better delay from those observations would bias the result. The 82 bp cost keeps the prior spot study comparable. The financing inputs are sensitivity scenarios informed by the current fee schedule. Historical borrow inventory, account eligibility, collateral requirements, intraday price extremes and executable quantity remain unknown. These are spot-price simulations. No margin positions were opened.

The alternative of reversing whole losing strategies was also weak. In 2022–25, shorting the qualifying SOL round trips lost 2.73%, shorting the second shocks lost 44.49%, and shorting the defensive trend periods lost over 99%. Trading costs apply in both directions. The persistence short lost 33.87% in 2022–25 and gained 6.96% in January–September 2026.

## Sources and reproduction

The same pinned Kraken archive inputs and long-only definitions are described in /Users/mitch/dev/solmargintrader/docs/SIGNAL-EXPERIMENTS.md

Kraken margin charges and rate variability

https://support.kraken.com/articles/206161568-what-are-the-fees-opening-and-rollover-for-trading-using-margin-

Margin pair eligibility varies by customer and jurisdiction

https://support.kraken.com/articles/227876608-margin-trading-pairs-and-their-maximum-leverage

The complete sensitivity tables are in /Users/mitch/dev/solmargintrader/research/results/rejected_shorts.json

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -W error -m research.opportunities.rejected_shorts --check
/Users/mitch/.venvs/solmargin-research/bin/python -W error -m unittest research.tests.test_opportunity_rejected_shorts
```
