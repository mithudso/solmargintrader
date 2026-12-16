# Trading research results

Version 1.0.1 · 16 December 2026 · Added follow-up studies without changing the original comparisons.

For the ZEC breakout, order-book, adaptive learning and SOL holding-period experiments see /Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-FOLLOWUPS.md

**Keep capital in cash for this experiment.** Of 68 directional replays, 13 made money after modeled costs. Removing each replay’s two biggest positive episode contributions left just one above zero. With doubled costs that count fell to zero. No strategy has passed a prospective test. These results do not justify leverage, deployment or a change to trading defaults.

The most informative case was **SOL volatility-adjusted trend**. Across 1,109 daily bars it gained 46.91% with 22.93% maximum drawdown. Holding gained 24.19% with 76.29% drawdown. The trend rule lost 21.33% in its worst rolling year, and removing two contributions from 36 invested episodes took the net gain to −5.19 percentage points. A conspicuous winner in a large search can depend on just a few moves.

The exact 25 rules, eight additional signals, data requirements, related evidence and comparisons that would count against each hypothesis are in the strategy guide at `/Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-STRATEGIES.md`

## What was actually measured

All 25 rules are implemented. **18 had historical screens and 17 produced entries**, including partial proxies. Funding and basis capture produced no entries. Seven rules lacked usable historical inputs. The unit tests exercise conditions and time ordering on controlled data. They establish no investment return.

| Ranked rule or variant | Directional replays | Positive | Median cumulative net return |
|---|---:|---:|---:|
| 1. Regime switching | 10 | 5 | −7.46% |
| 2. Compression breakout | 4 | 2 | +6.77% |
| 4. BTC lead and lag | 4 | 0 | −11.63% |
| 7. Failed breakout | 4 | 0 | −14.28% |
| 8. Statistical mean reversion | 8 | 0 | −7.86% |
| 8. BTC residual variant | 6 | 1 | −3.35% |
| 10. Momentum pullback | 4 | 0 | −2.89% |
| 14. Correlation breakdown | 4 | 0 | −20.43% |
| 15. Volatility-adjusted trend | 6 | 4 | +12.31% |
| 17. Anchored VWAP recovery | 10 | 1 | −52.72% |
| 19. Weekend reversal | 4 | 0 | −3.17% |
| 25. Adaptive grid | 4 | 0 | −17.10% |

Each row counts rule × asset × uninterrupted history combinations that actually entered. The cases overlap in time and assets and differ in length. Their median gives each case one vote. It is neither a portfolio return nor an annualized return. The other historical screens used different experiments below.

**Data.** Hyperliquid perpetual prices proxy cash returns without funding or leverage. BTC, ETH and SOL run from 14 November 2023 through 26 November 2026, HYPE from 5 December 2024. Coinbase HYPE and ZEC have 295 daily bars from 5 February through 26 November 2026. Their hourly samples split around the 8 May outage. Five flat zero-volume HYPE rows were excluded. We close any position on the last close of each segment. This retrospective boundary could not have been anticipated before an outage. Missing feeds, inadequate history and unsuitable bar lengths remain explicit. Daily and hourly cuts of the same market are dependent.

**Fills.** Signals use completed bars. A long-only position changes on the next open, limited by available cash. Each side costs 25 basis points in fees plus 2 in slippage on traded value. These assumed charges exclude additional spread, market impact, taxes, queue position and outages. The replay deducts the cost of liquidating remaining holdings at the end. The cash benchmark earns zero. The SOL 50-day moving-average rule lost 19.10%, a 30% volatility target gained 13.46%, and the trailing volatility match to the trend rule gained 3.64%. The latter scales the asset by the prior 60-bar ratio of strategy to asset volatility, capped at one. It does not guarantee equal realized risk.

| Execution assumption | Positive of 68 | Median net |
|---|---:|---:|
| Next open, 27 bp per side | 13 | −8.19% |
| Twice the charges | 8 | −15.31% |
| Three times the charges | 4 | −21.23% |
| One additional bar of delay, original costs | 14 | −8.01% |
| Two additional bars, original costs | 16 | −6.93% |

