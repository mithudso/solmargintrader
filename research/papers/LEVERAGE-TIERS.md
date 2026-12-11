# Leverage tiers: low, medium, high margin on SOL

Simulation only. Reproduce with `python3 -m research.leverage_tiers --asset SOL --interval 1d`
(about 6 seconds). Historical August raw rows: `research/results/leverage_tiers_sol_1d_summary.csv`,
`research/results/leverage_tiers_sol_1d_per_strategy.csv`, `research/json/results/leverage_tiers_sol_1d.json`.

## Conclusion

The corrected observed-rate replay still loses at every tier by median path
return. At 20×, 99.4% of paths contain at least one liquidation and the median
path loses the full account. At 5×, 66.3% of paths reach 10% starting equity or
less. At 2×, 15.2% do. [Paired borrow-rate rerun](results/borrow_fee_rerun_20261130.md)

## Setup

- Series: SOL daily, 1,875 bars (2021-06-17 to 2026-08-04), the sweep's medium-horizon parameters for all 25 registered base strategies.
- Evaluation: CPCV, 8 blocks, 2 test blocks per path, 28 paths per strategy, 514 pooled paths across the 25 strategies (block 0 has no warm-up history and slow strategies lose further blocks, so fewer than 25 x 28). No parameter is fitted, so no purge applies; warm-up comes from the bars before each block (`backtester/core/cpcv.py`).
- Tiers: low 2x, medium 5x, high 20x (configurable with `--tiers a,b,c`), plus a 1x perp as the unlevered reference on the same cost model.
- Costs on every run: 6 bps open and 6 bps close fee, 2 bps slippage, hourly long borrow on notional of 0.152 bps/h in the corrected scenario (legacy replay 0.8 bps/h), maintenance margin 0.2%, fill at next bar open.
- Liquidation: fill at the liquidation price (or the bar open if the market gapped through it) moved 50 bps against the position, remaining collateral forfeited. The 50 bps is an assumption, not a venue constant.
- Intrabar: every held bar is checked on the 1m bars (last 30 days) or 1h bars (366 covered days) inside it when a layer covers the bar completely, with borrow fees accrued to the moment of the touch. All other bars use the daily low/high, which is never less severe. Covered days: 26 (1m), 366 (1h), of 1,875. In the 366 days where both feeds exist, the daily low was never more than 5 bps below the lowest hourly low, so the two feeds agree.
- Ruin: equity at or below 10% of the starting capital at any point on a path. Paths concatenate per-block returns as the repo's CPCV does, so ruin is per two-block path, not one continuous history.

## Results (out of sample, pooled over strategies and paths)

| Tier | Legacy median return | Corrected median return | Corrected median Sharpe | Corrected max DD, median | Corrected paths with liquidation | Corrected P(ruin) |
|---|---:|---:|---:|---:|---:|---:|
| 1× perp | −28.98% | −12.80% | −0.010 | 47.2% | 0.0% | 0.2% |
| Low 2× | −62.55% | −36.53% | −0.028 | 73.8% | 14.6% | 15.2% |
| Medium 5× | −98.47% | −94.82% | −0.125 | 98.7% | 62.1% | 66.3% |
| High 20× | −100.00% | −100.00% | −1.251 | 100.0% | 99.4% | 95.1% |

The paired rerun uses the archived calendar and the current engine. The old-rate
rerun differs from the August output even though fine-bar coverage matches.
The August artifacts retain their original values. The paired rows above isolate
the fee change.

## What survives

Nine of 25 strategies have positive median Sharpe at 1×, ten at 2×, eight at
5× and two at 20×. The pooled median return remains negative at all four tiers.
The previously singled-out `hurst_switch` has median Sharpe 0.69, 0.69 and 0.74
at 1×, 2× and 5×. At 20× it has a 100% median loss and 80% ruin. Those rankings
are descriptive and reuse the already studied history.

At 0.152 bps per hour, carry is 3.648 bps of notional per day. With price and
notional held fixed, carry alone exhausts collateral at 20× after about 137 days,
versus 26 days in the legacy scenario. Actual liquidation remains price-path
dependent.

## Limits of this study

- Daily series only. Hourly SOL has two disclosed gaps and the engine refuses gapped cadence; 1h and 1m enter as intrabar layers instead.
- Intrabar layers cover about 20% of days. Elsewhere the check is the daily low/high. That is the honest limit of the cached data; daily and hourly bars hide intrabar liquidations in the flattering direction (Stele KNOW-657), so the 1x to 20x results are, if anything, optimistic for the uncovered 80%.
- Long/flat only. The wrapped strategies never short. Price-impact fees, keeper latency and priority fees are not modelled and each would worsen the numbers.
- Per-path ruin is a property of two-block concatenations of fresh-capital runs, not a single compounding history.

## Tests

`backtester/tests/test_intrabar_liquidation.py` fails if a liquidation hidden inside a daily bar is missed (hourly wick under a clean daily bar; daily low deeper than the hourly feed; close recovering after a wick), checks the adverse fill and forfeiture, the no-op case when nothing liquidates, the fallback count for uncovered bars, and a no-leak check that the tier decision ignores future bars.
