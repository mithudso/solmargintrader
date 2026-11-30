# Strategy lab study: SOL 1h

> Research output, not investment advice; simulation only. Leverage can lose more than the stake.

**Verdict: no promotion (no shortlisted candidate passed validation).** Evidence level: out-of-sample (one sealed holdout). A promotion here means the rule may start a frozen paper-forward test; it is not evidence for money.

- Contract `c3537d9b120b8cbf`; data `SOL_1h.csv` checksum `e61738b9991bc861`, 23178 bars; discovery/validation/holdout bars [0, 13906], [13906, 18542], [18542, 23178].
- Costs per fill: base 6.0 bps fee + 2.0 bps slippage; stress 25.0 bps. The pass rule is judged at stress cost.
- Trials: 60 in this study, 60 across all lab studies on this asset and interval (the deflated Sharpe uses the larger). Positive stress-cost CPCV median: 41. PBO of the search: 0.257. Validation looks: 2.

## Every trial (discovery only, stress cost)

| Candidate | Trades | Median path Sharpe | Q1 | Lower tail | Insufficient |
| --- | --- | --- | --- | --- | --- |
| `ema_crossover(fast=66, slow=73)` | 98 | 1.606 | 0.951 | 0.139 | False |
| `ma_crossover(fast=34, slow=166)` | 104 | 1.437 | 0.958 | 0.082 | False |
| `rsi(exit_level=56.01, oversold=18.77, period=21) AND sma_regime(window=130)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `bb_reversion(num_std=2.35, window=56) AND ts_momentum(threshold=0.05, window=46)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `ma_crossover(fast=42, slow=186)` | 86 | 1.813 | 1.021 | -0.032 | False |
| `ma_crossover(fast=49, slow=178)` | 88 | 1.792 | 0.880 | -0.110 | False |
| `ema_crossover(fast=78, slow=201)` | 66 | 1.497 | 0.798 | -0.174 | False |
| `ma_crossover(fast=18, slow=109)` | 150 | 1.496 | 0.356 | -0.177 | False |
| `zscore(entry_z=-1.74, exit_z=0.47, window=38)` | 268 | 0.097 | -0.145 | -0.336 | False |
| `keltner(atr_period=19, ema_span=35, mult=2.99)` | 136 | 0.911 | 0.250 | -0.431 | False |
| `stochastic(d_period=4, exit_level=86.35, k_period=22, oversold=18.53)` | 220 | 0.789 | 0.131 | -0.442 | False |
| `breakout(entry_lookback=46, exit_lookback=22)` | 162 | 1.321 | 0.576 | -0.486 | False |
| `sma_regime(window=183) AND ts_momentum(threshold=0.03, window=194)` | 356 | 0.510 | 0.001 | -0.547 | False |
| `ma_crossover(fast=22, slow=197) AND sma_regime(window=193)` | 224 | 1.061 | 0.556 | -0.664 | False |
| `bb_reversion(num_std=1.84, window=49)` | 246 | 0.816 | 0.033 | -0.712 | False |
| `rsi(exit_level=46.48, oversold=29.95, period=21)` | 76 | 0.098 | -0.478 | -0.737 | False |
| `breakout(entry_lookback=99, exit_lookback=20) AND sma_regime(window=241)` | 144 | 1.384 | -0.013 | -0.832 | False |
| `zscore(entry_z=-2.38, exit_z=0.44, window=18)` | 300 | 0.004 | -0.387 | -0.834 | False |
| `sma_regime(window=96) AND ts_momentum(threshold=0.01, window=183)` | 452 | 0.494 | -0.340 | -0.847 | False |
| `zscore(entry_z=-1.24, exit_z=0.02, window=82)` | 216 | 0.525 | 0.036 | -0.905 | False |
| `voltarget(target_vol=0.96, trend_window=74, vol_window=36) AND ma_crossover(fast=42, slow=143)` | 1917 | 1.013 | -0.268 | -1.026 | False |
| `bb_reversion(num_std=1.6, window=46)` | 278 | 0.150 | -0.211 | -1.042 | False |
| `bb_breakout(num_std=2.92, window=30)` | 146 | 0.491 | -0.464 | -1.093 | False |
| `keltner(atr_period=12, ema_span=14, mult=2.02)` | 210 | 0.727 | -0.248 | -1.101 | False |
| `keltner(atr_period=20, ema_span=18, mult=2.32)` | 192 | 0.306 | -0.323 | -1.105 | False |
| `ts_momentum(threshold=0.0, window=176)` | 380 | 0.863 | 0.067 | -1.153 | False |
| `ts_momentum(threshold=0.01, window=144)` | 426 | 1.480 | 0.216 | -1.176 | False |
| `voltarget(target_vol=0.71, trend_window=191, vol_window=53)` | 4531 | 0.565 | -0.141 | -1.262 | False |
| `bb_breakout(num_std=2.41, window=40)` | 202 | 0.737 | 0.262 | -1.307 | False |
| `ma_crossover(fast=12, slow=40)` | 366 | 1.287 | -0.336 | -1.310 | False |
| `ts_momentum(threshold=0.01, window=115)` | 454 | 0.791 | -0.127 | -1.321 | False |
| `sma_regime(window=218) AND ma_crossover(fast=32, slow=184)` | 220 | 0.767 | 0.369 | -1.349 | False |
| `bb_reversion(num_std=2.27, window=32)` | 240 | -0.357 | -0.877 | -1.409 | False |
| `sma_regime(window=229) AND ma_crossover(fast=47, slow=185)` | 228 | 0.916 | 0.184 | -1.513 | False |
| `rsi(exit_level=57.98, oversold=23.89, period=11)` | 96 | -0.495 | -0.897 | -1.530 | False |
| `keltner(atr_period=20, ema_span=31, mult=1.37) AND ma_crossover(fast=40, slow=146)` | 258 | 0.763 | -0.450 | -1.590 | False |
| `breakout(entry_lookback=83, exit_lookback=6) AND ts_momentum(threshold=0.03, window=194)` | 192 | 0.405 | -0.702 | -1.638 | False |
| `breakout(entry_lookback=14, exit_lookback=12) AND sma_regime(window=102)` | 452 | 0.218 | -0.801 | -1.672 | False |
| `keltner(atr_period=13, ema_span=27, mult=1.51)` | 348 | 0.281 | -0.863 | -1.800 | False |
| `bb_reversion(num_std=2.27, window=34)` | 222 | -0.677 | -0.920 | -1.860 | False |
| `ts_momentum(threshold=0.01, window=126)` | 446 | 0.430 | -0.698 | -1.887 | False |
| `ts_momentum(threshold=0.03, window=56) AND sma_regime(window=73)` | 546 | 0.064 | -0.422 | -1.888 | False |
| `bb_breakout(num_std=2.7, window=12)` | 152 | -0.029 | -0.862 | -1.892 | False |
| `ts_momentum(threshold=0.05, window=94)` | 406 | 0.559 | -0.607 | -1.936 | False |
| `voltarget(target_vol=0.47, trend_window=178, vol_window=10)` | 5787 | -0.549 | -1.427 | -2.106 | False |
| `voltarget(target_vol=0.88, trend_window=130, vol_window=16)` | 2923 | -0.137 | -0.838 | -2.191 | False |
| `rsi(exit_level=50.38, oversold=39.72, period=21) AND ts_momentum(threshold=0.0, window=173)` | 186 | -0.427 | -0.711 | -2.222 | False |
| `stochastic(d_period=2, exit_level=70.33, k_period=15, oversold=27.46)` | 508 | -0.800 | -1.593 | -2.277 | False |
| `bb_breakout(num_std=1.73, window=40)` | 294 | 0.599 | -0.134 | -2.279 | False |
| `stochastic(d_period=3, exit_level=60.76, k_period=18, oversold=25.03)` | 398 | -1.290 | -1.887 | -2.437 | False |
| `sma_regime(window=69)` | 708 | 0.520 | -1.666 | -2.441 | False |
| `zscore(entry_z=-2.7, exit_z=0.43, window=81) AND ma_crossover(fast=31, slow=156)` | 36 | 0.101 | -1.016 | -2.850 | False |
| `keltner(atr_period=12, ema_span=36, mult=1.5) AND ts_momentum(threshold=0.03, window=28)` | 548 | -0.953 | -2.137 | -2.871 | False |
| `macd(fast=19, signal=12, slow=26) AND sma_regime(window=174)` | 588 | -0.480 | -2.646 | -3.224 | False |
| `obv_trend(ma_window=42)` | 942 | -0.204 | -2.234 | -3.789 | False |
| `obv_trend(ma_window=41)` | 948 | -0.341 | -2.390 | -3.832 | False |
| `stochastic(d_period=3, exit_level=61.52, k_period=19, oversold=14.06) AND sma_regime(window=234)` | 98 | -0.782 | -2.893 | -3.939 | False |
| `obv_trend(ma_window=36)` | 1072 | -0.912 | -2.904 | -4.619 | False |
| `stochastic(d_period=4, exit_level=84.46, k_period=24, oversold=18.38) AND sma_regime(window=224)` | 192 | -1.694 | -3.470 | -4.656 | False |
| `obv_trend(ma_window=20)` | 1506 | -2.697 | -4.225 | -5.389 | False |

Ranking above is in-sample to discovery and is not a forecast. Re-running this study on the same data is refused; the holdout is spent once opened.
