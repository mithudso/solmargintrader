# Methods and validation

[All research](../../README.md)

Use the [historical synthesis](../../papers/META-ANALYSIS.md) and its [review record](../../papers/META-ANALYSIS.md.ddo-report.md) to trace the original conclusions. The [December review](../../../docs/STRATEGY-REVIEW.md) considers later tests.

## Study design

- [Optimization concepts](../../papers/docs/strategy-optimization-concept-family.md) · [Outside research questions](../../OUTSIDE-RESEARCH-TOPICS.md) · [Research plan](../../RESEARCH-PLAN.json)
- The [strategy lab](../../../docs/STRATEGY-LAB.md) covers candidate search, controls, one-bit validation and a sealed holdout. The [statistical gates](../../../docs/STATISTICAL-GATES.md) cover trial accounting, calibration and multiple comparisons. Check the [historical trial ledger](../../papers/results/historical_trial_ledger_20261130.md) before interpreting a winner.
- [Combinatorial purged cross-validation](../../papers/results/cpcv_tables.md) · [Combined rules](../../papers/results/cpcv_combos_tables.md) · [Sweep code](../../scripts/cpcv_sweep.py) · [Raw results](../../results/cpcv_results.csv)

The lab runs as `python -m research.lab` from the repository root. The research plan records pass and stop rules for nine workstreams across four phases.

## Execution and data quality

- [Candle gaps](../../papers/CANDLE-GAP-AUDIT.md) · [Market recording](../../../docs/MARKET-RECORDER.md) · [Event capture](../../../docs/MARKET-EVENT-CAPTURE.md) · [Execution replay and paper validation](../../../docs/CRYPTO-STRATEGY-VALIDATION.md)
- [Volatility targeting correction](../../papers/results/voltarget_rerun_20261130.md) and [borrow-fee correction](../../papers/results/borrow_fee_rerun_20261130.md) explain which older measurements need qualification.
- For the controlled strategy comparison, open the [report](../../json/strategy_experiment/REPORT.md), [integrity audit](../../json/strategy_experiment/audit_integrity.md) and [realism audit](../../json/strategy_experiment/audit_realism.md). Compare the [original](../../strategy_experiment/original/) and [candidate](../../strategy_experiment/candidate/) snapshots against the [result manifest](../../json/strategy_experiment/results/manifest.json). Keep each snapshot intact.

### Strategy comparison records

[Experiment setup](../../json/strategy_experiment/README.md) · [File inventory](../../json/strategy_experiment/FILES.md) · [Original vs. candidate](../../json/strategy_experiment/results/comparison.md) · [Auxiliary results](../../json/strategy_experiment/results/auxiliary.md) · [Earlier run with data gaps](../../json/strategy_experiment/results/initial-gapped-run/comparison.md)

## Forward tests

| Study | Protocol or service | Scoring notes |
| --- | --- | --- |
| Meta | [Forward protocol](../../../docs/META-FORWARD.md) · [Frozen rules](../../../docs/META-FORWARD-PROTOCOL.json) · [Risk amendment](../../../docs/META-FORWARD-RISK-AMENDMENT.json) | [Meta](../../papers/results/meta_forward_per_bar_scoring_2026-11-30.md) |
| HYPE | [Walk-forward study](../../papers/results/hype_walk_forward_2026-11-27.md) | [HYPE](../../papers/results/hype_forward_per_bar_scoring_2026-11-30.md) |
| ZEC | [Volty service](../../../docs/VOLTY-FORWARD-SERVICE.md) · [Ensemble study](../../../docs/ZEC-ENSEMBLES-FORWARD.md) | [Volty](../../papers/results/volty_forward_per_bar_scoring_2026-11-30.md) · [Ensembles](../../papers/results/zec_ensembles_per_bar_scoring_2026-11-30.md) · [ADX lab](../../papers/results/zec_adx_lab_per_bar_scoring_2026-11-30.md) |
| Kraken | [Forward walk](../../../docs/KRAKEN-FORWARD.md) · [Grid confirmation](../../../docs/KRAKEN-GRID-CONFIRMATION.md) | [Monitor](../../../docs/KRAKEN-MONITOR.md) |

The [bot monitoring study](../../papers/docs/crypto-bot-monitor-full-suite-20261109.md), [live prediction score](../../../docs/LIVE-PREDICTION-SCORE.md) and [Oracle forecast guide](../../../docs/ORACLE-LIVE-FORECAST.md) explain how observations are collected. A protocol alone does not establish a completed test.
