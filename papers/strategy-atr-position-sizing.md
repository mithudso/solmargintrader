# A 1% risk budget does not cap a loss at 1%

A range-based rule kept the largest decline below 4% in each SOL simulation. Its protection came from limiting exposure. A sharp fall could still travel well beyond the distance used to size the position.

## How a wider daily range shrinks the position

The rule only buys above the 100-day average. It measures typical movement with a 14-day average true range (ATR), which includes gaps from the prior close. It sizes the holding so that a move of two ATRs against it would consume 1% of equity at the entry size. If two ATRs equal 10% of price, that calculation allocates 10% of the account. Exposure cannot exceed the account value.

## Where the loss can exceed the budget

The model recalculates at daily boundaries and places no stop inside a day. A 20% drop on that illustrative position would cost about 2% of the account before charges. The two historical runs also required 243 fills in total. A useful comparison would hold a fixed small allocation on exactly the same trend days and charge both for every adjustment.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −1.27% | 3.87% | 149 | −1.26% | −1.60% |
| Dec 29, 2025 – Nov 26, 2026 | +2.58% | 2.90% | 94 | +2.86% | +2.86% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
