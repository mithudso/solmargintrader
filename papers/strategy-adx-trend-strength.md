# Why a strong trend can still lose money on SOL

An index of trend strength near its threshold tells a trader little about the direction of the next move. Adding a second check for upward movement still left the rule underwater in both historical periods.

## Strength and direction are separate questions

The 14-day Average Directional Index (ADX) measures how strongly one direction dominates. A falling market can score just as highly as a rising one. This rule holds SOL only when ADX exceeds 25 and the positive directional indicator leads its negative counterpart. Each uses smoothed prices, so an established trend can weaken before the indicators change sides.

## The cost of excluding uncertainty

In the second period the basic rule came close to breaking even. A separate filter learned to stay out when the market classification was uncertain. That decision increased the number of fills from six to 20 and deepened the loss to 11.07%. A filter can introduce exits and reentries even as it reduces time invested. Comparing time in the market and fees on the same days would help separate those effects.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −34.03% | 35.06% | 8 | −34.03% | −34.96% |
| Dec 29, 2025 – Nov 26, 2026 | −0.13% | 15.54% | 6 | −11.07% | −16.20% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
