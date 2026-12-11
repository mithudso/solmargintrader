# Strategy lab study: BTC 1d

> Research output, not investment advice; simulation only. Leverage can lose more than the stake.

**Verdict: no promotion (no shortlisted candidate passed validation).** Evidence level: out-of-sample (one sealed holdout). A promotion here means the rule may start a frozen paper-forward test; it is not evidence for money.

- Contract `ae7666bc5d5ac813`; data `BTC_1d.csv` checksum `ed1cdc54718abed6`, 2138 bars; discovery/validation/holdout bars [0, 1282], [1282, 1710], [1710, 2138].
- Costs per fill: base 6.0 bps fee + 2.0 bps slippage; stress 25.0 bps. The pass rule is judged at stress cost.
- Trials: 60 in this study, 60 across all lab studies on this asset and interval (the deflated Sharpe uses the larger). Positive stress-cost CPCV median: 50. PBO of the search: 0.500. Validation looks: 1.

## Every trial (discovery only, stress cost)

| Candidate | Trades | Median path Sharpe | Q1 | Lower tail | Insufficient |
| --- | --- | --- | --- | --- | --- |
| `keltner(atr_period=20, ema_span=18, mult=2.32)` | 18 | 1.095 | 0.990 | 0.193 | False |
| `rsi(exit_level=56.01, oversold=18.77, period=21) AND sma_regime(window=130)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `bb_reversion(num_std=2.35, window=56) AND ts_momentum(threshold=0.05, window=46)` | 2 | 0.000 | 0.000 | 0.000 | True |
| `zscore(entry_z=-2.7, exit_z=0.43, window=81) AND ma_crossover(fast=31, slow=156)` | 0 | 0.000 | 0.000 | 0.000 | True |
| `keltner(atr_period=12, ema_span=36, mult=1.5) AND ts_momentum(threshold=0.03, window=28)` | 30 | 1.431 | 0.922 | -0.010 | False |
| `bb_breakout(num_std=2.92, window=30)` | 16 | 0.674 | 0.000 | -0.066 | False |
| `keltner(atr_period=19, ema_span=35, mult=2.99)` | 14 | 1.010 | 0.735 | -0.103 | False |
| `bb_reversion(num_std=2.27, window=32)` | 34 | 0.840 | -0.043 | -0.288 | False |
| `ema_crossover(fast=66, slow=73)` | 12 | 0.756 | 0.085 | -0.313 | False |
| `rsi(exit_level=46.48, oversold=29.95, period=21)` | 12 | 0.646 | 0.267 | -0.443 | False |
| `keltner(atr_period=12, ema_span=14, mult=2.02)` | 22 | 1.256 | 0.577 | -0.445 | False |
| `voltarget(target_vol=0.96, trend_window=74, vol_window=36) AND ma_crossover(fast=42, slow=143)` | 36 | 0.340 | 0.011 | -0.511 | False |
| `bb_reversion(num_std=1.84, window=49)` | 26 | 0.507 | -0.345 | -0.566 | False |
| `breakout(entry_lookback=14, exit_lookback=12) AND sma_regime(window=102)` | 30 | 1.014 | 0.343 | -0.576 | False |
| `keltner(atr_period=20, ema_span=31, mult=1.37) AND ma_crossover(fast=40, slow=146)` | 22 | 0.952 | 0.285 | -0.579 | False |
| `stochastic(d_period=2, exit_level=70.33, k_period=15, oversold=27.46)` | 52 | -0.057 | -0.349 | -0.583 | False |
| `zscore(entry_z=-1.24, exit_z=0.02, window=82)` | 22 | 0.085 | -0.278 | -0.664 | False |
| `ma_crossover(fast=12, slow=40)` | 32 | 0.662 | -0.129 | -0.682 | False |
| `ts_momentum(threshold=0.01, window=126)` | 34 | 0.829 | 0.350 | -0.705 | False |
| `ma_crossover(fast=34, slow=166)` | 12 | 0.475 | 0.185 | -0.714 | False |
| `zscore(entry_z=-2.38, exit_z=0.44, window=18)` | 24 | 0.108 | -0.548 | -0.733 | False |
| `keltner(atr_period=13, ema_span=27, mult=1.51)` | 30 | 1.020 | 0.676 | -0.737 | False |
| `voltarget(target_vol=0.88, trend_window=130, vol_window=16)` | 37 | 1.083 | 0.524 | -0.746 | False |
| `ts_momentum(threshold=0.01, window=115)` | 34 | 0.964 | 0.104 | -0.759 | False |
| `rsi(exit_level=50.38, oversold=39.72, period=21) AND ts_momentum(threshold=0.0, window=173)` | 14 | 0.324 | -0.310 | -0.804 | False |
| `bb_breakout(num_std=2.41, window=40)` | 20 | 0.902 | 0.478 | -0.804 | False |
| `ts_momentum(threshold=0.03, window=56) AND sma_regime(window=73)` | 52 | 0.923 | 0.415 | -0.826 | False |
| `macd(fast=19, signal=12, slow=26) AND sma_regime(window=174)` | 28 | 1.193 | 0.626 | -0.833 | False |
| `bb_reversion(num_std=1.6, window=46)` | 26 | -0.102 | -0.494 | -0.856 | False |
| `sma_regime(window=218) AND ma_crossover(fast=32, slow=184)` | 18 | 0.535 | -0.051 | -0.916 | False |
| `bb_reversion(num_std=2.27, window=34)` | 28 | 0.075 | -0.530 | -0.981 | False |
| `ma_crossover(fast=49, slow=178)` | 12 | 0.429 | -0.088 | -1.005 | False |
| `ma_crossover(fast=42, slow=186)` | 12 | 0.388 | -0.072 | -1.020 | False |
| `zscore(entry_z=-1.74, exit_z=0.47, window=38)` | 26 | -0.173 | -0.592 | -1.032 | False |
| `voltarget(target_vol=0.71, trend_window=191, vol_window=53)` | 25 | 1.000 | 0.281 | -1.044 | False |
| `ma_crossover(fast=22, slow=197) AND sma_regime(window=193)` | 14 | 0.589 | 0.067 | -1.044 | False |
| `stochastic(d_period=3, exit_level=60.76, k_period=18, oversold=25.03)` | 42 | -0.165 | -0.599 | -1.047 | False |
| `ma_crossover(fast=18, slow=109)` | 16 | 0.839 | -0.018 | -1.075 | False |
| `stochastic(d_period=4, exit_level=86.35, k_period=22, oversold=18.53)` | 26 | -0.119 | -0.462 | -1.077 | False |
| `breakout(entry_lookback=83, exit_lookback=6) AND ts_momentum(threshold=0.03, window=194)` | 16 | 0.781 | 0.138 | -1.078 | False |
| `ema_crossover(fast=78, slow=201)` | 8 | 0.364 | -0.026 | -1.083 | True |
| `breakout(entry_lookback=46, exit_lookback=22)` | 18 | 0.116 | -0.415 | -1.146 | False |
| `bb_breakout(num_std=1.73, window=40)` | 22 | 1.043 | 0.551 | -1.149 | False |
| `breakout(entry_lookback=99, exit_lookback=20) AND sma_regime(window=241)` | 10 | 0.150 | -0.302 | -1.160 | False |
| `ts_momentum(threshold=0.0, window=176)` | 28 | 0.499 | -0.081 | -1.164 | False |
| `sma_regime(window=96) AND ts_momentum(threshold=0.01, window=183)` | 46 | 0.573 | -0.325 | -1.167 | False |
| `sma_regime(window=229) AND ma_crossover(fast=47, slow=185)` | 22 | 0.412 | -0.239 | -1.170 | False |
| `rsi(exit_level=57.98, oversold=23.89, period=11)` | 14 | 0.204 | -0.756 | -1.209 | False |
| `ts_momentum(threshold=0.01, window=144)` | 28 | 0.292 | -0.525 | -1.213 | False |
| `obv_trend(ma_window=20)` | 166 | 0.506 | -0.390 | -1.273 | False |
| `sma_regime(window=69)` | 52 | 0.494 | -0.125 | -1.318 | False |
| `voltarget(target_vol=0.47, trend_window=178, vol_window=10)` | 261 | 0.947 | 0.165 | -1.454 | False |
| `obv_trend(ma_window=36)` | 140 | 0.146 | -0.482 | -1.499 | False |
| `stochastic(d_period=4, exit_level=84.46, k_period=24, oversold=18.38) AND sma_regime(window=224)` | 10 | -0.714 | -1.272 | -1.529 | False |
| `ts_momentum(threshold=0.05, window=94)` | 32 | 0.675 | -0.234 | -1.566 | False |
| `sma_regime(window=183) AND ts_momentum(threshold=0.03, window=194)` | 34 | 0.412 | -0.350 | -1.621 | False |
| `bb_breakout(num_std=2.7, window=12)` | 18 | -0.261 | -1.109 | -1.861 | False |
| `stochastic(d_period=3, exit_level=61.52, k_period=19, oversold=14.06) AND sma_regime(window=234)` | 18 | 0.116 | -1.144 | -2.098 | False |
| `obv_trend(ma_window=41)` | 132 | 0.391 | -0.521 | -2.183 | False |
| `obv_trend(ma_window=42)` | 124 | 0.421 | -0.204 | -2.194 | False |

Ranking above is in-sample to discovery and is not a forecast. Re-running this study on the same data is refused; the holdout is spent once opened.
