# Strategy lab study: HYPE 1h

> Research output, not investment advice; simulation only. Leverage can lose more than the stake.

**Verdict: no promotion (nothing survived discovery).** Evidence level: out-of-sample (one sealed holdout). A promotion here means the rule may start a frozen paper-forward test; it is not evidence for money.

- Contract `561739eb9fdd1d07`; data `HYPE_1h.csv` checksum `05e8921a60846611`, 4410 bars; discovery/validation/holdout bars [0, 2646], [2646, 3528], [3528, 4410].
- Costs per fill: base 6.0 bps fee + 2.0 bps slippage; stress 25.0 bps. The pass rule is judged at stress cost.
- Trials: 60 in this study, 60 across all lab studies on this asset and interval (the deflated Sharpe uses the larger). Positive stress-cost CPCV median: 42. PBO of the search: 0.857. Validation looks: 0.

## Every trial (discovery only, stress cost)

| Candidate | Trades | Median path Sharpe | Q1 | Lower tail | Insufficient |
| --- | --- | --- | --- | --- | --- |
| `rsi(exit_level=56.01, oversold=18.77, period=21) AND sma_regime(window=130)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `bb_reversion(num_std=2.35, window=56) AND ts_momentum(threshold=0.05, window=46)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `stochastic(d_period=4, exit_level=84.46, k_period=24, oversold=18.38) AND sma_regime(window=224)` | 46 | 0.483 | 0.172 | -1.115 | False |
| `breakout(entry_lookback=83, exit_lookback=6) AND ts_momentum(threshold=0.03, window=194)` | 26 | 2.427 | -0.541 | -2.018 | False |
| `rsi(exit_level=46.48, oversold=29.95, period=21)` | 10 | -0.656 | -2.305 | -2.210 | False |
| `rsi(exit_level=50.38, oversold=39.72, period=21) AND ts_momentum(threshold=0.0, window=173)` | 36 | 2.124 | -0.735 | -2.455 | False |
| `bb_reversion(num_std=2.27, window=34)` | 60 | 0.963 | -0.704 | -2.562 | False |
| `zscore(entry_z=-1.24, exit_z=0.02, window=82)` | 38 | -0.131 | -1.256 | -2.701 | False |
| `rsi(exit_level=57.98, oversold=23.89, period=11)` | 14 | 0.200 | -3.227 | -2.838 | False |
| `zscore(entry_z=-2.7, exit_z=0.43, window=81) AND ma_crossover(fast=31, slow=156)` | 4 | -0.949 | -1.366 | -2.840 | True |
| `bb_reversion(num_std=1.6, window=46)` | 68 | 0.611 | -1.914 | -3.105 | False |
| `bb_breakout(num_std=2.7, window=12)` | 20 | 2.510 | -1.523 | -3.139 | False |
| `bb_reversion(num_std=1.84, window=49)` | 60 | 0.987 | -1.651 | -3.449 | False |
| `ts_momentum(threshold=0.01, window=115)` | 72 | 1.290 | -0.728 | -3.506 | False |
| `stochastic(d_period=4, exit_level=86.35, k_period=22, oversold=18.53)` | 48 | 0.411 | -2.332 | -3.545 | False |
| `bb_reversion(num_std=2.27, window=32)` | 64 | 1.224 | -1.582 | -3.581 | False |
| `sma_regime(window=218) AND ma_crossover(fast=32, slow=184)` | 42 | 0.834 | -0.829 | -3.662 | False |
| `keltner(atr_period=12, ema_span=14, mult=2.02)` | 42 | 0.861 | -1.073 | -3.708 | False |
| `stochastic(d_period=3, exit_level=61.52, k_period=19, oversold=14.06) AND sma_regime(window=234)` | 32 | 0.000 | -1.456 | -3.742 | False |
| `breakout(entry_lookback=14, exit_lookback=12) AND sma_regime(window=102)` | 80 | 0.643 | -1.566 | -3.781 | False |
| `ts_momentum(threshold=0.05, window=94)` | 78 | 1.947 | 0.811 | -3.887 | False |
| `bb_breakout(num_std=1.73, window=40)` | 58 | 1.578 | -2.866 | -3.899 | False |
| `ts_momentum(threshold=0.01, window=144)` | 88 | 0.224 | -1.809 | -4.002 | False |
| `ma_crossover(fast=49, slow=178)` | 20 | 0.846 | 0.439 | -4.078 | False |
| `keltner(atr_period=13, ema_span=27, mult=1.51)` | 74 | 0.313 | -1.413 | -4.172 | False |
| `zscore(entry_z=-1.74, exit_z=0.47, window=38)` | 68 | 0.376 | -2.341 | -4.252 | False |
| `ma_crossover(fast=34, slow=166)` | 22 | 1.290 | 0.046 | -4.378 | False |
| `sma_regime(window=229) AND ma_crossover(fast=47, slow=185)` | 54 | 0.434 | -1.628 | -4.439 | False |
| `keltner(atr_period=20, ema_span=18, mult=2.32)` | 38 | 0.985 | -1.215 | -4.475 | False |
| `zscore(entry_z=-2.38, exit_z=0.44, window=18)` | 54 | 0.690 | -3.052 | -4.585 | False |
| `ema_crossover(fast=78, slow=201)` | 18 | 0.681 | -2.617 | -4.699 | False |
| `ma_crossover(fast=42, slow=186)` | 20 | 0.940 | -0.403 | -4.797 | False |
| `bb_breakout(num_std=2.41, window=40)` | 30 | 1.584 | -0.059 | -4.811 | False |
| `keltner(atr_period=19, ema_span=35, mult=2.99)` | 26 | 3.515 | -0.106 | -4.832 | False |
| `macd(fast=19, signal=12, slow=26) AND sma_regime(window=174)` | 104 | 0.342 | -0.854 | -5.068 | False |
| `keltner(atr_period=20, ema_span=31, mult=1.37) AND ma_crossover(fast=40, slow=146)` | 56 | -0.061 | -2.735 | -5.308 | False |
| `stochastic(d_period=3, exit_level=60.76, k_period=18, oversold=25.03)` | 86 | -1.244 | -3.847 | -5.562 | False |
| `ma_crossover(fast=12, slow=40)` | 82 | 3.221 | -2.812 | -5.878 | False |
| `stochastic(d_period=2, exit_level=70.33, k_period=15, oversold=27.46)` | 112 | -0.461 | -3.153 | -5.894 | False |
| `sma_regime(window=183) AND ts_momentum(threshold=0.03, window=194)` | 56 | 1.443 | -0.392 | -5.904 | False |
| `sma_regime(window=96) AND ts_momentum(threshold=0.01, window=183)` | 82 | 2.017 | -0.417 | -6.051 | False |
| `bb_breakout(num_std=2.92, window=30)` | 16 | 3.667 | -3.169 | -6.225 | False |
| `ts_momentum(threshold=0.0, window=176)` | 56 | 0.753 | -1.381 | -6.368 | False |
| `ts_momentum(threshold=0.01, window=126)` | 58 | 0.937 | -1.288 | -6.389 | False |
| `ma_crossover(fast=22, slow=197) AND sma_regime(window=193)` | 54 | 0.522 | -1.827 | -6.500 | False |
| `breakout(entry_lookback=99, exit_lookback=20) AND sma_regime(window=241)` | 30 | 1.367 | -2.763 | -6.782 | False |
| `obv_trend(ma_window=20)` | 282 | -1.168 | -4.369 | -6.786 | False |
| `ma_crossover(fast=18, slow=109)` | 32 | -0.007 | -2.320 | -7.198 | False |
| `breakout(entry_lookback=46, exit_lookback=22)` | 38 | 0.027 | -4.372 | -7.282 | False |
| `obv_trend(ma_window=36)` | 230 | -1.727 | -4.088 | -7.464 | False |
| `sma_regime(window=69)` | 144 | -0.487 | -4.442 | -7.497 | False |
| `obv_trend(ma_window=41)` | 220 | -2.254 | -5.277 | -7.629 | False |
| `obv_trend(ma_window=42)` | 218 | -2.284 | -5.489 | -7.893 | False |
| `ema_crossover(fast=66, slow=73)` | 26 | 1.339 | -2.272 | -8.073 | False |
| `voltarget(target_vol=0.47, trend_window=178, vol_window=10)` | 1033 | -0.230 | -3.700 | -8.348 | False |
| `voltarget(target_vol=0.96, trend_window=74, vol_window=36) AND ma_crossover(fast=42, slow=143)` | 430 | 1.434 | -2.217 | -8.492 | False |
| `voltarget(target_vol=0.71, trend_window=191, vol_window=53)` | 844 | 0.480 | -3.822 | -8.573 | False |
| `voltarget(target_vol=0.88, trend_window=130, vol_window=16)` | 643 | 0.848 | -2.723 | -8.846 | False |
| `keltner(atr_period=12, ema_span=36, mult=1.5) AND ts_momentum(threshold=0.03, window=28)` | 120 | -0.310 | -3.578 | -9.500 | False |
| `ts_momentum(threshold=0.03, window=56) AND sma_regime(window=73)` | 132 | -2.387 | -5.860 | -11.015 | False |

Ranking above is in-sample to discovery and is not a forecast. Re-running this study on the same data is refused; the holdout is spent once opened.
