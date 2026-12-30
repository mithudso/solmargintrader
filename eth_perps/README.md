# Jupiter paper monitor

Service version 2.7.0 follows the three Jupiter JLP markets and discovers GUM and
1000x listings every five minutes. The same ticker can have different
contracts. The market name includes the venue. The December 22 check found
3 JLP, 13 GUM and 11 Classic 1000x markets, including non-crypto listings.

Run `python3 -B -m eth_perps.rotation tui` with Textual installed. Chrome
offers **Paper monitor** from Perps, 1000x and the toolbar. Both clients
share one local paper account. Closing either client leaves the service
running. The Chrome buttons need the SolTUI native host serving this checkout.

## Continuous forward tests

Open **Tests** in Chrome or press **T** in JupMonitor. **Forward** shows the
number of plans tracked, independent paper positions open and trades settled.
Each strategy shows closed trade count, realized paper net and, while a
fresh mark is available, the net if closed. These totals follow a strategy
on one listing across changes to its best settings. An open trade keeps the
entry plan, including signal exits and the original holding limit.

The local monitor runs one comparison per venue, contract, feed and strategy.
It uses the same quotes across comparisons. A strategy can enter on the first
fresh, eligible quote after its closed-bar test, even if its historical return
was negative. Rules with no usable plan cannot open. A closed listing can
still supply prices for existing holdings. A replacement listing starts its
own record. A settled rule waits for a new signal candle before reentry.

The service keeps running with Jupiter in the background, multiple tabs open
or all windows closed. Computer sleep and missing quotes can cause gaps.
Refreshes and restarts retain positions and results. Pausing **Paper Auto**
affects the shared account only. That account still has one position at a time
and chooses among historically profitable openings. Its balance and history
stay separate from the comparisons. Parallel tests have no funded controls.

## Compare paper tests

Press **C** on a strategy in **Tests** or **Opportunities**. In Chrome
0.71.0, choose **Tests** in the Perps or 1000x paper monitor and click
**Compare paper tests**. Both views show the last closed bar's shape,
volatility ratio and prior Bitcoin direction. **Matched** means the
current signal and filters agree. That paper test may already hold a
position or have used the candle. **Filtered** means a check failed or
lacked data. A stale quote removes the pick.

Each tested listing and strategy gets seven parallel paper records. A
fresh **Original** control starts with the experiments. Older forward
history stays in the main table. Historical comparisons start after 48
consecutive closes and use the same direction, entry rule and venue costs.
Skipping an entry can free a later one. A signal closes before the
simulated next open. A forward fill needs a fresh quote after the test.

| Paper test | Rule |
| --- | --- |
| Original | Keep the strategy's entry and exits. |
| Shape | Skip a trend, V or curved reversal facing against the trade. Ranges and compression pass. |
| Volatility | Require the population standard deviation of the last five log returns to be at most 1.5 times that of the preceding 20. A zero denominator gives no reading. |
| BTC lead | Require a BTC move in the trade direction ending a full bar before the signal close. Use Kraken daily, GUM hourly or Classic minute bars to match the strategy. BTC itself passes this check. |
| Consensus | Require any two of Shape, Volatility and BTC lead. A missing BTC bar casts no directional vote. |
| Adaptive | Select the highest historical net among Original, the three single filters, the three pairs, all three together and Consensus on this coin and strategy. Show the chosen filters. |
| Volatility exits | Keep the original entry. Multiply both stop and target distances by the volatility ratio clipped to 0.5–1.5 at entry. Keep the signal exits, holding limits and liquidation model. |

**Paper pick** ranks matching variants with positive backtest net by
settled forward net, then historical net. A variant without a closed
forward trade has zero realized dollars. Open P&L stays separate. The
ranking describes a signal and never places an order. It leaves Paper
Auto and funded plan selection unchanged. Adaptive's historical winner
was selected on those same observations. Its forward record measures
the changing selection rule. No backtest establishes future profit.

A comparison keeps its position, entry settings and results across
refreshes and restarts. The monitor retries a missing intraday BTC
history within 30 seconds while local comparisons continue. The native
bridge reads seven rows for the requested strategy in a single transaction.
It never adds experimental entries to the live strategy list.

## Find current openings

Press **O** in JupMonitor or select **Opportunities** in Chrome. This
table scans the full market list, including strategies other
than each coin's historical leader. Filters on Markets and Tests have
no effect here. A row needs a pattern on the latest tested closed bar,
at least one completed backtest trade and positive net after modeled costs.