Subtracting the largest two positive episode gains at their original dollar scale measures concentration. It does not resize later trades. The surviving base case was hourly ZEC compression on the longer segment, +14.91% over 18 episodes and only +0.68 points after the subtraction. SOL trend still gained 32.45% and 19.42% at double and triple cost before that subtraction.

## Findings across the ten research priorities

1. **Regime filters.** We replayed all 34 daily SOL defaults, including three leverage wrappers in cash mode. Each state required 20 invested training bars. A state was suppressed only when removing it alone improved training wealth. The combined exclusions stayed fixed in the next window. Train on 40%, score the next 30%, then expand training to 70% and score the final 30%. Among the 31 non-wrapper defaults, the first window had five improvements, ten declines and 16 ties. The second had 14 improvements, seven declines and ten ties. The median paired change was zero both times. The separate medians moved from −12.20% to −14.58% and from −8.98% to −5.32%. One good period gives weak support for a general filter.
2. **Cost thresholds.** Require the average gross move on at least 20 matured prior signals within 250 bars to exceed 1.5, 2, 3 or 5 times the break-even move. The four settings stayed entirely in cash on 56, 58, 62 and 67 paths, respectively. Six, six, two and zero paths ended profitable. Avoiding losses by abstaining is different from identifying profitable entries.
3. **Exit choice.** Compare loss of the original signal, fixed target, ATR trail, Chandelier, time, momentum, VWAP, regime, partial sale, volatility expansion, equilibrium, expected value, estimated half-life and drawdown. Seven numeric rules also vary their levels by ±20%. Every alternative standard exit had zero median paired improvement. Many positions lasted only one bar. Giveback measures the difference between the invested high and exit price relative to entry. It can greatly exceed the realized gain and is not attainable profit.
4. **Rotation and breadth, rules 5, 16 and 23.** We checked a four-asset proxy panel and 62 cost and allocation scenarios on eight surviving Binance spot pairs. From 2 March through 31 December 2024 after warm-up, BTC hold gained 49.18%, equal hold 40.02% and daily equal weight 44.92%. Top five gained 15.38%, adding breadth raised it to 24.85%, and inverse volatility with breadth gave 23.81%. The top two sectors with breadth lost 2.44%. A breadth-filtered top-one rule went from +23.25% to +56.59% at 6 bp fees plus 2 bp slippage, beating BTC at that lower price with deeper drawdown. Membership and sector definitions were fixed retrospectively. Delistings and historical eligibility remain material gaps.
5. **Mean reversion.** The raw log-price model lost money on all eight entered paths. Removing estimated BTC exposure using a lagged regression left one winner in six. A short estimated half-life is not a guarantee that a spread will revert before the exit.
6. **Cross-asset lag.** On Coinbase five-minute BTC, HYPE and ZEC bars, all six ordered pairs lost money at both delays. Average event returns ranged from −56.49 to −52.41 bp net. We matched non-lagging controls by pair, shock size and recency, requiring their outcomes to have matured. Reused controls and overlapping jumps limit inference. These are event returns, not compounded trades.
7. **Derivatives and venue signals.** On 2024 SOLUSDT, rule 6 used the previous settled funding rate as a persistence proxy alongside open interest. Zero entries in the first quarter led to a full-year exploratory extension. Its two entries lost 1.22% in aggregate. Rule 11, spot versus perpetual, lost 92.34% over 404 entries. Rule 12, Binance.US leading global spot, lost 89.56% over 418 entries. The two trials also lost money at the lower cost setting. Rule 18 screened 1,097 eight-hour intervals with no qualifying package. Mark and settlement proxies cannot establish funding forecasts, liquidation safety or collateral costs.
8. **Order flow.** Price, volume and open interest cannot identify forced long sales, replenishment or executable liquidity. The missing evidence table below explains where the study stops.
9. **Trade selection.** A separate SOL walk-forward trial below tested whether rejecting trades improved calibration or earned money. No filter met both criteria.
10. **Portfolio allocation.** Every 20 bars the allocator ranks the trailing 120 bars of net strategy returns, drops nonpositive candidates and those with absolute correlation of at least 0.70 to a selected candidate, then weights inversely to volatility. Two of ten histories gained. A separate guarded basket uses 60-bar joint volatility and the mean loss of the worst three observations. It targets at most 30% annualized volatility and 4% historical tail loss. It limits size to 0.1% of bar turnover and, when supplied, 10% of displayed ask depth. A 15% shock, an 8% rolling 30-bar loss or a 20% drawdown suspends exposure. A 10% drawdown halves it. Cash cannot recover from a permanent 20% halt without a separately defined restart. These thresholds are research choices. Realized losses can exceed them.

