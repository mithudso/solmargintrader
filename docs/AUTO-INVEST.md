# Auto-invest

Version 1.0.0 · 25 December 2026 · Initial product design and offline portfolio replay

**Build one portfolio that can decline a trade.** Start with scheduled spot purchases and a cash account. Let a Bitcoin trend rule compete for part of each deposit in a separate paper account. Make the rule earn its place by improving the investor’s result after every cost and within a loss budget chosen before the test.

The first release is a local research tool. It has no broker connection, wallet, approval or trading switch. The prototype implements the **historical comparison** below. The ongoing paper account, controls and acceptance tests are the proposed application. No strategy has established a reliably profitable optimum.

Open [/Users/mitch/dev/solmargintrader/design/auto_invest/index.html](/Users/mitch/dev/solmargintrader/design/auto_invest/index.html) in a browser. The numbers are embedded. Exclude ZEC to see the effect on the basket. Restore the full basket and change the loss limit from 20% to 10% or 25%. Selecting a table row changes the chart. The risk screen continues to use all 40 cases.

## The decision the app helps make

With a given stream of deposits, how much money could the account keep at the end, how much could it lose along the way and did the trading improve on buying on schedule?

The example starts at $2,500 on 1 January 2022 and adds $250 at each later month’s first open through September 2026. There are 56 additions and **$16,500 deposited**. These amounts, the 20% drawdown screen, the 50/50 split and the reserve choices are design examples. They do not represent the owner’s finances or permissions.

| Historical plan, keeping 80% of each deposit in USD | Ending value | Net gain | Trading costs paid | Base drawdown | Lowest ending value across 40 cases | Largest drawdown across 40 cases |
|---|---:|---:|---:|---:|---:|---:|
| Cash only, retaining 100% | $16,500 | $0 | $0 | 0% | $16,500 | 0% |
| Scheduled BTC | $19,547 | $3,047 | $79 | 22.99% | $19,481 | 22.99% |
| Scheduled nine-coin basket | $26,504 | $10,004 | $137 | 24.65% | $17,041 | 27.63% |
| Scheduled BTC and scheduled basket | $23,025 | $6,525 | $108 | 20.11% | $18,261 | 24.18% |
| **Scheduled BTC and timed basket** | **$21,901** | **$5,401** | **$413** | **14.45%** | **$19,132** | **17.32%** |
| Timed basket alone | $24,255 | $7,755 | $747 | 19.34% | $18,783 | 22.33% |
| Timed basket with daily equal weighting | $20,892 | $4,392 | $992 | 18.92% | $17,796 | 21.58% |

Dollar figures are rounded independently and already include costs. The lowest ending value and largest drawdown can come from different scenarios. Both describe this historical sample. Losses within a day and outside this history can be larger.

**What timing bought.** In the base case the timed split finished $1,124 behind the matched passive split and paid about $305 more in costs. Across stresses, it improved the lowest ending value by $871 and reduced peak loss by 6.86 percentage points. The active rule is a candidate for controlling loss. The evidence for higher profit is weak.

**Why the biggest balance is misleading.** ZEC contributed about 94.9% of the scheduled nine-coin basket’s net gain. The simulator bought equal dollars with every contribution and let positions drift. Excluding ZEC and reallocating across the other eight cuts the base ending value from $26,504 to $17,071 with the same 80% reserve. A historical winner can quietly turn an equal-purchase plan into a concentrated holding. The application must measure current exposure as well as the destination of deposits. This exclusion is a sensitivity check chosen after inspecting the data. It supplies no reason to buy or avoid ZEC today.

**How much the user’s loss limit matters.** Among 24 invested configurations plus cash, a 10% screen left cash alone. At 20%, only the timed split with 80% reserved passed. At 25%, seven configurations passed and scheduled BTC with 80% reserved had the highest minimum ending value. Changing the limit after seeing returns is another selection. None of the three cutoffs has special statistical standing.

