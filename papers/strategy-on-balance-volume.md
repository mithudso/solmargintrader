# What on-balance volume misses about a busy day

A SOL rule based on signed daily volume lost more than half its starting capital in one window. Its small gain in the other turned into a loss when the filtered version received more price history.

## One sign for a whole day of trades

On-balance volume adds all of a day’s volume if the close rises, subtracts it if the close falls and leaves the total alone on an unchanged close. The rule holds SOL while that running sum exceeds its 20-day average. A tiny closing gain after heavy two-way trading therefore adds just as much volume as a large gain on the same turnover.

## What the comparison can establish

The first window required 54 fills. A single large-volume day can move the running sum and keep influencing its average long afterward. In the second window, excluding strong uptrends improved the initial result, but that gain failed to survive a change in starting history. Testing whether buying pressure predicts returns would need individual trades classified by which side initiated them, together with a comparison that uses price alone.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | −53.08% | 54.85% | 54 | −53.08% | −53.08% |
| Dec 29, 2025 – Nov 26, 2026 | +1.11% | 24.88% | 28 | +4.31% | −1.70% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
