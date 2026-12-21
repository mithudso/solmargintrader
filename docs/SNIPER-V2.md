# Sniper v2 • What to test next

21 December 2026 · Version 1.3 · Chrome extension 0.65.1 · Jupiter executor 0.2.2

This revision adds a matched exposure comparison, faster standalone decisions and stricter paper recovery.

## Calendar paper control

The Sniper panel shows how much of the change comes from the timing of the stake. For each completed Follow opportunity, multiply its net return by the stake fraction set at entry. Subtract the return from using the same average stake throughout. Both calculations include skips at zero stake and exclude interrupted trades. A lower loss alone can reflect simply risking less. This calculation uses closed outcomes and never votes on a new trade.

The intraday experiment asks whether smaller stakes during volatile hours and fewer entries on quiet Saturdays help after costs. The time rules never choose long or short. They leave the original v2 decision and all exits intact.

The hourly sample covers Coinbase USD spot from 1 January 2023 through 18 December 2026. Each asset has 1,436 complete New York days including 1,033 weekdays. Exclude days with a missing or repeated hour. For each weekday hour measure the mean absolute open-to-close return. The reference pools all weekday hours outside 10–11 am. Divide it by the hour's move, capped at one, to obtain the paper fraction.

| Coin | Reference | 9–10 am ET | 10–11 am ET | 11 am–noon ET |
| --- | ---: | ---: | ---: | ---: |
| SOL | 0.6261% | 0.8475% → 73.9% | 1.0022% → 62.5% | 0.8354% → 74.9% |
| BTC | 0.3391% | 0.5518% → 61.5% | 0.6594% → 51.4% | 0.4873% → 69.6% |
| ETH | 0.4319% | 0.6494% → 66.5% | 0.7798% → 55.4% | 0.6054% → 71.3% |

Saturday was consistently the quietest day. The comparison pauses new entries for that New York day. Outside the three weekday hours and Saturday, the fraction is one. An open position retains its size until an ordinary exit. The Saturday pause is a hypothesis about costs relative to opportunity. A quiet session can still produce a winner.

**Direction remains exploratory.** Among 225 tests no directional pattern survived both corrected block checks. The notes flag stronger Wednesdays and 13ths, weaker Thursdays and a weaker SOL weekday 11 am hour in New York. Calendar months use longer UTC histories through November 2026. The notes flag weaker June for SOL and ETH, stronger July and September for SOL, and stronger February and October for BTC. Small samples, different venues and changing volatility limit transfer to other periods and leveraged products.

**How much came from timing?** As a retrospective check, fit the three fractions using only 2023–24 and apply them to 1,533 weekday morning hours per coin in 2025–26. Compare the mean absolute hourly move on the original budget at full stake, at a constant stake with equal average exposure, and with hour-specific fractions.

| Coin | Full stake | Constant smaller stake | Hour-specific stake |
| --- | ---: | ---: | ---: |
| SOL | 0.8500% | 0.6357% | 0.6314% |
| BTC | 0.5736% | 0.3625% | 0.3571% |
| ETH | 0.7684% | 0.5225% | 0.5167% |

Most of the reduction came from carrying less exposure. This check measures movement only. It includes no strategy decisions, fees or Saturday trades and establishes no profit advantage. The current profiles use the full sample, so only future observations can test them prospectively.

### Running the comparison

In **Scalp → Sniper**, Calendar automatically compares a resized Follow 1000× simulation against its original stake on the same closed opportunities. The frozen Adaptive estimates for the three covered coins have negative stressed returns throughout, so Adaptive would supply no trades. A fresh intraday v2 scan also previews the spot allocation at the bar close. The preview leaves the existing Scalp bots alone.