**A check against hindsight.** Apply the same 20% screen to 2022–25 alone. It selects scheduled BTC with an 80% reserve. Carry that choice without tuning into a fresh account for January–September 2026. It ends at $4,542 on $4,500 of contributions, versus $4,730 for the timed split at the same reserve. Choosing again on those nine months favors a different plan, daily equal weighting with no reserve. There was just one upward crossing in that period. Both periods were already studied. This illustrates selection instability, and supplies no independent validation.

## What the investor sees

1. **Plan.** Enter currency, settled starting cash, contribution amount, frequency, horizon, minimum accessible cash, maximum acceptable drawdown, per-asset and venue limits, and permitted spot markets. The app never initiates a bank transfer. A missing deposit stays missing. Show both an opening allocation and the next contribution. Offer cash, scheduled and experimental paper plans. Start disarmed with zero spend permission.
2. **Today.** Show net liquidation value, cumulative deposits and withdrawals, gain after costs, peak loss, reserved cash, open risk and last verified prices. Explain the next action in dollars, its earliest time, the signal, estimated total cost and what would cancel it. Show “Waiting for a new BTC crossover”, “Quote expired” and “Account needs reconciliation” as different conditions.
3. **Compare.** Plot the plan, a matching passive alternative and contributions. Show each strategy’s cost, market exposure, peak concentration, time in cash and worst stress. Keep blocked and missed trades in the denominator. Separate historical, frozen forward and operational records. Always show the passive result when an active rule loses to it.
4. **Review.** Open any day to inspect the exact bars, source and receipt times, rule revision, proposed and filled amount, vetoes, costs, residual and the counterfactual. Pause new entries independently of valuation and protective exits. Resuming requires a fresh reconciliation. A rule edit starts a new generation with a blank evidence record.

### A $250 contribution under the illustrative timed split

Keep $200 in the cash reserve. Allocate $25 to BTC and $25 to an equal-dollar basket. If the trend rule is off, accumulate the basket’s $25 in cash. If it is on, the pre-cost allocation is only $2.78 per coin. Small lots can fail exchange minimums. **Accumulate each shortfall as cash** until it is eligible or the signal expires. Do not round up, borrow, redirect a missing coin’s share or infer a fill. The historical illustration permits fractions of any size. An executable version must measure how much of its apparent advantage disappears at the actual account size.

If a scheduled withdrawal is due, first protect committed cash and release uncommitted balances. A shortfall pauses purchases and displays the amount still needed. Any sale requires the plan’s explicit withdrawal policy and the same checks as an exit. Transfers, deposits and withdrawals must never appear as investment profit.

## How the replay works

Use the repository’s pinned Kraken USD daily opens, with BTC closes from 26 December 2014 for warm-up. Reset holdings at each selected window. No partial candles, missing opens, forward-filled prices or newly downloaded data enter the comparison.

| Plan | Cash deployment and exit |
|---|---|
| Scheduled BTC or scheduled basket | Spend each available contribution at the scheduled open, including the initial deposit. Buy equal dollars per basket asset. Let quantities drift until the common final sale. |
| Every BTC crossover | Require a close strictly above the trailing 200-close simple mean following a close at or below its mean. Buy at the next open. Sell on the open after BTC closes back at or below the mean. Begin flat even if already above. |
| Expanding gap | At each crossing, fit an initial percentage-gap cutoff to match the count accepted by the seven-step rule on **earlier** crosses. Pick the smallest cutoff on a tie. Require a strictly larger gap. |
| Seven-step filter | At a cross, roll the mean forward seven times, dropping one old observation each time and inserting the current close in its place. Require the smallest projected gap divided by the current close to exceed 0.000000000001. A veto skips the entire spell. No future close enters the computation. |
| Daily reset | Keep the seven-step entries and exits. Rebalance the invested basket at each open to equal weights after charging costs on both buys and sells. The other timed plans use new cash only while invested. |
| Two split plans | Put half the investable part of every deposit into scheduled BTC. Give the rest to either the scheduled basket or the seven-step basket. No transfers between them. The two sets of holdings are disjoint. |

