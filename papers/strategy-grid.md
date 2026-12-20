# How a falling average changes a SOL grid

Buying progressively larger shares of SOL as it fell below its average produced 243 fills and two losing periods. A rolling reference price changed both the size of the position and the meaning of each rung.

## Where the first purchase happens

The rule targets one quarter of the account as soon as SOL closes below its 50-day average. At a 5% discount it aims for half, at 10% for three quarters and at 15% for full exposure. The next day’s average can move even if price stands still. That shift alone can change the target and force a trade.

## A limit order would answer a different question

A resting grid would need actual orders at specific prices, a record of which orders filled and a rule for selling each lot. This test adjusted the total investment at daily openings. Providing earlier price history deepened the first loss from 1.05% to 28.40%. A moving reference can put existing capital at risk much sooner. The two versions would need identical starting inventory and a common end valuation before their results could be compared.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −1.05% | 31.01% | 115 | −1.05% | −28.40% |
| Dec 29, 2025 – Nov 26, 2026 | −20.71% | 32.01% | 128 | −20.71% | −37.66% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
