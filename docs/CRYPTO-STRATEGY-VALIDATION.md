# Crypto strategy validation

Version 1.0.0. The strategy lab screens frozen hypotheses on candle history and performs statistical validation. The execution replay adds a separate check using recorded spot signals, bid and ask, size, a second price source, and the applicable fee schedule. It can replay a historical tape or consume a forward paper inbox. A successful execution screen authorizes statistical review.

## Run the execution check

Use Python 3.13 in the repository's normal backtest environment. The execution journal needs only the standard library. The registered-strategy adapter additionally uses the installed backtester dependencies. In the examples, the checkout lives at `/path/to/checkout` and the private trial workspace lives at `/path/to/trial`.

```sh
cd /path/to/checkout
python -m research.validation freeze --db /path/to/trial/trial.sqlite --mode historical \
  --contract /path/to/trial/contract.json --fee-evidence /path/to/trial/fee-evidence.txt
python -m research.validation ingest --db /path/to/trial/trial.sqlite --events /path/to/trial/tape.jsonl
python -m research.validation report --db /path/to/trial/trial.sqlite
```

Save the ingest receipt outside the journal. Compare its `head_sha256` with the report using `--expect-head`. Use `--details` for the hypothetical fills and paired candidate/hold equity marks. A paper journal uses `freeze --mode paper` before the fixed UTC start and `consume --inbox /path/to/trial/inbox` when capture files arrive. The consumer resumes from its SQLite batch sequence after process restart.

To generate historical signals from the project's strategy registry, compute the strategy hash and load a verified native OHLCV snapshot from the existing history archive.

```sh
cd /path/to/checkout
python -m research.validation fingerprint --spec /path/to/trial/strategy.json
python -m research.validation targets --spec /path/to/trial/strategy.json \
  --contract /path/to/trial/contract.json --archive /path/to/trial/history.sqlite \
  --interval 1h \
  > /path/to/trial/targets.jsonl
```

Set the returned fingerprint in the historical contract and set `signal_source` to `registered-candle-reconstruction`. Set `history_snapshot_sha256` and `historical_publication_delay_ms` in the contract. The strategy sees only complete bars up to each decision. Merge these target events with the quote feed in receive-time order before ingest. The report carries the frozen reconstruction assumption separately from captured timing. Measured paper signals need their actual completion and receipt timestamps and must be admitted prospectively.

### Freeze the contract

The contract accepts these fields. Times are integer UTC epoch milliseconds. Amounts, rates, and fractions are decimal strings to preserve precision.

| Fields | Meaning |
| --- | --- |
| `study`, `candidate`, `strategy_sha256` | Unique cohort ID, one frozen strategy or configuration ID, exact strategy fingerprint |
| `market`, `venue`, `quote_source`, `reference_source`, `signal_source`, `data_grade` | One native spot product, separate feed identifiers, and `observed` or `synthetic` |
| `historical_publication_delay_ms` | Frozen reconstructed delay after bar close for generated historical targets. Use null for captured signals. |
| `history_snapshot_sha256` | Verified bar archive snapshot for reconstructed targets. Use null for captured signals. |
| `start_ms`, `end_ms`, `opening_cash`, `min_round_trips` | Fixed window, capital in the market quote currency, and a minimum completed round-trip count |
| `fee_bps`, `fee_source_sha256`, `fee_effective_ms`, `fee_expiry_ms` | Base taker rate and SHA-256 of the exact dated fee proof. The schedule covers the full window. |
| `price_tick`, `size_step`, `cash_step`, `min_notional`, `max_participation` | Venue increments, minimum order size in quote currency and maximum fraction of displayed touch size the simulation may use |
| `clock_uncertainty_ms`, `max_quote_age_ms`, `max_quote_gap_ms`, `max_reference_age_ms`, `max_basis_bps`, `max_spread_bps` | Measured clock uncertainty and limits on tape freshness, coverage, divergence and spread |
| `max_signal_age_ms`, `min_delay_ms`, `base_impact_bps`, `stress_delay_ms`, `stress_impact_bps`, `stress_fee_bps` | Frozen order lifetime, latency, additional adverse price impact and higher fee scenario |