The basket is ETH, SOL, ZEC, ADA, BCH, DOT, LINK, LTC and XRP. BTC provides the clock and the separate core holding. Each timed basket invests accumulated eligible cash at entry, adds available contributions while active, and retains its sale proceeds for the next accepted crossing. No short, yield, leverage or size increase after losses.

The comparison covers one continuous history plus separate 2022–25 and January–September 2026 starts. Each runs once with the opening deposit only and once with additions. For each of those six histories use the full basket and nine single omissions, 82 or 110 basis points per side, and ordinary timing or one extra day of delay. This gives **40 related scenarios per history**. Omission reallocates equally across the remaining eight. BTC-only is unaffected by omissions. Delay also defers deposit availability by a day. Every plan liquidates at the common last open. Costs are dated assumptions covering trading and execution. They exclude taxes, individual discounts, order increments, capacity and changing quotes.

For fractional buys with budget B and per-side rate c, purchased value is B / (1 + c). A sale of value V credits V × (1 − c). The daily reset solves for equal post-fee weights. At reserve fraction r, combine r times cumulative contributions with (1 − r) times the fully investable account. This scaling works only with proportional costs and divisible lots. Recompute at actual size whenever minimums, tiers or impact apply.

Daily drawdown chains the opening move before the flow and the change from post-deposit value to post-trade value. Start the index at one and measure the largest fall from its running peak, including both marks. The legacy study marked after trades only. Monthly chart points use each month’s final daily open after fills. Terminal gain equals proceeds less net deposits.

For each plan and reserve in {0%, 50%, 80%}, take the lowest ending balance and largest drawdown across the 40 cases. Discard any plan that exceeds the chosen limit. Include the zero-yield cash account. Select the highest remaining minimum balance, breaking ties by smaller drawdown then larger reserve. This is a finite historical comparison. No risk limit can guarantee a future exit price.

## How to operate a paper portfolio

Use a single local owner for the cash ledger. Strategies propose positions and never move money. Run every comparison with its own virtual deposits, holdings and fee history. Never sum the profits from independent accounts as though the investor funded each with the same dollar.

| Existing module | Responsibility in the proposed application |
|---|---|
| Market recorder and Oracle | Publish immutable observations with event time, receipt time and venue. Use forecast scores for diagnostics. Quarantine stale, duplicated, revised or synthetic observations. |
| Backtester and research validation | Reproduce historical comparisons offline. Freeze rule, warm-up, fees, feed identity and decision times. Extend the existing single-market replay with an account-level clock and atomic portfolio journal. |
| Bot Manager | Own one paper worker and one leased writer per account. Persist the generation, deposit IDs, lots, reservations, cursor and exit obligations together. Reuse its lifecycle controls. |
| Ecosystem control room | Present balances, explanations, stress and paper-only pause controls. Keep public account definitions and the local owner separate. |
| Jupiter monitor, Kraken paper systems and Sniper | Read independent observations as research inputs. Require exact plan snapshots for forward comparisons. Keep existing monitor selection, held exits and service ownership unchanged. |
| Execution boundary | No submit path in this design. Any future funded project requires separate authorization, independent venue-specific verification, fresh terms, its existing risk checks and a separately armed adapter. |

### Decision cycle

