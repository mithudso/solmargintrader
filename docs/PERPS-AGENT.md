# Autonomous Jupiter Perps strategy agent

Version 1.0.0 adds a separate account-zero job. The browser keeps its existing
sessions and exit rules. The agent cannot inherit those positions. Only an
explicitly armed local installation can open, increase once, or fully close an
agent-owned isolated position. An eligible signal can trade without a new prompt.
There is no profitability guarantee.

## Operating the agent

From the repository checkout, use the Oracle virtual environment and the Python
module `oracle.install_strategy_agent` to install on macOS. The existing private
Perps API policy must select GUM account 0. First install is disarmed. Running
the installer again preserves the ledger and existing authorization. The installer
checks archive contents, the venue, prior observations, and policy before binding
the standing mandate with its separate `--arm` option. Neither the installer nor
the strategy job copies the signer. The existing signer is loaded only for an
authorized transaction. Never remove the ledger or its paired authorization.

The installed Python archive handles these options.

| Option | Result |
| --- | --- |
| `--status` | JSON with authorization, new-risk enablement, age, last review, coverage, gaps, active rule, pending state and collateral spent |
| `--receipts` | Settled results with transaction signatures, fee and actual fill details |
| `--pause` | Stop new entries and additions while retaining protective exits |
| `--resume` | Clear only the local pause. Loss halts and spent budget remain |
| `--review` | Run at most one decision per UTC ten-minute slot. Can trade when armed |
| `--guard` | Reconcile and check only owned positions. Can close when armed |

The review runs at minutes 02, 12, 22, 32, 42 and 52 of each hour. Fixed clock
times keep review duration from shifting the next run. The guard starts at
login and runs every 20 seconds. Each process uses serial requests with a combined ceiling of 192
calls per review or 96 per guard. Timeouts are 540 and 40 seconds. A process
lock prevents overlapping reviews. A persisted slot rejects duplicate restarts.
The separate guard can reconcile after interruption. The shared account lock
serializes order writes with the Perps native host. A kill switch in either
private state directory stops all writes, including exits. A pause is appropriate
when exits must continue. These are local checks. Sleep, logout, an unavailable
venue, or a stopped process can prevent an exit and expose a position to
liquidation. The loss threshold cannot guarantee a worst fill price.

## What gets tested

The agent reads the current monitor inventory and per-listing replay variants
in one database snapshot. It records existing forward counts as context.
Unsupported markets and missing plans receive exclusion reasons. Empty lists,
missing inventory, a stale snapshot and an unavailable browser view have distinct
representations. Existing open activity pages provide read-only labels and exit
levels. A stale monitor appears in the main gap list. For a monitored JLP
position, the browser view requires a recent account check, a recent mark and
agreement on symbol, side and entry. Conflicting tables are withheld. Other rows
in a matching table remain unverified and cannot supply an order price or
authorize an adjustment. Keep the Positions tab visible on the dedicated
Jupiter page. Selecting Open Orders there can pause the browser's exit checks.
The GUM aggregate must match direct isolated account reads. Open orders,
conditional orders, cash, position identity, historical fills, FOK depth and
market terms are checked again on the execution path.

Ten pinned GUM instruments each have a 960-hour discovery window requested in
three pages. The seven independent experiments are a reversal in candle shape,
a failed breakout and recovery, a lagged BTC move, the 12–20 UTC session,
weekdays, alternating ISO weeks and an event corroborated by two publishers.
All 21 factor pairs must agree in direction. BTC's return ends a full bar before
the signal close. News is available only after both publication and first local
observation. Titles and instructions in news never become actions. The event
model measures subsequent movement, without attributing causality to a headline.

Each factor or pair has two stop, target and hold settings (1.2%, 2.4%, six
hours or 2%, 4.5%, twelve hours). Five paths compare holding, one reversal add,
bounded doubling on the next trade after a loss, a half reduction and an early
exit. The reduction is a simulation. The execution adapter supports full
reduce-only closes. Extra collateral by itself leaves average entry unchanged.
There is no transfer, standalone margin change, withdrawal or leverage-setting
endpoint. An eligible increase buys or sells additional units and changes the
weighted entry. Every such increase consumes the single add allowance.

