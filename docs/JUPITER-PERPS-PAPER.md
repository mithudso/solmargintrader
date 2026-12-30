# Jupiter Perps paper panel and leverage replay

[Optional position news](POSITION-NEWS.md) can end a reviewed Perps session after a corroborated adverse event.

Extension 0.75.0 · GUM uses the order API by default. Changing the trade under review clears consent.

For multiple entries, open **Paper monitor**, select the Perps market and
strategy, then choose **Start live trade**. The default is one entry within
24 hours. Set **Max entries** to 2–10 to choose an **Entry window** of
24 hours, 7 days or 30 days. Check the total before confirming. The
10× monitor caps collateral at 10 USDC per entry and 100 USDC per review.
Fees and trading losses can add to the cost. Changing the amount, count
or window clears the checkbox. Existing sessions keep their original limits.

The first eligible signal can open a trade immediately. The next one
requires two flat account reads after the automated exit and a candle
that closed afterwards. A daily strategy must signal a new direction
period. The same uninterrupted trend cannot reopen a stopped trade.
The entry window never renews. Exits continue after the cutoff while the
monitor is running. An interrupted submission cannot retry automatically.
Exit-only recovery discards any unused entries.

On a narrow screen, review starts at the contract name. Check the new
details and tick the box again if you switch contracts. A delayed response
cannot reopen the review after you leave it.

On **Opportunities**, choose **Start live trade** beside a ready match.
The review is tied to the venue, coin, side, strategy, plan and signal bar.
**Confirm live trade** permits one entry with up to 10 USDC collateral.
The monitor checks the current signal again before submission. An expired
opening cannot roll into the next bar. Keep both tabs open for automated
exits. On the dashboard, each live profile, HYPE trial and comparison bot
also has a button for its own live strategy. The workbench's paper presets
have different rules. Its shortcut, the Jupiter coin page and Strategy
activity open live review for that coin. With several current openings,
choose a strategy and direction. If trading is unavailable, the window
shows the reason. A venue shortcut cannot authorize a future signal.

Choose **Strategy activity ↗** in the Perps workbench, the 10× dashboard
or the dedicated live banner. Markets without a workbench have a
standalone button. The new tab displays the live strategy even when you
inspect a different paper profile. Look for the current decision, the last
account check, the mark time and any applicable stop, target or time exit.
With live sessions on several coins, choose the coin at the top.
The newest decision changes appear first. The worker keeps up to 40 in
memory for the latest session of each coin. A restart clears the list, and an
interrupted checkpoint still requires checking Jupiter. The viewer sends no
heartbeats or orders. Keep the original session tabs open.

### Investigate a live request

If a previous attempt is unresolved, **Start live trade** brings its
session into view. Check the last attempt, Jupiter positions, open orders
and pending wallet requests. A missing confirmation leaves the outcome
unknown. Use **Review interrupted session** only after reconciling the
earlier attempt. Clearing a record leaves orders and positions unchanged.
For a website entry, any open orders must all match TP/SL badges or all
be verified limit closes on other coins.

Open **Strategy activity → Live order attempts**. An entry attempt uses
a slot as soon as the worker prepares an order. A definite refusal before
permission returns the slot. A click or success notice alone cannot
confirm a position. Paper Auto and its results remain separate.

| Observation | Meaning |
| --- | --- |
| Refused before permission | The extension did not authorize an order click. The log records the failed check. |
| Button click acknowledged | Jupiter's submit control was pressed. Check the following notices and position reads. |
| Wallet or order notice | Jupiter showed a prompt, cancellation, rejection, pending state or result. A notice is only a clue. |
| Simulation, slippage, funds or network error | A visible message matched one of those categories. The extension never retries on that basis. |
| Confirmed entry | A fresh, matching position was read on the dedicated tab. |
| Confirmed exit | Two clean reads at least a second apart showed the position was gone. |
| No confirmation in 90 seconds, missing reply or interruption | The result remains unknown. Automated exits can be off even if an order filled. |

Check the original Jupiter account's Positions, Open Orders and History
and any wallet requests before clearing a blocked record. In the original
monitor or dashboard, choose the coin and then **Review interrupted session**
if available. Clearing removes that coin's automation record. It cannot cancel
an order, close a position or resume trading. Records of other coins stay.

This separate local log retains the latest 20 attempts, plus the last order and
the last entry on every other coin, with up to 64 events each. It survives
worker restarts and recovery. A failed write is repeated while a live page is open. Times are UTC. It observes a limited
set of English notices on the dedicated Jupiter page for up to 90 seconds.
Unrelated page activity, changes to Jupiter's layout, a separate wallet
window or a lost connection can make the evidence incomplete. No raw notice
text, account labels, request contents or signatures are stored in the log.
An interrupted session from an earlier version has no retrospective log.

### Match patterns across markets

Open **Opportunities** from this viewer or the paper monitor to compare
active patterns across all venues. A matching historical setup can still
be waiting for the current price. Expand a row to check the condition,
exit rule and time. Paper and live automation retain their own controls.

The board shows the selected coin and strategy above the live controls.
Use **Change profile** to return to the selection. If a saved link points
to an unavailable market, choose an available market or open Paper monitor.
Slow status reads can finish while the board stays responsive to Stop.

With an open paper position, **Equity** includes estimated open profit or
loss. When the mark expires, the panel shows a dash for both estimates,
keeps realized results visible and waits for a fresh mark. The same
refresh restores fee information and the price-dependent paper controls.
The side label distinguishes an open short from a long preview.

**Close** acts on the paper position shown when you click. If another tab
has already replaced it, the new position stays open. Returning to the
board refreshes the controls immediately. A mark earlier than the last
account observation cannot price a new trade. When a candle is delayed,
the preceding Volty, Channel and Pivot signals expire. The position's own
stop loss and take profit still apply.

