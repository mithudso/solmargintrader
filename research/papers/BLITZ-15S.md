# Blitz at 15 seconds: what comes before a big move, and what calls its direction

Version: 1.1.0 (section 4: signals combined, a hedge at two leverages, and Perps at 25× and 50×). Earlier: 1.0.0. Data:
- Binance 1 second candles for SOL, BTC, ETH, ZEC and HYPE, 2026-11-01 to 2026-11-28 (28 days; BTC lacks 2026-11-15).
- The Pyth oracle price that 1000x trades against, from the market recorder, 2026-11-28 10:37 to 2026-11-29 13:51 UTC (24 hours with a few gaps, the same five coins).
- The scalp study's base (BTC and ZEC, 33 hours) and live recordings.

2026-11-29.

The owner asked (2026-11-29): "Blitz lets you set a timer of 15 seconds. Can you focus your next set of analysis on identifying correlations that precipitate a larger price variation? And also if there is a strategy that more reliably has a known price variation 15s later?"

## Short answer

- **The size of the next 15 seconds can be foreseen; its direction barely can.**
  - The busier the last minute was, the bigger the next 15 seconds' move. This held on all five coins, on 14 days held out of the discovery and on Jupiter's own oracle. Rank correlation was 0.28 to 0.44.
  - In the busiest tenth of minutes, the next move averaged 1.8 to 2.4 times its usual size. Moves of 10 bp or more were 2.5 to 4 times as common.
  - Moves are also about 1.6 times larger from 14:24 to 16:48 UTC (the US open). They are smaller when the price has not changed for a few seconds.
- **The most reliable calls of direction 15 seconds ahead:**
  - Following the last second's or the last 15 seconds' move: right 59% to 67% of the time on Jupiter's oracle for SOL, BTC and ETH, filled at once.
  - BTC having just jumped while the other coin has not moved yet: 54% to 64%.
  - The window's own strong call: 59% on 24 hours of oracle data.
  - Each is mostly gone by a 2 second fill (51% to 62%) and is a coin flip by 5 seconds.
- **None of them makes Blitz pay.** The moves they call average under 1 bp, and the 1000x payout cannot pay on a move that small. It charges a 0.2 bp close fee on every close (1% of the collateral at 500×, 2% at 1,000×). It pays a winning move well under its linear value until the move is several basis points. And it charges a losing move in full. To break even, a 15 second call must be right 84% of the time on 2 bp moves, 68% on 5 bp moves and 61% on 10 bp moves, at either leverage. Almost every signal tested lost 0.3% to 6% of the collateral per trade. The few cells above zero were inside their error (ZEC following BTC on the oracle: +2.3% ± 3.7%), and none was positive on every coin.
- **A long and a short Blitz opened together** bet on the size alone. The loser loses at most its collateral; the winner pays more than in proportion. That pays only when the move reaches about 15 bp in 15 seconds at 1,000× (26 bp at 500×). Opened in the busiest hundredth of minutes it came closest: about +4% ± 5% per pair on ZEC over 28 days, losses on the other coins. On 24 hours of oracle data the point estimates were positive but on 16 to 29 pairs a coin, well inside their error.

Nothing here was traded. Every figure is a count over recorded prices, and nothing was fitted on the half it is scored on.

## What a 15 second Blitz needs

A Blitz position cannot be closed early. It pays the 1000x payout on the move from its fill to the price 15 seconds later, and it is liquidated if the price reaches its bust price on the way (19.8 bp against it at 500×, 9.8 bp at 1,000×). For a move of a given size, the hit rate a call needs to break even is the same at any leverage up to the bust, since every figure scales with it:

| 15 s move | Net if the call was right (500×) | Net if it was wrong (500×) | Hit rate needed |
|---|---|---|---|
| 1 bp | −0.21% | −6.00% | none suffices |
| 2 bp | +2.12% | −11.00% | 83.8% |
| 3 bp | +5.19% | −16.00% | 75.5% |
| 5 bp | +12.35% | −26.00% | 67.8% |
| 7 bp | +20.17% | −36.00% | 64.1% |
| 10 bp | +32.45% | −51.00% | 61.1% |
| 15 bp | +53.53% | −76.00% | 58.7% |

The average 15 second move was 2.7 to 6.5 bp on Binance (BTC to ZEC) and 1.6 to 4.9 bp on the oracle over the 24 hours. So a call must be right three times in four on an ordinary move.

## 1. What comes before a bigger 15 second move

Each reading was taken at the second of entry, from that second and earlier. The readings' tenths were cut on 2026-11-01 to 14 and scored on 2026-11-15 to 28 (Binance, the liquidation path from each second's close).