Every input row has `kind`, `id`, `market`, `venue`, `source`, `event_ms`, `seen_ms`, and `capture_sha256`. A `target` row adds `target` in [0, 1] and `strategy_sha256`. Its event time is feature/decision availability before capture, typically the completed-bar boundary. A `quote` row adds `bid`, `ask`, `bid_qty`, `ask_qty`, `reference_mid`, `reference_ms`, `reference_seen_ms`, `reference_source`, `fee_bps`, and `fee_seen_ms`. Its event time is the venue quote timestamp. Each feed publishes strictly increasing timestamps per kind within a trial. If the venue sends several quotes at the same millisecond, the capture adapter must select one by venue sequence before writing the normalized tape. Keep the raw capture bytes and receipt outside the journal so a second reviewer can verify each claimed capture digest and derive the same normalized rows.

The paper producer publishes complete newline-terminated numbered batches such as `/path/to/trial/inbox/000000001.jsonl`, by atomic rename. Set the cadence from the strategy's signal lifetime and quote staleness budget. The order of arrival breaks equal receive-time ties. Store source and independent event-head receipts separately from the batch spool. Capture, provider choice, account fee-tier verification and scheduling happen in an external read-only collector. The replay never fabricates missing depth, private fee tiers, tradeable route prices or venue timestamps.

### How the execution screen works

The first eligible quote in each cost scenario must be observed after order arrival, remain fresh at admission, match the native market and fee schedule, agree with the separately timestamped price reference, and supply enough displayed depth. Paper order arrival uses the target's actual journal-admission clock plus the frozen delay. A quote timestamp minus the combined clock uncertainty must reach that arrival time. Fee and price references must already be available when the quote is seen. A stale or crossed quote, fee mismatch, divergent reference or shallow book is counted and can be bypassed by a later valid quote before the signal expires.

The buy price is `ceil_to_tick(ask × (1 + impact_bps / 10,000))`. The sell price is `floor_to_tick(bid × (1 − impact_bps / 10,000))`. Fees are charged on modeled notional and rounded up at the quote increment. The target position is rounded down from `target × (cash + inventory × midpoint) / midpoint`, subject to affordability, minimum amount and depth participation. The end mark uses the modeled sell side and its fee. An open position stays open and does not count as a round trip. The hold book starts at the same decision opportunity, with the same cost and depth rules; cash is the zero-return control.

The engine records base and stress returns, turnover inputs, fees, additional modeled price impact, drawdown, round trips, and a breakdown of rejected quote and fill attempts. The endpoint must have a fresh quote and enough depth. Quote coverage has an explicit maximum gap. A synthetic run or a run with missing evidence stays `needs_evidence`. A completed observed run with adequate execution evidence can fail its stress screen or qualify for statistical review by beating cash and buy-and-hold at stress cost. Neither outcome by itself determines statistical success. The engine is intended for bounded research cohorts. Each intake batch verifies the existing chain, so high-frequency input throughput needs independent testing. The observations are sampled quotes with a conservative marketable model. Maker queue priority, multi-level fills, options, perps, LP and routing require separate execution models.

The journal hashes the frozen contract and exact implementation, binds events in order, serializes concurrent writes and admits each batch in one transaction. It retries a transient SQLite write lock, resumes after a missing file, rejects a changed event, and makes batch reprocessing idempotent. A structurally broken input batch remains at the same cursor. Source repair republishes that unconsumed batch after recording the reason. Repaired inputs still have to meet the original decision and quote clocks. A correction to previously admitted facts creates a successor trial; the original keeps its hash and outcome. This prevents a recovery routine from silently making a weak result look better.

## From idea to verdict