**Ready** means the current market and the strategy's entry checks agree.
**Waiting** explains the missing condition, such as a breakout or updated
venue terms. **Stale** covers offline or missing observations,
quotes at least 12 seconds old and expired signal candles. A match alone
does not establish account eligibility or authorize a trade.

Within each group the highest score appears first, then the highest
historical net in USD. Score is the lower end of the 95% Wilson interval
for the fraction of profitable closed trades. A single win scores about
21%, while 15 wins in 20 trades score about 53%. Compare net and sample
size too. A dash means missing evidence. The tests use different time
periods and include overlapping patterns and rules chosen from past
results. Scores help order the list. They cannot estimate the chance of
winning the next trade.

In Chrome, select the coin to expand its rules and times. In the terminal,
move the highlight to inspect the match. Click **Start live trade** on
a ready row or press **V** in the terminal. The review identifies the
venue, strategy, direction, entry and exits. Check the collateral and
authorize the one real entry with **Confirm live trade** in Chrome.
The worker rechecks this opening on Jupiter and with the monitor. If the
signal is lost or its candle expires, this grant cannot enter on a later
candle. Exits continue for a confirmed position. Paper Auto is independent.
**T** takes a terminal match to Tests for a separate strategy review.

In **Tests**, highlight a strategy to see whether a signal can enter now.
An active signal can still be waiting for a fresh quote, another closed
candle or confirmation of a required breakout. Press **V** to review
the selection. The dialog shows conditions when it opened. Chrome checks
the plan again before you can authorize it. **Esc** cancels the review.
After **Y**, the terminal starts a new status check. **Esc** can still
cancel while that check is pending. If the selected
contract, leverage, position or plan changed, review the new details
before confirming again.

When a contract or price feed changes, the monitor discards the earlier
quotes and test results for that listing. Intraday replays skip entries
whose next opening candle is missing. Existing paper history stays intact.
The count of tested markets uses open listings. Closed and paused listings
stay visible for pricing and resume testing when the catalog reopens them.
Queued paper entries stay tied to the contract and feed accepted by the
service. A replacement listing needs a new request. Automatic entries
expire at the next candle boundary even if the quote is still fresh.

| Key | Action |
| --- | --- |
| M, arrows, / | Browse markets and filter the current table |
| O | Scan profitable patterns across all tracked markets |
| F | Sort and filter columns on Markets, Opportunities, Tests or Log |
| T or Enter | Inspect historical net, entries, exits and actual paper outcomes for the selected market |
| C | Compare seven paper tests on a highlighted strategy or opportunity |
| V or Start live trade | Review current openings for a market or the exact selected opportunity or test. |
| G | Search the most recent 80 events |
| A | Switch automatic paper entries on or off across all venues |
| U | Refresh the catalog and rerun tests on every market |
| L / S | Request a paper long or short on the selected market |
| X | Close the displayed paper position at a fresh mark |
| Y / N | Confirm or cancel a change |
| R / Q | Read the latest snapshot or quit the client |

Auto starts on for the paper observer and remembers explicit pauses across
restarts. Pause leaves the position, exits, tests and manual controls active.
The next automatic trade can follow a manual close if Auto is on. One
position can be open at a time. Requests expire after 30 seconds. Repeated
request IDs cannot create duplicate entries. The activity log records
acceptance and the separate result. An unavailable quote prevents a fill.
The paper service has no wallet, signing or funded order command.

## Sort and filter the monitor

In JupMonitor 2.6.1, hover over a column heading to see what it measures.
This also works in **Compare**. On a narrow screen, press **F** and hover
over a column name to see help for fields that do not fit in the table.

In terminal 2.5.0 and Chrome 0.70.1, click a heading to sort. Click again
to reverse. Numbers and dates start highest or newest first. Text starts
at A. Market sorts by coin, then venue. Missing values stay at the end.

In the terminal, press **F**, then use **Tab** to move between sort buttons
and filter fields. Press **Enter** in a field to apply or **Esc** to cancel.
In Chrome, choose **Filters** to show the fields. Use the **Sort** menu for
details such as paper net or entry rules, even on narrow screens.

