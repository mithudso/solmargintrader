# Statistical gates

Version: 1.0.3
Delta: record the three historical sweeps and their observation units. Earlier, 1.0.2: the strategy lab counts its trials in this ledger (`research/lab/global_ledger.py`), and the ledger gains unscored trials; 1.0.1: independent review fixes (ledger head hash and repair, atomic gate file, capped e-values, LLM training-overlap rule); first version, 1.0.0: Trial ledger, sealed holdout, data firewall, random-entry null, report card, Sharpe-difference tests, calibration and an online-FDR promotion gate.

Educational research tooling, not financial advice. Everything here is offline, reads local files
and places no order. `backtester/` stays simulation-only.

## Why these exist

[The research compendium](../research/RESEARCH-COMPENDIUM.md) says no strategy in this repository has
shown a profit after costs on data it did not influence, and its method critique says the gates that
would prove or disprove an edge were named but not built. These modules are those gates. They are
drawn from the trading-strategy-analysis family
(`~/.global-ai-hub/llms-concepts/trading-strategy-analysis-and-optimization.family/llms.txt`), most of
whose claims carry low confidence in their packs. Check a number against its source before relying on it.

They also answer how a language model should work with a strategy. The model proposes and the code
disposes: an agent writes a rule as a frozen configuration, the ledger counts it, the harness runs it,
and a sealed holdout is opened once. An agent never sees the holdout, never places an order and gets one
bit of feedback while it searches.

## The pieces, in the order to use them

| Step | Module | What it answers |
|---|---|---|
| 1 | `backtester/core/trial_ledger.py` | How many things were tried, so the Deflated Sharpe has a real N and trial variance |
| 1 | `backtester/core/holdout.py` | Splits with a purge gap; a holdout that can be spent once; one-bit feedback for a searching agent |
| 1 | `backtester/core/leakage.py` | Does a decision use the future? Joins by publication time, a replay check, a forward-only label store |
| 1 | `backtester/core/random_entry.py` | Does the rule's timing beat the same trades placed at random? |
| 2 | `backtester/core/report_card.py` | The six reporting lines and a verdict that cannot pass while one is missing |
| 3 | `backtester/core/sharpe_tests.py` | Is the Sharpe really different from buy-and-hold's? Memmel z and Ledoit-Wolf block bootstrap |
| 4 | `backtester/core/calibration.py` | Brier, ranked probability score, reliability, skill against the base rate, and directional hit rate against the majority call |
| 4 | `research/scripts/oracle_calibration.py` | The oracle's strategy calls scored read-only from its archive |
| 5 | `backtester/core/online_fdr.py` | Which forward-test candidates to promote, with false promotions controlled over the whole sequence |
| all | `backtester/core/resample.py` | Circular and stationary block bootstraps shared by the above |
| CLI | `backtester/statscli.py` | `ledger`, `compare-hold`, `fdr` and `holdout status` from the shell |

## A study, end to end

```python
from backtester.core.trial_ledger import TrialLedger
from backtester.core.holdout import chronological_splits, SealedHoldout, LadderFeedback
from backtester.core.report_card import build_report_card, PassRule

ledger = TrialLedger.open("research/ledgers/zec-hourly.jsonl", study="zec-hourly-2026-12")

# 1. Count every configuration, including sweeps, as it is evaluated. Repeats do not add.
rec, is_new = ledger.record(config, data_window=window, cost_scenario=cost, returns=net_bar_returns)
ledger.record_sweep(family, n_configs=6048, sharpe_mean=m, sharpe_variance=v, n_obs=n,
                    data_window=window, cost_scenario=cost)

# 2. Cut time-ordered splits with a gap at least as long as the label horizon.
splits = chronological_splits(n_obs, gap=horizon_bars)

# 3. Let an agent search the validation split with one bit of feedback, nothing else.
feedback = LadderFeedback(eta=0.02)
improved = feedback.submit(validation_score)       # True or False

# 4. Freeze at most three candidates, then open the holdout once. It cannot be opened twice.
holdout = SealedHoldout.seal("holdouts/zec-2026-12", holdout_returns, description=window)
holdout.spend([trial_id_a, trial_id_b], evaluate)

# 5. Report. The card refuses to pass while a line is empty, or for in-sample evidence.
card = build_report_card(strategy_id="zec_bb_40_2.5", study="zec-hourly-2026-12",
                         evidence_level="out-of-sample", window=window, cost_scenario="...",
                         strategy_returns=net, benchmark_returns=hold,
                         trade_returns_gross=gross, trade_returns_net_stress=stress,
                         ledger=ledger, pbo=0.31, periods_per_year=8760)
card.write("research/cards/zec_bb_40_2.5.json")
print(card.to_markdown())
```