For a separate standalone v2 paper ledger, use a 300 or 3600 second interval. The Jupiter label supports SOL. The Kraken label supports SOL, BTC and ETH. The control rejects preview and funded modes. Omit `--control calendar` to run the baseline separately at the same interval.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargintrader-docs/bin/python -B -m sniper_bot --venue kraken --asset ETH --step 3600 --control calendar
/Users/mitch/.venvs/solmargintrader-docs/bin/python -B -m sniper_bot --venue jupiter --asset SOL --step 300 --control calendar
```

The reading keeps the original weight and adds the time, research notes, stake fraction and proposed new entry weight under `calendar`. A 50% SOL allocation at 10 am ET on a weekday becomes about 31.2% of budget for a new position. The ordinary exit and risk checks still apply. The ledger can enter at a later eligible bar if the long condition persists. This differs from the matched window comparison, where a skipped opportunity stays at zero until its paired close.

## Original strategy review

**Keep this on paper. Compare SOL volatility-adjusted trend with v2, BTC 200 and cash.** In 2026 through December 17, standalone trend made 8.30% on SOL and 18.73% on ZEC. It lost on the other eight coins. One extra day of delay cut the SOL gain to 0.77%. Combining the rules reduced SOL drawdown but lost 5.31%. No funded deployment or research approval follows from these results.

## What the repository supports

I reviewed the strategy, experiment and runtime inventories against revision `016595a`. The experiment register accounts for 5,072 tracked research files at `5420db9`. Four new files and one modified overview cover the inversion work since then, bringing the count to 5,076. This is a review of the recorded findings plus a new replay of the most relevant spot rules. It does not reproduce every historical sweep, use sealed trials or update forward observations.

| Evidence | How it changed the design |
| --- | --- |
| Of 34 registered strategies, none of the 31 underlying SOL defaults was profitable in both original daily windows. All 608 supported daily and 87 hourly simultaneous indicator intervals included zero. | Retain the original 25 Sniper rows. Use RSI, ATR, volume and relative strength for interpretation. Avoid treating correlated indicators as independent votes. |
| Of 68 traded paths, four stayed profitable under separate fee and delay changes. They involved daily SOL or ZEC trend, daily ZEC regimes and hourly ZEC compression. All four lost their advantage when the two biggest contributions were excluded. The old SOL test used a perpetual price proxy. | Use rules 15, 1 and 2 as candidates. Test the daily rules again on spot. Keep the hourly breakout conditional and the five-minute check defensive. |
| Direct BTC lead and lag went 0/4. Six ordered Coinbase pairs lost at both delays. Relative-strength rotation trailed equal holding. One disagreement drove the apparent BTC durability advantage. | Display leaders, breadth and seven flat closes. Use the plain 200-day average as a separate control. No assumption that a leader forecasts another coin. |
| Reversal evidence depended on a few shared selloffs. Conditional RSI plus band lost 6.58% and 1.50% on two eight-coin portfolios. Failed breakouts, pullbacks, weekend reversals and adaptive grids also failed their screens. | Stay long or flat. No inverse bets, shorts, averaging down or position stacking. |
| Eight follow-ups found sparse or losing transfers, redundant spot premium conditions and missing matched depth or route evidence. Carry, options, liquidation, news, unlock and flow signals need observations unavailable in spot bars. | Never synthesize unavailable features or infer executable prices from candles. Fees, depth, balances and execution checks live at the venue. |
| Oracle, Council, Scalp, Blitz, Perps, ZEC and leveraged observers distinguish forecast accuracy from returns. Some carried prices counted as hits, and the illustrated high-leverage replays repeatedly liquidated. Other reports cover separate yield, arbitrage, credit and liquidity risks. | Keep the existing simulated Scalp payout isolated from the spot runner. No automatic transfer to Auto, manager delegation, perps, lending, cross-chain routes, or changes to the archived liquidity daemon. |

### Evidence trail

- [/Users/mitch/dev/solmargintrader/docs/STRATEGY-REVIEW.md](/Users/mitch/dev/solmargintrader/docs/STRATEGY-REVIEW.md) compares the 25 rules, follow-ups, friction and implementation risks.
- [/Users/mitch/dev/solmargintrader/docs/STRATEGY-REGISTER.md](/Users/mitch/dev/solmargintrader/docs/STRATEGY-REGISTER.md) covers the 34 IDs and the indicator cells.
- [/Users/mitch/dev/solmargintrader/docs/EXPERIMENT-REGISTER.md](/Users/mitch/dev/solmargintrader/docs/EXPERIMENT-REGISTER.md) maps the historical studies and their coverage.
- [/Users/mitch/dev/solmargintrader/docs/REGIME-INVERSION.md](/Users/mitch/dev/solmargintrader/docs/REGIME-INVERSION.md) tests conditional reversal and transfer.
- [/Users/mitch/dev/solmargintrader/docs/SIGNAL-TRANSFER.md](/Users/mitch/dev/solmargintrader/docs/SIGNAL-TRANSFER.md) and [/Users/mitch/dev/solmargintrader/docs/BTC-FILTER.md](/Users/mitch/dev/solmargintrader/docs/BTC-FILTER.md) cover cross-market controls and crossover sensitivity.

## Decision at each completed bar

The signal uses Coinbase Exchange USD spot. Each daily panel requires at least 220 aligned consecutive days for BTC, ETH, SOL, LTC, LINK and the traded coin. Incomplete, flat, inconsistent or expired inputs block new entries. An unavailable reading is distinct from an explicit cash signal. Every indicator uses completed UTC bars.

The current 20 closes must contain movement on both BTC and the traded
coin at the selected interval. A complete original scan can still lack v2
because a peer is unavailable. While that interval is visible or its v2 or
BTC 200 paper bot is running, the extension retries after one minute or on
expiry, whichever comes first. A failed refresh clears the prior result.

1. **Broad market.** BTC must close above its 200-day simple moving average for seven consecutive days. The average must be above its value 20 days earlier. At least three of the five panel coins must be above their own 50-day averages. Panic, strong downtrend and distribution on the selected coin block entry.
2. **Local opportunity.** Accept a daily trend or a regime-switch entry. Trend requires price above the rising 20-day mean and 20-day return volatility below the prior 60 observations’ 90th percentile. The switch uses the existing regime-dependent momentum, dip, sideways reversion and breakout rules. Its breadth input is the fraction of five coins above their 50-day averages. Original Sniper row 1 uses six-component participation. The two can disagree even on identical price bars. On hourly bars a qualifying compression breakout with positive BTC momentum and more than twice normal volume can substitute. The original breakout stop and timeout still apply to that signal.
3. **Timing and size.** At five minutes or one hour, require price above its 20-bar mean. Target at entry is the smaller of 100% and 30% divided by annualized 20-day return volatility. The spot runner holds those units until a cash decision, with no topping up. A warning or missing reading alone cannot liquidate. A separately requested exit can reduce owned inventory without a signal.
4. **Context.** The table ranks the fixed panel by seven-day return, with one-day and 30-day returns and 50-day status. The seven-flat-close metric is the minimum projected BTC cushion relative to price while the moving average rolls forward. RSI uses exponentially smoothed moves, ATR is 14-bar mean true range divided by price and volume is a multiple of the prior 20-bar median. No predicted lead time or probability is implied.

## Daily spot replay

All numbers are cumulative returns after **82 basis points each way**, rounded to two decimals. Each asset starts separately in cash. Enter at the next daily open using only the previous close, size once from available equity including the entry cost, exit at the next open on cash and charge an exit at the last close. Drawdown uses daily liquidation value. The 42 and 110 bp runs and one additional day of delay vary one assumption at a time. The ten USD markets are ADA, BCH, BTC, DOT, ETH, LINK, LTC, SOL, XRP and ZEC.

| SOL policy | Feb 2022–Dec 2025 | Jan–Sep 2026 | Oct 1–Dec 17, fresh start | Jan 1–Dec 17, continuous | Continuous 2026 max drawdown | Continuous 2026 entries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cash | 0% | 0% | 0% | 0% | 0% | 0 |
| Hold SOL | +22.90% | −6.68% | −53.30% | −55.70% | −63.09% | 1 |
| BTC 200 | +208.48% | +36.09% | −31.99% | −5.91% | −33.18% | 1 |
| Trend 15 | +13.23% | +8.96% | −1.31% | **+8.30%** | −20.93% | 15 |
| Regime 1 with v2 breadth | −31.44% | −20.13% | −4.38% | −23.63% | −27.23% | 14 |
| V2 | +91.96% | −4.73% | −1.31% | **−5.31%** | −7.35% | 5 |

**The September cutoff hides a reversal.** Every BTC 200 market participated in the same August 20 entry. At September 30 all ten were profitable after 42 days. The position lasted 85 days across the continuous 2026 test. Five markets remained positive and the median fell from +35.02% to −2.05%. Starting again on October 1, all ten lost under BTC 200 and all ten lost under v2. The October and continuous runs overlap. The ten markets share shocks. Neither count represents ten independent experiments.

V2 finished positive on three markets through December 17, with a median of −3.99%. Its earlier SOL gain of 91.96% came with an 18.00% drawdown versus 68.64% for BTC 200. In continuous 2026, SOL trend fell to +3.38% at 110 bp each way. V2 fell to −6.44%. One more day of delay gave +0.77% and −7.18% respectively. These are retrospective comparisons on a selected universe. The October extension was added after seeing the September ranking. No intraday profitability, venue-specific fill rate, leverage or statistical significance is established.

The scorecard contains 960 paths across ten markets, four windows, six rules and four cost or lag settings. Historical bars use the existing hash-checked Kraken archive through September. Ten public daily responses supply 78 completed rows each for October 1 through December 17. The saved hashes bind the exact selected rows in timestamp order, serialized as compact JSON. The still-forming candle is excluded. The public endpoint rolls forward, so the extended check fails when those rows age out. Historical returns use compounding, whereas forward orders use a fixed dollar budget. Coinbase signal prices, actual venue costs and execution may differ.

[/Users/mitch/dev/solmargintrader/research/results/sniper_v2.json](/Users/mitch/dev/solmargintrader/research/results/sniper_v2.json)

## Paper use

In the Jupiter 1000x Scalp window, open **Sniper** and select an interval. **Add v2 paper bot** and **Add BTC 200 control** start separate paper bots. Choose **On · View** to see one under **Paper bots**. The original daily rules 15 and 1 remain available. The 25 original display rows replay at 27 bp per side, rebalance to their targets and mark final holdings without an exit charge. Their spot results and the 82 bp scorecard have different assumptions. All require a fresh strong UP call. The original A simulation controls payout and exit, even when a scan expires. The panel's spot allocation never sizes the simulated leveraged trade. Keep Scalp open to collect data. When you reopen the market, bots resume with fresh scans unless you switched them off. Closed trades persist. Open simulations and session totals reset.

The standalone runner uses the same v2 filter directly, without the Scalp call or simulated leverage. Its default is one forward paper decision at the observed public bid or ask with an additional modeled 82 bp each way. Paper ledgers are separate by venue, coin, interval and control. Both paper venue labels use the same public reference. They do not simulate either exchange’s exact fills. The JSON output includes the reason, leaders, units and realized result less fees. Add `--watch` for the next completed bar and each one thereafter. Stopping the process leaves positions in the ledger.

The runner computes the same v2 reading without replaying the 25 display strategies. A decision that expires while waiting for data cannot move the ledger forward. Use full option names. Abbreviations such as `--li` are rejected.

A gap or zero-volume bar in the selected market's latest 100 bars blocks a new decision. Paper `--watch` prints the missing interval and waits until the next regular close. It never invents prices or fills for skipped bars. One-shot runs and other modes stop on that error. A paper fill index keeps the recent settlement lookup small as holds accumulate.

A pending simulated fill needs confirmation that it passed the final checks. A crash after confirmation can recover the fill once. An older pending paper record without that confirmation stops with `Unconfirmed paper intent`. Preserve that ledger for reconciliation. Its proposed price alone cannot prove a fill.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargintrader-docs/bin/python -B -m sniper_bot --venue jupiter --asset SOL
/Users/mitch/.venvs/solmargintrader-docs/bin/python -B -m sniper_bot --venue jupiter --asset SOL --control trend
/Users/mitch/.venvs/solmargintrader-docs/bin/python -B -m sniper_bot --venue kraken --asset SOL --control btc200
```