To find profitable backtests with at least ten trades, enter `>0` for
**History** (**Backtest** in Chrome) and `>=10` for **Trades**. Add
`<0` for **Paper net** to see which of those strategies lost money in
closed paper trades. This compares the underlying amounts before rounding.
An absent open result stays unknown. Strategies with no closed paper trades
have zero realized net.

Text matches any part of a field regardless of case. Use `none` for markets
without a signal, `yes` or `no` for active strategies, or part of a UTC
timestamp in the log. A bare number means equal. Numeric fields also accept
`=`, `!=`, `<`, `<=`, `>` and `>=`.

Each table keeps its own view through refreshes until you close the client.
**Reset columns** (**Reset** in Chrome) restores the table's default order
and clears column filters. Search and venue stay as set. These controls
only affect the display. The service still evaluates all markets.

## Run one selected strategy live

In Chrome, open **Paper monitor**. In the **Live auto** panel at the top,
choose **Coin and venue**, choose **Strategy**, then click **Start live trade**.
The same button appears on each strategy result. The menus follow the
table filters. Switching markets, filtering out the strategy or receiving
a changed plan clears the selection.

In JupMonitor 2.7.0, highlight a market with a ready opening and choose
**V Start live trade**. Chrome Beta opens the review for that coin and
venue. If several openings qualify, choose one in Chrome. When none
qualify, **V Choose strategy** shows the tests instead.

To select an exact strategy, highlight it in Tests or Opportunities,
press **V** and confirm the review to open Chrome Beta. Set the terminal launcher's
`JUPMONITOR_EXTENSION_ID` to the ID of the installed extension. The link
identifies the market, strategy and tested plan. Opportunities also pin
the signal candle and direction. Opening the link never
authorizes an order.

