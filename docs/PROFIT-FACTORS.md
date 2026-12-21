# What improved net trading results?

Version 1.0.0 · 20 December 2026 · Initial cross-study review through `7765c071d8114368417d0534c5613d78e52099da`

**Capped doubling earned more dollars on some historical paths. Fixed sizing finished more often and was profitable in more cases.** For the 10× paper comparison, keep a fixed-notional control. Track each alternative on the same signals, including skipped trades, financing, drawdown and cash required for the next order. The most consistent improvements came from reducing execution costs and liquidation exposure. Neither creates a profitable signal by itself.

## What happened after a loss?

The [deposit replay](DEPOSIT-REPLAY.md#design-and-interpretation) used $100 per account, a $10 initial deposit and six signal histories. The three scenarios were 1×, 3× and 3× with doubled costs. A loss raised the next **deposit** while leverage stayed constant. The capped rule reset to $10 whenever the next deposit would exceed $80. A required deposit above available cash stopped the account. Costs included per-fill fees, slippage and modeled carry. Coin-specific input prices came from Coinbase. These results cannot establish Jupiter 10× performance.

Recount of [all 108 rows](../research/results/deposit_replay.csv), paired by strategy, leverage and costs. Each row below covers the same 18 scenarios. Higher net per $100 deposited measures cumulative turnover efficiency. It does not adjust for risk.

| Sizing | Positive net | Stopped early | Higher net than fixed | Higher net per $100 than fixed | Deeper closed-trade drawdown than fixed |
|---|---:|---:|---:|---:|---:|
| Fixed | 16 | 0 | — | — | — |
| 1.5× after losses | 11 | 6 | 12 | 11 | 14 |
| 2× after losses, capped | 11 | 6 | 12 | 10 | 14 |
| Adaptive recovery | 11 | 6 | 11 | 8 | 15 |
| 2× after wins | 11 | 5 | 5 | 3 | 14 |
| 2× after losses, uncapped | 9 | 12 | 7 | 9 | 3 |

**Where the advantage came from.** Two histories had only 2 and 21 signals. They supplied six of the twelve capped-doubling wins over fixed. On the four histories with more than 100 signals, capped doubling led in dollars in 6/12 scenarios and in turnover efficiency in 4/12. It finished positive in 5/12 against fixed sizing's 10/12 and suffered deeper drawdowns in 11/12. This split is a retrospective diagnostic. The same six histories recur at different costs and leverage.

- **ZEC Channel, 15 minutes, 3×** — [rows 98–105](../research/results/deposit_replay.csv#L98-L105). Across 444 trades, fixed earned $21.78 and capped doubling $144.28, a $122.50 gain. Net per $100 deposited rose from $0.49 to $1.26. Drawdown rose from $11.67 to $25.90 and required cash from $19.47 to $93.40. Only 67 of 106 first wins after a loss cleared the streak. Uncapped doubling stopped after six trades at −$5.34. Its short observed drawdown hides that stop.
- **Same signal, twice the costs** — capped doubling earned $105.74. In 1,000 historical block resamples of 100 trades, the share unable to fund the next deposit rose from 20.6% to 29.5%. This estimates sensitivity to trade order. It cannot predict the probability of ruin.
- **ZEC Channel, 10 minutes, 3×** — [rows 80–82](../research/results/deposit_replay.csv#L80-L82). Fixed earned $23.71. Capped doubling stopped after 72 of 694 trades at −$21.03. The 1.5× variant earned $109.30. Ranking the sizing rules by their single best run would select different rules just five minutes apart.

## Does the current 10× portfolio benefit?

**Keep the fixed account as the benchmark.** One double after a loss improved the selected ZEC result. Repeated doubling relied on a few wins that came after the account would have stopped trading. The later data have been seen in related studies. Treat all alternatives as exploratory.

The [portfolio replay](JUPITER-PERPS-PAPER.md#portfolio-reproduction) uses 648,000 one-minute observations across BTC, ETH, SOL, HYPE and ZEC. The [sizing test](../research/scripts/perps/portfolio-sizing.mjs) replays the same 160 profiles in separate $2,500 accounts. The leverage stays at 10×. Fixed targets $250 per trade. A single double makes the next trade $500 after a loss at base size and resets on the following trade. The other schedules multiply by 1.5 or 2 after each loss and reset on a non-loss or if the next size would exceed $2,000. All runs start flat. Costs include fees, slippage, network costs, hourly GUM funding or JLP borrowing held at the captured rate. The stress case delays signals one minute, raises slippage from 2 to 5 basis points per fill and adds one basis point of impact on JLP.

### Selected ZEC EMA 9/21 pullback, 15 minutes, 3% target and 1.5% stop

The [ranked profiles](../extension/src/perps/portfolio-study.js) used October 1 through November 18, 2026 UTC for selection. The [sizing results](../extension/src/perps/portfolio-sizing.js) below cover November 19 through December 19. Columns are net dollars except average size and drawdown. The 5% rule blocks new entries after a drawdown from peak marked equity. Other columns allow trading to continue.

| Sizing | Avg target | Net | Matched constant net | Net less two best | Max drawdown | Net with 5% halt | Stress with halt |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed | $250.00 | +18.96 | +18.96 | +4.37 | 62.97 | +18.96 | +27.63 |
| Double once | $348.92 | +39.02 | +27.69 | +9.90 | 70.25 | +39.02 | +72.45 |
| Multiply by 1.5 | $518.66 | −60.43 | +42.51 | −121.79 | 184.18 | −72.40 | −89.64 |
| Double through 8× size | $672.66 | +113.68 | +56.07 | −3.01 | 180.59 | −41.71 | −64.09 |

- **Extra dollars vs timing.** A single double gained $20.06 over fixed size across the same 139 entries. Holding every target at $348.92, the average requested size in hindsight, accounted for $8.73 of that lift. The remaining $11.33 came from when the extra exposure landed. The comparator matches average dollars per trade. It does not equalize capital-hours, drawdown or risk.
- **How surprising was the timing?** Preserve the size sequence, move it around the ordered trade returns by each possible nonzero offset, and use the actual fee-adjusted outcome for each size. Of 138 shifts, 52 equaled or beat $39.02. Under stress, 28 of 139 shifts equaled or beat $72.45. These overlapping placebo schedules use hindsight and are not executable. The observed timing is compatible with luck.
- **Risk.** In 2,000 paired samples of 100 trades drawn in circular blocks of five, a 5% closed-trade drawdown occurred in 0.90%, 8.55%, 51.15% and 67.75% of paths respectively. Fifth-percentile net fell from −$67.67 fixed to −$95.65 with one double and −$223.69 with repeated doubling. These samples continue through a breach. A real-time halt also sees unrealized losses. On the actual replay the repeated double halted after 26 trades.
- **Different entries matter.** ZEC 10-minute Channel with signal exits improved from +$138.61 fixed to +$211.55 with one double ($193.59 matched), while the 15-minute version fell from +$14.50 to −$36.04. The extra December 20 window contained only one EMA trade, +$7.22 under each schedule. The 10-minute Channel lost $26 fixed and $40.05 with one double. A day supplies little confirmation.

### What generalized across the 160 profiles?

Each row describes the same 160 markets and rules. Positive, median and drawdown comparisons use the full later period before applying a halt. A matched win compares each policy with constant exposure at that policy’s average target for its own run.

| After loss | Median net | Positive | Positive less top two | Beat fixed | Beat matched | Worse drawdown than fixed | Hit 5% halt |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed | −$48.79 | 37 | 19 | — | — | — | 30 |
| Double once | −$68.71 | 40 | 17 | 53 | 85 | 155 | 85 |
| Multiply by 1.5 | −$58.72 | 48 | 10 | 71 | 96 | 154 | 128 |
| Double through 8× size | −$108.14 | 42 | 16 | 60 | 91 | 158 | 149 |

[Paired comparisons](../extension/src/perps/portfolio-factors.js) change one setting at a time within a market and signal family. The profiles share history, so counts describe this dataset.

- **Bar length.** Changing 10 minutes to 15 raised net in 61/80 validation pairs, 49/80 later pairs and 51/80 stressed later pairs. Median changes were +$42.99, +$11.24 and +$24.04. Later drawdown fell in 52/80. ZEC went the other way with only 5/16 higher and a −$15.50 median change. In the later period 19 of 80 slower strategies were positive compared with 18 faster ones.
- **Exit protection.** Adding the target and stop raised later net in 41/80 pairs (median +$0.88) and cut drawdown in 53/80. It improved just 29/80 in validation and 28/80 later under stress. The selected ZEC EMA gained $18.96 versus −$66.48 on signal exits alone.
- **Execution and concentration.** Delay plus higher costs reduced net in 151/160, with a median change of −$28.19. Fixed-size winners fell from 37 to 21. Five profiles stayed positive in both later simulations after removing the best two trades from each. They were the guarded 15-minute EMA pullbacks on ZEC and HYPE, 10-minute ZEC Channel with signal exits, 15-minute HYPE ATR with signal exits and guarded 10-minute ZEC SMA. Of those five, only the ZEC EMA passed the original selection criteria. The other eligible rule, ZEC range expansion, ranked lower on that coin. Reranking those five after seeing the results would bias the test.

All 640 original fixed results reproduced. Entries and trade counts matched across later sizing runs, although the timing of one stressed liquidation varied. In validation stress the ETH 10-minute Bollinger signal-exit comparator avoided a liquidation and had one fewer trade. Public minute bars can miss intrabar gaps, liquidity and fill prices. The separate [paper portfolio](JUPITER-PERPS-PAPER.md#perps-10-auto-and-comparison-bots) still uses fixed size.

To verify all six time and cost combinations with the two local captures, run

```sh
node /Users/mitch/dev/solmargintrader/research/scripts/perps/portfolio-sizing.mjs --capture /Users/mitch/Downloads/Jupiter-10x-Portfolio-20261220/portfolio.json --next /Users/mitch/Downloads/Jupiter-10x-Portfolio-20261220/dec20.json --output /Users/mitch/Downloads/Jupiter-10x-Portfolio-20261220/sizing.json --summary /Users/mitch/dev/solmargintrader/extension/src/perps/portfolio-sizing.js --check
```

## What changed when the market history stayed fixed?

I joined the [2,707-row strategy matrix](../research/results/opportunity_matrix.csv) by strategy, asset, source, start, end and bar length. The 68 paths with entries each have the original signal exit, 27 exit variants, four cost hurdles, two cost increases and two entry delays. The [execution assumptions](OPPORTUNITY-RESEARCH.md#L36) include 27 basis points per side at baseline. One basis point equals 0.01%. The SOL perpetual proxy in this screen excludes funding.

| Change against the original signal exit | Higher / lower net out of 68 | Median paired change in percentage points | Positive net | Positive after subtracting two largest episode gains |
|---|---:|---:|---:|---:|
| Original | — | — | 13 | 1 |
| Double costs | 0 / 68 | −9.26 | 8 | 0 |
| Triple costs | 0 / 68 | −17.34 | 4 | 0 |
| Delay one extra bar | 39 / 29 | +0.62 | 14 | 2 |
| Require 1.5× cost coverage | 56 / 12 | +8.19 | 6 | 1 |
| Require 5× cost coverage | 55 / 13 | +8.19 | 0 | 0 |
| Exit at VWAP | 28 / 10 | 0 | 12 | 1 |
| Fixed profit target | 9 / 13 | 0 | 10 | 4 |
| Partial exit | 10 / 14 | 0 | 11 | 2 |

**Fewer losses can mean sitting out.** The two displayed coverage hurdles left 56 and 67 paths entirely in cash. Delaying entry improved the median but only [seven of the original 13 winners](STRATEGY-REVIEW.md#L27) stayed positive. Subtracting top contributions is a concentration check, without recalculating later position sizes.

**Only one losing path became profitable under any of the 27 exit variants.** All three flips came from [SOL daily regime switching](../research/results/opportunity_matrix.csv#L384-L405), November 2023 through November 2026. The profit target moved it from −19.72% to +12.93%. Targets at 80% and 120% of that setting returned +9.80% and +13.06%. Removing the two largest contributions left all three negative. Every exit variant had zero median paired gain across the 68 paths.

## Where else did returns improve?

The comparisons below use each study's own account, dates and cost model. Dollar results, account returns, per-stake returns and forecast scores have different denominators.

| Factor | Observed improvement | What limited it |
|---|---|---|
| Lower execution costs | [One-minute screen](EXPERIMENT-REGISTER.md#L40) had 129 gross winners out of 200, five net winners and only three active net winners. [Short Z-score](EXPERIMENT-REGISTER.md#L64) median moved from −$15.27 to +$2.26 with fees added back. | Worse fills took the zero-fee median to −$9.34. [Kraken band re-entry](KRAKEN-PASSIVE.md#L11-L17) finished at $1,391.23 or $1,556.40 if all fees were repriced as maker. Both lost on $2,500. Actual resting limits change which trades fill. |
| Lower turnover | [Kraken's weakest-coin rule](KRAKEN-TURNOVER.md#L5-L13) earned $60.08 on price moves over 2,147 trips. Fees of $1,936.09 and execution of $254.31 left $369.68 of $2,500. | More volume reduced marginal rates while total costs grew. The modeled Kraken+ waiver excluded Pro orders. None of the fourteen later comparisons beat cash. |
| Smaller leverage and carry | [Corrected Jupiter carry](../research/papers/results/borrow_fee_rerun_20261130.md#L3-L22) improved SOL 2× median returns from −62.55% to −36.53%. Corrected 1×, 5× and 20× medians were −12.80%, −94.82% and −100% on 514 overlapping paths per tier. | A corrected cost estimate changes the simulation. At $250 exposure, [ZEC 5-minute GUM](../research/papers/results/zec_gum_5m_10m_replay.md#L17-L30) median test return rose from −5.75% at 50× to −1.04% at 25×. Liquidations fell from 63.2% to 1.7% of exits. All four validation picks lost later. |
| Trend and market breadth | [SOL volatility-adjusted trend](OPPORTUNITY-RESEARCH.md#L9) gained 46.91% versus 24.19% holding, with 22.93% versus 76.29% drawdown. [Breadth](OPPORTUNITY-RESEARCH.md#L53) raised top-five rotation from 15.38% to 24.85%. | SOL lost 21.33% in its worst rolling year. Two episodes exceeded total gains. Equal hold earned 40.02% on the survivor panel. [Sniper v2](SNIPER-V2.md#L5) lost 5.31% on SOL while standalone trend gained 8.30%, cut to 0.77% with another day's delay. |
| BTC confirmation and regime | [BTC filtering](OPPORTUNITY-REPLICATION.md#L5-L7) raised four-market net from −11.70% to +5.38% in 2022–25. [Seven flat closes](STRATEGY-REVIEW.md#L42-L52) beat a simpler gap rule by 7.36 points. | The first filter lost 19.05% across six additional coins. One skipped loss explained the second advantage. Both crossover filters earned 46.72% in the later window. [Conditional reversal](REGIME-INVERSION.md#L9-L18) lifted ETH relative to shorting every signal but hurt LINK. |
| Weekly trend and inventory limits on maker grids | [Later 1,056 settings](KRAKEN-GRID-CONFIRMATION.md#L11-L36) had 71 positive original accounts versus 148 with trend. Adding both rules moved median return from −26.07% to −20.26%, drawdown from 48.66% to 35.98% and fees from $188.56 to $132.35. | No combined setting earned money and beat both components across all four scenarios. [More cash](KRAKEN-GRID-FOLLOWUPS.md#L5-L15) helped by 19.66 points, but lagged the same reserve change in hold by 2.90 points. All 502 later high-frequency follow-up accounts lost. |
| Inventory accounting | [BCH maker grid](KRAKEN-GRID-RESULTS.md#L5-L17) earned $124.86 on matched sales but lost $215.77 on remaining inventory. [Adding only weekly trend](KRAKEN-GRID-CONFIRMATION.md#L42-L44) changed the later baseline from −3.64% to +4.74%. | Combining trend with sizing returned −0.96%. Across 9,600 [follow-up settings](KRAKEN-GRID-FOLLOWUPS.md#L5), development and later passing sets had no overlap. Count the entire open book. |
| Pine selection and holding winners | Only strict Pivot and Price Channel gained at both bar lengths in the [nine-rule ZEC proxy](../research/papers/TRADINGVIEW-NINE-COMMON-PROXY-2329.md#L5-L23). In the [ETH daily Pine replay](../research/topics/methods/sniper-profit.md#L102-L125), volume screening raised $177.68 to $187.03 by skipping one loss. | The best pivot runner earned $177.61. Carry at 2.5 bp per four hours left $144.48. All 37 variants lost in 2026 under cost stress after excluding two top gains. [Matched sizing](../research/topics/methods/swing-paper.md#L43-L47) also reversed rank after dropping two gains. Pine ports and [catalog coverage](KRAKEN-TRADINGVIEW.md#L19-L40) cannot verify native execution. |

## Timing, forecasts and incomplete evidence

- **Jupiter 1,000×, Sniper and browser Oracle.** [None of 936 configurations](EXPERIMENT-REGISTER.md#L111-L115) gained across all four samples. The [December 18–19 confirmed-swing replay](../research/topics/methods/swing-paper.md#L9-L34) averaged −16.68% of stake per follow entry. The opposite-turn exit improved that to −15.55% and exploratory 500× follow to −8.52%. The median swing lasted 14 seconds. The median delay from extreme to confirmation receipt was 4.74 seconds. [Better distance and time forecasts](../research/topics/methods/sniper-profit.md#L23-L59) still lost money. The strict policy made zero trades. Its per-trade return is undefined.
- **Terminal Oracle and reversals.** [Of 128 ZEC swing rules](../research/topics/methods/swing-paper.md#L37-L41), nine beat cash and holding in both partitions at zero cost. At 10 bp per side the three profitable rules per partition had no overlap. At 15 bp or more none profited. The [one-day 19/24 reversal](EXPERIMENT-REGISTER.md#L86-L89) weakened to 35.2–53.9% on longer cross-coin checks. [Scalp switching](STRATEGY-REVIEW.md#L22) raised directional accuracy from 54.4% to 55.1% but reduced the average signed move from 0.90 to 0.78 bp before costs.
- **Macro, news, depth, basis, liquidity and options.** [61 news events](../research/papers/NEWS-EVENT-STUDY.md#L43-L45) averaged +0.006 points relative to market over an hour, with interval −0.065 to +0.084. [Macro research](../research/papers/ULTRA-SHORT-MACRO-MICRO.md) describes mechanisms. [Bid-heavy signals](EXPERIMENT-REGISTER.md#L123) failed across three years at 2 bp each way. [SOL basis](EXPERIMENT-REGISTER.md#L65) never exceeded the 30 bp screen. [Pool yield](../papers/where-defi-yield-comes-from.md#L11-L23) needs inventory and incentive accounting. [Options and full-size exits](STRATEGY-REVIEW.md#L82-L99) lacked synchronized prices, hedges or depth. Those unresolved cases have no measured net advantage.
- **Forward and funded evidence.** The [separate HYPE RSI readout](EXPERIMENT-REGISTER.md#L128-L144) reported +7.78% versus −10.78% passive but only two of eight required trips and 45 late bars. The cited record sits outside this snapshot. META and ZEC cohorts encountered changed or missing bars. Existing trial calendars remain unchanged. No private funded journal was reconciled here.

## Coverage and reproduction

The [inventory script](../research/scripts/profit_inventory.py) enumerated **9,033 tracked paths and 5,533 distinct Git blobs** at the review revision. It records each path, role, blob identity, bytes, first identical path, change since the [earlier register](EXPERIMENT-REGISTER.md#L7-L16) and structured file size in rows, top-level items or members. Identical files and dissimilar summaries of the same experiment can both repeat evidence.

- **5,238 research paths** include 5,062 unchanged, ten modified and 166 added since `5420db9`. They include 3,645 frozen comparison files, 420 papers and profiles, 332 study archive files, 154 HYPE/ZEC bundle files and 145 result files. The remaining 542 cover runners, tests and supporting material. The 1,478 separate backtester catalog paths, software tests and publication copies add no independent return observations.
- The script parsed 137 CSVs, 386 JSON files and 19 JSONL files including compressed versions, and checked member integrity for nine ZIP archives. Seven global ledgers recorded **8,931 configurations** across 6,048 GUM, 1,707 spot, 936 scalp and 240 lab cases. Other searches overlap, including a separate 22,913-key archive. No repository-wide independent trial count or pooled win rate follows.
- The [single](../research/results/cpcv_results.csv) and [combined](../research/results/cpcv_combos_results.csv) SOL validation exports contain 1,121 rows, 999 sufficient. Of 519 with positive median Sharpe, 214 lacked positive median compounded return. [Lab validation](EXPERIMENT-REGISTER.md#L45-L54) advanced none of 180 discovery positives out of 240. [Indicator tests](STRATEGY-REVIEW.md#L19-L23) found all 608 supported daily and 87 hourly simultaneous intervals included zero.
- This is a complete tracked-file census and a study-family review. The script recounts the deposit, exit, minute, SOL and ledger comparisons from stored evidence. Other findings use linked reports. I did not rerun every historical simulation or verify private inputs and individual native fills. Reused time windows, overlapping trades, changing fees and survivor selection limit generalization.

From a checkout containing both pinned Git revisions, run the following for the totals and paired comparisons. The script reads Git objects without contacting venues. Use the second command to verify the delivered local inventory, or substitute `--write` and a new filename to create a fresh copy.

```sh
/Users/mitch/.venvs/solmargin-research/bin/python -B /Users/mitch/dev/solmargintrader/research/scripts/profit_inventory.py
/Users/mitch/.venvs/solmargin-research/bin/python -B /Users/mitch/dev/solmargintrader/research/scripts/profit_inventory.py --check /Users/mitch/Downloads/Jupiter-10x-Portfolio-20261220/test-inventory.csv
```

Expected inventory SHA-256 is `fc7bf257046a98dbf312fd656fd965c17fe012db8a9d8a10e05ca5a9e20cc988`.