## Which indicators predicted a move?

The implementation covers the proposed trend and regime, volatility, microstructure, positioning and statistical indicator groups. Some definitions have multiple outputs, such as the two directional indicators. Some are transformations of the same series. In particular the variance-ratio estimate of Hurst and its underlying variance ratio are not independent discoveries.

The **daily** study recorded 83 outputs × four assets × three horizons, or 996 cells. Only 54 outputs had actual observations. There were 375 unavailable cells, three missing a tail and ten with sparse observations. Compare an indicator’s upper and lower quartiles over a trailing 64 days, including the current observation and at least 16 previous valid ones. Measure gross change from the next open to the open 1, 5 or 20 days later. Each tail required 30 observations spread across six or more 60-day blocks.

**All 608 simultaneous 95% intervals contained zero.** They cover 53 outputs. This does not prove no effect exists. We used 1,999 common circular resamples of 60-day blocks, with a maximum standardized contrast across the supported cells. Shared dates retain market-wide shocks and overlap. Regime shifts, few independent blocks and reused histories limit the inference. These gross spreads could shrink further after trading costs.

The **hourly** study used separate spot and perpetual flow readings against the same next-open SOLUSDT spot returns over 1, 5 and 20 hours. The 64-hour ranks, UTC daily VWAP anchor, last settled funding rate and exact open-interest snapshot at 45 minutes past the hour use only earlier observations. USDT approximates USD. An unavailable perpetual hour breaks continuity. Of 150 cells, 63 lacked observations. All 87 supported contrasts had simultaneous 95% bands containing zero using 1,999 draws of 60-hour blocks. This is a separate family from the daily comparisons. Together the two studies observed 69 of 83 outputs. The remaining 14 need quotes, liquidations, capitalization, additional venues or term data.

## Did machine learning help?

A separate daily SOL trial scored 28 July 2024 through 26 November 2026 after 256 warm-up bars. Each of 387 positive 20-day momentum decisions generated a candidate one-day round trip. This experiment pays for a new trade each time. Holding SOL across this later interval lost 61.93%. Taking all candidates lost 88.53%. Cash returned zero.

| Trade selector | Accepted trades | Net change | Calibrated Brier score | Matched historical win-rate baseline |
|---|---:|---:|---:|---:|
| Boosted decision stumps | 70 | −57.95% | 0.242137 | 0.241432 |
| Online logistic regression | 141 | −66.89% | 0.242676 | 0.242254 |
| Temporal convolutional network | 3 | −4.11% | 0.241497 | 0.241481 |
| Transformer | 77 | −23.17% | 0.245044 | 0.241191 |

Lower Brier scores are better. Every calibrated classifier trailed a simple historical win frequency on the same eligible observations. The convolutional network mostly stayed in cash. Its small loss offers little evidence of selection skill. The boosted 10th to 90th percentile estimates covered 85.33% of observed returns where available, against a nominal 80%.