1. Reconcile balances, open orders, fills, holdings, pending withdrawals and prior intents against the authoritative paper venue. Use a unique event key for each external flow. An ambiguous outcome enters **Unknown**. Keep the cash reserved, block conflicting entries, seek authoritative evidence and never auto-retry.
2. Validate completed bars, ordering, expected cadence, quote age, second-source agreement, venue status, fees, increments and depth. A missing observation means **Unavailable**. It cannot create a buy or turn a prior long into a fresh sell signal. Maintain existing exit obligations through outages.
3. Mark inventory at executable exit bids, including fees and quantity limits. Show a conservative realizable lower estimate and list any unpriced residual separately. Unknown equity or a broken risk input blocks additions. Measure weights across all workers sharing the same assets and account.
4. Protect the cash floor, pending obligations and exit costs. Apply authorized reductions before additions. For each proposed purchase use the smallest of available spendable cash, target shortfall, remaining asset and correlated-group limits, venue headroom and executable size. Round down and recheck the complete portfolio. Only settled sale proceeds can fund a new purchase.
5. If the account reaches its loss limit, freeze additions and follow the predeclared reduction plan where executable. Show any unfilled risk. Never depend on a stop to cap a gap. Pausing or changing the entry policy cannot cancel a held position’s exit owner or reset its original deadline.
6. In one transaction persist the source revision, generation, decision, reason, quote, fee proof, planned lots, reservations and idempotency key. Process confirmations as separate events. Reconcile partial fills by execution ID. A crash and replay must produce identical balances, holdings and decisions.

A cash reserve is a destination for contributions. It does not cap the value of appreciated assets. The operational plan therefore checks the **current** asset and group weights on each mark and gives an explicit reduction policy precedence over normal buy-and-hold behavior. Any such policy changes the return path and needs its own replay.

### How an active policy earns capital

- **Freeze the experiment.** Register the plan family, all alternatives, dates, rule versions, clock, exact order-size model, baseline, intended loss limits, minimum worthwhile improvement and stopping rule before observing new returns. Include rejected trials. Preserve existing protected calendars. Do not transfer evidence between generations or from the same signal under another venue.
- **Start with matched controls.** Compare cash, scheduled BTC, scheduled basket, the passive split and the three crossover variants on the same flow dates. Include a passive account at matched risk and a fixed exposure chosen on development data. Attribute differences to market exposure, cash, asset selection, timing and execution costs. Never optimize on hit rate.
- **Test new observations once.** Require a common prospective clock and enough independent disagreement episodes for the prespecified effect. Size the cohort from development-only variability, with a power target fixed before starting. Resample whole time blocks jointly across assets and alternatives. Count a common BTC event once. Apply the repository’s multiple-testing controls. If the interval is too wide or fills unresolved, continue to label the result inconclusive.
- **Evaluate net growth under risk.** Within intervals between external flows, compound account returns after all charges. For each feasible policy estimate a simultaneous lower confidence bound for annualized log-growth improvement over each required control. Use the lowest bound across required costs, delays and controls. Require it to exceed the predeclared economic hurdle, with compliant drawdown, liquidity, turnover, concentration and tail loss. Choose the largest passing bound. Prefer the simpler plan if statistically indistinguishable. If nothing qualifies, leave discretionary cash idle and continue only the separately approved paper savings schedule. Require a second independent cohort and survival without the best episode before any deployment review.
- **Keep measuring.** Log the decision midpoint, first executable quote, intended and completed quantities, actual costs, opportunity cost of missed trades and terminal residuals. A broken feed, unpriced position, breached limit or material execution drift freezes new risk until reconciled. No passing score promotes a plan into an armed system.

## What the wider repository contributes

At 9a14e87426eefa87c6cbace80b6ff282270794f8 the inventory covered 9,138 tracked paths, 5,638 distinct blobs and 5,242 research paths. It parsed the structured research tables and checked nine ZIP archives. The 34 registered rules, archived copies, indicator variants, scripts and 8,931 configurations in seven ledgers are overlapping evidence. The review uses the family registers and most recent results, with a fresh comparison above. It did not rerun every historical search or read protected outcomes.