| Reading at entry | Rank correlation with the next 15 s move size (SOL / BTC / ETH / ZEC / HYPE) | Move size in its top tenth, × the average | Share of 15 s moves ≥ 10 bp: its top tenth vs all |
|---|---|---|---|
| Volatility of the last minute (rv60) | +0.33 / +0.39 / +0.39 / +0.31 / +0.30 | 1.80 / 1.82 / 2.00 / 1.99 / 1.77 | 21% vs 6% / 11% vs 3% / 20% vs 5% / 48% vs 20% / 30% vs 11% |
| Volatility of the last 5 minutes (rv300) | +0.34 / +0.40 / +0.39 / +0.30 / +0.32 | 1.82 / 1.84 / 1.99 / 1.95 / 1.79 | 21% vs 6% / 11% vs 3% / 20% vs 5% / 48% vs 20% / 30% vs 11% |
| Range of the last 30 s | +0.30 / +0.35 / +0.36 / +0.27 / +0.27 | 1.78 / 1.79 / 1.91 / 1.88 / 1.71 | 20% vs 6% / 11% vs 3% / 18% vs 5% / 45% vs 20% / 28% vs 11% |
| Volatility of the last 15 s | +0.29 / +0.35 / +0.36 / +0.28 / +0.26 | 1.76 / 1.81 / 1.97 / 1.94 / 1.70 | 20% vs 6% / 11% vs 3% / 20% vs 5% / 47% vs 20% / 28% vs 11% |
| Volatility of the last 5 s | +0.24 / +0.30 / +0.30 / +0.24 / +0.22 | 1.65 / 1.73 / 1.87 / 1.81 / 1.59 | 18% vs 6% / 11% vs 3% / 18% vs 5% / 44% vs 20% / 25% vs 11% |
| Volume of the last 15 s against the 5 minute rate | +0.07 / +0.08 / +0.08 / +0.06 / +0.08 | 1.08 / 1.12 / 1.11 / 1.15 / 1.08 | 7% vs 6% / 4% vs 3% / 7% vs 5% / 23% vs 20% / 13% vs 11% |
| Trades in the last 15 s against the 5 minute rate | +0.07 / +0.08 / +0.07 / +0.07 / +0.07 | 1.11 / 1.11 / 1.15 / 1.15 / 1.06 | 8% vs 6% / 4% vs 3% / 7% vs 5% / 23% vs 20% / 12% vs 11% |
| Range of 30 s against 5 minutes | +0.05 / +0.09 / +0.09 / +0.05 / +0.06 | 1.07 / 1.12 / 1.16 / 1.11 / 1.08 | 7% vs 6% / 4% vs 3% / 7% vs 5% / 22% vs 20% / 13% vs 11% |
| Taker buy/sell imbalance of the last 15 s | -0.01 / -0.00 / -0.00 / -0.00 / +0.00 | 0.74 / 0.72 / 0.65 / 0.85 / 0.72 | 2% vs 6% / 1% vs 3% / 1% vs 5% / 15% vs 20% / 4% vs 11% |
| Second of the minute | -0.03 / -0.02 / -0.03 / -0.04 / -0.04 | 0.99 / 0.99 / 0.99 / 0.97 / 0.97 | 6% vs 6% / 3% vs 3% / 5% vs 5% / 18% vs 20% / 10% vs 11% |
| Seconds since the price last changed | -0.15 / -0.15 / -0.18 / -0.14 / -0.17 | 0.67 / 0.67 / 0.58 / 0.69 / 0.64 | 1% vs 6% / 1% vs 3% / 1% vs 5% / 9% vs 20% / 3% vs 11% |

The same readings on Jupiter's oracle, the 24 hours scored on their second half:

| Reading at entry | Rank correlation (SOL / BTC / ETH / ZEC / HYPE) | Top tenth, × the average |
|---|---|---|
| Volatility of the last minute (rv60) | +0.32 / +0.43 / +0.44 / +0.28 / +0.28 | 2.03 / 2.36 / 2.19 / 1.88 / 1.79 |
| Range of the last 30 s | +0.28 / +0.39 / +0.42 / +0.24 / +0.22 | 1.98 / 2.40 / 2.33 / 1.91 / 1.75 |
| Volatility of the last 5 s | +0.22 / +0.34 / +0.31 / +0.21 / +0.16 | 1.78 / 2.38 / 2.29 / 1.58 / 1.67 |
| Seconds since the price last changed | -0.10 / -0.14 / -0.12 / +0.01 / -0.05 | 0.77 / 0.64 / 0.64 / 1.00 / 0.84 |

Mean 15 second move size (bp) by time of day, 2026-11-15 to 28 (Binance):

