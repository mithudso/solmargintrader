# Research

The local Kraken paper monitor tracks all 165 accounts in the forward walk and grid study. It shows collector health, recent fills, P&L and account details. Open /Users/mitch/.local/share/solmargintrader/kraken-monitor/index.html

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-MONITOR.md

The matched Kraken grid comparison runs trend filtering and inventory sizing separately and together. The historical study covers 16,942 accounts. A separate public-data collector follows 29 paper accounts at three fixed settings for 90 days.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-GRID-CONFIRMATION.md

The six follow-up experiments on Kraken maker-only grids cover 38,626 historical accounts. No configuration passed both windows. The report includes the paired fee, reserve, risk and cross-market tests and reproduction commands.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-GRID-FOLLOWUPS.md

The Kraken maker-only grid replay covers 6,986 historical accounts. Only one setting passed development, and it lost money in the later baseline after marking open inventory.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-GRID-RESULTS.md

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-MAKER-GRID.md

The Kraken forward walk follows both spot studies with public market data, independent paper accounts and a local dashboard.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-FORWARD.md

The Kraken maker study tests five passive spot strategies, their controls, interrupted trading and a monthly exit rule on a $2,500 cash account.

https://github.com/mithudso/solmargintrader/blob/master/docs/KRAKEN-PASSIVE.md

Start with the 18 December review of strategy results, signal quality and next paper tests. It links to both registers and checks historical findings against later replays.

https://github.com/mithudso/solmargintrader/blob/master/docs/STRATEGY-REVIEW.md

The follow-up paper test switches oversold signals from long to short according to the BTC trend. It checks shared selloffs, delays, financing and transfer to eight other markets.

https://github.com/mithudso/solmargintrader/blob/master/docs/REGIME-INVERSION.md

- [Research compendium](RESEARCH-COMPENDIUM.md) summarizes every strategy, study, finding and paper in the repository by category, with conclusions, open questions and next steps. The December review updates this historical summary.
- [Statistical gates](../docs/STATISTICAL-GATES.md) documents the trial ledger, sealed holdout, report card, Sharpe-difference tests, calibration and the online-FDR gate that the plan's standard protocol calls for.
- [Outside research topics](OUTSIDE-RESEARCH-TOPICS.md) turns the compendium's open questions into twelve self-contained briefs for an outside research agent.
- [Strategy lab](../docs/STRATEGY-LAB.md) (`python -m research.lab`) generates candidates by random search, keeps a trial ledger, runs CPCV discovery, one-bit validation and a once-only holdout against cash, buy-and-hold and a random-entry null, and paper-forwards frozen rules. The same page holds the step-by-step plan from study to a live pilot.
- [Research plan](RESEARCH-PLAN.json) (JSON) orders that work into nine workstreams and four phases, with pre-registered pass rules, stop rules and the tracked tasks.
- [Papers and strategy research](papers/) holds write-ups, model comparisons and research-only strategy cards.
- [Scripts](scripts/) holds research runners. Existing Python module commands such as `python -m research.coin_week` still resolve from the repository root.
- [JSON evidence](json/) holds configurations, manifests and structured results. The sealed [ETH](json/eth-week-20261117/report.md), [HYPE](json/hype-week-20261127/report.md), [native-pair](json/native-pairs-week-20261117/report.md) and [strategy-comparison](json/strategy_experiment/REPORT.md) bundles keep their reports beside their data.
- [Tabular results](results/) holds CSVs consumed by the research tools and SolTUI.

## 1%/day target check

Read [Does any current strategy make 1% a day?](papers/results/target_1pct_day_2026-11-27.md). It replays ZEC Volty(10 × 1.5) 5m, the HYPE RSI dip buyer and buy-and-hold from 1x to 25x with fees, slippage, funding and liquidation over 295 days. Nothing reached the target. Rerun with `python3 -m research.scripts.target_1pct_day`; output lands in [`json/target-1pct-day/`](json/target-1pct-day/report.md).

## Crypto strategy validation

