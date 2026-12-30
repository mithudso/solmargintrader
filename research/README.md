# Research

Start with the [December strategy review](../docs/STRATEGY-REVIEW.md) for the strongest objections to the results and the next paper tests. To look up a specific rule, use the [strategy register](../docs/STRATEGY-REGISTER.md). To find a run, use the [experiment register](../docs/EXPERIMENT-REGISTER.md).

## Crypto research collection

The December 30, 2026 snapshot covers 202 journal papers and their sources, 2,039 rule and indicator entries, and 5,428 comparison rows. A rule description alone provides no evidence of performance. Check the data window, costs, baseline and validation result before comparing studies.

The SKaaS catalog package is `mithudso/crypto/crypto-research`, version `1.0.0`. It includes the papers, original archive reports, research summaries, dataset profiles and a file directory. The release SHA-256 is `95b3efc980cb6bef60a13ec7ac130e38aa86f4e43d3ea11062a7c563ea1ddf41`. Public catalog listings require SKaaS review.

https://app.skaas.io/library/mithudso/crypto

With organization access, open the searchable guide and file catalog in SKaaS.

https://app.skaas.io/app/mithudso/repos/crypto/docs/crypto-research-guide

https://app.skaas.io/app/mithudso/repos/crypto/browse?category=research&item=crypto-research-index

Without a SKaaS account, use the pinned public source revision below and the [original archive downloads](topics/assets/README.md#november-2026-archives). The pinned revision preserves the inputs and historical paths behind the journal citations.

https://github.com/mithudso/solmargintrader/tree/fc6d3c71e26317e254e9b57a340675b201237247

## Browse by topic

The [Sniper profit study](topics/methods/sniper-profit.md) compares 26 paper policies and 37 ETH breakout variants, including missed large moves and costs.

The [swing confirmation study](topics/methods/swing-paper.md) tests Sniper and Oracle timing, fees, liquidation and ETH breakout sizing.

The [paired paper experiments](topics/methods/paired-paper.md) compare the same reversal opportunities, isolate the ETH entry filter and replay Kraken evidence rules after costs.

| Topic | Start here |
| --- | --- |
| [Strategy selection](topics/strategies/README.md) | [Rankings and sweeps](topics/strategies/README.md#rankings-and-sweeps) · [Portfolio choices](topics/strategies/README.md#portfolio-choices) · [New hypotheses](topics/strategies/README.md#new-hypotheses) |
| [Venues and costs](topics/venues/README.md) | [Kraken](topics/venues/README.md#kraken) · [Coinbase](topics/venues/README.md#coinbase) · [Jupiter and other perpetuals](topics/venues/README.md#jupiter-and-other-perpetuals) |
| [Asset studies](topics/assets/README.md) | [ZEC](topics/assets/README.md#zec) · [HYPE](topics/assets/README.md#hype) · [BTC, ETH, SOL and multi-coin studies](topics/assets/README.md#btc-eth-sol-and-multi-coin-studies) |
| [Signals and timeframes](topics/signals/README.md) | [Seconds](topics/signals/README.md#seconds) · [Five minutes](topics/signals/README.md#five-minutes) · [Reversals](topics/signals/README.md#reversals) · [Events and lead–lag](topics/signals/README.md#events-and-lead-lag) |
| [TradingView](topics/tradingview-scripts/README.md) | [Script coverage](topics/tradingview-scripts/README.md#script-coverage) · [Source rules and proxies](topics/tradingview-scripts/README.md#source-rules-and-proxies) · [Fee replay](topics/tradingview-scripts/README.md#fee-replay) |
| [Methods and validation](topics/methods/README.md) | [Study design](topics/methods/README.md#study-design) · [Execution and data quality](topics/methods/README.md#execution-and-data-quality) · [Forward tests](topics/methods/README.md#forward-tests) |

The [November compendium](RESEARCH-COMPENDIUM.md) explains earlier conclusions and open questions. Read each study with its dates, costs and controls. Historical replays and forward paper accounts measure different things. Neither establishes live profitability.

## Find the underlying files

| Material | Location |
| --- | --- |
| Written results | [Papers](papers/) · [Generated reports](papers/results/) · [Research-only strategy cards](papers/strategy_research/) |
| Reproduction | [Study scripts](scripts/) · [Opportunity studies](opportunities/) · [Strategy lab](lab/) · [Validation](validation/) · [Spot cohort](spot_cohort/) · [Tests](tests/) |
| Evidence | [Configurations and bundles](json/) · [Structured results](json/results/) · [CSV tables](results/) · [Longer coin runs](hype-suite/) |
| Frozen comparisons | [Original and candidate code](strategy_experiment/) · [Paired reports and manifests](json/strategy_experiment/) |

## Filing a new study

Choose the topic that best answers the study question. Link its report, inputs and reproduction steps from that guide. Cross-link a second topic when useful. Keep manifests and data together, and preserve the paths used by runners and published articles. Existing module commands such as `python -m research.coin_week` still run from the repository root.

Use the topic's local subfolder for private downloads, exports and work in progress. Git ignores these subfolders. The public article exporter skips the topic guides and their local material.