| Hours (UTC) | SOL | BTC | ETH | ZEC | HYPE |
|---|---|---|---|---|---|
| 00.0–02.4 | 3.7 | 2.6 | 3.4 | 6.5 | 4.5 |
| 02.4–04.8 | 3.9 | 2.9 | 3.4 | 6.9 | 4.7 |
| 04.8–07.2 | 3.3 | 2.5 | 2.9 | 5.8 | 4.0 |
| 07.2–09.6 | 3.3 | 2.5 | 2.9 | 5.7 | 4.0 |
| 09.6–12.0 | 2.9 | 2.1 | 2.5 | 5.3 | 3.8 |
| 12.0–14.4 | 3.9 | 3.0 | 3.5 | 6.7 | 4.7 |
| 14.4–16.8 | 5.9 | 4.6 | 5.5 | 9.9 | 7.0 |
| 16.8–19.2 | 3.9 | 2.9 | 3.4 | 7.0 | 5.1 |
| 19.2–21.6 | 3.2 | 2.3 | 2.8 | 5.6 | 4.5 |
| 21.6–24.0 | 2.8 | 1.9 | 2.3 | 5.4 | 3.6 |

What this means:
- **Volatility clusters.** The last minute's or five minutes' volatility is the best single forecast of the next 15 seconds' size, and it held out of sample on every coin.
- **The others add little.** The last few seconds' move, volume surges and the range give little beyond that.
- **Some readings carry nothing.** The second of the minute carries nothing. A stale price (no change for several seconds) means a smaller move.
- **The US open stands out.** The hours around it are the busiest of the day on every coin.

## 2. What calls the direction 15 seconds ahead

### The window's own calls, on the oracle

Each trade opens the second the signal turns on, fills 0, 2 or 5 seconds later, and closes 15 seconds after the fill. One trade at a time. Cells: hit rate · mean move its way · Blitz net at 500× / 1,000× (trades).

| Signal | Fill after | Base 60% | Base 40% | Recorder 24 h |
|---|---|---|---|---|
| follow strong call | 0 s | 55.1% · +0.70 bp · -2.6% / -3.8% (5977) | 57.9% · +0.86 bp · -1.6% / -2.1% (3326) | 59.2% · +0.73 bp · -1.5% / -2.7% (14806) |
| follow strong call | 2 s | 52.9% · +0.39 bp · -3.7% / -6.0% (5534) | 53.1% · +0.30 bp · -3.8% / -6.1% (3110) | 54.6% · +0.39 bp · -2.7% / -5.0% (13761) |
| follow strong call | 5 s | 51.4% · +0.10 bp · -5.0% / -8.5% (4960) | 50.7% · +0.16 bp · -4.3% / -6.6% (2831) | 53.0% · +0.25 bp · -3.3% / -6.1% (12423) |
| follow Very strong (no crowd) | 0 s | 54.9% · +0.62 bp · -2.9% / -4.4% (5173) | 58.2% · +0.82 bp · -1.7% / -2.4% (3038) | 59.5% · +0.77 bp · -1.4% / -2.5% (13511) |
| follow Very strong (no crowd) | 2 s | 51.8% · +0.29 bp · -4.2% / -7.0% (4804) | 52.5% · +0.38 bp · -3.4% / -5.6% (2846) | 55.1% · +0.42 bp · -2.6% / -4.8% (12591) |
| follow Very strong (no crowd) | 5 s | 51.0% · +0.17 bp · -4.7% / -8.0% (4369) | 50.3% · +0.30 bp · -3.7% / -5.9% (2613) | 53.1% · +0.26 bp · -3.3% / -6.0% (11447) |
| follow Turn | 0 s | 55.2% · +0.67 bp · -2.8% / -4.2% (4656) | 57.3% · +0.72 bp · -2.0% / -3.2% (2330) | 58.5% · +0.63 bp · -2.0% / -3.7% (10234) |
| follow Turn | 2 s | 53.1% · +0.35 bp · -4.0% / -6.4% (4356) | 52.1% · +0.27 bp · -3.8% / -6.5% (2219) | 54.4% · +0.28 bp · -3.2% / -6.0% (9711) |
| follow Turn | 5 s | 51.3% · +0.22 bp · -4.6% / -7.5% (3980) | 50.6% · +0.05 bp · -4.8% / -7.5% (2081) | 52.8% · +0.22 bp · -3.5% / -6.5% (9031) |
| fade strong call | 0 s | 44.9% · -0.70 bp · -8.1% / -14.1% (5977) | 42.1% · -0.86 bp · -8.2% / -14.2% (3326) | 40.8% · -0.73 bp · -6.9% / -12.9% (14806) |
| fade strong call | 2 s | 47.1% · -0.39 bp · -6.9% / -12.2% (5534) | 46.9% · -0.30 bp · -6.1% / -9.9% (3110) | 45.4% · -0.39 bp · -5.6% / -10.5% (13761) |
| fade strong call | 5 s | 48.6% · -0.10 bp · -6.0% / -10.1% (4960) | 49.3% · -0.16 bp · -5.6% / -8.7% (2831) | 47.0% · -0.25 bp · -5.1% / -9.6% (12423) |

### Simple signals, on Binance (scored on 2026-11-15 to 28)

Cells: hit rate · mean move its way (bp) · Blitz net at 500×. σ is the last minute's 1 second volatility scaled to the window.

