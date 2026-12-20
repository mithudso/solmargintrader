# How a flat price produced five losing trades

A strategy designed to buy sharp dips fired five times in a market where the price never moved. Fees and slippage alone reduced the simulated account by 2.664%. The cause lies in how two indicators handled a flat window.

## Two conditions that a flat market met

The trigger requires a Relative Strength Index below 30 and contact with the lower Bollinger Band. It holds for three bars with the optional stop disabled. In a controlled example, each of 140 daily candles had every price set to 100 and volume set to one. With neither gains nor losses the trigger calculated an index of zero. With no price dispersion, the lower band equaled the unchanged low.

## What the historical results can tell us

A separate RSI calculation assigned a neutral 50 to the flat series and placed no orders. The trigger completed five round trips including its final sale. That example establishes a formula discrepancy. It gives no estimate of how often actual SOL prices met those exact conditions. The historical results below would need a replay with neutral handling and a count of affected entries before attributing losses to that discrepancy.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +3.79% | 4.37% | 2 | +3.79% | +0.23% |
| Dec 29, 2025 – Nov 26, 2026 | −26.72% | 27.86% | 12 | −26.72% | −36.10% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
