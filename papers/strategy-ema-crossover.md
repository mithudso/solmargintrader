# How much evidence fits in one golden cross?

The 50-day exponential average above the 200-day average is a familiar sign of an uptrend. In these SOL windows the rule completed just one round trip apiece, and both lost money.

## Why the slow average matters

An exponential moving average gives each recent close more weight than an older close. The 50-day line reacts faster to new prices than the 200-day line. The strategy holds SOL while the faster line is higher and returns to cash otherwise. A rally can reverse while the fast average still reflects weeks of strength.

## The missing history at the start

Both initial runs started the indicators from scratch. Restoring earlier prices changed the first filtered loss from 39.42% to 43.04%. More history can change the first eligible entry even when the investor starts with the same cash. The passive alternative lost 47.72% and 42.70% over these dates. With only two completed positions in total, a smaller loss offers little evidence that the crossover can repeatedly identify exits.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −25.41% | 44.80% | 2 | −39.42% | −43.04% |
| Dec 29, 2025 – Nov 26, 2026 | −33.23% | 42.51% | 2 | −32.98% | −31.77% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