| Rule | Fill after | SOL | BTC | ETH | ZEC | HYPE |
|---|---|---|---|---|---|---|
| follow 1 s move ≥ 1σ | 0 s | 47.7% · -0.10 · -5.4% | 60.8% · +0.58 · -1.9% | 58.7% · +0.58 · -2.2% | 50.6% · +0.27 · -4.8% | 55.0% · +0.46 · -3.4% |
| follow 1 s move ≥ 1σ | 2 s | 49.5% · -0.07 · -5.3% | 55.9% · +0.29 · -2.9% | 54.1% · +0.26 · -3.3% | 49.2% · +0.09 · -5.6% | 52.9% · +0.26 · -4.1% |
| follow 5 s move ≥ 3σ | 0 s | 47.8% · +0.06 · -5.1% | 57.0% · +0.50 · -2.5% | 54.0% · +0.47 · -2.9% | 48.0% · +0.32 · -5.2% | 52.0% · +0.31 · -4.4% |
| follow 5 s move ≥ 3σ | 2 s | 47.6% · +0.13 · -4.9% | 52.7% · +0.22 · -3.5% | 50.7% · +0.23 · -3.8% | 48.2% · +0.19 · -5.6% | 49.5% · +0.03 · -5.6% |
| follow 15 s move ≥ 2σ | 0 s | 49.9% · +0.23 · -4.4% | 56.6% · +0.45 · -2.8% | 54.2% · +0.43 · -3.2% | 50.3% · +0.35 · -5.0% | 53.5% · +0.42 · -4.0% |
| follow 15 s move ≥ 2σ | 2 s | 50.0% · +0.21 · -4.4% | 53.3% · +0.21 · -3.7% | 50.6% · +0.18 · -4.1% | 49.2% · +0.18 · -5.8% | 51.9% · +0.25 · -4.6% |
| follow BTC's 5 s move ≥ 2σ, this coin still | 0 s | 63.7% · +0.91 · -1.1% | – | 55.9% · +0.37 · -2.7% | 52.2% · +0.56 · -4.0% | 60.5% · +1.00 · -1.4% |
| follow BTC's 5 s move ≥ 2σ, this coin still | 2 s | 55.3% · +0.32 · -3.3% | – | 52.3% · +0.18 · -3.3% | 50.1% · +0.28 · -5.2% | 54.6% · +0.45 · -3.5% |
| follow taker imbalance ≥ 0.8 | 0 s | 51.6% · +0.16 · -4.2% | 54.6% · +0.26 · -3.1% | 53.8% · +0.29 · -3.3% | 50.1% · +0.15 · -5.5% | 52.6% · +0.28 · -4.3% |
| follow taker imbalance ≥ 0.8 | 2 s | 51.1% · +0.09 · -4.5% | 52.4% · +0.12 · -3.6% | 51.3% · +0.13 · -3.9% | 49.5% · +0.06 · -5.9% | 51.7% · +0.20 · -4.6% |
| follow 15 s move ≥ 2σ, busy minute | 0 s | 50.7% · +0.40 · -4.6% | 52.3% · +0.39 · -3.8% | 50.3% · +0.42 · -4.2% | 49.5% · +0.36 · -6.0% | 50.0% · +0.14 · -6.3% |
| follow 15 s move ≥ 2σ, busy minute | 2 s | 49.1% · +0.27 · -4.9% | 49.7% · +0.15 · -4.8% | 48.4% · +0.21 · -5.1% | 49.1% · +0.38 · -5.8% | 49.9% · +0.10 · -6.3% |
| fade 15 s move ≥ 2σ, busy minute | 0 s | 49.3% · -0.40 · -7.7% | 47.7% · -0.39 · -6.8% | 49.7% · -0.42 · -7.6% | 50.5% · -0.36 · -7.3% | 50.0% · -0.14 · -6.9% |
| fade 15 s move ≥ 2σ, busy minute | 2 s | 50.9% · -0.27 · -7.3% | 50.3% · -0.15 · -6.0% | 51.6% · -0.21 · -6.8% | 50.9% · -0.38 · -7.0% | 50.1% · -0.10 · -6.7% |

### The same signals, on the oracle (scored on the second half of the 24 hours)