Use the [execution replay and paper validation guide](https://github.com/mithudso/solmargintrader/blob/master/docs/CRYPTO-STRATEGY-VALIDATION.md) to check a frozen strategy against observed spot quotes, fees and timing before a statistical review. The [first observed spot cohort](https://github.com/mithudso/solmargintrader/blob/master/docs/OBSERVED-SPOT-COHORT.md) supplies the Coinbase and Bitstamp intake.

## One-second bars on Jupiter 1000x

[One-second bars and the next 30 seconds on Jupiter 1000x](papers/SCALP-1S-STUDY.md) scores sixteen trend readings, a slope ladder and its second derivative against the next 30 seconds on recorded Jupiter oracle ticks, and prices a 30 second call with the product's payout formula. `python -m research.scalp_1s_study` writes [the tables](json/scalp-1s-20261127/summary.json), the extension's model constants and its parity fixture. The Chrome window built on it is described in [the 1s scalp window guide](../docs/JUPITER-1000X-SCALP.md). `python -m research.scalp_1s_questions` and `python -m research.scalp_1s_coins` write the paper's follow-up section ([tables](json/scalp-1s-questions-20261128/summary.json)): combinations of readings, agreement, large moves, Coinbase's book against the oracle, and one coin against another.

## After a big move

[After a big move: is there a correction, and is there a 30 second gap?](papers/LAG-STUDY.md) tests whether big moves are corrected and whether activity follows price with a gap, on 27 days of Binance 1 second candles and the recorder's first two hours. `python -m research.lag_study` (commands `binance`, `tick`, `1000x`, `gum`) writes [the tables](json/lag-study-20261128/).

## HYPE study

The working paper is [What holds up on HYPE? Strategies, patterns and price levels](papers/HYPE-STRATEGIES-PATTERNS-LEVELS.md), published with two figures at https://oraclebot.io/papers/hype-strategies-patterns-levels.pdf . Rebuild its figures with `python -m research.hype_paper_figures` and its PDF with `python -m website.scripts.build_paper research/json/hype-paper-20261127/paper.json`.

The study behind it is [HYPE: strategies, patterns and price levels](papers/HYPE-STUDY.md). It repeats the ZEC candle studies on one week of Binance HYPE/USDT minute bars, runs every registered strategy over two years of daily and 208 days of hourly Hyperliquid candles, and maps swing levels, volume by price and calendar effects. The [weekly report](json/hype-week-20261127/report.md) and the [price-structure report](json/hype-structure-20261127/structure.md) sit beside their data. `python -m research.coin_structure` produces the same structure report for any coin Hyperliquid lists. The [Coinbase HYPE suite](papers/results/hype_suite_20261127.md) is a second run of the same request on Coinbase HYPE-USD; the paper's last section compares the two.

## ZEC GUM 25× five-minute study

Read the [6,048-configuration walk-forward report](papers/results/zec_gum_25x_5m_walk_forward.md) and the [three strategy cards](papers/results/zec_gum_25x_5m_card_1.md). The report links to the other two cards, rankings, frozen selection and complete compressed replay. The [earlier 25×/50× sweep](papers/results/zec_gum_5m_10m_replay.md) covers the 5m and 10m comparison and the decoded archive leaders.

The [matched direction replay](papers/results/zec_gum_25x_5m_directions.md) compares long-only, short-only and two-sided entries on the three frozen profiles. It reproduces the original results for the two-sided accounts.

## Additional November 2026 runs

These archives preserve separate exploratory windows. Each contains the original report, inputs, outputs and SHA-256 manifest. End times are exclusive and in UTC. The runs overlap earlier studies and do not provide independent validation.

| Market | Window | Files | Archive |
| --- | --- | ---: | --- |
| Binance ETH/USDT | Nov 10–17 ending at 19:08 | 79 | https://github.com/mithudso/solmargintrader/blob/master/research/json/eth-20261117T1908Z.zip |
| Coinbase native pairs | Nov 10–17 ending at 20:47, subject to availability | 338 | https://github.com/mithudso/solmargintrader/blob/master/research/json/native-pairs-20261117T2047Z.zip |
| Binance HYPE/USDT | Oct 27–Nov 27 ending at 08:49 | 81 | https://github.com/mithudso/solmargintrader/blob/master/research/json/hype-20261127T0849Z-31d.zip |

The Coinbase batch tested four of fifteen combinations. Eleven lacked an available market or sufficient history. The 31-day HYPE run predates the volatility-targeting cadence fix. Treat affected rows as historical only. The corrected seven-day HYPE study covers a different window.