A two-state Gaussian hidden Markov filter, a truncated Bayesian change-point model and trailing anomaly scores provide context. Their parameters are experimental. The selectors learn only from matured outcomes. Calibration uses three fixed probability groups and requires at least 16 past non-overlapping outcomes in a group. The resulting estimate can be missing. The separate explanation command reports signal availability, market state, prior gains and losses, probability, one-bar forecast, cost hurdle, weight and reason. It can remain in cash when the evidence is inadequate. Its illustrative capital is $10,000.

A five-day barrier study counted a 2% loss threshold and a 4% profit threshold. On 28 of 387 opportunities, the candles could not establish which came first. Kaplan–Meier estimates use time to either barrier and censor expiry. Only 29.46% remained clear of both barriers after one day. We did not infer executable stop prices. In a separate every-other-day allocation trial, a contextual bandit lost 2.58%, tabular Q-learning lost 24.83% and the corresponding unfiltered trend lost 29.21%. Cash beat all three.

## How much confidence do these results warrant?

**No rule qualifies for funded trading.** The 2,707-row matrix records controls, historical paths, variants, unsupported inputs and selection diagnostics. A row is not an independent experiment. On the six daily histories we removed duplicate and constant return paths, split the remaining daily exit comparisons into six blocks and measured the probability of backtest overfitting by symmetric cross-validation. Estimates ranged from 0.25 to 0.90. The highest local deflated Sharpe statistic was 0.538. The adjustment covers only the local exit search. It omits other trials and historical research.

A separate check held out every pair of six blocks and excluded 20 neighboring bars on each side before choosing the highest training mean. The selected path earned a positive return on 11 of 15 SOL pairs and none of the 15 HYPE perpetual-proxy pairs. Selection can use later dates, positions can straddle boundaries and the strategy paths are not refitted. Only the chronological experiments test forward ordering of learning. None of these inspected histories is an untouched holdout.

The matrix also attributes changes in marked wealth to the previous close’s market state. SOL trend contributed −19.14 points after strong or weak uptrends, −0.11 after strong declines or panic, +9.70 after sideways readings and +56.46 in the remaining 545 bars, including warm-up. These add to the total before rounding. The headline return does not establish that the uptrend classification worked.

### Seven rules that still need data

| Rule | Evidence missing at decision time | Why substituting a price candle would mislead |
|---|---|---|
| 3. Liquidation exhaustion | Forced long sales, aggressor side, open interest and synchronized spot confirmation | Falling open interest includes voluntary closures. The sampled SOLUSDT liquidation archives were unavailable. |
| 9. Absorption | Bid refill, buyer-initiated volume and impact | A flat close cannot distinguish replenishment from absent orders. |
| 13. Liquidity vacuum | Offers within ten basis points and the simultaneous spread | A thin book can make the assumed fill impossible. |
| 20. Event momentum | Timestamped first receipt and independently assigned sentiment | Historical article publication times can precede delivery and incorporate price reactions. |
| 21. Unlock pressure | Schedules and circulating supply as they were known at the time | Revised vesting schedules can introduce future information. |
| 22. Stablecoin flows | Historical wallet labels and net external exchange deposits | A custodial transfer can look like buying power. |
| 24. Options divergence | Same-strike and same-expiry quotes, implied volatility and hedge prices | An index cannot price a simultaneous straddle and hedge. |

The public archive query for the missing SOL liquidation series returned no usable objects.

https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?prefix=data/futures/um/daily/liquidationSnapshot/SOLUSDT/&delimiter=/

## Evidence behind the design

These readings motivate the comparisons. They do not validate the code’s thresholds or establish a tradable edge. Where only an abstract was available, the conclusion below is limited to that abstract.

- Earlier samples show time-series momentum and a cross-sectional momentum factor. A later preprint reports that a particular technical signal lost significance after corrections. This is a reason to test costs and compare simple baselines in the same period.
  https://www.nber.org/papers/w24877
  https://www.nber.org/papers/w25882
  https://arxiv.org/abs/2611.01951
