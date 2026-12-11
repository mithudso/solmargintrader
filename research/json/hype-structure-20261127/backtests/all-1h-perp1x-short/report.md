```
==============================================================================
BACKTEST REPORT -- HYPE 1h
==============================================================================
Historical simulation for research and education only. NOT investment advice. Simulated past performance does not predict future results.

Range          : 2026-05-03 .. 2026-11-27  (4999 bars)
Mode           : perp @ 1x
Capital        : 10,000.00 USD
Accounting     : monetary values are in USD; no USD conversion
Costs          : fee 6bps, slippage 2bps
Borrow (max/hr): long 1.6bps, short 0.115bps @ utilization 0.095 long, 0.7 short (floor 0bps)
                 Borrow fees are charged on notional to BOTH sides and are never negative.
Fill           : signal at bar t -> fill at t+1 open
Sharpe         : mean(excess)/stdev(excess, ddof=1) * sqrt(periods_per_year); 365-day crypto year; risk-free rate is an explicit parameter
Periods/year   : 8760
Data           : csv:HYPE_1h.csv (sha256:71ca7fe81dce9ba9)
Seed           : 0

------------------------------------------------------------------------------
FULL SAMPLE -- net of fees, slippage, and borrow costs
------------------------------------------------------------------------------
                       strategy  total return     cagr  sharpe  sortino  max drawdown  calmar  win rate  trade count  exposure fraction  total fees  total borrow fees  liquidation count  final equity
-------------------------------  ------------  -------  ------  -------  ------------  ------  --------  -----------  -----------------  ----------  -----------------  -----------------  ------------
                adx_trend_14_25        67.88%  147.96%   2.161    3.597       -22.86%   6.473    73.75%         1158             23.16%    2,251.35             282.76                  0     16,788.49
              atr_sized_14_0.01        15.96%   29.64%   1.225    2.001       -11.78%   2.516    82.48%         1010             19.89%    1,121.64             165.62                  0     11,596.28
               bb_breakout_20_2       102.48%  244.35%   2.704    4.428       -17.11%  14.284    77.58%         1445             28.91%    2,325.17             360.30                  0     20,248.26
              bb_reversion_20_2        -2.01%   -3.49%   0.158    0.224       -27.71%  -0.126    24.96%         1426             28.53%    1,679.40             244.17                  0      9,799.36
                 breakout_20_10        11.03%   20.13%   0.606    0.927       -35.32%   0.570    73.79%         1835             36.71%    1,619.80             350.13                  0     11,103.38
                   buy_and_hold        51.52%  107.17%   1.276    1.888       -42.77%   2.506    98.22%         4998             99.98%       20.72             739.96                  0     15,152.42
                       dca_10x7        48.79%  100.65%   1.239    1.833       -42.78%   2.353    97.82%         4965             99.35%       20.98             735.58                  0     14,878.55
             dual_momentum_12_1        -6.09%  -10.42%   0.120    0.185       -46.61%  -0.224    64.86%         2470             49.41%    6,221.66             440.72                  0      9,391.44
           ema_crossover_50_200        82.54%  187.15%   1.986    3.027       -23.26%   8.044    87.77%         2208             44.17%      227.76             441.17                  0     18,254.48
             fib_60_0.382_0.786         1.01%    1.77%   0.263    0.384       -28.74%   0.062    51.91%         1516             30.33%    1,116.89             251.29                  0     10,100.86
       garch_voltarget_0.94_0.6        13.72%   25.27%   0.742    1.167       -22.77%   1.110    82.68%         1230             35.46%    2,037.89             314.43                  0     11,371.59
                 grid_50_4_0.05        -3.18%   -5.50%  -0.178   -0.260       -11.70%  -0.470    20.68%         1301             14.06%      908.37             109.10                  0      9,682.45
     hurst_switch_250_0.55_0.45        13.95%   25.71%   1.002    1.504       -13.93%   1.845    69.06%          265              5.30%    1,090.47              44.46                  0     11,394.61
               ichimoku_9_26_52        -4.69%   -8.08%   0.141    0.217       -40.04%  -0.202    81.03%         2019             40.39%    2,501.79             349.79                  0      9,530.96
                keltner_20_14_2        35.90%   71.20%   1.471    2.376       -22.08%   3.225    66.53%          992             19.84%    1,142.71             197.29                  0     13,590.23
      lev_high_20x_macd_12_26_9        45.33%   92.55%   1.396    2.173       -34.06%   2.717    70.79%         2475             49.51%    3,914.31             498.55                  0     14,532.73
        lev_low_2x_macd_12_26_9        45.33%   92.55%   1.396    2.173       -34.06%   2.717    70.79%         2475             49.51%    3,914.31             498.55                  0     14,532.73
     lev_medium_5x_macd_12_26_9        45.33%   92.55%   1.396    2.173       -34.06%   2.717    70.79%         2475             49.51%    3,914.31             498.55                  0     14,532.73
             ma_crossover_20_50        27.02%   52.07%   0.973    1.467       -28.84%   1.806    73.13%         2415             48.31%    1,139.96             473.76                  0     12,701.77
                 ma_ribbon_5x10         6.86%   12.33%   0.485    0.732       -34.88%   0.354    71.26%         2481             48.92%    1,812.78             453.42                  0     10,686.04
                   macd_12_26_9        45.33%   92.55%   1.396    2.173       -34.06%   2.717    70.79%         2475             49.51%    3,914.31             498.55                  0     14,532.73
                   obv_trend_20        16.48%   30.65%   0.742    1.128       -41.54%   0.738    74.84%         2361             47.23%    6,563.42             513.98                  0     11,647.94
           ou_reversion_250_2.5       -21.06%  -33.93%  -1.771   -2.509       -28.42%  -1.194    27.27%          418              8.36%      481.11              61.98                  0      7,893.93
                    ppo_12_26_9        31.33%   61.24%   1.101    1.705       -35.02%   1.749    69.83%         2463             49.27%    3,652.36             462.17                  0     13,133.30
                   rsi_14_30_50         7.81%   14.08%   0.543    0.784       -22.22%   0.634    27.84%          776             15.52%      545.42             115.56                  0     10,780.62
                 sma_regime_200        77.91%  174.49%   1.936    3.013       -26.29%   6.636    93.06%         2176             43.53%    2,025.07             487.79                  0     17,790.84
                     stoch_14_3       -28.85%  -44.92%  -1.046   -1.449       -42.86%  -1.048    22.30%         1462             29.25%    1,112.63             210.40                  0      7,115.46
               swing_20_10_50_2        13.10%   24.08%   0.664    1.017       -35.32%   0.682    74.01%         1820             36.41%    1,633.80             354.33                  0     11,310.08
trigger_rsi_lt30+bb_touch_lo_L3        24.85%   47.55%   2.378    4.075        -8.86%   5.367    57.22%          180              3.60%    1,008.99              28.68                  0     12,485.22
                 ts_momentum_60        -7.40%  -12.61%   0.094    0.144       -47.91%  -0.263    77.27%         2411             48.23%    2,549.48             365.50                  0      9,259.81
              vol_regime_20_0.5        -0.85%   -1.49%   0.142    0.210       -29.35%  -0.051    68.51%         1121             22.42%    2,165.47             200.60                  0      9,914.90
           voltarget_100_20_0.6        16.59%   30.86%   0.833    1.314       -23.49%   1.314    84.93%         1573             35.92%    2,162.41             328.35                  0     11,658.65
         vwap_reversion_20_0.02        16.08%   29.88%   0.780    1.127       -25.78%   1.159    33.23%         1327             26.55%    1,699.45             233.90                  0     11,608.42
                   zscore_20_-2        12.05%   22.06%   0.664    0.960       -20.97%   1.052    27.51%         1392             27.85%    1,726.18             250.93                  0     11,204.59

Gross (zero-cost) comparison, to show cost drag:
                       strategy  total return     cagr  sharpe  max drawdown
-------------------------------  ------------  -------  ------  ------------
                adx_trend_14_25        93.23%  217.24%   2.784       -17.56%
              atr_sized_14_0.01        28.84%   55.90%   2.101        -9.30%
               bb_breakout_20_2       129.34%  328.36%   3.277       -14.03%
              bb_reversion_20_2        17.23%   32.13%   0.860       -21.05%
                 breakout_20_10        30.73%   59.95%   1.153       -28.95%
                   buy_and_hold        59.13%  125.74%   1.387       -40.94%
                       dca_10x7        56.35%  118.88%   1.351       -40.92%
             dual_momentum_12_1        60.54%  129.25%   1.898       -22.73%
           ema_crossover_50_200        89.23%  205.84%   2.108       -21.96%
             fib_60_0.382_0.786        14.69%   27.15%   0.772       -27.20%
       garch_voltarget_0.94_0.6        37.24%   74.16%   1.610       -15.95%
                 grid_50_4_0.05         7.00%   12.59%   0.709        -7.75%
     hurst_switch_250_0.55_0.45        25.30%   48.47%   1.666       -12.01%
               ichimoku_9_26_52        23.83%   45.43%   0.968       -27.88%
                keltner_20_14_2        49.30%  101.88%   1.906       -17.73%
      lev_high_20x_macd_12_26_9        89.46%  206.47%   2.371       -30.11%
        lev_low_2x_macd_12_26_9        89.46%  206.47%   2.371       -30.11%
     lev_medium_5x_macd_12_26_9        89.46%  206.47%   2.371       -30.11%
             ma_crossover_20_50        43.15%   87.53%   1.331       -23.11%
                 ma_ribbon_5x10        29.52%   57.36%   1.138       -25.08%
                   macd_12_26_9        89.46%  206.47%   2.371       -30.11%
                   obv_trend_20        87.25%  200.25%   2.360       -20.44%
           ou_reversion_250_2.5       -15.63%  -25.76%  -1.303       -24.18%
                    ppo_12_26_9        72.48%  159.97%   2.077       -30.87%
                   rsi_14_30_50        14.42%   26.62%   0.841       -20.61%
                 sma_regime_200       103.04%  246.01%   2.387       -21.02%
                     stoch_14_3       -15.62%  -25.74%  -0.468       -33.12%
               swing_20_10_50_2        32.98%   64.81%   1.210       -28.98%
trigger_rsi_lt30+bb_touch_lo_L3        35.23%   69.72%   3.341        -6.98%
                 ts_momentum_60        21.75%   41.19%   0.889       -41.59%
              vol_regime_20_0.5        22.81%   43.35%   1.222       -19.90%
           voltarget_100_20_0.6        41.49%   83.74%   1.711       -16.49%
         vwap_reversion_20_0.02        35.42%   70.13%   1.391       -21.36%
                   zscore_20_-2        31.82%   62.28%   1.350       -18.07%

------------------------------------------------------------------------------
WALK-FORWARD -- in-sample vs out-of-sample (net)
------------------------------------------------------------------------------
        strategy  is return  is sharpe  is maxdd  oos return  oos sharpe  oos maxdd
----------------  ---------  ---------  --------  ----------  ----------  ---------
       adx_trend    100.46%      3.540   -19.17%     -16.25%      -3.521    -17.54%
       atr_sized     23.08%      2.234   -11.78%      -5.78%      -1.614     -9.34%
     bb_breakout    106.48%      3.579   -16.55%      -1.94%      -0.115    -17.11%
    bb_reversion     15.46%      1.048   -19.75%     -15.13%      -1.504    -25.54%
        breakout     46.72%      1.870   -32.93%     -24.32%      -3.975    -30.88%
    buy_and_hold    114.71%      2.599   -34.18%     -30.53%      -2.318    -41.99%
             dca    110.88%      2.551   -34.19%     -30.58%      -2.337    -41.99%
   dual_momentum     24.61%      1.161   -30.84%     -24.63%      -3.380    -31.77%
   ema_crossover     87.34%      2.577   -23.26%      -1.79%      -0.070    -15.55%
 fib_retracement     16.91%      1.054   -28.74%     -13.60%      -2.144    -22.97%
 garch_voltarget     33.76%      1.846   -19.87%     -14.98%      -2.461    -17.87%
            grid      3.21%      0.500    -8.05%      -6.21%      -1.632    -10.68%
    hurst_switch     16.27%      1.541    -9.19%      -2.00%      -0.347    -13.93%
        ichimoku     29.69%      1.341   -27.23%     -26.51%      -4.047    -30.54%
         keltner     53.70%      2.510   -16.21%     -11.58%      -2.324    -19.94%
        lev_high     60.90%      2.196   -34.06%      -9.32%      -0.901    -22.13%
         lev_low     60.90%      2.196   -34.06%      -9.32%      -0.901    -22.13%
      lev_medium     60.90%      2.196   -34.06%      -9.32%      -0.901    -22.13%
    ma_crossover     51.27%      1.838   -24.51%     -16.03%      -1.842    -22.35%
       ma_ribbon     40.08%      1.716   -29.38%     -23.72%      -3.565    -28.58%
            macd     60.90%      2.196   -34.06%      -9.32%      -0.901    -22.13%
       obv_trend     65.66%      2.238   -30.05%     -29.69%      -4.237    -33.08%
    ou_reversion     -3.40%     -0.492   -12.44%     -18.28%      -3.431    -18.92%
             ppo     48.86%      1.893   -35.02%     -11.76%      -1.253    -24.72%
             rsi     -3.86%     -0.127   -22.22%      12.14%       1.770    -10.33%
      sma_regime     99.18%      2.833   -26.29%     -10.68%      -1.454    -21.72%
      stochastic     -3.42%      0.027   -30.53%     -26.33%      -3.217    -30.72%
swing_confluence     49.45%      1.948   -32.93%     -24.32%      -3.975    -30.88%
   trigger_trade     -1.34%     -0.215    -8.86%      26.55%       5.711     -4.37%
     ts_momentum     13.89%      0.816   -47.91%     -18.69%      -2.328    -24.64%
      vol_regime     16.57%      1.141   -15.33%     -14.95%      -3.888    -18.22%
       voltarget     38.38%      1.986   -19.97%     -15.75%      -2.568    -18.71%
  vwap_reversion     22.54%      1.313   -21.04%      -5.27%      -0.354    -25.78%
          zscore     22.68%      1.412   -18.85%      -8.67%      -0.756    -20.97%

Out-of-sample indicators may warm up from the trailing in-sample bars; reading earlier history is not look-ahead.

------------------------------------------------------------------------------
VERSUS BUY-AND-HOLD BASELINE
------------------------------------------------------------------------------
Baseline buy-and-hold total return: 51.52%
UNDERPERFORMED the baseline:
  atr_sized_14_0.01        -35.56 pp vs baseline
  bb_reversion_20_2        -53.53 pp vs baseline
  breakout_20_10           -40.49 pp vs baseline
  dca_10x7                 -2.74 pp vs baseline
  dual_momentum_12_1       -57.61 pp vs baseline
  fib_60_0.382_0.786       -50.52 pp vs baseline
  garch_voltarget_0.94_0.6 -37.81 pp vs baseline
  grid_50_4_0.05           -54.70 pp vs baseline
  hurst_switch_250_0.55_0.45 -37.58 pp vs baseline
  ichimoku_9_26_52         -56.21 pp vs baseline
  keltner_20_14_2          -15.62 pp vs baseline
  lev_high_20x_macd_12_26_9 -6.20 pp vs baseline
  lev_low_2x_macd_12_26_9  -6.20 pp vs baseline
  lev_medium_5x_macd_12_26_9 -6.20 pp vs baseline
  ma_crossover_20_50       -24.51 pp vs baseline
  ma_ribbon_5x10           -44.66 pp vs baseline
  macd_12_26_9             -6.20 pp vs baseline
  obv_trend_20             -35.04 pp vs baseline
  ou_reversion_250_2.5     -72.58 pp vs baseline
  ppo_12_26_9              -20.19 pp vs baseline
  rsi_14_30_50             -43.72 pp vs baseline
  stoch_14_3               -80.37 pp vs baseline
  swing_20_10_50_2         -38.42 pp vs baseline
  trigger_rsi_lt30+bb_touch_lo_L3 -26.67 pp vs baseline
  ts_momentum_60           -58.93 pp vs baseline
  vol_regime_20_0.5        -52.38 pp vs baseline
  voltarget_100_20_0.6     -34.94 pp vs baseline
  vwap_reversion_20_0.02   -35.44 pp vs baseline
  zscore_20_-2             -39.48 pp vs baseline
Outperformed the baseline:
  adx_trend_14_25          +16.36 pp vs baseline
  bb_breakout_20_2         +50.96 pp vs baseline
  ema_crossover_50_200     +31.02 pp vs baseline
  sma_regime_200           +26.38 pp vs baseline

------------------------------------------------------------------------------
Configurations evaluated in this run: 34
------------------------------------------------------------------------------
SELECTION BIAS WARNING -- read before acting on the ranking above.

The best of N backtests is upward-biased by the act of selection, and the bias
grows with N. Two calibration points from the literature:

  * Harvey, Liu & Zhu (2016) audited 316+ published "significant" factors and
    argued the t-statistic bar should rise from ~2.0 to ~3.0+ once multiple
    testing is accounted for. Most published factors below t = 3.0 are likely
    false discoveries.
  * McLean & Pontiff (2016) tracked 97 published factors: returns decayed 26%
    in-sample post-publication and 58% out-of-sample.

Practical reading of this report: treat the out-of-sample column as the only
column that carries evidence, treat any strategy that fails to beat
buy-and-hold as failing, and remember that a strategy you arrived at by trying
several variants has already spent some of its statistical significance.

Historical simulation for research and education only. NOT investment advice. Simulated past performance does not predict future results.
```