| Rule | Fill after | SOL | BTC | ETH | ZEC | HYPE |
|---|---|---|---|---|---|---|
| follow 1 s move ≥ 1σ | 0 s | 66.8% · +0.82 · -0.8% | 67.2% · +0.56 · -1.3% | 64.0% · +0.87 · -0.4% | 55.7% · +0.87 · -2.2% | 59.0% · +0.83 · -1.5% |
| follow 1 s move ≥ 1σ | 2 s | 58.9% · +0.45 · -2.0% | 62.0% · +0.33 · -1.9% | 56.5% · +0.37 · -2.2% | 50.7% · +0.00 · -5.4% | 50.5% · +0.26 · -3.6% |
| follow 5 s move ≥ 3σ | 0 s | 61.7% · +0.80 · -0.9% | 64.6% · +0.72 · -0.6% | 61.3% · +0.57 · -1.4% | 53.2% · +1.71 · +1.6% | 58.7% · +1.73 · +2.3% |
| follow 5 s move ≥ 3σ | 2 s | 52.9% · +0.68 · -1.2% | 58.6% · +0.49 · -1.4% | 57.2% · +0.45 · -2.1% | 49.2% · +0.74 · -2.8% | 53.2% · +1.05 · -0.4% |
| follow 15 s move ≥ 2σ | 0 s | 61.2% · +0.78 · -1.2% | 64.4% · +0.65 · -1.0% | 59.4% · +0.72 · -1.2% | 53.3% · +0.97 · -1.8% | 58.2% · +1.11 · -0.2% |
| follow 15 s move ≥ 2σ | 2 s | 56.6% · +0.52 · -2.3% | 57.1% · +0.36 · -2.0% | 56.8% · +0.51 · -1.8% | 50.0% · +0.79 · -2.1% | 54.8% · +0.74 · -1.8% |
| follow BTC's 5 s move ≥ 2σ, this coin still | 0 s | 57.9% · +0.63 · -1.2% | – | 60.5% · +0.49 · -1.3% | 53.7% · +1.87 · +2.3% | 60.4% · +1.03 · -0.6% |
| follow BTC's 5 s move ≥ 2σ, this coin still | 2 s | 55.6% · +0.52 · -1.7% | – | 54.5% · +0.41 · -1.4% | 51.6% · +1.78 · +2.0% | 55.5% · +0.79 · -1.6% |
| follow 15 s move ≥ 2σ, busy minute | 0 s | 56.1% · +1.22 · -0.6% | 50.5% · +0.83 · -1.1% | 52.9% · +1.27 · +0.2% | 50.9% · +1.51 · -0.7% | 54.4% · +2.12 · +3.3% |
| follow 15 s move ≥ 2σ, busy minute | 2 s | 53.5% · +0.74 · -2.9% | 49.0% · +0.42 · -2.6% | 50.7% · +0.73 · -1.7% | 40.9% · +0.83 · -2.0% | 50.5% · +1.24 · -0.2% |
| fade 15 s move ≥ 2σ, busy minute | 0 s | 43.9% · -1.22 · -9.4% | 49.5% · -0.83 · -8.0% | 47.1% · -1.27 · -10.5% | 49.1% · -1.51 · -9.4% | 45.6% · -2.12 · -13.1% |
| fade 15 s move ≥ 2σ, busy minute | 2 s | 46.5% · -0.74 · -6.6% | 51.0% · -0.42 · -6.0% | 49.3% · -0.73 · -8.1% | 59.1% · -0.83 · -4.0% | 49.5% · -1.24 · -8.8% |

What this means:
- **Short moves carry on for a few seconds.** On the oracle more than on Binance, since the oracle follows the market a little late. BTC leads the other coins by a few seconds.
- **None of it is enough.** The best calls are right about 60% to 67% of the time when filled at once. But the moves they call average under 1 bp, where the payout needs over 80%. At a 2 second fill most of the edge is gone, and at 5 seconds all of it.
- **Busy minutes do not help.** Following or fading a move in a busy minute gave bigger moves but no better hit rate: about 50%.

## 3. Betting on the size alone: a long and a short together

Cells: net per pair, % of both positions' collateral, at 1,000× ± its error · the same at 500× (pairs, mean move size). Filled at once.

Binance, the liquidation path from each second's close (scored on 2026-11-15 to 28):

| When | SOL | BTC | ETH | ZEC | HYPE |
|---|---|---|---|---|---|
| every 15 s | -9.4 ± 0.0 · -5.0 (80639, 3.7 bp) | -8.4 ± 0.0 · -4.4 (74879, 2.7 bp) | -8.9 ± 0.0 · -4.8 (80639, 3.3 bp) | -9.6 ± 0.1 · -6.2 (80639, 6.5 bp) | -9.6 ± 0.0 · -5.5 (80639, 4.6 bp) |
| busiest tenth of minutes (rv60) | -10.8 ± 0.3 · -6.0 (2614, 5.4 bp) | -9.4 ± 0.2 · -5.2 (2630, 4.0 bp) | -10.2 ± 0.4 · -5.8 (2126, 5.2 bp) | -7.1 ± 1.1 · -6.3 (1732, 11.1 bp) | -9.9 ± 0.4 · -6.5 (2671, 6.9 bp) |
| busiest hundredth of minutes (rv60) | -5.7 ± 2.2 · -6.8 (329, 11.7 bp) | -9.2 ± 1.5 · -6.2 (396, 8.4 bp) | -8.3 ± 2.6 · -6.8 (313, 11.0 bp) | +3.7 ± 5.3 · -3.8 (263, 20.6 bp) | -2.8 ± 2.2 · -6.8 (389, 12.8 bp) |
| a 5 s jump ≥ 3σ in the busiest tenth | -9.8 ± 1.0 · -6.3 (915, 7.7 bp) | -9.0 ± 0.6 · -5.7 (1427, 6.0 bp) | -7.3 ± 1.0 · -5.8 (1153, 7.9 bp) | +0.9 ± 2.9 · -4.4 (586, 15.4 bp) | -7.3 ± 1.1 · -6.8 (978, 9.3 bp) |

