# Can the next win repay a losing streak?

Keep fixed sizing as the control. On the best historical combination, 15-minute ZEC Price Channel with capped doubling, only 67 of 106 first wins after a losing streak erased that streak. The 3× replay earned $144.28 with a $25.90 maximum closed-trade drawdown. Doubling all modeled costs left $105.74 but increased the estimated 100-trade funding failure rate from 20.6% to 29.5%. At 1× the same capped rule earned $48.09 with $8.63 drawdown and 0.4% funding failure. This is a candidate for independent paper testing. Selecting the best of these rows creates hindsight bias.

## Net dollars at 3× on separate $100 accounts

An asterisk means cash could no longer fund the next deposit. The account stopped with the P&L shown. Counts are available test trades before any stops.

| Signal | Trades | Fixed | Double | 1.5× | Adaptive | Reverse | No cap double |
|---|---:|---:|---:|---:|---:|---:|---:|
| HYPE RSI hourly | 21 | 7.53 | 11.88 | 9.49 | 13.60 | 20.69 | 11.88 |
| ZEC ADX daily | 2 | 10.45 | 21.72 | 16.09 | 10.92 | 10.45 | 21.72 |
| ZEC Pivot 10m | 1059 | 6.15 | -22.87* | -26.27* | -25.35* | -21.18* | -5.78* |
| ZEC Pivot 15m | 678 | 24.40 | -21.95* | -28.76* | -32.54* | 19.97 | 1.53* |
| ZEC Channel 10m | 694 | 23.71 | -21.03* | 109.30 | -27.24* | 33.58 | -3.13* |
| ZEC Channel 15m | 444 | 21.78 | 144.28 | 51.57 | 26.92 | -26.75* | -5.34* |

## Design and interpretation

The project's strategy compendium identified daily ZEC ADX through cross-validation, HYPE RSI through walk-forward tests, and Pivot and Channel through consistent proxy results. This comparison uses those four rules with committed Coinbase five-minute history from February 5 through November 27, 2026 UTC. It excludes zero-fee-only results and strategies requiring other signal inputs. No global ranking or prospective validation is implied. ADX and RSI samples are too small to rank reliably.

Aggregate complete UTC intervals after carrying the last close across missing slots. This can hide moves, including a multi-hour ZEC gap. Use 14-period exponentially smoothed directional strength above 25 with positive direction after 43 bars, or RSI(14) below 30 until above 55. Both enter long or exit next open. Channel uses 20 bars and Pivot uses strict 4/2 confirmation and a $0.01 tick. Resting stops reverse through the common nearest-extreme bar simulator. Close any remaining trade on the last close. Each test uses the second half by trade count, starting flat at its first entry. First-half median positive net return calibrates adaptive sizing (fallback 2% times leverage). Split dates differ and prior studies have seen this history.

All rules start at $10. Increase by 2× or 1.5× after losses, or by 2× after wins for reverse. Otherwise reset. Adaptive adds outstanding cycle loss divided by the calibrated return to $10. A proposed deposit over $80 ends the cycle and restarts at $10 on the next signal, retaining the realized loss. The uncapped variant removes only that ceiling. No top-ups. Results reflect unequal exposure. Net per $100 deposited measures turnover efficiency.

Model 3.5 bp ZEC or 4.5 bp HYPE taker fees and 2 bp slippage per fill plus 0.1 or 0.125 bp hourly carry on entry notional with a five-minute minimum. Stress doubles all three. Maintenance is 1% or 3% respectively. Charge full isolated deposit loss on a breach, conservatively checking both entire stop bars. Actual marks, latency, depth, deposit size constraints and historical funding are unavailable. Closed-trade drawdown understates intratrade risk.

The CSV gives USD drawdown, longest completed peak recovery in trades, unresolved duration, resets, first wins and streaks cleared, and hypothetical full-path capital, net and drawdown if every deposit could be posted. Liquidations count the entire signal tape. For at least 20 test trades, resample 1,000 paired paths of 100 trades in circular blocks of five with seed 161226. Failure means inability to post a deposit, even with positive cash. Loss means negative realized P&L at stop or finish. Both can occur together. These frequencies describe resampled history and cannot predict bankruptcy odds. Future market regimes, longer streaks and gaps may be worse.

Reproduce from the project root with Python 3.11 or newer using module research.deposit_replay. The CSV goes to standard output. No trading service is involved.