From the shell: `python -m backtester.statscli ledger summary study.jsonl`, `... ledger verify study.jsonl`,
`... compare-hold --strategy net.csv --benchmark hold.csv --periods-per-year 8760`,
`... fdr submit gate.json cand-1 --p 0.001`.

## Rules the code enforces

- **A ledger is append-only and tamper-evident.** Each line carries the hash of the line before it, and
  `verify` finds an edited, dropped or reordered entry. One ledger belongs to one study.
- **Dropping the newest ledger lines is invisible to the file alone.** A shorter chain is still a valid
  chain. `summary()` and the report card carry `head_hash` and `n_entries`; keep them somewhere the
  writer cannot reach and call `verify(expected_head=..., expected_entries=...)`. A crash mid-append
  leaves the ledger refusing to open; `TrialLedger.repair_truncated(path)` removes the partial line and
  logs it.
- **A repeat is not a new trial.** The same configuration, window and cost scenario returns the first
  record. Identical return streams merge in the *effective* count; sweeps and everything else stay whole.
- **Sharpe values are per observation.** The Deflated Sharpe needs that. Annualise only for display.
- **A sealed holdout is spent once.** The receipt is written and fsynced before the evaluation runs, so a
  crash still spends it. More than three candidates is refused.
- **The seal is procedural.** A process that can read the holdout directory can read the data. Run the
  agents that propose or tune strategies without access to it.
- **A card cannot pass while a reporting line is missing, or for in-sample evidence.** `unknown` is never
  rounded up. The pass rule is frozen into the card. The default is the *proposed* rule in
  `research/RESEARCH-PLAN.json`; freeze your own per study before looking at the results.
- **Replay checks detect, they do not certify.** `replay_check` finds decisions that change when only the
  future is altered. Passing it proves nothing about what a model memorised; for that, test on a window
  after the model's training cutoff or run a forward test.
- **An LLM test that may overlap the model's training data cannot pass** unless the rule says
  `allow_training_overlap=True`: there skill and recall are one number.
- **The gate file is replaced atomically** and an empty or corrupt one is refused, never treated as a
  fresh alpha budget. E-values are capped at 1e300.
- **The FDR gate defaults to a method valid under dependence.** e-LOND controls the false discovery rate
  for arbitrary dependence between e-values; LORD++ needs independent p-values and refuses to run
  unless you say you accept that. Neither says the edge persists after promotion.

## One counter: the strategy lab

`research/lab/` keeps its own per-study protocol log (contract hash, admissions, validation looks, the
holdout receipt). It does **not** own the trial count. Every scored lab trial is mirrored into the core
ledger, one file per asset and interval (`research/json/lab/global/<asset>-<interval>.jsonl`), and the
lab's Deflated Sharpe reads its N and the pooled trial-Sharpe variance back from it. Studies run before the
bridge existed are backfilled; on the four committed studies the pooled variance and N reproduce the
lab's earlier figures exactly (60 trials each), so no committed verdict changes.

- A trial is (spec, data window, stress cost): the same spec on the same bars counts once across studies.
- A candidate that was admitted but could not be scored is `unscored` (`record_unscored`): it adds to N and
  stays out of the Sharpe pool.
- An open study's admissions are `pending` until it closes, so N never dips while a study runs.
- The [historical import](../research/papers/results/historical_trial_ledger_20261130.md) records
  8,691 configurations. The spot template baseline enters the ZEC 1m pool and includes 84
  unscored flat accounts. Weekly GUM Sharpes and per-trade scalp Sharpes keep their own pools.
- The lab's holdout is a receipt in its log, written before the evaluation, and a crash consumes it, the same
  rule as `SealedHoldout`. The lab does not seal the data itself; keep that in mind before handing the CSV to an agent.

## What these do not do

- They do not find an edge. Several of them make the existing nulls easier to defend.
- The random-entry null keeps the rule's side and holding times and moves the entries; a rule that wins
  by *which* periods it avoids needs the controls in the research plan as well.
- Calibration of the oracle is directional only: its strategies issue -1, 0 or +1 and no probability, so
  there is no Brier or reliability score for them. A source that issues probabilities can use the rest of
  `calibration.py`.
- The bootstrap block length defaults to n^(1/3). Overlapping forecast horizons need a longer block.
- None of this tests live execution, latency or fills. Those remain separate gates.

## Verification

```bash
python3 -m unittest backtester.tests.test_trial_ledger backtester.tests.test_holdout \
  backtester.tests.test_leakage backtester.tests.test_random_entry backtester.tests.test_report_card \
  backtester.tests.test_sharpe_tests backtester.tests.test_calibration backtester.tests.test_online_fdr \
  backtester.tests.test_statscli research.tests.test_oracle_calibration
```
