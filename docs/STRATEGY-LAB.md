# Strategy lab: generator, backtester, forward tester, and the plan to a profitable rule

Version 1.0.1, 2026-11-30. Delta from 1.0.0 records the three historical sweep imports. Educational research tool and plan, not financial advice.
Simulation and paper trading only; leverage can lose more than the stake. Live orders
need the owner's go-ahead under the live-action conditions in [CLAUDE.md](../CLAUDE.md).

`research/lab/` turns the repository's standard test protocol
([research/RESEARCH-PLAN.json](../research/RESEARCH-PLAN.json)) and the deep strategy
optimizer's optimization levers (skill `deep-strategy-optimizer` 2.1.0, family OP) into
one command. It is built so that it **cannot promote noise and cannot be re-run until it
says yes**: the dishonest paths are closed by construction, not by discipline.

## Where we start

The [research compendium](../research/RESEARCH-COMPENDIUM.md) is the prior. No rule in
this repository has been profitable after costs on data it did not influence, at any
horizon, on any coin. Holding beat trading wherever the two were compared, and in-sample
rank was anti-informative (PBO 0.700 on SOL daily). The plan below therefore treats
"profitable" as **beats cash and buy-and-hold of the same asset, after stress costs, on
data that did not exist when the rule was frozen**. A positive return alone is not
enough: in a rising market a rule that is long half the time makes money and still loses
to holding.

## The tool

```bash
# data/ is the gitignored cache in the main checkout; pass absolute paths from a worktree.
python -m research.lab study  --data /Users/mitch/dev/solmargintrader/data/SOL_1h.csv --asset SOL --interval 1h \
    --budget 60 --seed 7 --out research/json/lab/sol-1h-s7     # one study per asset, interval and data range
python -m research.lab freeze --study research/json/lab/<promoted study> --data <fresh csv> --out research/json/lab-forward/<name>
python -m research.lab freeze --spec '<json>' --asset ZEC --interval 1d --source '<why>' --data <fresh csv> --out research/json/lab-forward/<name>
python -m backtester.core.fetch --asset SOL --interval 1h --start 2026-06-01 --out <fresh csv>   # refresh, then:
python -m research.lab tick   --forward research/json/lab-forward/<name> --data <fresh csv>
python -m research.lab report --forward research/json/lab-forward/<name> --data <fresh csv>
```

Use an interpreter with pandas and numpy, for example
`uv run -q --no-project --python 3.13 --with pandas --with numpy python -m research.lab ...`.

| Stage | What it does | Why it is built this way |
| --- | --- | --- |
| Contract | Hashes data checksum, splits, costs, pass rule, budget and seed into `ledger.jsonl` before the first candidate. A different contract in the same directory is refused. | A changed cost or window after seeing results is a new study (OP-09). |
| Generator | Uniform random search over 14 registered strategies and optional regime gates (`research/lab/space.py`), floats rounded to two decimals, order constraints enforced. | Random search is the baseline every optimizer must beat and cannot read the holdout (OP-02). |
| Ledger | Every candidate is admitted before it is scored; duplicates are refused and logged; the budget is a hard cap. The deflated Sharpe uses the trial count and trial-Sharpe variance from the **one core trial ledger** (`backtester/core/trial_ledger.py`), kept per asset and interval in `research/json/lab/global/<asset>-<interval>.jsonl` and fed by every lab study (`research/lab/global_ledger.py`). A spec on the same bars counts once, a candidate that could not be scored still counts, and an open study's admissions count as pending, so N never dips. | A second study on the same data does not reset the search burden (ST-07, ST-26). |
| Discovery (first 60%) | CPCV, 8 blocks, k=2, at base cost (6 bps fee plus 2 bps slippage) and stress cost (25 bps per fill), next-bar-open fills from the backtester engine. Loads the longest gap-free stretch, because the engine refuses gapped bars. | The only data selection may read. |
| Shortlist | Up to three candidates by the lower tail (worst 30%) of block Sharpes at **stress** cost, ties to the simpler rule. | A pooled score hides a bad block (OP-11); costs decide short horizons. |
| Validation (next 20%) | One bit per shortlisted candidate: positive mean trade, beats cash and buy-and-hold. Every look is logged. | A score would leak far more than one bit (OP-07). |
| Holdout (last 20%) | Opened once, by writing a receipt first. A rerun of a closed study is refused. | The holdout can gate one decision, never select (OP-06). |
| Pass rule (stress cost) | At least 30 exits; one-sided 95% lower bound on mean net per round trip above zero; beats cash and buy-and-hold; DSR at least 0.95 against the global trial count; PBO of the search below 0.5; at least the 95th percentile of a random-entry null with the same trade count and holding times. Also reported: PSR, a paired block-bootstrap gap to buy-and-hold with its minimum detectable effect, and the James-Stein-shrunk discovery Sharpe. | The repository's proposed default pass rule, frozen per study. |
| Verdict | `promoted to paper-forward`, `no promotion (...)`, or `undecidable (...)` with the failing point estimates. | An underpowered test is not evidence of no edge (OP-10). |
| Forward tester | `freeze` writes the spec, costs, code hashes, exit target and expected days to reach it; it refuses an unpromoted rule unless `--allow-unpromoted`, and then labels it exploratory. `tick` appends held exposure for each new closed bar after the freeze and **stops if any recorded decision changes** (repainting or rewritten history). `report` scores forward bars against cash, buy-and-hold and the random-entry null. | Paper-forward is the first evidence level a rule cannot have fitted. For hourly Coinbase cohorts with commit-before-candle guarantees use `ecosystem/meta_forward.py`. |

