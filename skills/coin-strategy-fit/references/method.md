# How to read a coin-fit report

Version 1.1.0 documents the existing `coin-fit/v1` report and policy version 1.

The [offline launcher](../scripts/coin_strategy_fit.py) and SolTUI Bots tab
use `soltui.coin_fit.rank_coins`. The underlying simulator is
`backtester.core.coinfit.simulate`. It calls the spot grid and DCA simulators
or schedules equal purchases from cash available at the start. The report
describes one configuration per bot. It never selects parameters or trades.

## Confirm the inputs

- The cache holds `ASSET_1h.csv` or, only if that file is absent,
  `ASSET_1m.csv`. Required columns are `timestamp,open,high,low,close,volume`.
  Use strictly increasing UTC epoch seconds, valid finite prices and volume.
  A minute-derived hour requires 60 distinct, aligned minutes. Missing bars
  cannot be interpolated.
- `--data-dir` selects an explicit cache. An unavailable directory stops the
  run. Otherwise the application resolves its default cache. `--coins ALL`
  uses the active cached symbols returned by `bots.available_coins`. Removed
  assets are filtered out. Retain every returned row, including data errors.
- The default window ends at the end of the newest cached hour in the group,
  capped at the last completed UTC hour. The newest coin does not need to
  have a full window to set the endpoint. An older cache may therefore lack
  sufficient coverage. UTC starts are inclusive and ends exclusive.
- `--days` defaults to 180 and allows 7–730 days in whole hours. `--start`
  accepts a UTC date or whole-hour epoch seconds. A requested end beyond
  the available period causes an error.
- Read `config` in each report. The CLI uses the saved shared grid or basket
  settings with defaults as fallback. It does not load per-coin overrides.
  Scheduled purchases default to 168-hour intervals. `--config` supplies an
  explicit JSON object. For `--bot all`, key it by bot name.
- CLI fees default to 6 basis points and adverse slippage to 2 per fill.
  Override with `--fee-bps` and `--slippage-bps`. Each must be nonnegative
  and below 5,000. Combined costs must be positive. Record whether the costs
  reflect the actual fee tier or a scenario.

## Identify the measured period

Quick reserves the newest quarter of requested hours, rounded down and
capped at 720 hours. It scores up to the last 2,160 development hours ending
before that reserve. A 180-day request therefore scores 90 days and reserves
the newest 30. The oldest 60 days fall outside the quick score.

The audit requires complete coverage. It runs five scenarios at base costs
and repeats all five at twice both fee and slippage.

1. Three consecutive development folds start fresh accounts.
2. A fourth fresh account measures the reserved newest period.
3. A continuous account carries cash and inventory throughout the full period.

Quick checks coverage of the scored slice. Missing reserved bars can leave
the quick score intact and still prevent audit. The data hash covers the
available input across the full requested period, even bars outside the score.

The primary `metrics` describe the quick slice or the continuous base account.
Report those dates separately from `common_start` and `common_end` where they
differ. Use `windows` to extract both `reserved_holdout` results and check
`stress`. Never infer a holdout result from the headline audit return.

## Apply policy version 1

The primary account must finish positive after all costs and terminal
liquidation. The absolute drawdown limit is 25%. Grid and basket DCA
require at least three completed cycles or deals.

- Grid spacing must be at least three times the modeled round-trip cost,
  computed as twice the sum of the per-fill fee and slippage.
- Basket DCA requires a funded ladder of base and safety orders plus fees.
  Quick checks base fees. Audit requires the reserve at stressed fees.
  The default capital includes the larger reserve. At least 70% of attempts
  must hit their exit. Count stopped and unfinished deals in the denominator.
- Scheduled accumulation requires an approved ownership thesis with a reason
  and a source. A missing thesis leaves an otherwise passing result
  `INSUFFICIENT_DATA`. A negative assessment or failed financial check yields
  `POOR_FIT`. Confirm the supplied evidence separately.

Audit adds these checks. At least 60% of the four base reset windows must be
positive, which requires three of four. The newest period must be positive at
both costs. All ten drawdowns must stay within the cap. The policy does not
require a positive doubled-cost continuous account or outperformance of
buy-and-hold. Disclose either weakness when present.

Use `--policy` for explicit JSON overrides. Supported thresholds are
`max_drawdown`, `min_cycles`, `min_spacing_cost_ratio`,
`min_positive_window_fraction`, `min_exit_hit_rate` and
`score_drawdown_penalty`. Fractions use 0–1. Keep the policy version fixed.

Score equals 100 times the median base return minus 100 times the penalty
times the absolute worst drawdown. The default penalty is 0.5. Quick uses
one window. Audit takes the median over four base reset windows and the worst
risk over all ten scenarios. Rows sort first by verdict, then by descending
score, then by symbol. A negative score can coexist with a passing verdict.
Neither the cutoffs nor the penalty are validated optimal settings.

## Account for cash and inventory

- Orders decided at a close can fill only on a later bar. The engines
  charge costs on entry and exit. Terminal liquidation records the prior
  inventory and leaves unfinished baskets visible. A forced sale does not
  count as a completed cycle.
- The denominator includes idle cash and reserves, including when
  `--capital` overrides the funded amount. Scheduled purchases use equal
  prefunded portions, with no subsequent contributions or cash interest.
- Buy-and-hold spends the same starting cash at the next observed open
  and pays terminal costs. Cash earns zero. Drawdown and days underwater
  use full hourly closing marks before the display curve is sampled.
  Intrabar losses can be larger.

## Read the evidence fields

The [screening template](../assets/screening-fields.csv) defines 22 questions.
A completed row identifies each metric, state, basis, value and reason.
Error rows may have no metrics. Do not substitute zero.

The template describes the evidence one would ideally collect. The simulator
can supply only the following measurements for these questions.

- `as_of` marks the primary metrics window's end. It cannot establish data
  publication time or exchange eligibility.
- Grid occupancy and downside escapes use closing prices and the initial
  band. Efficiency measures net log drift relative to total traveled distance.
  None proves a future edge.
- DCA recovery p95 covers only completed deals. `adverse_excursion` repeats
  account drawdown. A separate measure of each basket's peak loss is
  unavailable. The reported reserve uses base fees.
- `oos_rank_stability` counts positive base reset windows in audit. It cannot
  establish that the coin ranking itself generalizes across dates.
- Venue access, observed order-book depth and asset fundamentals require
  separate checks. Accounts are independent. Simultaneous reserve needs
  across coins remain unknown.

For scheduled purchases, `--context` accepts a JSON object keyed by symbol.
Replace both placeholders below only with evidence the user supplied.

```json
{
  "SOL": {
    "investment_thesis": {
      "approved": true,
      "reason": "<ownership rationale and invalidation conditions>",
      "source": "<durable evidence reference>"
    }
  }
}
```

## Reproduce an audit

JSON preserves the configuration, policy, costs, capital, timing, identities
and per-coin hashes. Audit JSON also contains fill records. CSV and Markdown
are summaries. Keep the original quick report and any context inputs.

The Bots tab binds a selected quick row's `selection_id` and `data_sha256`,
configuration, policy, costs, capital and dates. A changed hash requires
a fresh ranking. A separate CLI audit computes its own identity. Compare
its inputs with the quick report before interpreting differences, including
the original context. Repeated inspection of the reserved dates can bias
selection. The audit establishes no independent statistical edge.

The original screening rationale is available at
https://github.com/mithudso/crypto-grid-dca-research/blob/main/report.md