Use `--step 300`, `--step 3600` or the default `--step 86400`. Single-rule controls `trend`, `switch` and `btc200` are daily paper only. The `switch` control uses v2 breadth, matching this scorecard. A repeated decision on the same bar reports `already-processed`. The paper and replay paths need Python 3.13 with the project’s NumPy and pandas dependencies.

## Spot execution and recovery

The runner checks the saved event, position, basis, intent and UTC day before
acting. A stored loss date before the decision day or a clock rollback stops
the run. An interrupted paper entry needs its original ask. A paper exit
needs its original bid. The runner recomputes units, cash and fees at that
price. An old pending intent without a recorded price stays unresolved.
Keep the ledger intact for review. Completed history remains available.
Inconsistent fees, cost basis or realized totals make paper evidence unavailable.

There is no order command in the native scan or the Sniper tab. The separate command-line runner supports **Jupiter SOL/USDC** and **Kraken USD spot for SOL, BTC, ETH, LTC, LINK and ZEC**. It never places a short or uses leverage. The default order budget and hard ceiling are $10 per entry per venue. The same budget applies to every entry, with volatility reducing the allocation. There is one live ledger per venue. A different coin, interval or account cannot silently inherit it. Do not share the account with another strategy or run another copy on a second host.

- **Venue validation.** `--preview` requests a Jupiter dry-run simulation or a Kraken validation-only order when a trade is indicated. A flat result makes no submission and proves no route. The executor package and dependencies must be available to the Python process for Jupiter. Using `PYTHONPATH=/Users/mitch/dev/solmargintrader/executor/src` selects the reviewed executor code for this checkout.
- **Approval.** `--live` is a distinct mode. The runner reads private files only on the host. The directory /Users/mitch/.sniper-v2 must be owned by the operator with mode 0700. Use owner-only regular files, mode 0600, no links. The relevant policy is /Users/mitch/.sniper-v2/live-jupiter.toml or /Users/mitch/.sniper-v2/live-kraken.toml. It must match `mode` (live), `strategy` (sniper-v2), `venue`, `asset`, `step` (integer seconds), `order_usd` (decimal string matching `--usd`) and `account`. Entry also requires a true `research_approved` flag and future integer `valid_until` in Unix seconds. That flag is an operator decision, never a conclusion of this study. No approval or credential file ships with the code.
- **Jupiter.** The account is the executor owner public key. The existing executor must independently be enrolled and live. Its dedicated sniper-v2 research and dry-run soak, wallet authority, reserve, quote, simulation, transaction verification, caps and journal apply. An override cannot substitute for a research pass here. Manager delegation remains disabled. For SOL/USDC across this executor, the V1 client requests direct Raydium CLMM, Whirlpool or Meteora DLMM routes. This can reduce price competition. If Jupiter rounds a minimum up, the builder requests tighter slippage while retaining the original minimum and exact original quote. The verifier still rejects any weaker bound or unsupported program.
- **Kraken.** Use a dedicated account with zero initial base inventory and a trading key without withdrawal permission. /Users/mitch/.sniper-v2/kraken.toml contains `api_key` and `secret`. The account binding is the lowercase SHA-256 digest of the public API key. Permissions must cover balances, open and closed orders, trade fees and order submission. The runner checks inventory, open orders, tick and lot precision, order minimums, available funds, fee tier, spread, book depth, age and an independent Coinbase bid and ask. It requests a quote-currency fee and an immediate-or-cancel limit at the observed touch with a five-second deadline. Missing information or a size below the minimum blocks the order. Partial fills leave real inventory, which can be too small for an automated exit.
- **Stop and exit.** /Users/mitch/.sniper-v2/KILL stops entries. The $10 daily loss stop accumulates losing realized changes and fees, reset by UTC day. Jupiter additionally applies its own rails. Neither control guarantees a maximum loss. `--exit` attempts a single sale of owned units only, with the same venue, mode, account and bar interval. The budget must match the current live policy. It still needs authority and executable prices. The local stop, expired research approval or a missing signal alone do not prevent a tracked reduction.
- **Recovery.** Each decision runs under an exclusive lock. The local SQLite events record the signal and a unique intent before submission. A receipt alone leaves the intent pending. Settlement requires matching terminal venue evidence. If a send times out, stop and check the venue. The next invocation reconciles the existing ID and returns without a new order, even with `--exit`. Check `units` and `exit_still_needed` after a reconciled fill. Any remaining units require a separate exit decision. A missing or contradictory result remains blocked, including after restart. Do not delete state, assume rejection, replace an identity or retry a submission manually. A rejected or interrupted pre-send attempt without conclusive evidence may need manual reconciliation. The watcher stops on errors except for the selected-market history gap in paper mode described above. A stopped process cannot monitor exits.

