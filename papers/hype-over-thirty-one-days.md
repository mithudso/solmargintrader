# A 31-day look at HYPE trades

One ten-minute HYPE reversal rule gained 5.89% in the final stretch of a month-long test. It closed positions only nine times. A five-minute rule that also looked promising in selection lost 7.37% in the same cost scenario.

## A full month of minute prices

The comparison used 44,640 consecutive one-minute candles from Binance HYPE/USDT between October 27 and November 27, 2026, with both boundaries at 08:49 UTC. The simulated accounts began with 10,000 USDT, held HYPE or cash and entered at the next opening price.

The study considered 1,707 templates with six filtering and comparison choices, four intervals and four fee levels. The first 60% of observations supplied training history. The next 20% selected a rule before the final 20% was examined.

## The same rule at three prices

The ten-minute selection combined a 45-bar relative strength index with a fitted price cycle. It looked for readings below 35 and used 55 as the exit threshold. Each fee scenario added two basis points per fill for execution.

| Commission per fill | Validation return | Final return |
| --- | --- | --- |
| 0.10% | 7.90% | 5.89% |
| 0.15% | 6.40% | 4.94% |
| 0.25% | 3.46% | 3.07% |

## What changed after a sizing error surfaced

The original ten-minute selection at 0.60% commission used a volatility target. A calculation error made those positions too small. The November 30 correction covered a week on Binance and a month on Coinbase. This 31-day Binance comparison remains uncorrected.

The reversal rule in the table did not use that sizing calculation. Its returns describe the original simulation. Its ranking could change if the competing rules were rerun.

A separate search of 26 features found no predictive association after correcting for the number of comparisons. The nine exits and lack of an order book capacity model limit what the selected returns can establish.
