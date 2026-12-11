```
==============================================================================
BACKTEST REPORT -- HYPE 1d
==============================================================================
Historical simulation for research and education only. NOT investment advice. Simulated past performance does not predict future results.

Range          : 2024-12-05 .. 2026-11-26  (722 bars)
Mode           : perp @ 1x
Capital        : 10,000.00 USD
Accounting     : monetary values are in USD; no USD conversion
Costs          : fee 6bps, slippage 2bps
Borrow (max/hr): long 1.6bps, short 0.115bps @ utilization 0.095 long, 0.7 short (floor 0bps)
                 Borrow fees are charged on notional to BOTH sides and are never negative.
Fill           : signal at bar t -> fill at t+1 open
Sharpe         : mean(excess)/stdev(excess, ddof=1) * sqrt(periods_per_year); 365-day crypto year; risk-free rate is an explicit parameter
Periods/year   : 365
Data           : csv:HYPE_1d.csv (sha256:772e446a5838794c)
Seed           : 0

------------------------------------------------------------------------------
FULL SAMPLE -- net of fees, slippage, and borrow costs
------------------------------------------------------------------------------
                       strategy  total return     cagr  sharpe  sortino  max drawdown  calmar  win rate  trade count  exposure fraction  total fees  total borrow fees  liquidation count  final equity
-------------------------------  ------------  -------  ------  -------  ------------  ------  --------  -----------  -----------------  ----------  -----------------  -----------------  ------------
                adx_trend_14_25       -28.15%  -15.41%  -0.128   -0.192       -63.70%  -0.242    75.14%          185             25.63%      234.67             641.94                  0      7,185.09
              atr_sized_14_0.01         7.95%    3.95%   0.829    1.330        -6.06%   0.652    91.96%          199              4.32%       19.12              93.80                  0     10,795.31
               bb_breakout_20_2        21.96%   10.57%   0.445    0.718       -41.19%   0.257    80.32%          188             26.05%      234.47             717.16                  0     12,195.79
              bb_reversion_20_2        60.90%   27.22%   0.757    1.186       -41.43%   0.657    34.73%          167             23.14%      272.54             901.35                  0     16,090.31
                 breakout_20_10         0.69%    0.35%   0.292    0.454       -53.01%   0.007    70.77%          260             36.02%      206.68             916.90                  0     10,068.63
                   buy_and_hold       343.03%  112.45%   1.237    1.983       -68.83%   1.634    98.34%          721             99.88%       45.45           2,474.23                  0     44,303.30
                       dca_10x7       149.44%   58.84%   0.956    1.492       -65.32%   0.901    83.43%          688             95.53%       36.03           2,449.29                  0     24,943.93
             dual_momentum_12_1       -27.30%  -14.91%   0.121    0.183       -72.29%  -0.206    66.22%          370             51.26%      733.24           1,301.00                  0      7,270.01
           ema_crossover_50_200        26.98%   12.85%   0.509    0.780       -49.98%   0.257    81.88%          414             57.36%       32.97           1,337.88                  0     12,698.15
             fib_60_0.382_0.786        58.81%   26.39%   0.705    1.082       -36.72%   0.719    66.26%          246             34.08%      180.09           1,153.77                  0     15,881.41
       garch_voltarget_0.94_0.6        71.24%   31.30%   0.832    1.334       -43.56%   0.719    85.92%          142             39.80%      271.59           1,434.13                  0     17,123.81
                 grid_50_4_0.05         6.46%    3.22%   0.317    0.470       -48.70%   0.066    28.50%          193             26.81%      342.74             815.65                  0     10,646.05
     hurst_switch_250_0.55_0.45         0.00%    0.00%   0.000    0.000         0.00%   0.000     0.00%            0              0.00%        0.00               0.00                  0     10,000.00
               ichimoku_9_26_52        20.91%   10.09%   0.457    0.696       -64.77%   0.156    84.38%          352             48.77%      412.21           1,312.81                  0     12,091.33
                keltner_20_14_2        63.80%   28.38%   0.783    1.284       -34.04%   0.834    80.24%          167             23.14%      233.43             858.18                  0     16,379.98
      lev_high_20x_macd_12_26_9        35.93%   16.81%   0.557    0.912       -62.32%   0.270    67.95%          312             43.23%      552.73           1,135.16                  0     13,592.63
        lev_low_2x_macd_12_26_9        35.93%   16.81%   0.557    0.912       -62.32%   0.270    67.95%          312             43.23%      552.73           1,135.16                  0     13,592.63
     lev_medium_5x_macd_12_26_9        35.93%   16.81%   0.557    0.912       -62.32%   0.270    67.95%          312             43.23%      552.73           1,135.16                  0     13,592.63
             ma_crossover_20_50       143.53%   56.92%   1.006    1.605       -40.19%   1.416    80.64%          408             56.53%      154.63           2,051.03                  0     24,353.05
                 ma_ribbon_5x10       111.45%   46.09%   0.926    1.442       -43.43%   1.061    78.99%          376             54.11%      374.00           2,038.20                  0     21,144.94
                   macd_12_26_9        35.93%   16.81%   0.557    0.912       -62.32%   0.270    67.95%          312             43.23%      552.73           1,135.16                  0     13,592.63
                   obv_trend_20        53.65%   24.29%   0.651    1.074       -61.07%   0.398    77.16%          324             44.89%    1,067.89           1,310.64                  0     15,364.62
           ou_reversion_250_2.5        19.65%    9.51%   0.656    1.364        -8.39%   1.133    71.43%           14              1.94%       34.48              51.12                  0     11,964.57
                    ppo_12_26_9        16.02%    7.81%   0.426    0.691       -56.71%   0.138    70.27%          296             41.01%      430.13             905.21                  0     11,601.85
                   rsi_14_30_50        -8.51%   -4.40%   0.012    0.017       -38.54%  -0.114    32.88%           73             10.11%       48.03             274.87                  0      9,149.35
                 sma_regime_200        10.61%    5.24%   0.390    0.600       -55.46%   0.094    91.17%          385             53.34%      100.17           1,084.77                  0     11,061.00
                     stoch_14_3        61.72%   27.55%   0.700    1.111       -39.93%   0.690    30.63%          222             30.76%      320.79           1,220.64                  0     16,172.33
               swing_20_10_50_2         0.69%    0.35%   0.292    0.454       -53.01%   0.007    70.77%          260             36.02%      206.68             916.90                  0     10,068.63
trigger_rsi_lt30+bb_touch_lo_L3        24.27%   11.63%   0.931    1.821        -8.46%   1.374    83.33%           12              1.66%       72.59              48.24                  0     12,426.57
                 ts_momentum_60       101.43%   42.55%   0.861    1.379       -58.92%   0.722    88.36%          421             58.33%      440.81           2,020.61                  0     20,143.34
              vol_regime_20_0.5        14.59%    7.14%   0.371    0.600       -33.88%   0.211    48.74%          199             27.57%      264.41             859.59                  0     11,459.01
           voltarget_100_20_0.6        73.01%   31.98%   0.827    1.322       -44.88%   0.713    84.33%          217             41.39%      300.99           1,557.60                  0     17,301.12
         vwap_reversion_20_0.02        72.61%   31.83%   0.745    1.112       -47.38%   0.672    23.75%          320             44.34%      976.82           1,897.69                  0     17,260.69
                   zscore_20_-2        73.54%   32.19%   0.851    1.355       -41.43%   0.777    38.30%          141             19.54%      247.56             738.77                  0     17,353.90

Gross (zero-cost) comparison, to show cost drag:
                       strategy  total return     cagr  sharpe  max drawdown
-------------------------------  ------------  -------  ------  ------------
                adx_trend_14_25       -19.38%  -10.33%  -0.022       -60.29%
              atr_sized_14_0.01         9.08%    4.50%   0.943        -5.87%
               bb_breakout_20_2        31.47%   14.86%   0.524       -38.62%
              bb_reversion_20_2        72.64%   31.84%   0.847       -40.74%
                 breakout_20_10        11.92%    5.87%   0.377       -50.06%
                   buy_and_hold       368.23%  118.48%   1.274       -67.14%
                       dca_10x7       174.29%   66.66%   1.014       -61.26%
             dual_momentum_12_1        -6.96%   -3.58%   0.263       -64.29%
           ema_crossover_50_200        40.69%   18.87%   0.586       -47.43%
             fib_60_0.382_0.786        72.15%   31.65%   0.791       -36.05%
       garch_voltarget_0.94_0.6        88.30%   37.76%   0.962       -41.45%
                 grid_50_4_0.05        18.04%    8.76%   0.415       -46.98%
     hurst_switch_250_0.55_0.45         0.00%    0.00%   0.000         0.00%
               ichimoku_9_26_52        38.16%   17.78%   0.569       -60.72%
                keltner_20_14_2        74.72%   32.64%   0.866       -31.13%
      lev_high_20x_macd_12_26_9        52.81%   23.94%   0.650       -57.95%
        lev_low_2x_macd_12_26_9        52.81%   23.94%   0.650       -57.95%
     lev_medium_5x_macd_12_26_9        52.81%   23.94%   0.650       -57.95%
             ma_crossover_20_50       165.59%   63.96%   1.088       -39.35%
                 ma_ribbon_5x10       135.57%   54.31%   1.036       -40.41%
                   macd_12_26_9        52.81%   23.94%   0.650       -57.95%
                   obv_trend_20        77.43%   33.68%   0.773       -56.09%
           ou_reversion_250_2.5        20.50%    9.90%   0.679        -8.27%
                    ppo_12_26_9        29.37%   13.92%   0.509       -52.30%
                   rsi_14_30_50        -5.28%   -2.71%   0.065       -37.57%
                 sma_regime_200        22.46%   10.80%   0.466       -52.46%
                     stoch_14_3        77.14%   33.57%   0.784       -37.46%
               swing_20_10_50_2        11.92%    5.87%   0.377       -50.06%
trigger_rsi_lt30+bb_touch_lo_L3        25.47%   12.17%   0.969        -8.25%
                 ts_momentum_60       126.05%   51.12%   0.964       -56.25%
              vol_regime_20_0.5        25.83%   12.34%   0.484       -32.77%
           voltarget_100_20_0.6        91.60%   38.98%   0.960       -42.65%
         vwap_reversion_20_0.02       101.35%   42.52%   0.873       -45.95%
                   zscore_20_-2        83.40%   35.94%   0.928       -40.74%

------------------------------------------------------------------------------
WALK-FORWARD -- in-sample vs out-of-sample (net)
------------------------------------------------------------------------------
        strategy  is return  is sharpe  is maxdd  oos return  oos sharpe  oos maxdd
----------------  ---------  ---------  --------  ----------  ----------  ---------
       adx_trend    -12.47%      0.007   -54.35%     -17.91%      -0.415    -41.54%
       atr_sized      4.29%      0.750    -6.06%       3.51%       0.990     -2.43%
     bb_breakout     -9.67%      0.074   -41.19%      35.02%       1.201    -29.40%
    bb_reversion     66.09%      0.990   -41.43%      -3.12%       0.008    -21.21%
        breakout     -9.73%      0.159   -53.01%      11.54%       0.602    -31.48%
    buy_and_hold    198.56%      1.259   -68.83%      43.58%       1.139    -39.19%
             dca     70.19%      0.878   -65.32%      12.96%       0.639    -39.45%
   dual_momentum    -18.99%      0.154   -69.54%     -10.26%       0.035    -52.59%
   ema_crossover    -11.56%      0.118   -49.98%      43.58%       1.139    -39.19%
 fib_retracement     58.07%      0.907   -36.72%       0.47%       0.299    -30.24%
 garch_voltarget     41.91%      0.837   -43.56%      20.68%       0.851    -20.68%
            grid     11.27%      0.423   -48.70%      -4.32%      -0.141    -18.99%
    hurst_switch       -inf       -inf      -inf        -inf        -inf       -inf
        ichimoku     -7.02%      0.182   -64.77%      30.15%       0.992    -28.90%
         keltner     44.07%      0.804   -33.64%      13.69%       0.730    -19.91%
        lev_high     -1.49%      0.320   -62.32%      37.98%       1.225    -35.12%
         lev_low     -1.49%      0.320   -62.32%      37.98%       1.225    -35.12%
      lev_medium     -1.49%      0.320   -62.32%      37.98%       1.225    -35.12%
    ma_crossover     92.72%      1.054   -40.19%      25.83%       0.897    -29.70%
       ma_ribbon     58.70%      0.855   -43.43%      33.44%       1.090    -28.69%
            macd     -1.49%      0.320   -62.32%      37.98%       1.225    -35.12%
       obv_trend     12.90%      0.453   -61.07%      36.34%       1.104    -31.35%
    ou_reversion       -inf       -inf      -inf        -inf        -inf       -inf
             ppo    -17.81%      0.099   -56.71%      35.24%       1.165    -35.12%
             rsi     -4.96%      0.072   -38.54%      -3.73%      -0.266    -14.70%
      sma_regime    -22.55%     -0.106   -55.46%      42.27%       1.126    -37.42%
      stochastic     80.19%      0.961   -39.93%     -10.25%      -0.323    -21.69%
swing_confluence     -9.73%      0.159   -53.01%      11.54%       0.602    -31.48%
   trigger_trade      9.78%      0.552    -8.46%      13.20%       2.369     -0.08%
     ts_momentum     66.40%      0.893   -58.92%      20.56%       0.793    -32.55%
      vol_regime       -inf       -inf      -inf        -inf        -inf       -inf
       voltarget     47.02%      0.869   -44.88%      17.68%       0.770    -21.77%
  vwap_reversion     37.44%      0.680   -47.38%      25.59%       1.013    -32.43%
          zscore     66.09%      0.990   -41.43%       4.49%       0.400    -14.70%

Out-of-sample indicators may warm up from the trailing in-sample bars; reading earlier history is not look-ahead.

------------------------------------------------------------------------------
VERSUS BUY-AND-HOLD BASELINE
------------------------------------------------------------------------------
Baseline buy-and-hold total return: 343.03%
UNDERPERFORMED the baseline:
  adx_trend_14_25          -371.18 pp vs baseline
  atr_sized_14_0.01        -335.08 pp vs baseline
  bb_breakout_20_2         -321.08 pp vs baseline
  bb_reversion_20_2        -282.13 pp vs baseline
  breakout_20_10           -342.35 pp vs baseline
  dca_10x7                 -193.59 pp vs baseline
  dual_momentum_12_1       -370.33 pp vs baseline
  ema_crossover_50_200     -316.05 pp vs baseline
  fib_60_0.382_0.786       -284.22 pp vs baseline
  garch_voltarget_0.94_0.6 -271.79 pp vs baseline
  grid_50_4_0.05           -336.57 pp vs baseline
  hurst_switch_250_0.55_0.45 -343.03 pp vs baseline
  ichimoku_9_26_52         -322.12 pp vs baseline
  keltner_20_14_2          -279.23 pp vs baseline
  lev_high_20x_macd_12_26_9 -307.11 pp vs baseline
  lev_low_2x_macd_12_26_9  -307.11 pp vs baseline
  lev_medium_5x_macd_12_26_9 -307.11 pp vs baseline
  ma_crossover_20_50       -199.50 pp vs baseline
  ma_ribbon_5x10           -231.58 pp vs baseline
  macd_12_26_9             -307.11 pp vs baseline
  obv_trend_20             -289.39 pp vs baseline
  ou_reversion_250_2.5     -323.39 pp vs baseline
  ppo_12_26_9              -327.01 pp vs baseline
  rsi_14_30_50             -351.54 pp vs baseline
  sma_regime_200           -332.42 pp vs baseline
  stoch_14_3               -281.31 pp vs baseline
  swing_20_10_50_2         -342.35 pp vs baseline
  trigger_rsi_lt30+bb_touch_lo_L3 -318.77 pp vs baseline
  ts_momentum_60           -241.60 pp vs baseline
  vol_regime_20_0.5        -328.44 pp vs baseline
  voltarget_100_20_0.6     -270.02 pp vs baseline
  vwap_reversion_20_0.02   -270.43 pp vs baseline
  zscore_20_-2             -269.49 pp vs baseline
No strategy beat simply holding the asset over this period.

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