Tests: `python -m unittest research.tests.test_lab -v` (10 tests) and `python -m unittest research.tests.test_lab_global_ledger -v` for the bridge to the core ledger. They check that noise is not
promoted, studies close, contracts bind, and duplicates, a second holdout, a spent holdout and stress
below base are refused. Round-trip returns must equal the engine's own equity change. The forward
tester must record only post-freeze bars, detect rewritten history and warm-up bars, and keep its
first verdict.

## First results (2026-11-30, budget 60 each, seed 7, the repository's local bar caches)

| Study | Verdict | PBO of the search (stress) |
| --- | --- | --- |
| [SOL 1h](../research/json/lab/sol-1h-s7/report.md) | no promotion: the shortlisted candidates failed the validation bit | 0.257 |
| [SOL 1d](../research/json/lab/sol-1d-s7/report.md) | no promotion: the shortlisted candidate failed the validation bit | 0.500 |
| [HYPE 1h](../research/json/lab/hype-1h-s7/report.md) | no promotion: nothing passed discovery at stress cost | 0.857 |
| [BTC 1d](../research/json/lab/btc-1d-s7/report.md) | no promotion: the shortlisted candidate failed the validation bit | 0.500 |

No holdout was opened, so all four holdouts stay sealed for a later pre-registered test.
Most candidates had a positive stress-cost CPCV median in discovery (41 of 60 on SOL 1h,
50 of 60 on BTC 1d). That is the long-only drift of rising markets, not timing. The
validation bit and its buy-and-hold comparison caught it.

> ⚠️ An independent review before the first commit found that per-trade returns were shifted
> one bar against held exposure, which dropped each trade's entry fee. With that bug an
> SOL hourly crossover reached the holdout as "undecidable". Corrected, it fails validation.
> The regression test `test_round_trip_returns_match_the_engine_equity` pins round-trip
> returns to the engine's own equity. The review's nine other findings were fixed too:
> PBO on stress blocks with the finalist required in it, a spent holdout refused across
> studies, stress cost not below base, the forward warm-up history hashed, the forward
> verdict written once, and study costs carried into the freeze.

**Forward test started:** the compendium's strongest weak lead, `adx_trend(14, 25)` on ZEC
daily (card defaults, untuned), is pre-registered in
[research/json/lab-forward/zec-1d-adx-trend-prereg](../research/json/lab-forward/zec-1d-adx-trend-prereg/frozen.json).
It was frozen at 2026-11-30 00:00 UTC, at 60 bps per fill stress cost, against cash, buy-and-hold and random entry. Its
reading horizon is unknown until it trades; a daily trend rule will need many months for
30 exits.

## The plan: create, test and implement a profitable strategy

Each step has an owner, a command and a gate. A gate that fails closes the line with a
written null result. It is never re-tuned on the same data
([RESEARCH-PLAN stop rules](../research/RESEARCH-PLAN.json)).

### Step 0. Prerequisites that every later verdict depends on (now to 2026-12-14)

1. **Read the running forward tests on schedule** (agent): the HYPE RSI trial after
   2026-12-11 12:00 UTC and the META-FORWARD day-30 check about 2026-12-11. Write each reading up,
   including nulls (RESEARCH-PLAN W0).
2. **Price the venue you would trade** (agent, W1): add funding, borrow and impact for
   Jupiter Perps and Hyperliquid from the market recorder. Calibrate the 2 bps slippage
   default against recorded fills. Until then the lab runs **spot, long-only**, and its
   stress cost (25 bps per fill; use `--stress-bps 60` for Coinbase simple trades) stands in for what is unmeasured.
