# The SOL strategy that waited for calm and never bought

A strategy designed to invest only in calm uptrends recorded no trades in its first window. Giving it earlier prices changed that flat result to a 17.64% loss. A quiet account can conceal a shortage of data.

## A moving definition of calm

The rule calculates volatility from 20 days of returns and compares it with a trailing median using a 250-day lookback. It buys only when volatility is at or below that cutoff and the close exceeds the 100-day average. The threshold comes from past observations. A hidden Markov model would estimate unobserved market states and would require a separate test.

## Why the start date matters

A 333-day test leaves little time for decisions after the rule has built that volatility history. In the second period the original rule recorded only four fills. A further market filter turned a small loss into a gain, with a larger gain after adding earlier observations. Those variations show sensitivity to which days were eligible. A clearer comparison would begin the calm-market rule and the trend-only rule with equal price history and report how often the calm condition kept the account out.

## Two 333-day SOL simulations

| Dates | Net return | Largest decline from peak | Fills | With filter | Filter with prior prices |
|---|---|---|---|---|---|
| Jan 30 – Dec 28, 2025 | 0.00% | 0.00% | 0 | 0.00% | −17.64% |
| Dec 29, 2025 – Nov 26, 2026 | −1.29% | 14.34% | 4 | +2.30% | +10.91% |

The daily SOL study used Hyperliquid perpetual prices as a proxy for unleveraged purchases. Each period began with $10,000. Trades filled at the next open with a 0.25% fee and 0.02% slippage per side. Any remaining position sold at the final close. The model omitted funding, changing spreads and market depth.

The first three figures describe the original rule. The filter skipped a market condition only if at least 20 invested days followed it in training and skipping it improved wealth. The last column also uses prior prices to initialize the rule. All versions reuse the same historical dates.
