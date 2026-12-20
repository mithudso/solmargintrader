# What one trip above a 200-day average can tell us

A SOL strategy that waited for price to exceed its 200-day average finished the second period slightly ahead. It bought once and sold once. An investor looking for repeated evidence of trend timing has just one example there.

## The value of waiting in cash

The rule holds SOL while the close exceeds the simple average of the latest 200 closes. Below that line it keeps cash. When a test begins without earlier prices, the average takes much of a 333-day period to form. A large portion of the account’s protection can come from the days it had no opportunity to invest.

## How to separate timing from low exposure

A passive holding lost 47.72% and 42.70% in these windows. The trend rule suffered smaller final losses, yet its first peak-to-trough decline still exceeded 33%. A fairer benchmark would hold the same average share of capital in SOL over the eligible days and keep the rest in cash. Comparing both accounts from the first date the 200-day line was available would help identify the value of the signal.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −9.71% | 33.17% | 2 | −26.67% | −32.22% |
| Dec 29, 2025 – Nov 26, 2026 | +0.76% | 29.38% | 2 | −7.38% | −7.38% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
