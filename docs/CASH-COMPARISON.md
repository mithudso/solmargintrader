# Removing margin from the existing rules

Version 1.0.0 • 2026-12-15 • Historical simulation

Cash reduced the median SOL drawdown from 87.87% to 59.25%. Most rules still lost money. Keep the results in paper testing. The comparisons below use cumulative returns after costs, measured separately for each strategy. They do not describe a combined portfolio.

## Daily SOL

The 1,109 daily Hyperliquid perpetual candles span 2023-11-14 through 2026-11-26 UTC. Both sides use these same prices, so the cash account is a proxy subject to spot basis and execution differences. The replay covers 34 default registry entries. Three leverage wrappers replicate MACD and are excluded from aggregate counts. The other 31 include buy and hold. All use long or flat signals with next-open fills. The comparison uses 2× for the ordinary entries and the wrappers' own 2×, 5× and 20× settings. Borrow and liquidation follow the engine defaults, with daily high and low checks. No finer layers were supplied.

| Account | Full median | Profitable | Median maximum drawdown | Last 30% median |
|---|---:|---:|---:|---:|
| Cash, 25 bp | −8.82% | 12/31 | 59.25% | −8.98% |
| Cash, 6 bp | −4.19% | 14/31 | 57.51% | −7.23% |
| 2× perpetual, 6 bp | −45.31% | 8/31 | 87.87% | −22.85% |

Cash at 25 bp beat the leveraged account in 27 of 31 full replays and 21 of 31 late replays. Buy and hold made 24.19% in cash and lost 37.75% at 2×.

| Cash rule | Full | First 70% | Last 30% | Full maximum drawdown |
|---|---:|---:|---:|---:|
| Bollinger breakout | +72.21% | +95.85% | −12.36% | 47.53% |
| PPO | +58.63% | +6.68% | +39.60% | 63.77% |
| MACD | +50.15% | +1.04% | +41.89% | 61.72% |
| OU reversion | +40.75% | +21.5% | +15.81% | 27.22% |

OU reversion warrants a forward paper test because it gained in both segments with a smaller drawdown than the other displayed rules. This is a retrospective selection across many rules. The last segment starts 2025-12-29 and is already seen. No independent forward validation or statistical superiority is claimed.

## Current intraday study

Coinbase candles span 2026-02-05 through 2026-11-26 UTC. The prior study fills missing five-minute slots at the previous close with zero volume (80 ZEC, 125 HYPE across their respective histories). HYPE starts at 19:00 UTC after hourly grouping. The first hour may be partial. Gaps and the assumed within-bar path can affect fills.

| Rule | Cash 25 bp | Cash matched fee | 1× perpetual | Leveraged | Cash last 30% |
|---|---:|---:|---:|---:|---:|
| ZEC Volty 5m | −99.99% | −63.51% | −97.05% | −100% at 25× | −91.04% |
| ZEC Volty with 0.8% stop | −100% rounded | −52.79% | −96.80% | −100% at 25× | −94.66% |
| HYPE RSI 1h | −9.12% | +7.52% | +5.75% | +6.22% at 2× | +14.49% |

Spot buy and hold returned +169.79% on ZEC and +90.06% on HYPE. The Volty bands retain length 10 and multiplier 1.5. A down trigger sells to cash, so the comparison also removes short exposure. RSI retains period 14 and thresholds 30/55. HYPE changes sign with fee assumptions. The comparison uses an illustrative 2× HYPE account and the prior 25× ZEC scenario. Perpetual fees are 3.5 bp for ZEC and 4.5 bp for HYPE with modeled hourly funding of 0.1 and 0.125 bp respectively.

## Reading the replay

All fees are per side plus 2 bp slippage. Cash spends only available funds including fees, with no borrowing, shorting, funding or liquidation. Matched cash uses the corresponding perpetual trading fee. These are scenarios, not verified historical fee schedules. Each window starts with fresh capital and settles open positions after costs at its last close. Intraday indicators carry prior history into the late segment. Daily SOL strategies warm up anew in each window. Segment returns therefore do not compound to the full result. Drawdown uses bar-close equity including starting capital. The 366 rows preserve returns, drawdowns, dates and liquidation counts. No strategy parameters were optimized.

## Reliability check

All 12 profitable SOL entries lost money over at least one 365-day period. The smallest such loss was 0.24% for the Hurst regime switch, which earned 11.65% overall. The worst year for Bollinger breakout lost 42.93%.

OU reversion closed only 10 trades in 1,109 days. Six won. On a simulated $10,000 starting account, the two largest net gains were $2,484.61 and $1,921.44. Together they exceeded the entire $4,074.91 profit. The other eight trades summed to −$331.14 at their original sizes. This measures concentration without simulating different position sizes. Its worst 365 days lost 10.80%.

Of 1,019 overlapping 90-day OU windows, 380 gained, 254 lost and 385 finished flat. The worst lost 22.97%. These observations include warm-up and idle days. They are dependent and cannot estimate an independent success probability. Each rolling return divides full-run closing equity by its value 90 or 365 bars earlier and subtracts one. This includes fees on actual fills and does not force a sale at every window boundary.