The oracle (scored on the second half of the 24 hours):

| When | SOL | BTC | ETH | ZEC | HYPE |
|---|---|---|---|---|---|
| every 15 s | -7.2 ± 0.2 · -3.8 (3266, 2.3 bp) | -6.1 ± 0.1 · -3.2 (3266, 1.6 bp) | -6.7 ± 0.2 · -3.6 (3266, 2.1 bp) | -9.4 ± 0.4 · -5.5 (3267, 4.9 bp) | -8.4 ± 0.2 · -4.6 (3267, 3.3 bp) |
| busiest tenth of minutes (rv60) | -8.2 ± 1.4 · -4.9 (99, 4.1 bp) | -7.7 ± 2.0 · -4.4 (85, 4.0 bp) | -6.0 ± 2.6 · -3.9 (113, 4.3 bp) | -8.2 ± 3.6 · -7.3 (114, 8.3 bp) | -5.3 ± 3.0 · -4.6 (110, 5.9 bp) |
| busiest hundredth of minutes (rv60) | +17.5 ± 24.1 · +4.3 (21, 14.2 bp) | +4.5 ± 12.7 · -4.6 (16, 10.2 bp) | +33.6 ± 34.5 · +9.3 (18, 19.1 bp) | +77.2 ± 50.2 · +22.5 (20, 31.1 bp) | +18.2 ± 14.6 · +2.2 (29, 14.8 bp) |
| a 5 s jump ≥ 3σ in the busiest tenth | -6.6 ± 3.0 · -5.1 (58, 5.5 bp) | -6.5 ± 3.0 · -4.6 (63, 5.4 bp) | -2.2 ± 5.1 · -3.3 (72, 7.9 bp) | +9.5 ± 21.7 · +2.3 (49, 14.7 bp) | +2.1 ± 6.6 · -1.6 (77, 8.5 bp) |

A pair loses on an ordinary move: both pay the close fee, and the winner earns less than the loser loses. It gains only when the move passes about 15 bp at 1,000× (26 bp at 500×). The busiest hundredth of minutes averages 8 to 21 bp on Binance, and 10 to 31 bp on the oracle, so it is the only place it comes close.

With each second's high and low on Binance as the path (trade wicks inside a second, which the oracle need not show), every figure is worse; the files have both. Whether 1000x lets one wallet hold a long and a short Blitz on the same coin at once was not checked; it allows any number of positions.

## 4. Signals combined, a hedge at two leverages, and Perps at 25× to 50×

The owner asked (2026-11-29):
- Hedge the risk: 1,000× on the side more likely to win, and 500× on the other side.
- Combine slope, shape and BTC as a few-second predictor.
- Do all this on Perps at 25× to 50×.

`extension/tools/scalp-blitz-combos.mjs` measures it on the oracle recordings with the window's own code. Each second gets six votes, each its way or none:
- the strong call;
- the 5 s and 10 s slopes;
- the chart's shape over 30 s;
- BTC's last 5 s move, when it is at least twice its usual 5 s move (for the other coins);
- the coin's own last 1 s move, when it is at least its usual one.

Signals are single votes and combinations that must all agree. Each trade is paid six ways:
- Blitz at 1,000× and at 500×.
- The hedge: the signal's side at 1,000× plus the other side at 500×, equal collateral, net per pair.
- Perps at 25× and 50×: the leveraged move less a taker fee each way. That is 6 bp plus at least 1 bp of impact on Jupiter Perps for SOL, BTC and ETH, and 3.5 bp on GUM for ZEC and HYPE.
- Perps at 25× with GUM's 0.5 bp maker fee each way, as if both orders filled resting on the book.

On the 24 hours of oracle data (cells: mean net, % of collateral per trade):

