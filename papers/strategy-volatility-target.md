# A 60% volatility target can still mean a steep decline

A SOL rule that scaled exposure to recent volatility suffered a peak-to-trough loss above 35% in its first period. A target for annualized movement leaves open how much money the account can lose before prices recover.

## What the target controls

The rule holds SOL only when the price exceeds its 100-day simple average. It divides a 60% annual target by annualized volatility measured over 20 days of returns. With volatility at 120%, it aims for half the account. At 40%, the allocation reaches its ceiling of the full balance. An unusually quiet period can therefore leave the account fully exposed just before a large move.

## Why resizing deserves a benchmark

The original strategy needed 121 fills in the first period and 51 in the second. A forecast giving extra weight to recent moves delivered −18.79% and +12.49% on the same dates. Both approaches depended on the same trend test. To isolate the value of changing size, the comparison should include a fixed allocation on those same trend days, with realized volatility and trading charges shown for all three.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −21.83% | 35.52% | 121 | −21.46% | −24.98% |
| Dec 29, 2025 – Nov 26, 2026 | +13.18% | 21.60% | 51 | +16.48% | +16.48% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
