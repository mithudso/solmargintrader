# Profitability rerun with corrected Jupiter borrow

The paired backtests use 0.152 bps/hour long and 0.0805 bps/hour short, down from 0.8 and 0.15. The corrected scenario applies the November 28–30 SOL and USDC custody observations as fixed inputs. Within each pair, candles, sizing, fill timing, commissions, slippage, and liquidation rules are identical. The change is to borrow on notional. Scenario source: https://github.com/mithudso/solmargintrader/pull/433

## What changed

| Backtest | Legacy borrow replay | Corrected borrow replay |
|---|---:|---:|
| HYPE daily 1× passive perpetual, full history | +143.44%, 1 liquidation | +343.03%, 0 liquidations |
| HYPE hourly 1× passive perpetual, full history | +23.92% | +51.52% |
| SOL daily CPCV, 1× median return | −28.98% | −12.80% |
| SOL daily CPCV, 2× median return | −62.55% | −36.53% |
| SOL daily CPCV, 5× median return | −98.47% | −94.82% |
| SOL daily CPCV, 20× median return | −100.00% | −100.00% |
| Five-coin momentum rotation, 2× monthly | +2.32% | +12.50% |
| Five-coin momentum rotation, 3× monthly | −12.65% | +0.95% |
| Five-coin momentum rotation, 5× monthly | −100.00% | −100.00% |
| SOL spot ladder, 1,875 daily bars | +32.10% | +32.10% |

- **HYPE:** replayed all 34 configurations at both intervals. The daily legacy run reproduced the published rows, and the hourly legacy run reproduced all returns except GARCH volatility targeting, which now uses corrected hourly annualization in both fee scenarios. On $10,000 starting capital, daily passive borrow fell from $15,083.79 to $2,474.23, and hourly passive borrow fell from $3,499.90 to $739.96. In the last 30% of the daily sample, passive returned +43.58% and no active rule exceeded it among 30 evaluable rules. On hourly bars, two of 33 active rules earned positive net returns in the last 30%, while passive lost 30.53%. These are historical comparisons on previously examined candles. The model uses Jupiter SOL/USDC borrow on Hyperliquid HYPE candles, without realized Hyperliquid funding. [Daily output](../../json/hype-structure-20261127/backtests/all-1d-perp1x-short/report.md) and [hourly output](../../json/hype-structure-20261127/backtests/all-1h-perp1x-short/report.md).
- **SOL tiers:** each tier has 514 overlapping CPCV paths across 25 strategies. Ruin, defined as touching at most 10% of starting equity, fell from 1.17% to 0.19% at 1×, 21.40% to 15.18% at 2×, and 75.10% to 66.34% at 5×. At 20× it moved from 95.33% to 95.14%. The reconstructed calendar yields 1,875 daily bars and the archived 26/366 days of complete minute/hourly coverage. At the legacy rate some current-engine outputs differ from the August archive. The table reports the two rates on the same reconstructed data and engine.
- **Rotation:** both runs used 144 configurations and the same 563-day evaluation slice. The long-only 1× result stayed +12.94% per month. Of 36 neutral momentum configurations, 29 versus 36 had positive Sharpe. Reversion remained negative in all 72 configurations across the two books. The corrected 3× run reached a 99.3% drawdown. The legacy replay differs slightly from the August archive, which reported +12.93% per month at 1×.
- **Frozen strategy experiment:** reran the three perp tiers in each variant using the recorded data hashes. All 48 contiguous-tail cells reproduced the published legacy returns. The initial gapped run reproduced its 36 completed cells and retained its 12 intentional hourly refusals. On the SOL daily candidate holdout, 2× moved from −74.38% to −36.72%, 5× from −99.66% to −97.32%, and 20× remained −100%.
- **Grid:** replayed the static spot ladder and all eight reset blocks at each schedule. All nine paired runs had identical P&L and zero carry. The reconstructed cache prefix differs from the archive's byte hash. The static grid return matches, but its hold control is +87.62% versus the archived +88.10%, and the last reset block also differs slightly from its archived return.
- **Closed-form economics:** with a 12 bps round-trip trading charge, borrow reaches the same cost after 78.9 hours long and 149.1 hours short, compared with 15 and 80 hours under the legacy model. The 720-hour move needed to cover commission and borrow is 1.214% long and 0.700% short. These thresholds exclude slippage and other execution costs.

Lower borrow improved historical account returns. Passive HYPE captured much of the improvement alongside the active rules. The SOL tier medians remained negative, and the leveraged rotation runs remained exposed to severe drawdowns. These reruns reuse earlier evaluation periods and support a cost sensitivity comparison.

## Reproduction and artifacts

The [paired results and source hashes](../../json/borrow-fee-rerun-20261130/summary.json) identify the precise price-cache hashes and the tier coverage. The [offline replay entry point](../../scripts/borrow_fee_replay.py) takes the existing cache with `--data-dir` and writes both schedules to a new `--out` directory. Use Python 3.13 with NumPy and pandas. The archived HYPE results and earlier SOL studies are available at source baseline `39eee17`. The paired CSVs and exact tier rows are available alongside the summary.