| Signal | Fill after | Trades | Hit | Move its way (bp) | Blitz 1,000× | Blitz 500× | Hedge: 1,000× its way + 500× the other | Perps 25× | Perps 50× | Perps 25×, maker fees |
|---|---|---|---|---|---|---|---|---|---|---|
| strong call | 0 s | 14806 | 59.2% | +0.73 | −2.71 ± 0.36 | −1.52 | −4.79 | −2.61 | −5.21 | −0.07 ± 0.01 |
| strong call | 2 s | 13761 | 54.6% | +0.39 | −5.04 ± 0.36 | −2.75 | −5.31 | −2.69 | −5.39 | −0.15 ± 0.01 |
| BTC lead | 0 s | 6648 | 59.6% | +0.94 | −1.40 ± 0.65 | −0.92 | −4.72 | −2.39 | −4.78 | −0.02 ± 0.02 |
| BTC lead | 2 s | 6372 | 55.0% | +0.61 | −3.97 ± 0.72 | −2.19 | −5.20 | −2.47 | −4.95 | −0.10 ± 0.02 |
| 1 s jump | 0 s | 18107 | 58.9% | +0.65 | −3.50 ± 0.30 | −1.98 | −5.14 | −2.58 | −5.15 | −0.09 ± 0.01 |
| 1 s jump | 2 s | 16519 | 54.6% | +0.35 | −5.25 ± 0.32 | −2.94 | −5.38 | −2.65 | −5.30 | −0.16 ± 0.01 |
| call + 5 s slope + shape | 0 s | 13596 | 59.4% | +0.77 | −2.49 ± 0.38 | −1.40 | −4.77 | −2.60 | −5.21 | −0.06 ± 0.01 |
| call + 5 s slope + shape | 2 s | 12670 | 55.0% | +0.43 | −4.73 ± 0.38 | −2.58 | −5.22 | −2.69 | −5.38 | −0.14 ± 0.01 |
| call + BTC lead | 0 s | 4580 | 60.3% | +1.14 | −0.02 ± 0.91 | −0.18 | −4.28 | −2.42 | −4.84 | +0.04 ± 0.03 |
| call + BTC lead | 2 s | 4450 | 55.0% | +0.71 | −2.95 ± 0.89 | −1.66 | −4.82 | −2.52 | −5.05 | −0.07 ± 0.03 |
| BTC lead + 1 s jump | 0 s | 4816 | 60.2% | +1.04 | −0.69 ± 0.86 | −0.60 | −4.54 | −2.40 | −4.80 | +0.01 ± 0.03 |
| BTC lead + 1 s jump | 2 s | 4671 | 55.0% | +0.66 | −3.25 ± 0.86 | −1.91 | −4.91 | −2.49 | −4.98 | −0.08 ± 0.03 |
| BTC lead + 5 s slope + shape | 0 s | 5628 | 58.9% | +0.94 | −1.41 ± 0.75 | −0.90 | −4.62 | −2.43 | −4.86 | −0.01 ± 0.02 |
| BTC lead + 5 s slope + shape | 2 s | 5436 | 54.5% | +0.61 | −3.80 ± 0.78 | −2.10 | −5.08 | −2.51 | −5.02 | −0.10 ± 0.02 |
| call + slopes + shape + BTC lead | 0 s | 4254 | 59.4% | +1.10 | −0.38 ± 0.98 | −0.36 | −4.33 | −2.44 | −4.89 | +0.02 ± 0.03 |
| call + slopes + shape + BTC lead | 2 s | 4142 | 54.7% | +0.69 | −3.06 ± 0.95 | −1.71 | −4.81 | −2.54 | −5.09 | −0.08 ± 0.03 |
| 4 or more of 6 votes, none against | 0 s | 16465 | 59.3% | +0.68 | −3.15 ± 0.33 | −1.76 | −4.99 | −2.60 | −5.20 | −0.08 ± 0.01 |
| 4 or more of 6 votes, none against | 2 s | 15155 | 54.3% | +0.38 | −5.16 ± 0.34 | −2.79 | −5.40 | −2.68 | −5.35 | −0.15 ± 0.01 |

The best combination, the strong call with BTC's lead, on every recording:

| Recording | Fill after | Trades | Hit | Move its way (bp) | Blitz 1,000× | Blitz 500× |
|---|---|---|---|---|---|---|
| Recorder 24 h | 0 s | 4580 | 60.3% | +1.14 ± 0.11 | −0.02 ± 0.91 | −0.18 ± 0.47 |
| Recorder 24 h | 2 s | 4450 | 55.0% | +0.71 ± 0.11 | −2.95 ± 0.89 | −1.66 ± 0.46 |
| Base 60% | 0 s | 1106 | 53.0% | +0.99 ± 0.29 | −1.94 ± 2.13 | −2.33 ± 1.18 |
| Base 60% | 2 s | 1070 | 50.5% | +0.35 ± 0.28 | −7.79 ± 2.10 | −4.95 ± 1.15 |
| Base 40% | 0 s | 586 | 57.0% | +1.85 ± 0.45 | +3.97 ± 3.52 | +1.11 ± 1.87 |
| Base 40% | 2 s | 569 | 53.8% | +1.07 ± 0.46 | −0.38 ± 3.53 | −2.31 ± 1.92 |
| Live 11-27 | 0 s | 151 | 70.5% | +1.40 ± 0.45 | +2.85 ± 3.04 | +0.58 ± 1.76 |
| Live 11-27 | 2 s | 149 | 58.4% | +0.79 ± 0.45 | −2.03 ± 3.05 | −1.71 ± 1.78 |
| Live 11-28 | 0 s | 146 | 51.4% | +0.02 ± 0.39 | −8.99 ± 3.03 | −4.87 ± 1.60 |
| Live 11-28 | 2 s | 142 | 45.4% | −0.27 ± 0.37 | −10.97 ± 2.79 | −5.89 ± 1.56 |