| Stage | Work and output | Exit condition |
| --- | --- | --- |
| 1. Define experiments | Give each idea a source ID, scope and counterfactual. Bind formula, code/data inputs, comparator, exit logic, costs, timing, risk and falsifier. Canonicalize equivalent strategies, but preserve every trial attempted. | An independent reviewer can reproduce the spec and knows what would count as failure. |
| 2. Verify data | Require native instrument and listing history, complete bars, tradeable quotes/order book, fee evidence, original event/receive times, and frozen snapshot hashes. Correct time zones, unavailable features, and symbol mapping before releasing a tape. For perps add settled funding/borrow, index and mark, liquidation and margin. For AMMs add route output, gas, priority fees, finality and LP inventory. | Cross-check samples against source bytes. Any missing mandatory field leaves that cohort without an economic verdict. |
| 3. Develop and stress | Reserve chronological 60/20/20 development, validation and a sealed holdout. Walk forward within development. Purge overlapping label/position horizons and embargo by the longest planned horizon or information lag. Compare with hold, cash and the relevant matched-risk or placebo arm. Verify prefix invariance and adverse-path fills. | Stable net performance over adjacent parameters, time blocks and venues under frozen fees and latency. Count all configurations, including invalid, halted and flat runs. Read one validation outcome per shortlisted candidate. |
| 4. Historical confirmation | Open the independent holdout once. Use paired calendar-aligned returns with a time-block bootstrap and compare after-cost incremental return against a registered economically meaningful effect. Record sample size and power. Use the strategy lab's DSR/PBO, exposure-matched random-entry null and trial ledger with their applicable denominators. | An execution screen plus a positive dependence-aware lower bound over the registered effect size, with multiplicity controlled and risk limits passed. Underpowered results remain inconclusive. |
| 5. Paper confirmation | Before the window opens, lock the exact strategy, market set, fee tier, captures, pass/fail rules, end time and effect size. Compare point-in-time decisions captured before market outcomes. Reconcile data to a second source. Keep summaries blind until cutoff. | Hit the sample and power requirements, meet pre-registered cost/latency and drawdown limits, and show after-cost incremental value in observed paper evidence. Otherwise retire, pause for data, or mark inconclusive as appropriate. |
| 6. Portfolio test | Add one qualified sleeve at a time. Compare with the current combined book, equal weight and a passive baseline on the same tape. Fit weights on past data only. Reconcile matched-risk comparators, capacity at multiple ticket sizes, turnover and conditional tail losses. | Incremental net contribution, independent forward replication, and a risk budget that remains feasible under correlated drawdowns. |

Pre-register a paired primary endpoint and the smallest economically worthwhile return. Estimate block length, 80% power and a required effective sample using development data. For each measured return, use the last eligible quote at or before the fixed calendar boundary, reject missing marks and keep candidate and controls on identical timestamps. Report confidence intervals, gross and net P&L, eligible coverage, turnover, fees, quote/decision/receipt latency quantiles, drawdown and rejection reasons together. Use one multiple-testing family per genuinely distinct research cohort and register its confirmation budget. For example, use a fixed Holm family for one scheduled batch or the existing online FDR gate with pre-registered valid evidence statistics for staggered cohorts. An adaptive change after a result needs a new candidate ID and an untouched confirmation window.

Use the [strategy lab](https://github.com/mithudso/solmargintrader/blob/master/docs/STRATEGY-LAB.md) for chronological partitions, trial counting and historical statistical checks. Use the [statistical gates](https://github.com/mithudso/solmargintrader/blob/master/docs/STATISTICAL-GATES.md) for sealed evidence, family statistics and the report card. Connect the new quote results through matched calendar-aligned return series; keep candle-only comparisons visibly distinct from executable-tape results.

### Sequence the first integrations

1. Begin with native spot. Prove that target decisions, fee evidence, quote availability, hold/cash comparators and timestamped equity marks reconcile on a small frozen control cohort. Use one registered trend or reversal strategy and a cost-veto comparison, plus always-flat and a buy-and-hold control.
2. Add sizing and regime overlays as one-variable paired tests. Compare equal exposure, equal risk and identical fee assumptions. Treat correlated indicators as one family. Portfolio evidence needs net improvement over the prior book at the same risk budget.
3. Add scheduled DCA and grid with separate cash-flow/inventory accounting and the existing ladder simulation. Scheduled contributions require matched inflows. Maker fills require observed order-book/trade evidence or conservative bounds on fill probability and adverse selection.
4. Add derivatives, execution and on-chain ideas only after their cost and price adapters reconcile funding/borrow and margin, order-book or route size, finality, gas and executable exit evidence. Compare venue-specific times and settlement currencies.
5. Run at least two disjoint, prospectively frozen paper cohorts for any idea that survives confirmatory testing. A failed screen is terminal for that hypothesis and window. A later refit remains a different hypothesis with its own budget and tests.

Publish a dated status per idea with one of **awaiting source**, **ready to implement**, **needs evidence**, **failed execution**, **failed economics**, **inconclusive**, or **confirmed in paper**. Preserve failed ideas, raw receipts, code identities and the exact pass rule. During a forward window, the agent can repair collector availability and resume the inbox without altering decisions, fees, settings or the window. Shrinking risk, re-estimating a cost model or changing any strategy rule is tested separately, on fresh evidence.