The authenticated Kraken path has synthetic contract tests only. Jupiter passed unsigned SOL-to-USDC simulation and an in-memory purchase with a test wallet. The USDC-to-SOL network diagnostic returned insufficient funds. There were no funded trades. New live use still needs prospective evidence, actual venue validation and separate approval.

### Reproduce

The first two commands verify or populate the pinned archive inputs. The offline check then reproduces 480 paths. The extended check reads public market data and verifies all 960 paths and the ten input hashes.

```sh
cd /Users/mitch/dev/solmargintrader
/Users/mitch/.venvs/solmargin-research/bin/python -B -m research.opportunities.kraken_data --fetch
/Users/mitch/.venvs/solmargin-research/bin/python -B -m research.opportunities.btc_filter --fetch
/Users/mitch/.venvs/solmargin-research/bin/python -B -m research.opportunities.sniper_replay --check
/Users/mitch/.venvs/solmargin-research/bin/python -B -m research.opportunities.sniper_replay --check --extend
/Users/mitch/.venvs/solmargintrader-docs/bin/python -B -m unittest discover -s /Users/mitch/dev/solmargintrader/research/tests -p 'test_sniper*.py'
```

### Venue references

https://docs.kraken.com/api-reference/trading/add-order

https://docs.kraken.com/exchange/guides/rest/authentication

https://dev.jup.ag/api-reference/swap/quote

https://dev.jup.ag/api-reference/swap/swap