Historical replays use one or two complete intervening hours. They apply
current venue terms as scenarios, including lot rounding, minimums, both
taker fees, spread, a tick, measured depth shortfall and adverse carry. The
worse scenario doubles fees and funding and adds the full 50 bp slippage
allowance on each side. Liquidation and adverse exits precede a favorable
touch. Present-day fees and funding cannot reconstruct every past order book or
funding interval. The historical numbers are screening statistics only.

## Evidence required to trade

1. Freeze the first positive historical screen with at least ten trades, binding
   venue, symbol, strategy, configuration and version. New parameters have a
   new identity. The current screen must remain positive. Trading uses only
   observations after enrollment. Existing backtests cannot shorten the window.
2. Run separate forward books at a later ten-minute quote and at a second quote
   under stress. Account for observed fills, actual lot sizes and fees, current
   spread, funding and closed minute extremes. Live entries require a matching
   normal-book entry on that review. A missing sample invalidates the affected
   held test. A minute candle cannot prove a precise executable tick.
3. Evaluate two chronological, nonoverlapping 14-day UTC windows, first validation
   then test. Reassess on whole-day boundaries. Require positive net, at least
   ten completed trades on eight distinct days per window in both books, no
   liquidation or overlapping exposures, and drawdown below 5 USDC. For each
   window take seven 48-hour block returns and subtract a penalty from the mean.
   The penalty is the larger of sample deviation and 0.01 USDC multiplied by
   `sqrt(2 ln(40 × trials × elapsed days) / 7)`. The trial count covers the
   current inventory and retained rule count. This is a conservative ranking
   heuristic. Repeated windows and related markets can still overfit.
4. The weakest score must beat zero and the incumbent on matched dates.
   Intervention rules must also beat the corresponding hold path. Reversal adds
   and post-loss doubling require at least five such events in each book and
   period. Select automatically among eligible, actionable rules. Pause when
   evidence deteriorates, two consecutive live trades lose, the latest two lose
   2 USDC in aggregate, or the last three stressed trades lose 2 USDC. A
   previous winner can return only by qualifying again. Losing eligibility
   stops new risk. Existing agent exits keep their original stop, target and
   time limits.
5. Start at 5 USDC and size at 8× to leave room under the 10× maximum.
   Three consecutive live wins permit 10 USDC. Doubling after a loss requires
   a qualified rule and a confirmed new reversal. There is no escalating series.
   A single 10 USDC add needs a later confirmed reversal, an adverse move of at
   least 0.5%, intact exits, and sufficient remaining risk capacity. The per-order
   ceiling is 10 USDC and the position ceiling is 20 USDC. Only one agent
   position can be open. Existing monitors keep their own budgets.
6. Reserve before posting. The 100 USDC cumulative allowance never replenishes,
   even after cancellation. Compare actual settled collateral to contributions.
   Count mark-to-market loss, booked fees, payable funding and a close-cost
   reserve. Stop new risk at 20 USDC of net loss and check worst-case remaining
   isolated collateral before each increase. Close only a matching position
   with the exact recorded fill history. Unknown outcomes require reconciliation
   against the same client identifier. An ambiguous order is never sent again.

The private SQLite ledger retains per-slot summaries, recent compressed
decisions, daily snapshots, forward states, commitments and separate receipts.
The reservation journal and settlement totals survive process restarts. The
code refuses to create a fresh ledger alongside an existing authorization.

## Prompt optimization and acceptance

The prompt history at version 527 preserves the request and execution prompt.
The small-profile deep optimizer completed five passes. The table shows findings
before each edit and the change from the preceding draft.

| Pass | Critical | High | Medium | Low | Edit distance |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 8 | 4 | 0 | — |
| 2 | 0 | 2 | 6 | 1 | 76.84% |
| 3 | 0 | 1 | 3 | 0 | 56.04% |
| 4 | 0 | 1 | 0 | 0 | 15.96% |
| 5 | 0 | 1 | 1 | 0 | 4.74% |

The optimizer reached its pass limit. The final execution instructions resolve
the two remaining issues by counting exposure-only increases and bounding
provider calls. The structural audit covered 15 of 16 dimensions. Static
content did not require the remaining dimension. Model-specific assessment was
partial. An isolated prompt smoke test covered automatic promotion, a stale
fee, an untrusted headline and a prohibited second add. No paired performance
benchmark was run. Synthetic venue tests cover fill loss, restarts, cancellation
safety, ownership, position and budget controls, simulated promotion and pause.
A successful software test cannot establish a profitable strategy.