(The live recording of 11-28 overlaps the recorder's first hours.)

What this means:
- **Combining helps a little, and only at once.** The strong call with BTC's lead was the best combination. Filled at once, its average move was +1.1 bp, against +0.7 bp for the strong call alone. That was about even on Blitz over the 24 hours (−0.02% ± 0.91% at 1,000×). Two recordings were positive and two negative, each inside its error. Adding the slopes and the shape kept the same trades and added nothing. At a 2 second fill (a press takes about that long to land against the oracle), every combination lost 1.7% to 3% per trade on the 24 hours.
- **The hedge loses more, not less.** It cut the swings but lost 4% to 5% per pair under every signal. Its second position bets against the signal, and betting against these signals lost 5% to 8% per trade (section 2). Both positions also pay the close fee. A leg with a loss expected of it can lower the variance; it cannot raise the expected result.
- **Perps pay in a straight line, so only the average move against the fee counts.** The signals' average move is about 1 bp in 15 seconds. The round-trip taker fee is 7 bp on GUM and about 14 bp on Jupiter Perps. Every signal lost about 2.4% per trade at 25× and about 4.8% at 50×. With GUM's maker fee (1 bp round trip) every combination came out within 0.2% of even. But a resting order fills when the price comes to it, which is when the signal is wrong, so the real figure would be lower. Lower leverage only scales the loss down; it does not change its sign.
- **The answer is the same in all three.** The edge is about 1 bp, spent within 2 seconds. The 1000x payout needs several basis points to pay, and Perps' fees are 7 to 14 bp.

## Method

- **The payout** is the 1000x program's own arithmetic, which reproduced Jupiter's realized PnL to the micro-dollar on 2,825 real positions (`extension/tools/verify-1000x-payout.mjs`), with the win fee's first bracket (3%). A position is liquidated if the move against it at any second of the hold reaches the bust price.
- **Readings** use only the seconds up to the signal. They are listed in `research/scripts/blitz_15s_study.py`.
- **Trades** open on the second a signal turns on, at least 15 seconds after the previous one. Statistics use one sample per 15 seconds, so neighbouring samples do not share their move.
- **The window's calls** are its weighted grid replayed over the oracle recordings (`research/scripts/scalp_1s_export_calls.py`). They are read with the window's own code (`extension/tools/scalp-blitz.mjs`): the call, Very strong without the crowd (not recorded over these hours) and Turn.
- **Discovery and check.** Cuts (tenths, the busiest tenth and hundredth) were taken on the first half of each source and scored on the second.

**Limits.**
- 24 hours of oracle data is thin for rare conditions: the busiest hundredth holds about 20 pairs per coin.
- Binance is one venue; the oracle blends several.
- Fills were taken at the close of a second; a real fill lands between.
- About 60 rules were tested, so the best of them looks better than it is.

Reproduce:

```sh
cd /Users/mitch/dev/solmargintrader
python -m research.scalp_1s_export_calls --base ~/.local/state/oracle-leverage/dual-quotes \
  --live research/json/scalp-1s-20261127/ticks-live.jsonl.gz --live research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz \
  --live <the recorder's oracle hours for SOL, BTC, ETH, ZEC and HYPE, joined in one file> --out /tmp/calls-all.jsonl.gz
python -m research.blitz_15s_study --binance /Volumes/dasdata/CoinTradingData/binance-1s --calls /tmp/calls-all.jsonl.gz --out /tmp/blitz
python -m research.blitz_15s_study --binance /Volumes/dasdata/CoinTradingData/binance-1s --binance-path close --out /tmp/blitz-close
(cd extension && node tools/scalp-blitz.mjs --calls /tmp/calls-all.jsonl.gz --out /tmp/window-calls.json)
(cd extension && node tools/scalp-blitz-combos.mjs --calls /tmp/calls-all.jsonl.gz --out /tmp/combos-hedge-perps.json)
```

Results:
- `research/json/blitz-15s-20261129/summary-candle-path.json.gz`: Binance with each second's high and low as the path, and every oracle set.
- `summary-binance-close-path.json.gz`: Binance with closes as the path.
- `window-calls.json`: the window's calls on every oracle set.
- `combos-hedge-perps.json`: section 4.

## What to do with it

- **Do not trade Blitz on these signals.** The call is right more often than not, but not by enough for moves this small.
- **The size forecast is real.** The window could show it (the last minute's volatility against its usual level) as a reading of when a big move is likely.
- **The size-only pair is the one open question.** Busiest hundredth of minutes, 1,000×, ZEC first. It needs the recorder's oracle data to grow from one day to weeks before it can be told from noise. Since extension 0.38.0 the window's **Paper Blitz** box forward-tests it without money: a fixed timer, on the call or as the pair in the session's busiest tenth or hundredth of minutes.