3. **One global trial ledger** (agent): every lab study already counts toward the global N
   for its asset and interval. The [historical import](../research/papers/results/historical_trial_ledger_20261130.md)
   records 6,048 ZEC GUM configurations, 1,707 spot templates and 936 scalp strategies in the
   core ledger format. The spot baseline enters the ZEC 1m pool. The two other sweeps carry
   weekly or trade-level Sharpes, each with its own ledger. Method 1 still tracks the wider census
   and comparable evidence for the remaining leads.

### Step 1. Generate: breadth before depth (2026-12-14 to 2027-01-11)

4. **One study per (asset, interval), budget fixed in advance** (agent): SOL, ETH, BTC,
   HYPE, ZEC, AVAX, LINK at 1d and 1h, budget 60 each, seed recorded, stress cost matched to
   the venue. Total budget 840 trials; write the number down before starting. One study per
   cell, never a second on the same data.
5. **Pre-register the weak leads through the same gate** (agent). Use
   `freeze --spec` for the leads in the compendium: `adx_trend` on ZEC daily, the HYPE hourly RSI
   dip buyer, and five-minute `htf_trend`. Each gets a frozen spec and an untouched window, and
   none is tuned.
6. **Gate:** a study counts only with a `promoted to paper-forward` verdict. Expect most to
   end `no promotion` or `undecidable`; that is the base rate (14% of 311 configurations had a positive
   out-of-sample Sharpe in the earlier sweep), not a tool failure.

### Step 2. Improve: pull levers in order, each through the gate (2027-01-11 to 2027-02-08)

Levers are proposals; each change is a new candidate in a new study with its own
contract. The order follows
[optimization-levers.md](https://github.com/mithudso/skills/blob/main/misc-catch-all/references/deep-strategy-optimizer/references/optimization-levers.md):
cheapest search burden first.

7. **Selection that ignores drift** (code, next lab version): score discovery blocks on
   the excess over buy-and-hold, or against an exposure-matched twin (OP-19). The first
   results show raw Sharpe in discovery mostly rewards being long in a rising market.
8. **Sizing, not direction** (W3): add a volatility-target overlay as a lab family. The one
   durable positive finding in the repository is that move size is forecastable (rank 0.28 to
   0.44); sizing is where that can pay (OP-17).
9. **Exits from excursions** (OP-16), then **plateau or ensemble choices** (OP-14, OP-15),
   then **allocation across survivors against 1/N** (OP-18), then a **regime gate against an
   exposure-matched twin** (OP-19, W4). Each lever spends trials; stop when the global
   budget is spent.
10. **Gate:** a lever is kept only if its own study promotes. A promoted lever result
    replaces nothing until its paper-forward test passes.

### Step 3. Paper-forward (from promotion until the exit target)

11. **Freeze and tick daily** (agent or a scheduled job the owner approves): fetch, `tick`,
    and `report` weekly. Exit target 30 round trips, with the expected days computed at freeze.
    A rule that needs more than about 120 days to reach 30 exits is a poor first candidate.
    Prefer faster rules for the first live pilot.
12. **Gate (frozen at freeze time):** at least 30 exits, mean net per round trip lower
    bound above zero, beats cash and buy-and-hold over the forward bars, and at least the
    95th percentile of the random-entry null. Any repaint stop or code change that alters
    a past decision voids the test and needs a new freeze.

### Step 4. Implement with real money (owner go-ahead only)

13. **Pilot** (owner approves; agent operates within CLAUDE.md conditions): smallest size
    the venue allows, through the existing rails: `executor swap` for Solana spot, the armed
    Coinbase path in SolTUI for Coinbase. Record every fill in one real-money ledger (date,
    venue, amount, fees, funding, outcome; compendium next step 3).
14. **Live-versus-paper tracking** (CE-42, RP-39, OV-21): replay the days actually traded
    and compare decisions, prices and sizes; suspect latency first and the fill model second.
    Do not scale until they align.
15. **Kill rules, fixed before the first order:** stop if live drawdown exceeds the
    95th-percentile drawdown of the paper-forward block bootstrap, if realised cost per fill
    exceeds the stress assumption, or if a break monitor calibrated on noise (RA-36) fires and
    peer rules stay quiet. Re-entry needs a new freeze.
16. **Scale** only after a second independent forward window passes, and never past the
    capacity the impact model supports (CE-13).

### What would change this plan

- A W1 cost result that moves the stress assumption changes every verdict; re-read rather
  than re-run (the studies keep their ledgers).
- A promoted rule whose forward test fails closes that line; its family's later studies
  inherit the larger global N.
- If no study promotes after Step 1 and Step 2's budget is spent, the honest conclusion is
  that none of these families keeps an edge at retail costs. The plan's answer is then cash or
  holding, which is what the evidence has favoured so far.