- Short-interval order-flow imbalance helps explain contemporaneous price changes in equity data. The DeepLOB study used 100 observations of a ten-level book. Simulation evidence links delay to poorer imbalance-trader outcomes. A candle cannot reconstruct those inputs or fill priority.
  https://arxiv.org/abs/1011.6402
  https://arxiv.org/html/1808.03668
  https://arxiv.org/abs/2006.08682
- A study of seven crypto-perpetual cascades documents stress events. It cannot supply a general probability of reversal. Evidence of slow decentralized exchange adjustments likewise does not establish that a US exchange leads global spot.
  https://arxiv.org/abs/2608.03616
  https://arxiv.org/abs/2109.12142
- Industry reports disagree on whether small unlocks matter. One finds little relationship in the 0–1% band, another reports widespread selling pressure, and a third distinguishes daily releases from large discrete events. These are observational estimates with different event definitions. The 1% threshold remains a hypothesis.
  https://6thman.ventures/writing/token-unlocks
  https://keyrock.com/from-locked-to-liquidity-what-16000-token-unlocks-teach-us
  https://research.animocabrands.com/post/cm5f38cc9w12m07l9sp7x99qq
- Deribit describes DVOL as a 30-day annualized gauge. Its settlement terms illustrate why a volatility index and the actual option package need separate treatment.
  https://insights.deribit.com/exchange-updates/dvol-deribit-implied-volatility-index
  https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options
- The original online change-point construction assumes independent parameters across segments. A cryptocurrency forecasting study favors a four-state model in its comparison. Our shorter two-state approximation and truncated filter require their own tests.
  https://arxiv.org/abs/0710.3742
  https://arxiv.org/abs/2011.03741
- Tree boosting, conditional quantiles, convolution, attention, contextual bandits and survival models are distinct prediction tools. Reference applications include article selection and limit order fill times. Our small classifiers and time-to-barrier study address different outcomes.
  https://arxiv.org/abs/1603.02754
  https://scikit-learn.org/stable/auto_examples/ensemble/plot_gradient_boosting_quantile.html
  https://arxiv.org/abs/1803.01271
  https://arxiv.org/abs/1706.03762
  https://arxiv.org/abs/1003.0146
  https://arxiv.org/abs/2306.05479
- Reinforcement learning searches can generate false positives. A foreign exchange preprint finds larger transformer errors than a linear baseline on many windows. Neither justifies trusting a complex selector because it avoided transactions.
  https://arxiv.org/abs/2209.05559
  https://arxiv.org/abs/2604.00064
- Adaptive reuse of test data, choice of rolling window, calendar dependence and omitted execution effects all threaten performance estimates. This motivates a separate fixed prospective observation and explicit cost sensitivity.
  https://arxiv.org/abs/1506.02629
  https://arxiv.org/abs/2602.10785
  https://arch.readthedocs.io/en/latest/bootstrap/timeseries-bootstraps.html
  https://docs.alpaca.markets/us/docs/paper-trading

## Prospective protocol

A single **365-day Coinbase SOL-USD paper trial** was registered at 03:01:03 UTC on 16 December 2026. The choice of rule 15 followed inspection of the results above. Its future outcomes remain unknown. The trial fixes that rule, 27 bp per side, no leverage, cash and buy-and-hold controls. Compare net wealth and drawdown to both controls at the end, record turnover and ending exposure, and report any missing decisions. Even a positive year will be one observation after extensive selection.

The warm-up contains 349 completed UTC days. Skip the day already in progress. The first decision uses the completed 17 December 2026 bar. The first eligible entry is the next open. The terminal mark is **17 December 2027 at 00:00 UTC**. At the terminal close, mark any open holdings without charging a hypothetical sale. There is no interim performance output. The registration digest is `152671dba73c1ce1826aac8f9535284c025d9db1a0d4adc9df443afe69f5e88d`.