| Evidence | Consequence for this design |
|---|---|
| Only 305 of 519 positive-median-Sharpe SOL configurations also had positive median compounded return. None of 240 lab trials advanced. | Display net wealth alongside risk. Keep a complete candidate ledger. |
| Of 68 entered opportunity paths, four stayed positive under the base and four separate cost and delay tests. All four lost their gains when the two largest episode contributions were subtracted. | Stress costs, delays, concentration and independent market episodes. A fixed-size contribution subtraction is a diagnostic. |
| The original daily-reset basket earned 106.31% versus 98.95% for the expanding gap over 2022–25. The difference came from 19 October 2025. Both earned 46.72% in January–September 2026. | Keep the simpler gap and all-cross controls. Separate changes in timing from changes in weighting and contributions. |
| The registry’s scheduled exposure ramp could make 65 fills for ten steps. Of 502 later high-frequency grid cases all lost. A BCH grid’s $124.86 closed gain hid $215.77 of inventory loss. | Model actual deposits, defer small trades and value all open inventory. Keep grids and averaging-down rules outside the base plan. |
| Cash beat 2× in 27 of 31 full SOL proxy comparisons. Doubling once worsened drawdown on 155 of 160 later leveraged profiles. | Exclude leverage, recovery sizing and liquidation-dependent returns. |
| Jupiter approved 1,356 paths for paper comparison in its eight-market study. A single profitable trade can qualify. The strongest BTC result turned negative under stress. The ETH short held up better but used refreshed collateral and proxy prices. | Preserve those independent forward observations. Rebuild a capital-constrained path before evaluating any separate derivatives mandate. |
| Sniper v2 lost 5.31% on SOL in the cited 2026 study. The HYPE forward readout closed two of eight required trades. The ZEC and short-horizon studies remain sensitive to cost and liquidation assumptions. | Keep Sniper, Volty, reversal rules, Oracle votes, indicator ensembles and chart adaptations as challengers. Price prediction accuracy alone cannot allocate money. |
| Timing, order-flow, funding, spread, options, basis and yield proposals need aligned executable quotes, financing, depth or custody evidence. The Aero manager is retired. | Leave these out of investable returns. Idle USD earns zero. Keep the archived manager and scout disabled. |

## Verification and build sequence

| Stage | Exit condition |
|---|---|
| Offline design, delivered here | Rebuild embedded observations from pinned public history. Match the original two filtered daily-reset balances to the cent. Test fill lag, deposit timing, fees, cash, split funding, drawdown, missing inputs and truncation. Exercise the interface with no network. |
| Account ledger | Replay duplicated deposits, two competing workers, a pending withdrawal, a tiny lot, a halted market and a restart between intent and fill. Require zero duplicate spending and a balanced account on every restart. |
| Executable paper comparison | Capture size-matched quotes and realistic minimums. Reprice every leg, including missed fills, delistings and residuals. Reject any comparison that silently drops a failing asset. |
| Prospective decision | Freeze the new cohort separately. Report the adjusted paired growth interval, observed drawdown, time in market, fill rate, turnover and worst concentration with a reproducible journal. Leave unsupported rules on paper. |

### Reproduce locally

