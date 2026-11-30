# Strategy lab study: SOL 1d

> Research output, not investment advice; simulation only. Leverage can lose more than the stake.

**Verdict: no promotion (no shortlisted candidate passed validation).** Evidence level: out-of-sample (one sealed holdout). A promotion here means the rule may start a frozen paper-forward test; it is not evidence for money.

- Contract `117ec061caf56cb1`; data `SOL_1d.csv` checksum `01088784f699fcbf`, 1971 bars; discovery/validation/holdout bars [0, 1182], [1182, 1576], [1576, 1971].
- Costs per fill: base 6.0 bps fee + 2.0 bps slippage; stress 25.0 bps. The pass rule is judged at stress cost.
- Trials: 60 in this study, 60 across all lab studies on this asset and interval (the deflated Sharpe uses the larger). Positive stress-cost CPCV median: 47. PBO of the search: 0.500. Validation looks: 1.

## Every trial (discovery only, stress cost)

| Candidate | Trades | Median path Sharpe | Q1 | Lower tail | Insufficient |
| --- | --- | --- | --- | --- | --- |
| `rsi(exit_level=46.48, oversold=29.95, period=21)` | 12 | 0.368 | 0.181 | 0.053 | False |
| `rsi(exit_level=56.01, oversold=18.77, period=21) AND sma_regime(window=130)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `bb_reversion(num_std=2.35, window=56) AND ts_momentum(threshold=0.05, window=46)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `breakout(entry_lookback=83, exit_lookback=6) AND ts_momentum(threshold=0.03, window=194)` | 8 | 0.939 | 0.000 | 0.000 | True |
| `zscore(entry_z=-2.7, exit_z=0.43, window=81) AND ma_crossover(fast=31, slow=156)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `breakout(entry_lookback=99, exit_lookback=20) AND sma_regime(window=241)` | 6 | 0.638 | 0.000 | 0.000 | True |
| `stochastic(d_period=3, exit_level=61.52, k_period=19, oversold=14.06) AND sma_regime(window=234)` | 4 | 1.090 | 0.000 | 0.000 | True |
| `ema_crossover(fast=78, slow=201)` | 8 | 1.194 | 0.339 | 0.000 | True |
| `ma_crossover(fast=34, slow=166)` | 12 | 0.969 | 0.009 | -0.168 | False |
| `rsi(exit_level=57.98, oversold=23.89, period=11)` | 8 | -0.021 | -0.253 | -0.315 | True |
| `bb_reversion(num_std=2.27, window=34)` | 26 | 0.038 | -0.199 | -0.375 | False |
| `rsi(exit_level=50.38, oversold=39.72, period=21) AND ts_momentum(threshold=0.0, window=173)` | 10 | 0.000 | -0.264 | -0.382 | False |
| `ma_crossover(fast=12, slow=40)` | 32 | 0.855 | -0.413 | -0.527 | False |
| `zscore(entry_z=-1.24, exit_z=0.02, window=82)` | 26 | 0.268 | -0.519 | -0.656 | False |
| `ma_crossover(fast=49, slow=178)` | 12 | 0.971 | 0.079 | -0.669 | False |
| `ma_crossover(fast=18, slow=109)` | 18 | 0.778 | -0.205 | -0.679 | False |
| `obv_trend(ma_window=41)` | 84 | 0.966 | 0.064 | -0.720 | False |
| `obv_trend(ma_window=42)` | 78 | 1.183 | 0.189 | -0.743 | False |
| `bb_reversion(num_std=2.27, window=32)` | 24 | -0.118 | -0.344 | -0.757 | False |
| `ts_momentum(threshold=0.0, window=176)` | 26 | 1.411 | 0.185 | -0.794 | False |
| `bb_breakout(num_std=2.7, window=12)` | 14 | -0.269 | -0.622 | -0.879 | False |
| `stochastic(d_period=4, exit_level=86.35, k_period=22, oversold=18.53)` | 24 | 0.190 | -0.777 | -0.941 | False |
| `zscore(entry_z=-2.38, exit_z=0.44, window=18)` | 22 | -0.336 | -0.843 | -0.949 | False |
| `ts_momentum(threshold=0.01, window=126)` | 30 | 0.896 | -0.102 | -0.973 | False |
| `obv_trend(ma_window=36)` | 94 | 0.976 | -0.094 | -0.990 | False |
| `ts_momentum(threshold=0.01, window=115)` | 50 | 0.735 | -0.635 | -1.002 | False |
| `keltner(atr_period=12, ema_span=14, mult=2.02)` | 20 | 0.911 | 0.000 | -1.058 | False |
| `bb_reversion(num_std=1.84, window=49)` | 20 | -0.333 | -0.759 | -1.084 | False |
| `ts_momentum(threshold=0.01, window=144)` | 20 | 0.386 | -0.269 | -1.106 | False |
| `keltner(atr_period=20, ema_span=18, mult=2.32)` | 18 | 1.185 | 0.000 | -1.147 | False |
| `sma_regime(window=229) AND ma_crossover(fast=47, slow=185)` | 28 | 0.851 | 0.034 | -1.147 | False |
| `ma_crossover(fast=42, slow=186)` | 12 | 0.843 | -0.047 | -1.155 | False |
| `stochastic(d_period=3, exit_level=60.76, k_period=18, oversold=25.03)` | 44 | 0.100 | -1.019 | -1.164 | False |
| `bb_reversion(num_std=1.6, window=46)` | 24 | -0.499 | -0.938 | -1.171 | False |
| `ma_crossover(fast=22, slow=197) AND sma_regime(window=193)` | 28 | 0.711 | -0.585 | -1.205 | False |
| `voltarget(target_vol=0.71, trend_window=191, vol_window=53)` | 375 | 1.139 | -0.771 | -1.251 | False |
| `stochastic(d_period=2, exit_level=70.33, k_period=15, oversold=27.46)` | 46 | -0.339 | -0.984 | -1.282 | False |
| `stochastic(d_period=4, exit_level=84.46, k_period=24, oversold=18.38) AND sma_regime(window=224)` | 18 | 0.000 | -0.280 | -1.286 | False |
| `zscore(entry_z=-1.74, exit_z=0.47, window=38)` | 26 | -0.483 | -1.043 | -1.296 | False |
| `sma_regime(window=183) AND ts_momentum(threshold=0.03, window=194)` | 30 | 0.920 | -0.823 | -1.343 | False |
| `keltner(atr_period=19, ema_span=35, mult=2.99)` | 16 | 0.646 | 0.000 | -1.364 | False |
| `keltner(atr_period=20, ema_span=31, mult=1.37) AND ma_crossover(fast=40, slow=146)` | 18 | 1.234 | -1.012 | -1.416 | False |
| `ts_momentum(threshold=0.05, window=94)` | 42 | 1.061 | -0.747 | -1.436 | False |
| `bb_breakout(num_std=2.92, window=30)` | 12 | 0.103 | -0.995 | -1.504 | False |
| `bb_breakout(num_std=1.73, window=40)` | 26 | 0.939 | 0.062 | -1.550 | False |
| `macd(fast=19, signal=12, slow=26) AND sma_regime(window=174)` | 40 | 1.150 | -0.400 | -1.568 | False |
| `sma_regime(window=218) AND ma_crossover(fast=32, slow=184)` | 36 | 0.599 | -0.755 | -1.634 | False |
| `sma_regime(window=96) AND ts_momentum(threshold=0.01, window=183)` | 30 | 1.265 | -1.074 | -1.638 | False |
| `voltarget(target_vol=0.88, trend_window=130, vol_window=16)` | 305 | 0.989 | -1.099 | -1.650 | False |
| `obv_trend(ma_window=20)` | 146 | 0.529 | 0.048 | -1.680 | False |
| `breakout(entry_lookback=46, exit_lookback=22)` | 18 | 0.359 | -0.498 | -1.701 | False |
| `ema_crossover(fast=66, slow=73)` | 16 | 0.021 | -1.108 | -1.720 | False |
| `voltarget(target_vol=0.47, trend_window=178, vol_window=10)` | 420 | 0.723 | -1.072 | -1.901 | False |
| `bb_breakout(num_std=2.41, window=40)` | 24 | 0.531 | -0.312 | -1.931 | False |
| `keltner(atr_period=12, ema_span=36, mult=1.5) AND ts_momentum(threshold=0.03, window=28)` | 36 | 1.297 | -0.783 | -1.947 | False |
| `keltner(atr_period=13, ema_span=27, mult=1.51)` | 32 | 1.108 | 0.075 | -2.181 | False |
| `voltarget(target_vol=0.96, trend_window=74, vol_window=36) AND ma_crossover(fast=42, slow=143)` | 181 | 0.076 | -1.651 | -2.250 | False |
| `breakout(entry_lookback=14, exit_lookback=12) AND sma_regime(window=102)` | 46 | 0.361 | -1.403 | -2.451 | False |
| `sma_regime(window=69)` | 60 | 0.684 | -1.193 | -2.663 | False |
| `ts_momentum(threshold=0.03, window=56) AND sma_regime(window=73)` | 70 | 0.438 | -1.345 | -2.805 | False |

Ranking above is in-sample to discovery and is not a forecast. Re-running this study on the same data is refused; the holdout is spent once opened.