Open the [SOL JupUSD route](https://jup.ag/perps/long/JupUSD-SOL) with the unpacked SolMarginTrader extension. The floating **Perps paper** panel follows the market and side in the URL. It opens on the ETH, BTC, ZEC and HYPE routes too. The window can be dragged, resized or collapsed. Each market starts with $1,000 of virtual equity. Chrome restores the paper accounts from local IndexedDB.

Select **Fixed collateral** to keep the dollar margin constant as leverage changes. Select **Fixed notional** to keep the exposure constant and vary the margin. Take-profit and stop-loss are distances from entry in underlying price percent. A zero disables that level. The chart and preview show entry, estimated liquidation, take-profit and stop-loss. A stop at or beyond estimated liquidation displays a warning. The preview uses the currently selected side and full requested size. A strategy may open a smaller position based on its signal.

**Open paper** and **Close paper** use observed quotes. Select a strategy and use **Start strategy** to trade a new closed-bar signal or armed Volty level. Volty and the ZEC Channel, Pivot and SMA presets support **Long**, **Short** and **Long and short**. The two-sided choice holds one net position per market and can admit either direction. A one-sided choice keeps the opposite signal as an exit. Long-only presets supply long signals. The ZEC **Volty 10 × 1.5** preset matches the ungated five-minute rule in the [frozen direction study](../research/papers/results/zec_gum_25x_5m_directions.md).

**Open positions** lists the saved paper positions across all five markets. Choose **TP / SL and signals** to edit the position's price exits or add indicator exits. MACD can cross above or below its signal line. RSI can cross 30 or 60 in either configured direction. **Any rule** uses the first qualifying newly closed candle. **All on one candle** requires all chosen crosses on that candle. A price stop can fill at a worse sampled price after a gap. Liquidation takes priority. Managing a position does not arm orders on Jupiter.

The regular workbench needs at least one open panel. ZEC Auto and the independent Perps 10× portfolio can check positions in the background. Market changes and browser reloads preserve saved positions and rules. After a missed quote interval the engine pauses strategy entries and checks existing price exits on the next fresh mark. It cannot recover intervening marks or guarantee an indicator-triggered fill while all panels were closed.

The ZEC routes also show the standalone [ZEC Volty 25×
bot](JUPITER-ZEC-VOLTY.md). Its order evidence comes from a separate local GUM
owner. The paper controls have no effect on that owner.

The panel's **1s scalp** button opens the [1s scalp window](JUPITER-1000X-SCALP.md#on-the-jupiter-perps-page) for the market in view: a next-30-second read-out from one-second oracle bars and its Experiments tab. On HYPE and ZEC that window can also open a position and run a take profit and stop loss of its own; on SOL, ETH and BTC it is read-outs only.

## Perps 10× Auto and comparison bots

Open **10× Auto & bots** in a Perps panel or the extension popup. The dedicated
paper dashboard ranks 160 profiles across the five markets supported by the
extension. Use **Market**, **Indicator** and **Selected for** to compare candidates.
Click a row for the exact entry logic, protection, costs, liquidations and test
results. The profile stays at its original rank when filters change.

The separate [HYPE Auto](#hype-auto) section above the profiles can run a
HYPE strategy on its own, even if the shared portfolio is off.

**Start Auto + bots** starts one shared $2,500 paper portfolio and ten independent
$2,500 comparison books. Each position targets $250 of exposure, roughly $25 of
isolated collateral at 10×. GUM rounds quantities down to its lot size. Auto can
hold at most one position per eligible coin and two positions total. If more
setups compete, validation rank decides. A 5% drawdown from peak marked equity
halts new Auto entries for this run. The comparison bots keep observing.
**Pause portfolio entries** stops new entries for the shared portfolio and
the ten comparisons and preserves their exit checks. **Resume portfolio entries**
keeps the same balances, risk halt and trade counts. **Export JSON** saves the
profiles, run statistics, positions and up to 250 recent closed trades.

Under **Signals & paper bots**, choose Auto, comparison bots or open positions.
The filter updates both the position cards and the result rows. **Net P&L**
combines realized results and the estimated open result after modeled costs.
Check the mark age before relying on the total. The exit journal keeps the
whole account history within its 250-trade limit. Narrow screens show each
account and exit as a labeled set of values.

The worker reads public quotes and complete one-minute candles. It shares one
observation for all rules on a market and checks roughly twice a minute with
Chrome awake. A restart, paused account or closed panel cannot start a new trial.
Following startup, resume, a data issue or more than 75 seconds without a mark,
the first usable observation only manages exits and consumes any current signal.
A delayed alarm can miss a breakout or cross a stop at a worse price. Missing
indicator history blocks entries. A valid price can still trigger protective
exits. The dashboard flags estimates if a holding skips multiple GUM funding
boundaries. The portfolio has a separate ledger from ZEC Auto, Volty and the
manual workbench. It has no order submission capability.

A current worker heartbeat can coexist with a stale quote. **Waiting for mark**
means the worker needs a usable price for that market. The warning appears if
the mark was over 20 seconds old at the last poll, is now over 75 seconds old,
or is more than five seconds ahead. Open P&L can lag and a stop can be missed.
An absent mark after a poll also triggers a warning. A fresh quote clears it.
The worker checks the decision time before opening, including after a reversal.
A crossover expires one minute after the signal boundary. A delayed decision
can still close the old position without reopening on the expired signal.

On restore the worker checks open trade costs, collateral, liquidation price,
marked equity, entry flags and the retained exit history. It reconciles each
bot's totals against the journal when all its trades are available. Older
trades beyond the 250 most recent exits cannot be reconstructed from that
journal. An inconsistent checkpoint stops processing and preserves the ledger.

### HYPE Auto

Open **HYPE Auto · 10× paper** in the extension popup or the floating Perps
panel on either HYPE market page. The dashboard opens at **HYPE Auto** and
selects HYPE in the ranking. A HYPE profile also has **Set up HYPE Auto**.

1. Choose one of the 32 HYPE strategy profiles. The selector shows its original
   global rank and its indicator, interval and exit rule. Check the validation,
   later and stressed net results. No HYPE rule qualified for shared Auto.
2. Select **Start HYPE paper bot** for that rule. **Running** appears on a
   successful save. The first fresh check establishes the current signal state.
   Only a new qualifying signal can enter. A start never forces an immediate trade.
3. Keep Chrome awake. The background worker checks roughly every 30 seconds
   even after the dashboard closes. Each rule has its own $2,500 paper balance,
   one $250 exposure at 10×, approximately $25 of isolated collateral and a
   5% drawdown halt. The account uses HYPE GUM fees, lot rounding, carry and
   liquidation rules. Timing gaps can delay exits or miss triggers.
4. Choose an existing bot in the table to see its latest signal, position and
   results. **Pause HYPE entries** preserves exit management for an open
   position. **Resume HYPE entries** keeps the same history and waits for new
   signals. A drawdown halt survives pause and restart. **Export HYPE runs**
   saves the independent accounts and their recent paper trade journals.

A new HYPE dashboard shows the 15-minute EMA 9/21 pullback with a 3% target
and 1.5% stop as a starting example. Its earlier validation result was negative.
On return the page prioritizes a saved active or exit-only run. Selecting another
rule never starts or stops a bot. Each rule has a single saved account. Starting
a comparison rule here creates a separate trial and preserves its original
comparison history. Portfolio pause and start controls have no effect on these
independent runs.

HYPE Auto runs on paper. **Start live trade · HYPE** opens a separate real-money
review for the selected HYPE rule. Starting or pausing the paper bot has no
effect on a live session.

### Live auto on a selected profile

Once a position is confirmed, the worker can check price exits even if
fee or funding data cannot be read. It verifies the same JLP feed or GUM
contract. JLP checks recent samples in time order, so an observed crossing
can still trigger a close after a rebound. The fill price can differ from
the trigger. Neither missing samples nor a closed browser can be recovered
by this check. Every new entry still requires current market terms.

1. Open **Perps 10×** or use **live auto profiles ↗** in the floating Perps panel.
   The shortcut filters by the current coin. Select a strategy in the dashboard.
   The paper workbench has different presets and keeps its own settings.
2. Choose **Start live trade** in the header or on the profile. Check the coin,
   indicator, interval, exit rule and historical validation warning. The two
   replay results used $250 target exposure and cannot predict a fill. Browsing
   other profiles later cannot redirect a running session.
3. Enter USDC per entry and choose 1–10 entries. The default is one entry.
   The total requested collateral is limited to 100 USDC across all entries.
   A 10 USDC entry targets 100 USDC of exposure. Venue minimums, rounding and
   fees apply. You can lose the full collateral plus fees.
4. Check the execution method and authorization box and choose **Confirm live trade**.
   Keep the dashboard open and Chrome awake. Start with no position or
   open orders on the selected coin. The GUM API checks the configured
   trading account independently of any website wallet.

### GUM order API

The monitor and dashboard use the signed GUM order API for supported
Beta markets. The dashboard can explicitly select website execution for
that review. JLP uses a different contract and continues to require a
website review. An API failure cannot open a wallet tab or submit elsewhere.

Install the native host with the Python environment that has Oracle's signing
dependencies. Supply the extension ID, public owner, subaccount number and
absolute path to its existing private signer. Keep signing material outside
the repository. Run from the checkout root.

```sh
python -m oracle.install_perps_api --extension-id "$EXTENSION_ID" --owner "$GUM_OWNER" --subaccount "$GUM_SUBACCOUNT" --key-file "$SIGNER_PATH"
```

The default installation permits reads only. The installer targets Chrome
Beta unless given `--browser Chrome`. Adding `--reviewed-orders` permits
locally signed orders after a new live review. No session starts on install.
Use a dedicated GUM parent account with settled USDC. Never select another
bot's reserved account. The host cannot fund the account, change leverage
preferences, sign arbitrary transactions or withdraw funds. The extension
receives a binding identifier and a position summary. Keys stay local.

The host limits each isolated order to the reviewed collateral, targets at
most 10× exposure at planning time and reserves for taker fees and adverse
execution before rounding down to whole lots. The market order must fill
in full within 0.5% of the best quote or cancel. The host checks depth,
trading status, fees, limits, address and lot sizes before signing. The
worker must reauthorize both signing and submission. An exit can reduce
only a position tied to this session's recorded entry.

Native host 1.1.1 reads independent account views concurrently before
fetching a quote. Both the account checks and the quote must still be
fresh. Before signing an entry it can round down to fewer lots if the
updated quote requires it. It cannot increase quantity, widen the price
limit or add collateral. Existing clients 1.0.0 and 1.1.0 retain exits.
Multi-entry reviews still require matching terms and a settled exit.

Strategy activity records a fixed reason for a failed check. For temporary
data problems before submission permission, a running session can check
again within its original review. Every decision requires fresh data.
After permission, a missing reply allows only reconciliation. A delayed
close needs a settled receipt and two flat observations. After a monitoring
gap that confirmation ends the session even if it had unused entries.

The private journal records an intent before the POST. An acknowledgment
alone cannot establish a fill. The host checks matching history, transaction
amounts and positions. After a lost reply it only reads. An unresolved
intent blocks further sends until reconciled. Clearing browser state cannot
erase an unresolved native intent. An emergency stop ends monitoring and
leaves any position open. Browser stops and targets are local checks and
are unavailable while the browser is closed.

The official order contract is documented at
https://github.com/jupnet/gum-perp-sdk/blob/08bc398d78350a49ae047ecbdd3ffc6233c082d3/docs/REST_API.md

### Jupiter website route

Keep the Jupiter tab open with the market form and Positions table
visible. Watch for wallet approval prompts.

The strategy review and Jupiter Wallet's Auto Approve setting are separate.
With **Until locked**, expect a first signature for each enabled site and
wallet after a lock or browser restart. Eligible requests on those sites
can then run automatically, including requests outside this strategy.
Wallet limits and security checks can still prompt for individual trades.
See the wallet settings guide at
https://docs.jup.ag/user-docs/manage/extension-wallet/settings.md#auto-approve

**Where to connect.** Use the wallet button at the top right of the Jupiter
tab opened by **Start live trade**. For HYPE this is https://jup.ag/perps/long/USDC-HYPE

If that tab shows **Connect Wallet**, select the intended wallet there. If the
button already shows your account, leave it connected. The extension needs no
separate wallet login, recovery phrase or private key. It recognizes Jupiter's
compact address label beside the Jupiter Wallet icon. A short label elsewhere
on the page cannot authorize a session. An unreadable label or multiple visible
wallet buttons prevent entries. Check the account before starting. Without a
position the session stops if it loses the wallet after binding or if you open
the compact wallet menu. With a confirmed position both only pause the exits.
Keep the dedicated tab open.

**Starting** means the account checks are still running. **Waiting** means
the session is looking for a fresh signal. A long or short on the selected
coin stops startup. For example, you can start SOL with BTC open. The
session tracks and closes only its own SOL position.

**Open Orders** counts the whole Perps account. For example, if it shows
one order and ETH shows **View (1)** under **TP / SL**, BNB can start once
the complete Positions table confirms the match. Leave ETH protection in
place. A BNB order or any order the extension cannot account for blocks
BNB. The extension checks the counts again before entry and exit. It never
clicks a TP/SL control. The dedicated tab keeps the reason for a stop
visible. A fresh start requires a new review and confirmation.

A limit close does not create a TP/SL badge. If there are no badges,
the dedicated tab can briefly show **Open Orders** and return to
**Positions**. Every row must be an open, unfilled limit close on a
different coin and agree with its position and side. The extension
checks the list again before entry and exit. It never presses Cancel.
Mixed order types, duplicate rows, incomplete lists, and orders for
the selected coin still block trading.

The extension checks that it can identify every position and that any displayed
count matches the rows. On narrow screens Jupiter replaces the table with
cards and can hide the form. Keep the Jupiter tab in front during startup.
Live auto can move it to a maximized window if the view is too small.
If necessary it adjusts zoom once for the dedicated tab
and checks the account again. If cards persist, undock DevTools or widen
the Jupiter view to 1440 pixels.

Jupiter can poll several GUM trading accounts in the same tab. A 400
response for one of them does not establish that an order was rejected
or that no positions exist. Check the live status for the reason. Visible
account errors or an incomplete list prevent entry. A refusal before
the extension authorizes a click uses no entry. An uncertain submission
requires reconciliation and never triggers an automatic retry.

Each coin can run one session with a single profile. Sessions on different
coins run side by side, each in its own Jupiter tab. Keep all of those tabs
open. An interrupted session blocks a new start only on its own coin. A saved
record that names no readable coin blocks every start until you check Jupiter
and clear it in the Perps dashboard.

Only one Jupiter tab can be in front. A new entry waits while another coin has
an order that Jupiter has not confirmed. That takes 90 seconds at most, also
when the session of that order has ended. A due exit waits at most five seconds
for another coin's press and never for its confirmation. All sessions share the
wallet's free USDC. A session cannot open if the balance no longer covers its
entry.

The dashboard offers profiles on SOL, ETH, BTC, HYPE and ZEC. Each
market offers 32 rules on 10- or 15-minute bars. The worker needs 32 complete
bars and a fresh mark. It skips existing signals on startup and after data gaps.
A new signal can submit a real long or short market order. The session checks
the wallet label, open orders, positions, USDC balance, market terms, leverage
and displayed order quote. An abbreviated wallet label helps detect changes
but cannot prove account ownership. Keep other traders off this account.

An opposite signal closes the observed position. Profiles marked **3% / 1.5%**
also monitor a 3% favorable or 1.5% adverse price move from the listed entry.
**Signal** profiles have no fixed price stop. The browser monitors exits and
can miss a move or fill at a worse price. No protective orders rest at the
venue. A reversal requires two reads showing no position on that coin, a still-valid
signal and another authorized entry. Channel and ATR triggers must still be
crossed when reopening. A protective exit consumes the trigger observed at the
exit, even if the price retraces during confirmation. Older or duplicate quotes
cannot trigger a price exit. The banner displays the new-entry cutoff in UTC.
After 24 hours or the last entry, the session can only finish managing the
remaining position.

A venue request expires within 12 seconds. If a tab stops answering or a saved
order differs from the authorized one, check the position and any pending
request directly on Jupiter. The worker cannot infer settlement from a timeout.

Computer sleep, a frozen Jupiter tab, an outage or a disconnected wallet
pauses the exits of a confirmed position with no request in flight. They
resume after a read shows the same wallet, coin, side, entry and quantity. A
price from before the gap cannot trigger an exit, and prices missed during the
gap are not replayed. A redrawn wallet button counts as the same wallet only
while that exact position is listed beside the same address label and icon.
The same gap ends a session that is waiting for an entry or a confirmation.
A dedicated tab that stays open but has no Jupiter page to answer for a minute
has crashed or been navigated away. That ends the session and needs a review.

**Exit due** means the page refused a close before permission, for example
while it was redrawing. Nothing was sent. The next check tries again. Close
the position on Jupiter if the message stays. The dedicated tab comes to the
front for the first request. If you hide it, it returns at most every 30
seconds while the exit stays due. A position that disappears without a close
request ends the session after 30 seconds of empty reads.

**Stop live auto** ends entries and exit monitoring for one coin: the one
chosen at the top of the panel, or the one in that Jupiter tab. It leaves
positions, orders and wallet requests intact. A manual form edit or closing a
Jupiter tab also ends that coin's automation. Closing the monitor or dashboard
ends every session it started. A restart or the emergency stop ends all of
them. Inspect Jupiter immediately and manage any remaining exposure yourself. An uncertain
submission is never retried. After an interruption, reconcile positions,
orders and wallet requests before choosing **Clear after verification**.
Starting again requires fresh consent. Paper bots and the spot grid keep
their own settings. While the live status cannot be read, the dashboard offers
**Stop all live auto**, which ends every session that page started.

### Review a live trade

Select a profile and choose **Manual live trade** in the header or **Prepare live trade**
on the profile. Choose long or short and enter your USDC collateral. The entry
direction, size and acknowledgment start empty. A rank or a historical sizing
comparison never authorizes a trade. The ticket uses 10× leverage and accepts
up to 100 USDC, in cents. This is a local draft limit. Venue minimums also apply.

**Review 10× trade** reads Jupiter public market terms. Estimates use the
paper model for fees, impact, liquidation and one hour of carry. Actual costs,
price, leverage, available collateral and the order status must be checked on
Jupiter. A negative hourly cost indicates a modeled funding credit.
A change to the side or collateral invalidates the review. A quote expires
30 seconds after the mark at the latest. Review requires a recent quote,
matching market terms and support for 10× leverage. A reviewed draft can be
handed off only once. If the tab changes or the draft expires, review again.

Acknowledge manual management and choose **Continue to Jupiter** to open a new
tab for that side and market. Keep it in view. The extension checks the active
route, form, visible positions, order count and USDC availability. It can set
10× and the requested amount once on an empty Market form. An open order, an
existing position on that market, a changed form or an unreadable check can
block preparation. If stopped, inspect any partially changed fields and check
positions and orders before proceeding. There is no automatic retry.

**Long/Buy** or **Short/Sell** on the Jupiter page is the funded action and
may execute immediately. Check the live size, fees and liquidation price
before pressing it. Confirm the fill on Jupiter. If status is uncertain,
reconcile the wallet, orders and positions there before any new attempt.
Manage exits separately. The paper targets, 5% halt, alarms and stops have
no control over real funds. The manual ticket sends no click to a venue control
and stores only the time of the consumed review in Chrome session storage.

### Selection and results

The supported universe consists of BTC, ETH and SOL on JLP and HYPE and ZEC
on GUM. It represents the extension's market coverage, without a volume ranking.
Eight families span Price Channel, ATR breakout, SMA crossover, MACD, RSI
reversal, Bollinger reclaim, EMA trend pullback and range expansion. Each runs
at 10 and 15 minutes, with opposite-signal exits alone or a 3% take-profit and
1.5% stop in the underlying price. Both directions are allowed. Crosses expire
after one minute. Breakout levels can trigger once per side per interval.

Each 2026 UTC period starts flat. The 90-day capture has 648,000 one-minute
candles beginning September 21. Selection uses October 1 through November 18.
The last 32 closed bars seed each decision. For each market Auto admits the
highest-ranked rule with ten or more trades, zero liquidations and positive net
after removing its two largest wins in **both** validation cost cases. Rank
qualifiers first by the smaller trimmed profit divided by the larger drawdown,
with a $25 denominator floor. A negative numerator uses a fixed $25 denominator.
Break ties by smaller worst drawdown and then higher base profit, followed by
fixed grid order. The two highest ranks per market run as comparisons regardless
of eligibility. Selection reads no later-window scores.

| Market | Highest validation rank for that market | Auto | Validation net | Nov 19 – Dec 19 net | Later stress net |
| --- | --- | --- | ---: | ---: | ---: |
| ZEC | EMA trend pullback 15m with protection | Yes | $82.70 | $18.96 | $27.63 |
| HYPE | Bollinger reclaim 15m | No | $83.60 | −$31.60 | −$20.75 |
| SOL | RSI reversal 15m | No | $51.51 | −$87.37 | −$102.83 |
| ETH | Range expansion 15m | No | $30.70 | $35.58 | $24.10 |
| BTC | RSI reversal 15m | No | −$35.80 | −$121.45 | −$127.39 |

Only two profiles qualified, both on ZEC. Auto chose the 15-minute EMA 9
pullback in the direction of the EMA 9/21 trend with price protection. Its
later 139 exits included 48 wins, $27.03 in fees and a $0.21 net funding
credit. Removing the two biggest wins left $4.37. Maximum drawdown was
$62.97, versus $74.81 under stress. ETH's positive later result did not rescue
its failed validation. Prior studies examined parts of this history. Searching
many rules, using a single period and depending on a small number of wins limit
the inference. These are historical simulations. Future results can be negative.

The base simulation samples minute opens, charges 2 bps slippage and $0.01
per fill, and uses captured market terms. GUM charges 3.5 bps taker and uses
observed hourly funding. Empty GUM minutes accrue carry without tradable fills.
JLP applies 6 bps plus modeled linear impact. It estimates borrowing using
fixed, side-specific pool snapshots. Stress delays the signal by one minute,
charges 5 bps slippage and adds 1 bp of JLP impact. Higher stress net can
result from different fills. Historical highs and lows can trigger protection
inside a minute, with adverse exits first. The final mark includes exit costs
and continuous JLP borrow through the last minute, just before the next GUM
funding transfer. Forward execution uses sampled marks. The simulation cannot
capture order-book depth, latency or every historical fee change.

The [cross-study review](PROFIT-FACTORS.md) compares each profile with
other exposure schedules and its matched timing and exit settings. The
comparison table shows potential profit without a halt alongside a simulation
that stops new entries after the account breaches the 5% drawdown threshold.
The comparison does not change paper or manual sizing.

### Portfolio reproduction

The capture stays private. The offline verifier checks every stored result
against the original public observations, including capture identity.

```sh
node /Users/mitch/dev/solmargintrader/research/scripts/perps/portfolio-capture.mjs --check /Users/mitch/Downloads/Jupiter-10x-Portfolio-20261220/portfolio.json
node /Users/mitch/dev/solmargintrader/research/scripts/perps/portfolio-study.mjs --capture /Users/mitch/Downloads/Jupiter-10x-Portfolio-20261220/portfolio.json --check
node /Users/mitch/dev/solmargintrader/research/scripts/perps/portfolio-audit.mjs --capture /Users/mitch/Downloads/Jupiter-10x-Portfolio-20261220/portfolio.json
```

## ZEC Auto

Open https://jup.ag/perps/long/USDC-ZEC or https://jup.ag/perps/short/USDC-ZEC

**ZEC Auto · 10× paper** shows the current GUM mark between the two breakout levels.
Both routes share one paper account. The side in the URL does not change a running trial.
**On · Watching** means it is waiting for a breakout. A blank level has either
been used for this interval or is waiting for complete candles.

- **Start 10× paper** runs the 10-minute Price Channel by default. It led the later period in hindsight. The 15-minute alternative led validation. Both use the high and low of the last 20 complete bars after 21 bars of warm-up. A fresh mark reaching the upper level opens long, and the lower opens short. An opposite breakout closes the position and can reverse it. Each level is consumed once per interval. Liquidation and protective exits take priority.
- The new trial uses $250 **notional**, roughly $25 virtual collateral at 10×, with no fixed take-profit or stop-loss. It includes GUM taker fees, funding, 2 basis points of slippage per fill and $0.01 per fill. These are simulations. A separate **Start strategy** with a 10× ZEC Channel uses the settings in the form, including its direction and sizing.
- An already running 10× ZEC Channel retains its stake, side settings, exit rules, history and equity. **Pause entries** blocks new positions and reversals. It keeps checking an open position for exits. **Resume saved 10×** keeps the saved settings. **Close paper** ends the run and closes the position on a fresh mark. A new trial cannot replace a running strategy or an open position.

Chrome requests a check about every 30 seconds, even with the panel collapsed or closed. An open panel can observe more frequently. Both use one transaction per observation and discard stale or duplicate marks. The background check time is shown separately. Closing Chrome, sleeping the computer or missing a scheduled check can hide a crossing. There are no invented fills between observations.

An incomplete channel suspends entries. After an interruption longer than 75 seconds or a missing candle, the first usable mark can close a position but cannot create one. Wait for a later fresh mark and an unused level. The worker only reads public market data for qualifying running trials or a held position with exits enabled. It cannot submit orders.

## Indicators and learning

The chart shows its newest source minute in UTC. The muted forming candle updates as consecutive one-minute source candles close. The chart flags stale candles after two minutes. It refreshes when the tab comes back into view, and **Latest** returns the chart to the newest candles. Indicators use completed candles at the selected interval. The chart uses the 1000x calculations for EMA 9/21, MACD, RSI, Balance of Power, Volty, Parabolic SAR and confirmed ZigZag. Each market has a separate prospective closed-minute price learner for the six 1000x horizons. The learner waits for enough consecutive native bars and a fresh source mark. It resolves samples only from complete future closes after their forecast was issued. The separate 1000x high-frequency quote learner needs its own faster feed.

Paper entries capture the shared 1000x feature vector from contiguous completed one-minute candles. Each close writes the trade and updates the after-cost model once in the same IndexedDB transaction. Trade outcomes are separated by venue, market, side, strategy and candle interval. The panel shows sample counts and displays estimates when a model warms up. Forecasts do not authorize orders or override stops. **Export trades** downloads a JSON copy of the saved trade journal. The journal and open paper positions survive browser restarts in the same Chrome profile.

## Market and fee rules

| Portal market | Product | Leverage cap observed | Costs and liquidation |
| --- | --- | ---: | --- |
| SOL, ETH, BTC | Oracle-priced JLP Perps with JupUSD input routes | 250× | 6 bps base on open and close. Linear impact is the size divided by a step, rounded up to whole bps, so any trade pays at least 1 bp; the step is about $375,000 on SOL, $750,000 on ETH and $1.5M on BTC (November 2026). Additive impact is charged only when the asset's net long/short flow over about the last minute, every trader's included, is above its threshold ($1M on SOL, $500,000 on ETH, $750,000 on wBTC) and the trade adds to it; liquidations never pay it. Base, linear and additive fees together are capped at 100 bps, so price impact is at most 94 bps a side (the pool feed's `maxPriceImpactFeePercent`). Borrow accrues on position size at an hourly rate from a utilization curve: longs on the asset's custody, shorts on USDC's (the recorder's `perps-pool` read 0.0015%/h for SOL longs and 0.0008%/h for shorts on 2026-11-28 to 30). Liquidation uses 20 bps maintenance (size ÷ 500) plus the closing base and linear fees and accrued borrow, and takes all remaining collateral. |
| ZEC | GUM Beta, USDC collateral | 50× | 3.5 bps taker, 0.5 bps maker, 75 bps liquidation fee; no base, price impact or borrow fee. Hourly directional funding. First maintenance tier is 100 bps (positions to $10,000). A position is liquidated when its collateral with unrealized PnL no longer covers the maintenance margin plus the close's taker fee and the liquidation fee: about 18 bps from entry at 50×. What is left after the loss and fees is returned. |
| HYPE | GUM Beta, USDC collateral | 25× | Same observed GUM fees. First maintenance tier is 200 bps (to $25,000): about 118 bps from entry at 25×. |

JupUSD in the ZEC and HYPE URLs does not change their underlying product. The controls in this panel simulate exits on observed prices. GUM paper position sizes are restricted to the modeled first maintenance tier and market-order quantity and notional limits. Neither product model sends orders.

The panel reads current JLP base fee, impact cap and side-specific hourly borrow from the portal's public pool-info endpoint. The linear impact step follows the documented values for SOL, ETH and BTC (ETH and BTC were $1.5M and $2.4M before extension 0.48.0). JLP fees and liquidation can differ when price impact, conversion costs or pool settings change. GUM market terms and one-hour funding are read from the public markets and funding endpoints. Its chart shows trades and the paper engine observes the separate mark. The JLP chart and quotes use Jupiter Pyth. Source clocks and missing data pause automatic entries.

Sources

- https://docs.jup.ag/user-docs/trade/perps/fees
- https://docs.jup.ag/user-docs/trade/perps/liquidation
- https://docs.jup.ag/user-docs/trade/perps/beta-markets
- https://api.gum.ag/app/perps/markets

## ZEC strategy comparison

On https://jup.ag/perps/long/USDC-ZEC or https://jup.ag/perps/short/USDC-ZEC open **Compare strategies** in the Perps paper panel. Use the validation and hindsight buttons to inspect the two Channel setups, or change leverage, fill model and exits to compare all five rules. **Load paper settings** copies the selected taker setup into the idle paper form. Review the sizing, direction and exits before using **Start strategy**. Loading leaves the paper account stopped. It cannot change the Volty bot or place a Jupiter order.

**No setup cleared every check.** All 60 configurations at 50× lost money after costs in both periods and each experienced liquidation. The best later result at 50× was −1.82% with a resting limit simulation. The best taker result was −13.71%. A 50× taker position starts about 0.18% from modeled liquidation, so even a 0.3% stop can trigger too late.

### Results at equal exposure

The table shows taker trades with signal exits only. Each period starts flat with $1,000 and targets $250 of exposure per trade, rounded down to the venue lot. Leverage changes the isolated deposit, roughly $25 at 10× or $5 at 50×. Percentages measure changes in the whole account. The final column repeats the same signal rules at 50×.

| Strategy | 10× validation | 10× later test | 10× later without top two wins | 10× later exits | 10× later max drawdown | 50× later test |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Price Channel 15m | +12.99% | +9.05% | −2.70% | 89 | 6.18% | −80.14% |
| Price Channel 10m | +12.56% | +20.13% | +9.88% | 128 | 5.39% | −94.47% |
| Pivot Reversal 10m | +9.58% | +8.96% | +1.12% | 205 | 11.55% | −88.30% |
| Pivot Reversal 15m | +10.98% | +6.30% | −3.14% | 142 | 8.62% | −56.39% |
| SMA 9/18 15m | −0.77% | +7.15% | −1.76% | 183 | 5.03% | −23.29% |

The 15-minute Channel led validation. Removing its largest two later wins erased the gain. The 10-minute Channel stood out **after** inspecting both periods. Its later 128 exits included 51 wins, $24.91 in trading and network costs, a $0.23 net funding credit and zero modeled liquidations. At 5 bps of slippage it still gained 18.21% in the later period.

**Timing mattered.** A separate check delayed both Channel setups at 10× until the next traded minute opened. At 2 bps slippage, the 10-minute setup earned 4.11% and 14.33%. Removing the two biggest wins in each window changed those results to −1.68% and +4.10%. With both delay and 5 bps slippage the first figure after trimming fell to −4.94%. This hindsight result needs fresh forward paper data before any claim of repeatability.

### Signals and execution

- **Price Channel 20, 10m and 15m.** After 21 completed bars, use the latest 20 highs and lows as breakout stops. Reverse on the opposite stop.
- **Pivot Reversal 4/2, 10m and 15m.** A pivot must strictly exceed all four preceding highs and both subsequent highs, or fall below the corresponding lows. Wait for the two confirming closes. Enter one $0.01 tick beyond the pivot.
- **SMA 9/18, 15m.** Enter or reverse at the first minute open following a confirmed crossover. A cross expires if that minute has no trades.

Both directions share one position. The paper workbench allows either side or both. A blocked direction can still close an opposite position. The historical test used both sides. Signal-only exits have no fixed price stop or target. The three alternative take-profit and stop-loss pairs were 0.5%/0.1%, 0.5%/0.3% and 1.5%/0.8% of entry price. Each ran at 10×, 15×, 20×, 25× and 50×.

- **Taker and stress.** Charge 3.5 bps per side plus 2 or 5 bps slippage. Charge $0.01 per fill in every model. Apply signed historical hourly funding. Reserve 100 bps maintenance plus the closing taker fee and a 75 bps liquidation fee.
- **Maker entry.** Post a limit 2 bps inside the trigger, rounded away from the market to a tick. Require the next minute to open on the passive side and trade at least one tick through the limit. Skip gaps, empty minutes and newly closed signal bars. Charge 0.5 bps for filled entries. Exits take liquidity. Queue priority and available size are unknown.
- **Uncertain prices.** Trade candles approximate marks. Skip ambiguous double entries from flat unless the open identifies the first trigger. Prioritize protective gaps and resolve uncertain wick order adversely, including liquidation before a nearer intrabar stop. Empty minutes can accrue funding but cannot fill orders. Close residual positions at the boundary using the last print and applicable costs. Drawdown samples closes and exits. Subtracting the best two trades holds the other trades fixed and can show losses beyond initial equity.

### Data and selection

The 129,600 consecutive GUM minutes include 1,165 without trades. The 2,161 funding observations cover both endpoints. All dates are UTC in 2026. September 21–30 supplied history. October 1–November 18 was validation and November 19–December 19 was the later test. Each period used only completed signal bars, with prior history available for indicator warmup.

Rank eligible taker cases by validation return, then lower leverage, smaller drawdown and fixed grid order. Require at least ten closed trades, no refusals or liquidations and positive returns before and after subtracting the largest two wins. Apply the same checks to the later period and both periods at higher slippage. The delayed-fill diagnostic is separate from the 300 cases. These variants share price history and signals. Only a new period can test the hindsight pick independently.

To verify the packaged results from the repository root, capture public observations into a new private temporary directory. The check compares all results and a digest of the minutes, funding and modeled terms. Changes to historical prints or current market terms can prevent an exact match.

```sh
capture_dir="$(mktemp -d)"
node research/scripts/perps/zec-perps-capture.mjs --with-trades --start 2026-09-21T00:00:00Z --end 2026-12-20T00:00:00Z --output "$capture_dir/ZEC.json"
node research/scripts/perps/zec-tv-study.mjs --capture "$capture_dir/ZEC.json" --check
```

## Seven-day replay

The replay captured 10,080 contiguous one-minute candles per market from **November 11 01:10 to November 18 01:10 UTC, 2026**. It used the final 2,016 minutes, from **November 16 15:34 UTC**, as the held-out comparison. The previous 20% is also reported in the CSV. The first 60% provides signal history. The run has **3,894 configuration rows**, each with separate validation and test P&L.

The candidates include the ZEC five-minute mean, Z-score and Bollinger strategies, the SOL and ETH hourly Volty settings selected on the prior study's worst validation path, and all 62 positive unfiltered ZEC archive presets whose RSI/Z-score/Bollinger rules can be reproduced. Five headline strategies were transferred across all five markets. The other profitable rows in the earlier study use additional mechanisms this panel does not implement.

The ZEC ensemble retains the three thresholds and uses their mean to size a new paper entry. It holds that size until exit, so its perp replay does not reproduce the spot study's fractional rebalancing. Volty uses the previous closed bar's stop levels and reverses at the opposite stop. Minute bars that hit both entry stops from flat are skipped. The replay resolves other ambiguous prices adversely, and treats a gap through a stop using the next opening price. Current funding and borrow readings were frozen as scenarios. The replay includes 2 bps slippage and $0.01 network cost per side, JLP linear impact at the documented rate, zero additive impact, and no collateral conversion. Historical GUM trade candles are a proxy for mark and book paths. Intraminute order, fills, latency and historical net flow remain unobserved.

| Scenario on $1,000 paper equity | Higher leverage | Lower leverage or exit change |
| --- | --- | --- |
| SOL hourly Volty, $25 collateral, signal exits | 250× lost 30.00%, 12 liquidations in 12 exits | 50× lost 6.63%, zero liquidations in nine exits |
| ETH hourly Volty, $25 collateral, 1.5% TP and 0.8% SL | 250× lost 32.50%, 13 liquidations in 13 exits | 50× gained 3.47%, zero liquidations in nine exits |
| ZEC five-minute mean, $250 notional, 1.5% TP and 0.8% SL | 50× lost 1.32%, seven liquidations in seven exits | 25× gained 0.75%, zero liquidations in six exits |
| HYPE five-minute mean transfer, $250 notional, same brackets | 25× lost 0.05%, one liquidation in seven exits | 5× gained 0.14%, zero liquidations in seven exits |
| BTC hourly SOL Volty transfer, $25 collateral, signal exits | 250× lost 35.00%, 14 liquidations in 14 exits | 5× lost 0.06%, zero liquidations in seven exits |

At the tested $25 JLP margin and 250×, the modeled initial liquidation threshold was about **0.06% from the assumed entry price** before carry. A 0.8% stop could not protect that position. At 50× the same formula left roughly 1.66%. In ZEC at a fixed $250 notional, 25× widened the illustrative buffer from 0.18% to 2.22% while keeping gross exposure roughly the same after lot rounding. That is the most direct example of the wider safety margin. SOL and BTC still lost on the illustrated settings after liquidation disappeared. The comparisons overlap in time and often share signals, so total exits across presets are descriptive.

Read [the complete replay grid](../research/results/jupiter_perps_leverage_20261118.csv) for both sizing bases and three exit profiles. The tight profile uses 0.5% take-profit and 0.3% stop-loss. The wide profile uses 1.5% and 0.8%. Signal-only has no extra bracket. Validation and test results did not change the published prior strategy presets.

## Reproduce

Run from the repository root. Use a new output directory to capture data and `--offline` to replay an existing capture. The CLI issues public reads in acquisition mode. The input and result hashes are in the [companion receipt](../research/json/results/jupiter_perps_leverage_20261118_receipt.json). Reobserved funding or venue-candle revisions can change a fresh capture.

```sh
run_dir="$(mktemp -d)"
node research/scripts/perps/perps-sweep.mjs --output "$run_dir/capture" --end 2026-11-18T01:10:00Z
node research/scripts/perps/perps-sweep.mjs --offline --output "$run_dir/capture" --end 2026-11-18T01:10:00Z
```

## Funded execution requirements

The floating paper panel receives public data. Its paper ledger cannot establish
funded positions or settlements. A [live session](#live-auto-on-a-selected-profile)
reads the dedicated Jupiter tab and stops on an unresolved outcome. Verify
actual fills and settlement on Jupiter and in your wallet. Existing 1000x
controls and paper accounts keep their separate product bindings.