The preview needs only a browser. Rebuilding the numbers uses the repository’s existing research environment and ten checksum-pinned daily histories under /Users/mitch/.cache/solmargintrader/opportunity-frontier/kraken-2026q3

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -B -m unittest design.auto_invest.test_replay
/Users/mitch/.venvs/solmargin-research/bin/python -B -m design.auto_invest.replay --check
```

The verification command compares the embedded records without writing. The replay has no download step. Missing or changed input bytes block regeneration. The source is [/Users/mitch/dev/solmargintrader/design/auto_invest/replay.py](/Users/mitch/dev/solmargintrader/design/auto_invest/replay.py)

### Source map

To reproduce the inventory at the design baseline, set the inventory module’s REVIEW variable to the revision below in the calling process before running its main function. The paths use the owner’s checkout. The repository snapshot is available at https://github.com/mithudso/solmargintrader/tree/9a14e87426eefa87c6cbace80b6ff282270794f8

**Inventory, corrected costs and comparison counts**

- [/Users/mitch/dev/solmargintrader/research/scripts/profit_inventory.py](/Users/mitch/dev/solmargintrader/research/scripts/profit_inventory.py)
- [/Users/mitch/dev/solmargintrader/docs/PROFIT-FACTORS.md](/Users/mitch/dev/solmargintrader/docs/PROFIT-FACTORS.md)
- [/Users/mitch/dev/solmargintrader/docs/STRATEGY-REGISTER.md](/Users/mitch/dev/solmargintrader/docs/STRATEGY-REGISTER.md)
- [/Users/mitch/dev/solmargintrader/docs/EXPERIMENT-REGISTER.md](/Users/mitch/dev/solmargintrader/docs/EXPERIMENT-REGISTER.md)
- [/Users/mitch/dev/solmargintrader/docs/STRATEGY-REVIEW.md](/Users/mitch/dev/solmargintrader/docs/STRATEGY-REVIEW.md)

**Signal definitions, prior decisions and market inputs**

- [/Users/mitch/dev/solmargintrader/research/opportunities/signal_transfer.py](/Users/mitch/dev/solmargintrader/research/opportunities/signal_transfer.py)
- [/Users/mitch/dev/solmargintrader/research/opportunities/daily_signals.py](/Users/mitch/dev/solmargintrader/research/opportunities/daily_signals.py)
- [/Users/mitch/dev/solmargintrader/research/opportunities/signal_portfolio.py](/Users/mitch/dev/solmargintrader/research/opportunities/signal_portfolio.py)
- [/Users/mitch/dev/solmargintrader/research/results/signal_transfer.json](/Users/mitch/dev/solmargintrader/research/results/signal_transfer.json)
- [/Users/mitch/dev/solmargintrader/research/results/kraken_sources.json](/Users/mitch/dev/solmargintrader/research/results/kraken_sources.json)
- [/Users/mitch/dev/solmargintrader/research/results/btc_filter_sources.json](/Users/mitch/dev/solmargintrader/research/results/btc_filter_sources.json)
- [/Users/mitch/dev/solmargintrader/docs/SIGNAL-TRANSFER.md](/Users/mitch/dev/solmargintrader/docs/SIGNAL-TRANSFER.md)

**Opportunity, portfolio and venue comparisons**

- [/Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md](/Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-REPLICATION.md)
- [/Users/mitch/dev/solmargintrader/docs/CASH-COMPARISON.md](/Users/mitch/dev/solmargintrader/docs/CASH-COMPARISON.md)
- [/Users/mitch/dev/solmargintrader/papers/strategy-scheduled-purchases.md](/Users/mitch/dev/solmargintrader/papers/strategy-scheduled-purchases.md)
- [/Users/mitch/dev/solmargintrader/docs/KRAKEN-GRID-RESULTS.md](/Users/mitch/dev/solmargintrader/docs/KRAKEN-GRID-RESULTS.md)
- [/Users/mitch/dev/solmargintrader/docs/KRAKEN-GRID-FOLLOWUPS.md](/Users/mitch/dev/solmargintrader/docs/KRAKEN-GRID-FOLLOWUPS.md)
- [/Users/mitch/dev/solmargintrader/docs/SNIPER-V2.md](/Users/mitch/dev/solmargintrader/docs/SNIPER-V2.md)
- [/Users/mitch/dev/solmargintrader/eth_perps/README.md](/Users/mitch/dev/solmargintrader/eth_perps/README.md)

**Trial protection and account ownership**

- [/Users/mitch/dev/solmargintrader/docs/STATISTICAL-GATES.md](/Users/mitch/dev/solmargintrader/docs/STATISTICAL-GATES.md)
- [/Users/mitch/dev/solmargintrader/docs/CRYPTO-STRATEGY-VALIDATION.md](/Users/mitch/dev/solmargintrader/docs/CRYPTO-STRATEGY-VALIDATION.md)
- [/Users/mitch/dev/solmargintrader/docs/ECOSYSTEM-CONTROL-ROOM.md](/Users/mitch/dev/solmargintrader/docs/ECOSYSTEM-CONTROL-ROOM.md)
- [/Users/mitch/dev/solmargintrader/docs/KRAKEN-FORWARD.md](/Users/mitch/dev/solmargintrader/docs/KRAKEN-FORWARD.md)