The collector is invoked on demand. It can backfill the frozen interval after the end date, checks overlapping pages, rejects revisions to previously recorded bytes and recomputes decisions from each eligible prefix. The SQLite journal permits a single final evaluation per ledger. It relies on the local clock and provider data. It cannot prove data delivery in real time, prevent copying the local ledger or verify actual fills. The registration is separate from any pre-existing protected holdout. No execution service, signer, exchange account or trading default is involved.

## Reproduce the studies

Use Python 3.13 with NumPy 2.5.5 and pandas 3.1.2. The optional neural models used CPU PyTorch 2.15.0. These commands print to standard output. The shortest useful check prints the latest one-bar decision explanations for SOL and runs the synthetic and historical regression tests.

```sh
cd /Users/mitch/dev/solmargintrader
paper_python() {
  uv run --no-project --python 3.13 --with pandas==3.1.2 --with numpy==2.5.5 python "$@"
}
paper_python -m research.opportunities --explain 15 | tail -n 3
paper_python -m unittest discover -s /Users/mitch/dev/solmargintrader/research/tests -p 'test_opportunity_*.py'
```

For a custom historical series, the `--csv` option accepts ascending, unique UTC bar-open timestamps in integer Unix seconds with columns `timestamp,open,high,low,close,volume`. Price and base volume must be positive. Supply only completed bars at a fixed interval. Align optional feeds to first availability. Missing input is distinct from an explicit zero. The trial collector is separate from this historical interface.

| Experiment | Module to pass to `paper_python -m` | Recorded result |
|---|---|---|
| Directional comparisons | `research.opportunities` | `/Users/mitch/dev/solmargintrader/research/results/opportunity_matrix.csv` |
| Walk-forward regime filter | `research.opportunities.legacy` | `/Users/mitch/dev/solmargintrader/research/results/opportunity_legacy.csv` |
| Daily indicator contrasts | `research.opportunities.indicator_trial` | `/Users/mitch/dev/solmargintrader/research/results/opportunity_indicators.csv` |
| Five-minute event pairs | `research.opportunities.lag_trial` | `/Users/mitch/dev/solmargintrader/research/results/opportunity_lag.csv` |
| Funding and venue events | `research.opportunities.derivative_trial` | `/Users/mitch/dev/solmargintrader/research/results/opportunity_derivatives.csv` |
| Hourly flow contrasts | `research.opportunities.flow_trial` | `/Users/mitch/dev/solmargintrader/research/results/opportunity_flow.csv` |
| Rotation | `research.opportunities.rotation_trial` | `/Users/mitch/dev/solmargintrader/research/results/opportunity_rotation.csv` |
| Forecasts and allocation | `research.opportunities.model_trial` | `/Users/mitch/dev/solmargintrader/research/results/opportunity_models.json` |

The archive experiments use 438 derivative and venue archives and 96 daily spot archives. Supply the cache directory with `--cache`. On a fresh machine, the first two commands below retrieve only public historical archives and checksums. Omit `--fetch` once cached. The hourly study shares the derivative cache. The last command reproduces the optional models.

```sh
paper_python -m research.opportunities.derivative_trial --cache /private/tmp/smt-lab-1215-historical --fetch
paper_python -m research.opportunities.rotation_trial --cache /private/tmp/smt-lab-1215-historical --fetch
paper_python -m research.opportunities.flow_trial --cache /private/tmp/smt-lab-1215-historical
uv run --no-project --python 3.13 --with pandas==3.1.2 --with numpy==2.5.5 --with torch==2.15.0 python -m research.opportunities.model_trial --deep
```

Archive locations, byte counts and SHA-256 digests are recorded in `/Users/mitch/dev/solmargintrader/research/results/opportunity_derivative_sources.csv` and `/Users/mitch/dev/solmargintrader/research/results/opportunity_rotation_sources.csv`. The two other price manifests are `/Users/mitch/dev/solmargintrader/research/hype-suite/history/manifest.json` and `/Users/mitch/dev/solmargintrader/research/json/hype-structure-20261127/source.json`. Neither a checksum nor an archive timestamp proves historical execution quality.