Check direction, trigger, leverage, price stop, target, holding limit and
any lost-direction exit. Enter collateral, check the real-funds consent
box and choose **Confirm and start live auto**. Editing collateral clears consent.
For GUM, the extension checks the configured Perps account through its
[local API host](../docs/JUPITER-PERPS-PAPER.md#gum-order-api).
It signs locally only during an authorized session and checks both
the matching fill and position. Keep the monitor open through exit.
Its paper service has no access to the signer.

For website execution, the dedicated Jupiter tab must show one connected wallet, the correct
market and order form, and a complete Positions table. On either venue,
a long or short already open for the selected coin blocks entry. Other coins
can stay open. Perps allows open orders only when the full Positions table
identifies all of them as TP/SL orders on other coins.
The wallet may prompt for approval. Check the live status in the monitor.

Perps runs one session per coin, so you can start a second coin while the
first one is waiting, holding or in need of review. Buttons at the top of
**Live auto** choose the coin that the status and the **Stop** and **Review**
buttons refer to. An interrupted session blocks a new start only on its own
coin. Classic runs one session at a time. One coin cannot run on Perps and
Classic together.

The Chrome picker and order review show the selected strategy's current
entry check. Daily plans can enter at a fresh mark even after a move of
more than 1% from the signal close. A breakout plan must still clear its
20-day level. A regular strategy can wait for an eligible reading within
the session. A new bar may change the signal. Daily plans reviewed under
the previous price rule require a new review before entry. Positions already
open keep their original exit rules.

* A strategy defaults to one entry within 24 hours, including on an eligible
  closed bar. A new ranking cannot switch the selected trade. A changed
  plan before entry requires a new review. There is no profit cutoff for
  explicit selection. Rows without a tested plan show a disabled button.
* A 10× Perps strategy can also authorize 2–10 entries over 24 hours,
  7 days or 30 days. The cap is 10 USDC collateral per entry and
  100 USDC total per review. A later entry needs two flat readings after
  the automated close and a newly closed signal bar. A daily strategy
  must also leave its previous direction and signal again. Expiration
  stops new entries. An open position keeps its exit rules. Exit-only
  recovery cannot authorize unused entries.
* The GUM listings for BTC, ETH and SOL share Jupiter routes with JLP
  and cannot be targeted separately.
  Other contracts must meet current venue limits.
* Classic uses 5–10 USDC at 500×. At 10 USDC this is 5,000 USDC of
  exposure. Liquidation is possible during the 15-second exit lock.
* Keep the monitor and every Jupiter tab it opened until the exit. The
  browser watches the confirmed fill and automates exits. These are local
  checks and can miss prices. **Stop live automation** ends monitoring of the
  chosen coin and leaves positions open.
  Check Jupiter for pending orders, positions and wallet requests after
  interruption. Resolve them before clearing an interrupted session.
  Restarting cannot restore consent or retry an uncertain submission.
* With a confirmed Perps position and no request in flight, computer sleep,
  a frozen Jupiter tab, an outage or a disconnected wallet pauses the exits.
  They resume once the same wallet, coin, side, entry and quantity are read
  again. The next fresh price decides. Prices missed during the gap are not
  replayed. Without a position, or with an order in flight, the session ends.
  It also ends when the open Jupiter tab has no page to answer for a minute.
* **Exit due** means the page could not take a close yet. Nothing was sent.
  The next check tries again. Close the position on Jupiter if it stays.

**Review exits only** appears for interrupted, confirmed Perps
positions with an unchanged fixed exit plan and a verified opening record.
The status names the coin, side, quantity and entry. First check the connected
account, that position and any outstanding orders on Jupiter. If the position
is still open, confirm the original stop, target and holding deadline. Other
coins keep running meanwhile. A record
from before 0.70.1 also asks for the coin quantity. The extension checks the row
again on a new Jupiter tab. Wait for **Holding**. If the position is closed,
choose **Review interrupted session** to clear the record.

The dollar value moves with the mark, and hourly funding settles into the
collateral. Neither one changes the position's identity. A different quantity,
entry or side stops the watch. This review cannot place a new entry or
retry an uncertain close. Wallet approval may still be required at exit.

## Paper sizing and simulation

Paper collateral stays at or below $10. Perps model 10× and up to $100
exposure, with GUM quantities rounded down to the lot size. Classic 1000x
uses the venue minimum of 500× ($5,000 exposure), public close and marginal
win fees, payout cap and liquidation buffer. The first 15 seconds allow
liquidation but no voluntary exit. Manual Perps use a 3% price stop, 6%
target and 24-hour limit. Classic uses 0.1%, 0.2% and five minutes.
Gaps in observed prices can miss exits and liquidation.

The eight original markets retain the daily tests below. Additional GUM
listings use up to 320 hourly bars. Classic uses up to 720 minute bars.
Both test long and short directions for 5/20 moving averages, 20-bar
breakout, range reclaim and five-bar momentum. Each uses the respective
manual exit settings. The simulation enters at the next open, counts
completed trades only, skips gaps and gives liquidation and adverse
touches precedence. A first-minute Classic target requires the closing
price to reach it. Bar data cannot establish the order of intrabar moves.
Current venue costs model past trades. History lengths, exposure and trade
frequency differ, so a larger total need not imply a better future return.

The terminal polls every two seconds and a visible Chrome tab every four.
Use `python3 -B -m eth_perps.rotation desk` for the shared JSON snapshot.
Historical results come from replay. Forward results begin when the service
observes an eligible entry. No historical trade is backfilled into them.

## What the study compares

The daily study tests each of the 34 backtester registry entries, 127
TradingView studies, 27 Sniper entries including v2 and its BTC control,
eight Jupiter board families, five common workbench presets and the
original rotation breakout. ZEC has 68 additional workbench presets.
Unsupported Sniper rows remain visible with their missing inputs or cadence.
TradingView includes indicator proxies. The workbench and board use daily
adaptations of their rules. This comparison does not reproduce native
intraday, tick, multi-leg or spot inventory strategies. It uses the
direction of a target, standardizes sizing, and treats cash as flat.
The original breakout contributes its raw direction after warmup, including
its short oscillator test. Its old exit rules cannot suppress new trials.

The report displays equivalent daily paths once for the trial count and
retains their names for lookup. Five entry choices test a new direction
alone, a new direction with three votes, the first alignment with three or
four votes and a confirmed 20-day breakout. Votes come from EMA 9 versus 21,
the MACD 8/17/6 histogram, RSI 14 versus 50 and volume above its prior
20-day mean. Direction alone requires no additional confirmations. Each
entry tests these stop, target and time combinations
with and without closing at the first loss of the underlying signal.

| Stop | Target | Maximum days |
| ---: | ---: | ---: |
| 1.5% | 3% | 3 |
| 2% | 6% | 6 |
| 3% | 9% | 12 |
| 3% | 25.3% | 24 |
| 4% | 12% | 12 |
| 5% | 20% | 24 |

Signals use completed Kraken daily USD candles. Study 2.4.0 uses the next
opening price regardless of the gap from the close. Plans that require a
breakout skip the entry if it reversed. Opening gaps fill first. A stop wins a same-day dual
touch. An intraday exit incurs the full day's adverse carry. Each window
starts flat and counts only completed, nonoverlapping trades. Results
include estimated liquidation, fees, slippage, network costs, and adverse
carry from the captured venue terms. Actual historical Jupiter funding,
fills, margin schedules and liquidity are unknown. Current market rules
are scenarios. Stress uses 100 bp per fill plus 5 bp slippage and doubles
adverse carry. The replay ignores favorable funding in both scenarios.

## BTC, ETH and SOL daily results through December 20, 2026

**502 distinct strategies earned paper approval on the original three markets.** Each coin
had 1,815 completed UTC days starting January 1, 2022. Of 202 named rules
per coin, 184 had usable inputs. After grouping identical paths, the study
tested 11,040 settings on BTC, 10,980 on ETH and 11,040 on SOL. In the
interactive report choose **Original · BTC, ETH, SOL** to compare them.

These are the highest full-period net results in the tested grid.
Dollar totals sum closed trades at a fixed $100 exposure. Drawdown is
the largest decline in cumulative closed-trade profit. It can exceed
the $10 collateral per trade because every trade starts with a fresh stake.

| Coin and rule | Wins / trades | Net | Higher costs | Drawdown | Final 20% net | Final 20% higher costs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BTC long · Consecutive Up/Down | 22 / 57 | +$116.54 | −$4.58 | $26.13 | +$12.01 | −$9.49 |
| ETH short · Rotation breakout | 9 / 27 | +$156.23 | +$104.35 | $26.14 | +$48.38 | +$32.87 |
| SOL long · Price Oscillator | 23 / 61 | +$235.59 | +$108.71 | $32.21 | −$0.55 | −$16.54 |

The final 20% starts December 23, 2025. These leaders were selected using
all dates, including that window. Their later results describe where the
profit came from. All three leaders are approved for paper trading. A
current entry signal is required before the monitor can open a position.

### Entry and exit rules of the historical leaders

The December 20 study required the next UTC open to be within 1% of the
signal close. Current studies allow larger gaps and may rank different
plans. All three historical leaders used a 24-day limit. Stops and
targets refer to the underlying price.

- **BTC.** Three consecutive rising closes switch the rule to long. Enter
  when it first has at least three of the four confirmations above.
  Use a 3% stop and 25.3% target. Exit at the next open after three
  consecutive falling closes. Losing confirmations alone does not close it.
- **ETH.** Enter on a fresh close below the prior 20 days' lowest low if
  the next open remains below that low and the short oscillator agrees.
  At the signal close the seven-day simple moving average must be below
  the reference price. Use the 51-day average of the 50-day moving average
  as the reference when the close differs from it by more than 1%,
  otherwise use the close. The historical leader required no additional
  votes. Use a 3% stop above entry and a 25.3% target below. Ignore later
  signal loss.
- **SOL.** Enter on the first alignment of EMA 10 above EMA 21 and all
  four confirmations. Use a 5% stop and 20% target. Ignore later signal loss.

Holding the other settings fixed, switching the signal exit on or off
changed subsequent entry availability and total profit.

| Coin | Stops / targets / signal exits / timeouts of leader | Net with signal exit | Net without signal exit |
| --- | ---: | ---: | ---: |
| BTC | 28 / 4 / 21 / 4 | +$116.54 | +$84.97 |
| ETH | 18 / 8 / 0 / 1 | +$75.31 | +$156.23 |
| SOL | 37 / 22 / 0 / 2 | +$223.40 | +$235.59 |

## Approval across eight markets

Replaying the same 89,820 combinations from the December 21 capture
approved 1,356 distinct profitable paths. The remaining paths include
50 with zero or negative net and six without a completed trade.
Duplicate rules share the result of the first equivalent path. The 154
unavailable rows lack the inputs needed to produce a result.

| Coin | Distinct paths | Approved for paper |
| --- | ---: | ---: |
| BTC | 174 | 170 |
| ETH | 173 | 165 |
| SOL | 173 | 167 |
| ZEC | 208 | 201 |
| HYPE | 170 | 164 |
| NEAR | 172 | 166 |
| JUP | 171 | 157 |
| BNB | 171 | 166 |

The study used captured hourly borrowing of 0.14,
0.12 and 0.14 bp for BTC, ETH and SOL longs respectively and 0.05 bp for
shorts. The saved input SHA-256 was
`61a03715258b23662e2e74a6222569b4fe9bcf96b7b47c7c79789138564c6486`.

## How the monitor decides

1. For each strategy, take the settings with the highest total net profit
   after standard modeled costs on completed trades over the full history.
   Break ties by higher stressed net, then lower closed-trade drawdown.
   Approve the plan for paper trading whenever that total is positive.
   One completed trade can qualify. Keep identical paths together.
2. Report trade count, higher costs, profit without the two biggest wins,
   both chronological halves and the 60% / 20% / 20% breakdown for the
   same plan. None of those diagnostics can veto approval. Every period
   contributed to the choice of settings. The historical maximum can
   overstate future performance. Forward paper results are separate.
3. Keep testing even with a position open. Update daily studies every
   20 minutes, at the UTC boundary and on terms changes. Update intraday
   comparisons after each closed bar. Rank active profitable plans by
   historical net, breaking exact ties by descending venue and symbol.
   Recheck the selected contract, terms, quote age (12 seconds maximum)
   and available capacity. Daily rules recheck any required breakout.
   Markets missing data remain ineligible until they recover.
4. Save the chosen exit rules on entry. Check held marks each loop,
   using intervening JLP and Classic ticks where available. GUM can miss
   between-poll moves. A loss can consume all collateral. A signal exit
   can use only the held rule. After downtime compare every newly closed
   bar since entry and close on a fresh mark after a missed signal loss.
5. Commit the exit before comparing fresh marks. Wait for the next
   signal bar on that contract and never reuse a signal. An intraday review
   can enter at a different price than the replay's next open. Individual
   strategy totals cannot be combined into a portfolio return.

## Monitoring and reproduction

Use Python with NumPy and pandas and Node.js 22 or later. Run
`python3 -B -m eth_perps.suite OUTPUT` with a new private output
directory to capture public inputs and generate the JSON results and
interactive HTML table. Add `--replay INPUTS` with the previously captured
input document for a network-free rerun. This creates no orders or positions.

Run `python3 -B -m eth_perps.rotation report` for the last decision, open
position, net results and drawdown. Use `status` for JSON, `history` for the
append-only event and trade log, or `check` for a read-only daily preview.
Approved counts distinct profitable paths out of distinct historical paths.
The historical leaders section shows the full-period net and latest daily
signal. Select Paper approved or Approved with signal in the HTML report
to distinguish approval from a current entry opportunity.

GUM entries require funding data no older than five minutes. The forward
model estimates funding at UTC hour boundaries, applies the published
taker fee plus 5 bp slippage per fill and estimates liquidation from the
first maintenance tier. A funding gap keeps price exits active and suppresses
funding credits. Stress uses 100 bp per fill plus slippage, doubles funding
costs and gives no credit for favorable funding.

The rotation runs independently of the ETH-only TradingView chart. It needs
eight pinned Kraken 2026 Q3 daily histories and six peer series in the local
research cache. ADA, BCH, DOT, LINK, LTC and XRP are comparison inputs only.
Each update verifies the archive digest, seven days of overlapping public
prices and volume, and all later completed bars. Refresh the verified
archive before September 13, 2028 when the API window loses overlap.
For first installation, verify the previous observer is flat and stopped.
Use `python3 -B -m eth_perps.rotation init` once and then
`python3 -B -m eth_perps.rotation monitor`. Keep the ledger across restarts.
Do not run both observers together. For upgrades from 1.8.0 through 2.1.0, stop the old
process and start the new monitor against the same ledger without running
`init`. It keeps the open position, used signals, results and review history.

The original JLP study covered only BTC, ETH and SOL. In the April 29,
2025 through December 20, 2026 comparison, the control
strategy produced 23 BTC, 23 ETH and 29 SOL candidates. Applying the screen
using hourly borrow scenarios of 0.14, 0.12 and 0.14 bp respectively for
longs and 0.05 bp for shorts left one qualifying ETH short. It also cleared
the four confirmations using the following daily open as a price proxy and
assuming sufficient liquidity. It lost money. There was no historical
contest between two qualified candidates. Synthetic tests exercise that
choice, exit ordering and recovery. The ranking has no demonstrated edge.

## Original ETH paper study

Version 1.7.0 adds a separate, paper-only Jupiter JLP observer for ETH. It can
record **one long or one short** with **$10 collateral at 10×** ($100 exposure).
It never contacts a wallet or submits an order. A closed position stays closed
across restarts. There is no reset or live command. Keep the ledger for review.

### Signals and evidence

The private Pine strategy uses standard KRAKEN:ETHUSD daily bars as a price
proxy. Its strict defaults evaluate each direction separately on completed,
non-overlapping control trades. A candidate needs at least 20 prior results,
a positive mean after costs, a target above estimated costs, positive stressed
performance in both chronological halves and positive stressed performance after
removing the best two trades. The stressed mean must exceed 1.96 standard errors.
This screen is a research heuristic. It does not correct for all the strategies
tried, serial dependence or the choice of thresholds after seeing the data.

The replay through December 19, 2026 admitted one short on December 5–6.
The windows beginning April 29, 2022 and April 29, 2025 contain that same trade.
It lost $3.28 at modeled costs and $5.20 under stress. By the final observation
neither direction qualified. Unfiltered shorts were profitable under stress in
the later study but lost money in the 2018–2021 diagnostic. No independent
profitable holdout has been established.

TradingView's Tester uses a 0.22% commission each way for both directions and
rounds quantity to the chart step. It showed a $3.44 loss. The historical
comparison uses fixed $100 exposure, direction-specific costs, an assumed
hourly borrow rate and conservative conversion costs on long notional. Neither
calculation contains historical Jupiter execution prices.

### ETH-only forward model

* The observer checks the named TradingView Alert Log approximately every five
  seconds. It accepts one unambiguous, correctly directed order fill no older
  than 120 seconds and newer than initialization. A fresh ETH price must follow
  the signal, stay within 1% of it and have adequate liquidity on that side.
  The signal supplies no sizing or leverage.
* A 3% adverse move from the modeled fill, a 25.3% favorable move, a 24-day
  timeout, liquidation or a matching close ends the paper position. A pending
  close survives quote loss. The observer still checks local levels while the
  chart is unavailable. A gap through liquidation can consume all collateral.
* Public JLP pool terms and Jupiter's recent Pyth ETH ticks supply the forward
  estimate. The model charges 6 bp plus 1 bp linear impact per fill, assumes
  5 bp slippage and $0.01 network cost per leg, and converts long collateral
  and proceeds at 10 bp. Borrow accrues on full size at the observed hourly
  rate. There is no additional funding charge. Stress assumes 100 bp total
  venue fees per fill and twice the borrowing cost.
* The Pyth feed is a proxy for the venue oracle. The estimate can miss price
  moves, rate changes, keeper delays and execution failures. Polling gaps over
  30 seconds accumulate in `gap_s`. Open P&L and drawdown use modeled exit
  value. A paper stop cannot guarantee an exit price.
* While waiting, the observer records hypothetical round-trip costs on each
  side about every 20 minutes. These observations consume no entry. They confer
  no execution simulation credit. Both research and execution checks remain
  unsatisfied. Separate spot simulations give no credit for perpetuals.

### ETH-only operation

Keep the dedicated signed-in Chrome Beta chart open, with the strategy report
visible and the Alerts Log selected at the top. The expected title is
`Scalping Line | Jupiter ETH daily perps v1.7.0`. Use the order-fill message
from the script and the alert name `Jupiter ETH daily perps 1.7.0 | paper 10x`.
No webhook is needed. A sleeping Mac, hidden or stale log, disconnected chart
or missed fill can interrupt collection. Check the timestamp as well as the
status flags.

From the checkout, `python3 -B -m eth_perps status` reads the private ledger.
`python3 -B -m eth_perps check` reads the chart and fresh public quotes without
recording a trade. A new installation uses `init --layout LAYOUT_ID` once,
then `monitor`. Keep one monitor per ledger. Run the offline tests with
`python3 -B -W error::ResourceWarning -m unittest discover -s eth_perps -t .`.

## Venue references

- https://docs.kraken.com/exchange/guides/general/historical-data
- https://docs.jup.ag/user-docs/trade/perps/faq
- https://docs.jup.ag/user-docs/trade/perps/fees
- https://docs.jup.ag/user-docs/trade/perps/liquidation
- https://docs.jup.ag/user-docs/trade/perps/technical-reference
