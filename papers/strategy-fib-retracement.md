# Did a Fibonacci pullback identify a better entry in SOL?

Three round trips produced a 39.91% gain in the first period. Giving the same rule access to the preceding price history cut that gain to 4.03%. What counted as a pullback depended on which swing the rule could see.

## Where the retracement begins

The strategy identifies an upswing over a 60-day range. It waits for the price to give back between 38.2% and 78.6% of that rise and turn upward. The percentages refer to the distance from trough to peak. A 50% retracement of a rise from 100 to 120 lands at 110. The position exits on a recovery to the high or a break below the permitted zone.

## Could ordinary pullbacks explain it

The second window also contained only three round trips. Adding prior prices deepened that loss. To learn whether these particular ratios add anything, a comparison would keep the same swing definition and rebound requirement, then move both boundaries together while preserving the width of the zone. That would separate an effect of the ratios from the simpler habit of buying after a bounce.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | +39.91% | 29.45% | 6 | +39.91% | +4.03% |
| Dec 29, 2025 – Nov 26, 2026 | −22.04% | 34.28% | 6 | −22.04% | −32.94% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
