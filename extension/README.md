# SolMarginTrader

A Chrome MV3 extension for the owner's Base and Solana money: **holdings, profit and loss, pool
discovery, backtests and strategy changes, swap quotes, and alerts** when a more profitable pool or
strategy appears. It also keeps an **experimental grid trading strategy on Jupiter (Solana)** with
hard risk rails, on its own tab, **dry-run by default** — it will not place an order until you
change the mode and type a confirmation. A historical report says the grid lagged buy-and-hold walk-forward on 9 of 9 coins;
that result has not been reverified. Version 0.3.0 moved it off the front page.

## Market-aware paper tests (0.71.0)

Open **Paper monitor** from either Jupiter panel. In **Tests**, choose
**Compare paper tests** on a tested strategy. Inspect the current
shape, volatility and lagged BTC direction, then compare historical
results, settled paper profit, open P&L and exits for seven variants.
The original control starts with the six experiments. Paper picks
have no order controls. The local monitor must run version 2.6 or later.

## Paper monitor columns (0.69.3)

Click a heading in Markets, Strategy results or Activity log to sort.
Click again to reverse. **Filters** combines per-column conditions with
the existing search and venue controls. Try `>=10` trades and `>0` backtest
net, then sort by **Paper net** to compare realized results.
**Reset** clears the column settings for that table. Filters stay in the
current tab and leave automatic trading and signal rankings unchanged.
Price updates leave unchanged strategy rows and the activity log in place.
Review becomes unavailable if the monitor goes offline. When it reconnects,
check the selected strategy for its current signal and any required breakout.
If a refresh is incomplete, the monitor keeps the last usable table and
disables actions until it reconnects. **Confirm** checks the current
paper terms again. **Cancel** still works during that check.

## Strategy activity and Opportunities (0.72.3)

On Jupiter Perps, select **Strategy activity ↗** to see live decisions.
The dashboard and the dedicated live banner also have this button.
The tab shows the running profile, the latest account and market checks,
exit levels and the last 40 decision changes available in the worker.
An inspected dashboard or workbench strategy appears separately under
paper activity. A browser or worker restart clears the decision history.
From Strategy activity, **Start live trade** opens the selected dashboard
profile for review. If you came from a Jupiter coin page, the shortcut
keeps that coin even when Activity is showing another running session.
The viewer cannot keep a session alive or replace the original tabs.

On a coin page, in the workbench or in Scalp, **Start live trade** opens
the review for that contract's current signal. If several strategies
qualify, select the direction and strategy you want. If none qualify,
the window explains why. A closed 1000x contract stays on 1000x even
when the same ticker has a Perps signal. Only **Confirm live trade**
authorizes one entry. Changing routes before confirmation dismisses the
previous review and resets consent. Check Live auto for the result.

If the same contract already has a session, its status and controls appear
directly. An interrupted attempt with zero confirmed entries can still have
reached Jupiter. Check positions, orders and outstanding wallet requests
before using **Review interrupted session**. Clearing a record cannot
cancel an order or close a position. A new trade needs fresh consent.

In **Paper monitor**, open **Opportunities** to scan Perps and 1000x
for active patterns with positive after-cost backtests. Expand a match
to see why it is ready, waiting or stale. Click **Start live trade** on a
ready row, verify the venue, rule, direction, size and exits, then authorize
**Confirm live trade**. That authorization expires with this opening. The
Markets table shows the first actionable strategy in the same ranking beside
each coin. The popup's **View opportunities** opens the full list. The default sort accounts for
sample size. Scores describe past wins and cannot predict a fill or profit.

## Position news (0.75.0)

[Monitor financial and crypto feeds](../docs/POSITION-NEWS.md) for adverse events
on existing Perps holdings. Enable paper Auto or include a full news exit
in a fresh live review. An exit ends that session after confirmation.

## Live auto (0.75.1)

**Running · Waiting for a signal** means the strategy is already checking
closed candles. Strategy activity shows the next close and both closes
against EMA 9 for a trend pullback. A live price crossing between closes
does not count. A past entry window can end while exits remain active.
Keep the original dashboard open. A worker timer checks for delayed tab
updates during an active session. It cannot restore a lost session.

GUM markets use the local API host by default. Check the collateral in
the configured GUM Perps account before confirming. A request stays on
that account and needs no connected Jupiter tab. See the
[GUM order setup](../docs/JUPITER-PERPS-PAPER.md#gum-order-api).
JLP markets use the separately labeled website route. There is no
automatic switch between the two.

Perps runs one live session per coin. An
interrupted trade blocks only its own coin. With more than one, buttons at the
top of **Live auto** choose the coin to watch, stop or review. Classic runs one
session at a time, and a coin cannot run on both at once.

**Strategy activity → Live order attempts** shows the latest 20 Perps
requests in this browser, plus the last ones on every other coin, including
attempted exits. Expand a row to see UTC timestamps and what the page reported. The monitor counts attempts
and confirmed entries separately. A press can use an entry before the
position appears. Only a matching position confirms an entry.

The local order log survives a worker restart and clearing a blocked
session. It cannot authorize orders or retry them. The browser stores
short event codes, times, market, rule, side and action. It does not
save notice text, wallet identifiers, signatures or balances in this log.
The observer can miss notices and cannot see inside a separate wallet
popup. An unknown outcome requires checking Jupiter and the wallet.

On the website route, a visible Jupiter dialog pauses trading. The session keeps checking
the account. Once the check succeeds, the banner clears the warning and
shows the current strategy result. A waiting session can still trade when
its signal arrives. **Stop live auto** ends automation for the chosen coin and
leaves positions and orders on Jupiter untouched.

Open **Paper monitor** and choose the coin, venue and strategy at the top.
**Start live trade** opens the review for this selection. The same button
appears on each strategy result. The menus follow the current filters.
The live picker and review show when an entry is waiting for a signal,
updated data or a breakout. Daily entries no longer wait for the mark to
return within 1% of the signal close. A daily plan reviewed under the old
rule needs a fresh review before entry.
The terminal opens this same review. Only an explicit
**Confirm and start live auto** in Chrome authorizes the chosen plan.
The default is one entry within 24 hours. For a Perps strategy, you can
choose **Max entries** from 2 to 10, then an **Entry window** of 24 hours,
7 days or 30 days. Each entry can use up to 10 USDC collateral, up to
100 USDC total per review. A new entry requires a confirmed exit and a
later closed candle. Daily strategies also need a new direction signal.
An expired window still allows the current trade to exit. The window
does not renew. One-off Opportunities and Classic keep a single entry.

Perps uses 10× and
Classic uses 500× with a 15-second exit lock. Both venues block an entry
if a long or short is already open on that coin. Positions in other coins
can stay open. Keep the monitor and its Jupiter
tabs open. Stopping automation leaves positions open. The
[monitor guide](../eth_perps/README.md#run-one-selected-strategy-live)
describes venue restrictions and recovery. Automated tests use simulated
orders. Wallet settings and security checks can still require a signature.

## Jupiter Perps paper window

The SOL, ETH, BTC, HYPE and ZEC Perps routes open a floating chart and paper
workbench. It shows 1000x indicators and candle forecasts, supports Volty entry
direction and managed exits, and saves paper positions, trade history and
learning in Chrome's local database. The [Perps guide](../docs/JUPITER-PERPS-PAPER.md)
covers the controls, separate JLP and GUM terms and replay evidence.

### Perps 10× (0.69.3)

**HYPE Auto · 10× paper** in the popup opens the
[HYPE controls](../docs/JUPITER-PERPS-PAPER.md#hype-auto). Select a rule,
then **Start HYPE paper bot**. Each rule has an independent paper account.
Pausing entries leaves exits active. No HYPE strategy met the shared Auto
criteria. The separate live review shows each rule's historical qualification.

Open **10× Auto & bots** from the Perps panel or the extension popup.
Inspect the ranked profiles before starting the paper portfolio and ten
independent bots. **Pause entries** preserves managed exits and **Resume entries**
keeps the ledger. Chrome must stay open to run the worker. The desk can close.
The [portfolio guide](../docs/JUPITER-PERPS-PAPER.md#perps-10-auto-and-comparison-bots)
covers the screening rule, replay assumptions, account limits and performance.
The strategy filter applies to both position cards and paper results. Net P&L
includes open positions marked after modeled costs. Check stale warnings before
comparing strategies. On narrow screens each row has its own field labels.
Review the [profit factors](../docs/PROFIT-FACTORS.md) and the four sizing rows
for each profile. **Manual live trade** opens a USDC draft for you to submit.

For [live auto](../docs/JUPITER-PERPS-PAPER.md#live-auto-on-a-selected-profile),
choose **Start live trade** directly on a profile, HYPE trial or bot row to review
10× long and short trades. Enter USDC per entry and a maximum entry count,
check the total and confirm. On GUM the selected route resets to API
when a new review starts. Changing the route clears consent.
On the website route, the new Jupiter tab uses the wallet shown in
its top-right button, including the compact Jupiter Wallet address. A connected
account needs no second login. A position on the selected coin stops startup.
Live auto checks the account-wide count against TP/SL badges on other coins.
When there are no badges, it can also verify open limit closes on other
positions in the dedicated tab's Open Orders list. Unexplained orders,
mixed lists and orders for the selected coin block entry.
Keep the Jupiter tab and dashboard open.
If Jupiter hides the table, the extension can move its dedicated tab into
a maximized window and adjust that tab's zoom during startup.
Stopping, reloading or losing the browser can leave
a funded position unmanaged. The banner shows the UTC cutoff for new entries.
Paper accounts stay separate.

### ZEC Auto · 10× paper (0.59.0)

On https://jup.ag/perps/long/USDC-ZEC the top card shows the saved strategy,
order size, mark, breakout levels and time since the last background check.
**Start 10× paper** uses $250 of exposure, about $25 of virtual collateral.
**Resume saved 10×** keeps the previous size. At 10×, $250 of collateral
instead gives about $2,500 of exposure. **Pause entries** leaves existing
positions under exit management. The [Auto guide](../docs/JUPITER-PERPS-PAPER.md#zec-auto)
explains the 30-second checks and what happens after an interruption.

### ZEC strategy comparison (0.57.0)

Use **Compare strategies** on either ZEC route to inspect Price Channel, Pivot
Reversal and SMA 9/18. Filter by leverage, fills and exits. **Load paper settings**
copies a taker case into the draft. It leaves **Start strategy** to you.
The [ZEC comparison](../docs/JUPITER-PERPS-PAPER.md#zec-strategy-comparison) shows why
the two leading Channel setups still need forward testing. Every 50× case lost
money in both periods. The separate Volty bot keeps its existing configuration.

## ZEC Volty 25× bot

Open the standalone **ZEC Volty 25×** section on either ZEC Perps route. It shows
the host heartbeat, current GUM mark and breakout levels, the latest signal decision,
and expandable history with skipped crossings, order receipts and confirmed fills. The
[operator guide](../docs/JUPITER-ZEC-VOLTY.md) covers observation, funded
activation and reading the trade evidence.

## Saved learning and disk backup (0.12.4)

Both browser Oracle learners retain per-coin, per-source and six-horizon models,
pending forecasts and results across chart changes and reloads. Saved counts stay
visible as historical when the feed is paused or stale. The native helper mirrors
complete checkpoints to private SQLite storage; the panel shows acknowledged disk
status and provides **Save now**. Browser learning continues if backup is unavailable.
See [storage, exact-identity recovery and limits](../docs/ORACLE-LEARNING-STORAGE.md).

## Profit forecasts in Sniper (0.58.0)

Open **1000x Scalp → Sniper** on BTC, ETH, SOL or ZEC. The paper panel
estimates the remaining move and time to the next extreme. It compares
following the current leg with trading against it. It can stay in cash.
The two independent session comparisons run even when the combined
policy stays flat. Reference quotes are optional. See the
[model and controls](../docs/JUPITER-1000X-SCALP.md) and
[paper results](../research/topics/methods/sniper-profit.md).

## Price swings in Sniper and Oracle (0.56.0)

Open **Sniper** in the 1000x Scalp window or look above **Live Oracle** in
the Jupiter indicator panel. Both use the same directional change rule on
the window’s fresh Pyth USD ticks. Each window starts from its own first
observation. The spot bar and chart interval controls do not resample these ticks.

The solid line joins confirmed highs and lows. The dashed line follows a
forming extreme. The progress bar shows how far price has reversed toward
confirmation. Choose 3, 5, 10 or 20 basis points per window. Changing the
threshold discards the prior turns. This advisory never fires Auto’s Swing
rule or a paper order. See the [swing guide](../docs/JUPITER-1000X-SCALP.md#price-swings).

## Live Oracle (0.12.2)

The Live Oracle estimates whether the price at each selected horizon will be
above, below or equal to its reference price. It shows UP, DOWN and FLAT
model estimates across six horizons after at least 30 seconds of fresh
observations. These estimates are uncalibrated; they are not a measured success
rate or a promise of profit.

For supported shared assets, an UP or DOWN estimate of at least 80% opens a
window. The panel shows its start, observed span and peak. For ended windows,
it also shows elapsed time to the end and whether 15 seconds were sustained.
The sustained label requires 15 seconds between qualifying observations. If sharing is unavailable, the browser can still show its local
estimates, but the shared window is unavailable. The separate minute-close
learner below uses a different UP versus NON-UP target.

### Windows, shared sessions and stored data

Jupiter panels in the same Chrome profile share the persistent learner state.
Different browser profiles learn independently. Live learning needs an open
Jupiter panel receiving the source; the TUI reads the shared relay. Closing all
panels stops new live estimates but keeps saved browser learning.

By default, native controls in either interface address one shared paper session.
Two TUI windows are views of that session, not independent traders: Start and
Stop affect the same paper position. Separately, the quote collector stores
normalized observations in hourly gzip files under a seven-day retention policy;
the browser does not contain the complete quote history.

When the paper-session helper cannot connect, Auto Long / Short shows the
underlying connection error and setup hint. Paper defaults load after the helper
answers; a connection failure does not mean a paper configuration is invalid.

## Streaming Oracle (0.10.0)

The existing 1000x window trains six independent prospective rolling price-direction
models for 1m/5m/10m/15m/20m/1h from one validated public minute stream. The chart
selector changes displayed detail only; every horizon continues learning through
chart-only loading or failure. Each fresh completed 1m cutoff may issue one
immutable forecast per horizon. UP means that horizon's later close exceeds its reference;
NON-UP includes both DOWN and exact FLAT. This target is separate from the
DD/UU candle-pattern context below. Overlapping targets are not independent.

A bounded L2 logistic candidate learns only after genuine completed outcomes.
Cold start serves a labeled fixed 0.5 baseline while shadow learning continues.
The compact panel distinguishes candidate, actually served and fixed-baseline
accuracy/Brier/log-loss metrics, recent and cumulative, plus trained/resolved,
pending, expired and flat counts. Probabilities are uncalibrated shadow estimates;
no improvement or profit is promised. Unknown outcomes never train the model.

The overview shows all six horizons with trained/resolved/pending counts, stored
served predictions, state and paired recent Brier metrics. Selected detail keeps
all three predictors' recent/cumulative accuracy, Brier and log-loss metrics.
Native IndexedDB commits each horizon's pending forecasts, weights and metrics atomically across
windows and reloads. State is isolated by market/source/horizon/feature version.
Genuine 0.9 ten-minute keys, weights, pending forecasts and metrics stay compatible.
New horizons begin prospectively without historical label training. There are 64
pending slots per model and 96 total partitions; capacity failures do not evict
evidence or stop healthy existing models. Hidden windows pause learning; the
same feed and collapse/route teardown apply. No wallet or trading permission
is added. See [target, update equations, bounds and research status](../docs/EXTENSION-STREAMING-ORACLE.md)
and the [exact approved execution prompt](../docs/EXTENSION-STREAMING-ORACLE-PROMPT.md).

## Jupiter 1000x indicator window (0.8.0)

On `https://jup.ag/1000x`, the extension adds a draggable, resizable floating
window with oracle candles, configurable ZigZag, Wilder RSI, Balance of Power,
Volty Expan Close, Parabolic SAR, EMA9/21 and MACD12/26/9. The same public Jupiter
Pyth source supplies history and one streaming subscription. The default chart
interval is 10m; 1m, 5m, 15m, 20m and 1h are also available.
Developing values and provisional ZigZag endpoints stay separate from completed
candle explanations. Stale quotes, gaps and partial history withhold signals.
Collapse or hide the window to stop its feed. Market navigation creates a fresh
session. Settings stay in local browser storage. No wallet connection is needed.

The reversal section always uses the previous two completed 10m candle bodies:
DD watches UP (long context); UU watches DOWN (short context). The developing
target stays separate and can change color. Flat or mixed pairs have no setup.
Four shape cards use 48 completed 5m/10m/15m/20m bars and restart after a gap.
The separate closed 1m momentum row matches the research EMA9/21, MACD12/26/9
and BOP SMA3 formulas, with 78 contiguous bars before a reading. The chart's
indicator table uses its selected interval and labels that distinction.

Heuristic alignment counts how many of EMA trend, MACD histogram and BOP agree
with the watched direction. It is not a probability. The DD/UU section has no compatible empirical pattern model or typed position
source: its empirical probability, model score, ROE and exit intent remain
unavailable. The separate streaming Oracle is not a DD/UU pattern probability. The window does not borrow UU probabilities
for DD or simulate a position from candle colors.

The chart and its forecasts remain analysis views. The separate **Auto Long / Short**
section controls the shared owner described below. Load or reload the unpacked
extension, then reload the portal tab. Its header identifies extension version 0.12.4.
See [design, formulas and verification](../docs/JUPITER-1000X-OVERLAY.md),
[optimized execution prompt](../docs/JUPITER-1000X-OVERLAY-PROMPT.md), and
[SDK create/close capabilities and remaining gates](../docs/JUPITER-1000X-SDK.md).

## Jupiter 1000x 1s scalp window, entries, exit guard, Auto, timeframes, paper payout, crowd watch and shapes (0.35.0)

The Indicators overlay on `https://jup.ag/1000x` has a **1s scalp** button. It
opens a separate window for that market: read-outs on the left, the order form
to the right of the chart. A dropdown at the top switches the watched coin.
Every tile, column title and control explains itself on hover, and every reading
shows its own running hit rate over the next 5 s to 5 min.

It reads the next 30 seconds from one-second oracle bars: sixteen trend readings
vote, and the window shows the vote, a 1s chart with the expected 30 second range
drawn ahead of price, a slope ladder (5s to 5m, with each slope's second
derivative, range, time since its last reversal and a running accuracy gauge)
and a score of its own calls. The grid needs about 80 seconds of live ticks to
warm up. In the study a one-sided grid was right about 53% of the time, which
the 1000x payout does not reward: treat it as a lean.

The call weighs each reading by how far its running 30 second hit rate is above
50%; a reading at or under 50% has no say. An **Experiments** tab keeps testing
380 settings of the readings (123 of them MACD pairings of fast, slow and signal
averages) at twelve intervals from 3 seconds to 5 minutes on the live ticks and
shows each one's hit rate. A tile takes the setting of its kind with the
highest hit rate once both have 20 minutes' worth of settled calls and it is a
point ahead, and then keeps it for 30 minutes; the earlier cautious rule and
"never" are a choice in the tab. The tab also runs an inverse-vote experiment all the time:
the call made with readings under 50% voting the other way, scored beside the
call in use. Results are kept per coin between windows. On the recording,
weighting gained about one point (54.4% against 53.3% for strong calls, within
one standard error); taking the highest hit rate gave 55.1% against 54.4%,
and inverse votes 54.6% on fewer seconds, both inside the error.

The **Perps paper** overlay on a Jupiter Perps market has the same **1s scalp**
button. On **HYPE and ZEC**, where Jupiter offers no take profit or stop loss,
the window opens a position with the page's own buttons (HALF or MAX, a leverage
preset, Long/Buy or Short/Sell) and runs the take profit and stop loss itself:
in Press Close mode it presses the position's own Quick close and answers the
page's confirmation. That protection lasts only while the window stays open,
and neither press has been exercised on the real page. On SOL, ETH and BTC the
window is read-outs only; those markets have Jupiter's own Add TP / SL.

A **Sound on / Muted** button in the window's header silences its alert tone,
the only sound any extension page makes. Alerts still show on screen and as
silent notifications.

It opens a position on request. One press of **Long** or **Short** sends the
order: there is no unlock and no second press, and the buttons are never greyed
out (0.24.0). A quarter, half or all
of the available funds press the page's own 25%, Half and Max buttons; three
quarters is typed from the page's Max. The window then presses the page's own
Long or Short button once, at the leverage the page shows or at its 500× or
1,000× preset if you choose one.

**Auto** (0.25.0; closing rules and timeframes 0.26.0) waits for the next strong call and opens the trade itself, in paper (pretend, nothing pressed) or live (the same press as Long or Short). A paper trade is timed like a real fill (0.27.0): it starts 5 s after the call, cannot close for 15 s after that (nothing inside that hold counts: a signal in it is dropped, not saved up for its end; after it, **After the hold, close on** offers two readings to compare: the call showing, or a new signal only), and its close lands 5 to 10 s after Close is pressed, each at the oracle price then; the figures are editable under **Paper timing**. Since 0.30.0 a paper trade is also paid after fees at a leverage from 1 to 1,000 (**Paper payout**: the 1000x page's own payout, or Perps fees and liquidation) and liquidated the moment the price passes its liquidation distance; two more closing rules (the second strong opposite call, and **take what you can get**: in profit after fees with the chosen slope no longer going its way), a cooldown from 0 to 600 s, **Swing** into the call that closed the trade, and a **Trades table** with CSV and clipboard export. Since 0.31.0 a **Crowd** meter reads the coin's ten best open 1000x positions (the page's Top uPnL list) every second (long or short, 500× or 1000×; kept with each trade and recorded by the market recorder), a **Very strong** line shows when the strong call, both short slopes, the chart's shape and the crowd all agree, a **Shapes** table reads the shape-aware detector over 5 to 60 seconds, and the timeframe offers 5, 10 and 60 seconds too. Since 0.32.0 a swing can be limited to a Very strong closing call and/or the chosen slope pointing the new way, and a **Turn** line marks a strong call that turns rather than extends a move, scored live. Since 0.33.0 an entry (by hand or live Auto) can be an exact dollar amount from $5, typed only into a dollar pay token and pressed only once the page shows it took it; the figure and the choice of $ are remembered. Since 0.34.0 the trades table logs hand trades as well as Auto ones, and fills in each live and hand trade's real result (exit fill, realized PnL after fees) from Jupiter's history, marked ✓. Since 0.41.0 a hand call keeps its own take profit and stop loss while Paper or live Auto runs: live Auto's trade is watched separately, with **Auto's levels** (its own take profit and stop loss in the Auto box, always pressing Close), and on 1000x a hand position no longer holds Auto back. Since 0.47.0 the call and its lines sit in the header to the right of the crowd meter, in three fixed one-line rows. Since 0.48.0 the estimated liquidation on the Perps page's ZEC and HYPE counts the fees as Jupiter does: the collateral, already less the open's 3.5 bp taker fee, must still cover the maintenance margin, the close's taker fee and the 0.75% liquidation fee, so 18 bp from entry on ZEC at 50× and 118 bp on HYPE at 25× (it showed 100 and 200 bp, the margin alone). The stop presets scale to it, and a stop loss inside it is refused with that reason. The Perps paper panel's linear impact step on ETH and BTC is $750,000 and $1.5M a basis point, as Jupiter's fee page gives it (it was $1.5M and $2.4M), and its additive impact field goes to 93 bp. Since 0.49.0 Live long and Live short work while no position is open: Jupiter now shows "Your Degen positions will appear here" in place of an empty positions table, which the window had read as "the positions table is not visible" and refused every entry; the page's own "Positions (0)" now counts as an empty list, and a press first shows the page's Positions tab if another one is showing. Since 0.46.0 each paper bot has **To Auto** (copies its settings into the Auto box), and the Order box is **Manual live trade** with **Live long** and **Live short**. Since 0.45.0 each paper bot opens (▸) to its settings in words, its backtest and its record in this window. Since 0.44.0 **Short only or long only?** (Paper bots box) runs the side backtest through SolTUI's native host (`scalp.sides`, `tools/scalp-sides.mjs`). Since 0.43.0 an update waits to load while a scalp window watches a live position, since loading it closes the window (the version badge says **update waiting**). Since 0.42.0 Paper plays Auto's levels exactly as live: a paper trade closes at Auto's take profit or stop loss on the first fresh quote past it (inside the hold, Close is pressed as the hold ends) and the close lands after the paper close delay. Since 0.39.0 the scalp window times every live and hand press to its fill (`src/1000x/fill-delay.js`) and offers the median as the paper open delay. Since 0.38.0 the scalp window has **Paper Blitz** (`src/1000x/blitz-paper.js`): 1000x's fixed-timer mode on paper, on the call or as a long and a short together in busy minutes. Since 0.37.0 the scalp window starts on the backtest's least bad strategy that 1000x can trade (strong entries, the next strong opposite call and take what you can get, a swing only into a Very strong call, 500× paper payout; it still loses, just least), and the 1000x paper payout takes only the 500× to 1,000× that 1000x offers. Since 0.36.1 the 1000x payout is checked against Jupiter's settlements (exact on 2,825 real positions; `tools/verify-1000x-payout.mjs`) and charges the win fee in brackets. Since 0.36.0 the **Paper bots** box runs up to twelve paper strategies side by side (`src/1000x/paper-bots.js`), six of them the backtest's closest candidates; none won. Since 0.35.0 Paper may run up to 10,000 trades, or for ever; Auto can enter on a Turn or a Very strong call only; and `tools/scalp-backtest.mjs` backtests every paper strategy with the window's own engine (none won; [the paper](../research/papers/SCALP-PAPER-BACKTEST.md)). It can close at the first reversal against the trade, at the next strong opposite call, or both (each is an On/Off radio pair; the first rule to fire closes it, as does a take profit or stop loss in Press Close mode). A **Timeframe** of 15, 20 or 30 seconds sets how far ahead the call looks and the length of the big-move timer. It is off in every new window, needs a real click, a stop loss or a closing rule, one trade at a time, and a trade cap, and it stops at the first thing it cannot explain. A **big-move timer** under the call counts down 30 seconds after a move of four times the usual noise and shows a 30 second window; it says when to look, not which way. See [the scalp guide](../docs/JUPITER-1000X-SCALP.md).

It adds a take profit and a stop loss, as basis points from entry or as prices,
with **No TP**, **No SL** and **No TP/SL**. A position opened from the window has
them armed from its real entry once it is listed. Alert only is the default; in
close mode the window asks the Jupiter tab to press that position's own Close
button when the oracle price reaches a level.

Jupiter builds every trade and the wallet signs it; the extension never signs
and never presses "Close all". A stale price, an ambiguous row, the wrong market
or mode, or an unreadable page is refused and reported. The guard stops when its
window closes. Neither an open nor a close has been exercised on the real page.

See [the window, its rails and its limits](../docs/JUPITER-1000X-SCALP.md) and
[the study](../research/papers/SCALP-1S-STUDY.md). Run `npm run e2e:scalp` for
the real-browser gate.

The **Paper bots** tab (0.54.0) shows closed trades, win rate, average
and total net, and each bot’s latest result. Choose **Trades** for its
history and filtered CSV. **Saved history** survives restarts. Choose
**This window** to isolate the current session. Bots start On. The six built-ins, custom bots and any
added Sniper rules resume when you reopen Scalp unless you switched them
off for that market. Keep the window open to collect trades. Closed trades
persist across restarts. Open simulations and session tallies reset.

**Sniper** appears only in Jupiter 1000x Scalp. Open the tab to read 25
research rules through SolTUI. Choose **Add bot** on a supported reading to
start it. Choose **On · View** to find its row under **Paper bots**. The
filter admits a new strong up call only while the latest closed spot bar
says Long. It never arms Auto, changes a live setting or presses a page button.

## Market recorder

`tools/market-recorder.mjs` is a separate, long-running program, not part of the
loaded extension. It records every Jupiter 1000x and Perps market, with Coinbase's
order book and trades for the same coins, to one folder per coin as hourly JSON
lines files:

```bash
node tools/market-recorder.mjs --out /Volumes/dasdata/CoinTradingData
```

It reads public data only: no wallet, no key, no order. It refuses to start when
the output folder is missing, never writes anywhere else, and exits when the disk
goes away so a supervisor can start it again. `tools/market-recorder-fill.mjs`
fills gaps in that recording from a second machine's short-lived copy
(`--keep-hours`) and compares the two. See
[what it records, its files and its failure behaviour](../docs/MARKET-RECORDER.md).

## Shared automatic paper trading (0.11.0)

**Start Paper** runs the selected BTC/ZEC 10x or 1000x observed-price model through
one durable owner shared with the Oracle TUI. It freezes an entry, target, stop,
liquidation boundary and modeled execution costs. Start chooses Long or Short
within 15 minutes when fresh execution observations are available. Missing or
invalid observations cause a visible failure. Stop prevents new entries and
continues managing an open position. Closing the panel leaves the owner running.
Paper results include observed liquidation touches as failures and retain unknown
outcomes when continuity is lost. They do not establish actual venue fills.

Version 0.12.4 displays saved per-coin learning and disk status. The compatible
BTC/ZEC models and resolved samples persist in the private shared owner's local
SQLite journal across settings changes, coin switches and helper restarts. The
10x and 1000x models remain separate. Remembered model samples do not qualify a
new policy for increased exposure. An older or unavailable helper reports that
limitation instead of showing a new empty model as a successful save. See
[storage and migration](../docs/ORACLE-AUTO-TRADING.md#learning-confidence-and-bounded-exposure).

**Start Live** checks explicit collateral/session-loss limits and backend
readiness. Automatic live opening remains unavailable: the 10x path lacks verified
position/fill/net-settlement binding; the 1000x path lacks verified close, queue and
payout handling. A high directional score does not override these requirements.
The optional private advice setting defaults off. No key goes into browser storage.
See [controls, execution assumptions and live blockers](../docs/ORACLE-AUTO-TRADING.md).

## Signal Desk workspace (0.6.3)

The full dashboard opens a focused **Live signals**, **Backtesting**, **Forward testing**, or
**Bot monitor** workspace. The popup shows a automatically refreshed signal/process glance and four
shortcuts. Unavailable predictions request paper recovery automatically. The interface uses recorded/native-host data; it contains no demonstration values.
The persistent right monitor keeps voting, Council/grid status, separate paper P&L and covered wallet
actions visible across sections. **Start / resume paper bots** coordinates historical/forward tests,
the existing grid session, paper Council and validated optimization in one action. It preserves active
work and does not arm live orders. Hover voting strategies for saved-rule explanations; select up to
two saved strategy charts. **Follow stream** defaults checked. The popup can pin a live window above
other windows through Document Picture-in-Picture; a cold helper requires its own Pin click.
All tools, experiments, wallets/orders, settings, legacy wallet views and document editing remain
reachable. Archived liquidity mutators are discoverable but disabled, including in expert forms.

Backtesting retains completed/partial sweep snapshots with the actual loaded-data hash, strategy
parameters, code revision, CPCV geometry and cost assumptions. Saved comparisons check compatibility.
**Stage paper trial** stores a draft; **Review pinned paper setup** fills the existing prepare form.
The backend verifies the snapshot and pins its one strategy and full cost scenario. Preparing starts
no worker; **Start prepared checks** is a separate explicit action. Changing code or overriding a
pinned asset/cost is refused. Unsupported wrapper translations are refused rather than approximated.

SolTUI strategy predictions keep their ten-second read cadence and immutable observed score tape.
Accuracy/sample floors and paper confidence remain separate. The bot monitor shows session and
detached lifetimes, liveness and output freshness independently. Search filters tool descriptions
locally; every backend docs.search remains a deliberate resource-disclosed operation.

View asset, last workspace, density, up to twelve run snapshots, comparison choices and a staged
draft persist in local browser storage. New historical sweeps use saved backend research settings,
which are clearly labeled separately from the view asset. Additional drawdown/equity/benchmark
figures remain unavailable until a typed backend result supplies them. No browser permissions,
CSP, engine defaults, trading rails or forecast code hashes were changed.

See [Signal Desk workflows](../docs/SIGNAL-DESK.md) and
[bridge lifecycle and verification](../docs/EXTENSION-TUI-PARITY.md).

**Council** in Bot monitor aggregates eligible current strategy votes and manages
a persistent paper position. Strong Buy opens long; Sell exits; optional shorts
mirror this. Leverage is opt-in. See [Council rules and fill assumptions](../docs/COUNCIL.md).

Manual Jupiter previews remain unsigned, and submission refuses before key loading/signing
until independent V2 economic verification exists. Coinbase previews retain their separate confirmed
submission flow. Catalogued document saves require the original exact-byte revision and preserve
drafts on conflict.

## Existing market views

| Tab | Source | Label it carries |
| --- | --- | --- |
| Overview | The stored alert scan, then a live holdings read | — |
| Holdings | Base: JSON-RPC `eth_getBalance` + ERC-20 `balanceOf` in one batch (chain id checked, 8453), prices from DefiLlama. Solana: Jupiter's holdings read (`lite-api.jup.ag/ultra/v1/holdings`), Solana RPC as fallback, prices from Jupiter Price v3. LP positions from the aero-lp daemon via soltui `liquidity.data` | `live`, `partial`, `failed` per chain |
| Profit & loss | soltui `pnl.summary` / `pnl.series`; simulated and real sections are never summed | `real money` / `simulated` |
| Discover pools | Aero scout (`liquidity.data`: modelled net APR from measured fee growth and gauge share) first; DefiLlama yields (`yields.llama.fi/pools`) second | `modelled` / `quoted` |
| Backtest & strategies | soltui `top5.list`, `roster.*`, `backtest.run`, `strategies.history`, `signals.*` | `backtest` |
| Swap | Solana: Jupiter Metis quote. Base: Aero Slipstream pools read on chain (exact CL math inside the active tick range; refused past it) | quote only — you sign on jup.ag or aerodrome.finance |
| Alerts | `scanAlerts` (periodic alarm, default hourly): a scouted pool beating a position or idle Base stablecoins above its break-even deposit, a new Top 5 leader or one beating the active strategy, quoted pool leads | `modelled` → worth acting on (only when the scout is under 48 h old, backtest-positive, medium/high confidence and unflagged), `backtest` → review, `quoted` → lead (no notification unless asked) |
| Grid | Unchanged engine, rails and journal | `experimental` |

**Swaps are quote-only.** The extension builds and signs no swap transaction; the bundled signer has
no semantic transaction verifier (Stele KNOW-837). **Quoted APYs never raise an "act" alert**:
`liquidity/CLAUDE.md` forbids treating a quoted APR as income (Stele KNOW-838). The public Solana RPC
answers HTTP 403 to any request carrying a `chrome-extension://` Origin, which is why Solana balances
come from Jupiter's holdings read in the browser; the CLI and API fall back to RPC when Jupiter fails.

**Live signing gate:** the bundled signer does not yet verify the economic intent of
remote-crafted deposit/withdrawal transactions. Trigger live writes therefore refuse
automatic signing, even with a session key and live confirmation. Dry-run works. A trusted
semantic-verification bridge and validated live fixtures are required before enabling
those writes; see `../docs/jupiter-trigger-contract.md`.

> **Not financial advice.** Grid trading is a short-volatility strategy: it makes money in a
> range and loses money in a trend. Any leveraged position can be liquidated. In the included dry
> run, a simulated 24% drawdown leaves the grid **−$8.62 on $48 of deployed capital** with four
> open lots and no closed round trips — that is what a grid does in a one-way move. Trade only
> capital you can lose entirely.

---

## Two findings that changed the design

**1. The downloaded site copy does not contain Jupiter's code.**
`../jup.ag/` is a 16-file rendered-HTML dump (~42 MB) from the "Website Downloader" extension.
It has **zero `.js` bundles** — it references `https://jup.ag/assets/index-*.js` and friends, but
never downloaded them. So the premise "should have all of the code it runs" does not hold.

What it *was* good for: confirming the intended venue (the saved root page is
`jup.ag/perps/long/SOL-SOL.html`), extracting real token mints (SOL, USDC, USDT, JUP, jupSOL,
jupUSD), and showing the site bundles `vendor-anchor-*.js` — a hint that on-chain interaction is
built client-side with Anchor rather than driven by a REST API.

**2. Jupiter Perps has no public REST write API.**
Jupiter's own docs, checked live on 2026-08-04:

> **WARNING** — The Perps API is still a **work in progress**, stay tuned!

with a pointer to Anchor IDL parsing of the perps program. Opening or closing a leveraged position
therefore requires building Anchor instructions and going through the keeper request/fulfil flow —
not something to ship inside a service worker on a first pass.

The grid's intended venue is the **Trigger V2 API**, which returns signable transactions over
HTTP. Trigger live writes remain blocked pending independent transaction verification. A grid is a ladder of resting limit orders, which is precisely what Trigger is for. It also
keeps pending orders **off-chain**, so your ladder is not a public roadmap for front-runners — a
real advantage over the V1 on-chain PDA model.

Both venues sit behind one `VenueAdapter` interface, so Perps drops in when its API ships.

---

## Install

```bash
cd ~/dev/solmargintrader/extension
npm test              # unit and parity tests; no dependencies to install
node tools/dryrun.js  # end-to-end tick against the live SOL price
```

Then load it in Chrome:

1. `chrome://extensions` → enable **Developer mode**
2. **Load unpacked** → select `~/dev/solmargintrader/extension`
3. Open the extension → **Dashboard & settings** → set your grid, then **Save**

Chrome 137+ is recommended: full-auto signing uses WebCrypto Ed25519, which landed in 137.
Everything else works from Chrome 120.

**Did a reload pick up the new code?** The popup header and the dashboard title show the
loaded manifest version. Every change to `src/` or `manifest.json` bumps it, in
`manifest.json` and `package.json` together; CI fails a pull request that changes either
without a bump, and `test/version.test.js` keeps the two fields equal. The SolTUI console
is the primary dashboard workspace (popup → **Full workspace**).

If a Jupiter panel disconnects after an update, check any open positions directly on
Jupiter. The old Scalp window has stopped monitoring. Once it is safe to refresh,
reload the affected Jupiter tab and reopen Scalp. Saved paper bot choices survive
an update. Live Auto and local trade guards require fresh authorization.

If GUM reads remain blocked in a fresh panel, check the extension's Chrome site
access for `api.gum.ag`. The extension checks access before requesting market data.
When a scheduled check cannot reach GUM or the SolTUI host, the extension logs a
`background-deferred` event with the reason. The next scheduled check can recover.

---

## Modes, and what each one can actually do

| Mode | Current order behavior | Intended signing | Unattended design |
|---|---|---|---|
| `dry-run` *(default)* | Simulated fills; no orders | Never signs | Yes |
| `semi-auto` | Trigger live writes blocked pending independent transaction verification | Approval for every signature | No |
| `full-auto` | Trigger live writes blocked pending independent transaction verification | Dedicated session key | Yes |

**Why three modes and not one:** an injected browser wallet (Phantom et al.) cannot produce a
silent signature, and `window.solana` does not exist in a service worker at all. "Unattended bot"
and "wallet popup per trade" are mutually exclusive. A single "live" mode would have to quietly
pick one, so both are named instead.

`dry-run` is not a mock: it uses the real price feed, the real grid engine, the real risk rails and
the real journal. Only the fills are simulated, and they are simulated **pessimistically** — every
rung fills at its trigger price moved against you by the full slippage allowance, because an
optimistic simulator makes a losing grid look profitable.

---

## Key custody

`full-auto` is the only mode where a key exists in the browser. The rules it follows:

- Use a **dedicated keypair** holding only grid working capital. Never your main wallet.
- At rest the 32-byte seed is **AES-GCM** encrypted under a passphrase-derived key
  (**PBKDF2-SHA256, 600,000 iterations**), with a fresh 16-byte salt and 12-byte IV per
  encryption. Same plaintext never produces the same ciphertext — there is a test for that.
- It is stored in `chrome.storage.local` **only**. Never `.sync`, which would upload it to Google.
- The decrypted seed exists only inside a signing call, is never logged, never stringified, and
  never crosses a message boundary.
- A wrong passphrase fails closed and does not distinguish "wrong passphrase" from "tampered
  record".
- The Jupiter API key gets the same `.local`-only treatment and is cleared from the DOM after save.

One custody fact you should know and cannot change: Trigger V2 deposits go into a **Privy-managed
custodial vault**, one per wallet. Funds for resting orders sit there, not in your wallet. Getting
them back from an unfilled order is a two-step cancel-and-withdraw.

---

## Risk rails

All enforced in `src/core/risk.js` as a gate every order must pass. A rail that lives only in a
README is not a rail.

| Rail | Default | What it stops |
|---|---|---|
| `killSwitch` | off | Latching hard stop; a stray "arm" cannot resume trading |
| `maxTotalNotionalUsd` | 500 | Total capital at risk across all rungs |
| `maxNotionalPerOrderUsd` | 100 | One fat-fingered rung |
| `maxConcurrentOrders` | 12 | Ladder sprawl |
| `maxLeverage` | 1 | Leverage creep |
| `dailyLossLimitUsd` | 50 | Halts the engine for the UTC day when realized P&L hits it |
| `maxSlippageBps` | 300 | Getting filled at a terrible price |
| `minLiquidationDistancePct` | 25 | Perps only; ignored when the venue reports no liquidation price |
| `maxOrdersPerTick` | 4 | Rate-limit blowout on a cold start |

Batch admission applies caps **incrementally**, so six orders that each pass the per-order cap
cannot collectively breach the total cap. There is a test for that too.

---

## How restart-safety works

Solana has no client-order-ID primitive, and an MV3 service worker can be killed at any moment —
including between "write the intent" and "the venue accepted the order". Two mechanisms handle it:

1. **Write-ahead journal.** An intent is persisted with status `submitting` *before* the network
   call. A worker that dies mid-submit leaves a record.
2. **Reconcile before plan, every tick.** The venue's live order list is the source of truth; local
   state is only a cache. An intent marked `submitting` that is *not* live becomes `unknown` and is
   **never auto-retried** — auto-retry is exactly how you double-fire a rung after a crash. `tick()`
   holds every `unknown` rung out of planning and re-centring (result reason
   `unknown-intent-needs-review`, key list in `unknownIntents`) until a fill arrives or a human runs
   `resolveIntent --intentKey <key> --confirm`. Live
   orders with no journal entry are adopted so they occupy cap space.

Rung identity is derived from `(gridId, side, level)`, the only things the venue echoes back.

The tick also records the **actual wake delta**. Chrome silently clamps short alarm periods, and a
clamp that goes unnoticed makes a live run behave unlike its dry run.

---

## Leverage — read this before setting it above 1

Trigger V2 is a **spot** venue. Setting `leverage: 3` on it does not create leverage. Rather than
trade unleveraged while the config claims 3x, the worker **refuses to tick** and logs why.

Real leverage needs one of:

- **Jupiter Perps** — native leverage, blocked on the missing write API described above.
- **Jupiter Lend borrow** — borrow against collateral, grid the borrowed size, and track the borrow
  rate as a carry cost. **Not implemented** (see stubs below).

The P&L module never assumes a funding rate. Carry costs are passed in explicitly, because
Jupiter perps charges a borrow rate against the pool rather than a symmetric CEX-style funding
payment between longs and shorts — hardcoding the latter would be a silent lie in your numbers.

---

## How the grid actually earns its spread

Each exit rests **one rung above** the lot it closes, so the gross captured per round trip equals
the rung width. This sounds obvious and is easy to get wrong: assigning each level a side purely by
comparing it to the current price means a level whose bid just filled gets an *offer at that same
price* as soon as the market gaps below it. That round trip captures zero and still pays two fees.
The first working version of this file had exactly that bug; `expectedRoundTripUsd()` and a test
asserting `gross === notional × rungWidth` exist to keep it fixed.

Consequently:

- Bids are placed at levels below the market that do not already hold a lot
- Every sell is the paired exit of a specific buy, derived from open lots — never from a level's
  position relative to the market
- Only the bids need funding up front; each becomes the inventory backing its own exit

**Lot linkage.** The planner pairs each exit to specific lots (`lots` on the exit intent) and the
sell fill records them as `closesLots`. P&L closes those lots first, so the residual `planGrid` and
`recentreDecision` read is the inventory actually held, and realized P&L (including the daily-loss
rail) is that of the lot actually sold. Without this, an exit for the $90 lot filling before the
$100 lot's exit would consume the $100 lot under FIFO and leave a phantom $90 lot, whose exit would
then rest at $100: zero spread. Fills stored before linkage have no `closesLots` and fall back to
FIFO.

## Auto re-centring — opt-in, and narrower than it sounds

`lower`/`upper` are static config, so a ladder can end up nowhere near the market. The stock
defaults are 60–90; on the real SOL daily series that band is outside the market on **87.3% of
bars**. `autoRecentre` lets `planGrid` move the ladder to `0.85x–1.15x` of price — the same
convention `tools/dryrun.js` uses, so there is only one.

It is **off by default** and a fresh install behaves exactly as it did before it existed. To turn it
on, and to see what it would do before arming anything:

```bash
node tools/cli.js setConfig --autoRecentre true --recentreSpanPct 0.15
node tools/cli.js plan          # reports `recentre`; computes only, places nothing
```

`setConfig` range-checks both values, because `ConfigStore.setConfig` is a blind merge — an
out-of-range span would otherwise not surface until it threw inside every tick, which fails closed
but bricks the grid silently instead of refusing the input.

**`recentreDecision()` refuses far more often than it acts, and the refusals are the feature.**
Moving the bounds changes every level, and a level is what an order's identity and a lot's paired
exit are derived from:

| Refusal | Why |
| --- | --- |
| `open-lots-would-be-stranded` | An open lot's exit is derived from the *current* levels. Re-centre downward while holding inventory and that lot's sell is recomputed onto the new, lower ladder — **below its own entry**. That is the zero-spread bug above, except now it realizes a loss. Counted, not summed, so a `NaN` quantity cannot read as flat. |
| `resting-orders-would-be-stranded-and-tick-cannot-cancel` | `tick()` has **no cancel step** — `cancelOrder` is a manual command. A moved ladder would leave real orders live at abandoned levels with capital committed to a ladder the strategy no longer believes in. |
| `price-inside-ladder` | Nothing to fix. `recentreDriftBps` adds slack beyond the bounds first. |
| `auto-recentre-disabled`, `unusable-price`, `already-centred` | Off; no usable price; would be a no-op. |

So it can only act on a grid holding nothing with nothing resting. **Measure it before believing
it helps:**

```bash
node ../research/scripts/perps/measure-recentre.mjs --csv ../data/SOL_1d.csv
```

The script moved from `extension/tools/` to `research/scripts/perps/`. With no `--csv` it reads
`data/SOL_1d.csv` at the repository root, a gitignored fetch cache that a worktree does not have.

On SOL daily (1,875 bars) it fires **exactly once, on the first bar** — because once bids rest they
stay resting, and if they fill there is a lot. And the honest result is that on this path it made
placement **worse**: one inception-time re-centre locked the ladder onto the 2021 price of $39.25
(→ 33.36–45.14) and the market left it behind, giving **93.1%** of bars outside the ladder versus
**87.3%** for the untouched 60–90 default.

Read that as what it is. The value here is *not* return; it is that a grid armed today starts with a
ladder around today's price instead of a hardcoded band. Tracking the market after that needs a
cancel path in `tick()`, which is a change to the order lifecycle and is not this.

And to keep it in proportion: at the time of writing (2026-08-04) SOL is **$74.03**, which the stock
60–90 ladder already contains, so `autoRecentre` would return `price-inside-ladder` and change
nothing at all. Turning it on is not a decision with much upside; leaving it off costs nothing.

The moved bounds are **persisted before any order is placed** (`engine.js`), for the same reason the
intent journal is written before the network call. `planGrid` is pure, so an uncommitted re-centre
would vanish: the next tick would see the new orders resting, refuse to re-centre, fall back to the
old bounds and place a **second ladder** at the levels this tick just abandoned. There is a test.

## P&L accounting

Realized P&L closes the lots each sell was **paired** with (`closesLots`), then falls back to **FIFO**
for anything unlinked (legacy fills, unmatched sells). The planner, `recentreDecision` and the
daily-loss rail all use this paired view. Strict FIFO — the IRS default for property, which tax tools
expect — is `snapshot({ linkage: false })` / `matchFifo(fills, { linkage: false })`; nothing in the live
path uses it, so use it for a tax-style reconciliation. The CSV export preserves numeric fills and quotes text safely. Formula-leading external text receives
an apostrophe for spreadsheet safety; the JSON export retains original identity strings. It is
unaffected.

- Entry fees ride on the lot, so a partial close realizes only its proportional share
- Unrealized is net of entry fees still sitting on open lots
- Carry costs are subtracted from realized P&L and folded into the equity curve at their own
  timestamps
- A sell with no lot behind it is surfaced as `unmatchedSellQty`, never silently dropped
- Equity curve, max drawdown (dollars and % of peak), win rate, total fees, CSV export

A worked case from the test suite: buy 1 @ $100 (fee $0.50), sell 1 @ $110 (fee $0.55) →
gross $10.00, fees $1.05, **net $8.95**; with $2.00 carry, **realized $6.95**.

---

## Three surfaces, one registry

Every action lives in `src/core/commands.js`; use the generated command listing for the current inventory. The Chrome message handler, the CLI and
the HTTP API are thin adapters over it, so anything you can do in the UI you can script — and
`test/surfaces.test.js` fails the build if any surface drifts.

```bash
node tools/cli.js                                   # all commands, auto-generated help
node tools/cli.js <command> --help                  # arguments and types
node tools/cli.js setConfig --lower 60 --upper 90 --rungs 7 --notionalPerRungUsd 12
node tools/cli.js levels                            # rung ladder + gross per round trip
node tools/cli.js plan --price 75                   # what it WOULD place; places nothing
node tools/cli.js arm && node tools/cli.js tick --count 3
node tools/cli.js pnl --json
```

```bash
export SMT_API_TOKEN="$(openssl rand -hex 24)"       # value is not printed
node tools/api-server.js --port 8787                # requires SMT_API_TOKEN
curl -s -H "Authorization: Bearer $SMT_API_TOKEN" http://127.0.0.1:8787/v1/commands
```

The API is loopback-bound, requires a bearer token compared in constant time, allows `GET` only for
read-only commands, and refuses any request carrying `Origin` or `Sec-Fetch-Site` — a web page *can*
post to localhost, so a token alone would not be enough.

Useful CLI flags: `--json` for machine output, `--ephemeral` for throwaway in-memory state, and
`--store-path` / `--config-path` to isolate a run. An unknown flag is rejected rather than ignored;
a silently dropped `--notionalPerRungUsd` would be a money bug.

File-backed CLI/API execution holds an exclusive filesystem lease for the full
reconcile, plan, journal and submit operation. Another process receives
`FILE_STORE_BUSY` and places nothing. Corrupt JSON or journal shapes are refused;
invalid persisted risk limits block admission. Only the boolean `armed: true`
counts as permission, and an invalid kill-switch value remains engaged.

`kill` persists the emergency latch independently of a busy journal owner. Once
that write is acknowledged, the final serialized permission check prevents a
new venue invocation. A call already started can still complete and must be
reconciled; kill does not claim to reverse it. `disarm` uses the journal lease
and can report `FILE_STORE_BUSY`; use `kill` for the emergency path. Arm and
clear-kill compare the recorded stop generation, so an older request cannot
clear a newer stop. Missing legacy generations start at zero; explicitly
malformed generations remain held for review.

HTTP response bodies have a four MiB default limit and a deadline through body
reading. The large DefiLlama pool feed explicitly allows up to 32MiB. Writes are
never retried automatically. Swap quotes bind the input amount, tokens, mode
and tolerance; editing the form also invalidates any pending quote response.

The Node entrypoints support `--help` before reading state, fetching data or
starting a listener. Unknown or missing arguments exit 2 with usage. The API
requires its bearer token in the service environment and reports missing
configuration before creating its stores.

A crash leaves `<canonical-journal-path>.lock` in place. The next process never
steals it by PID or elapsed time. For recovery, stop all owners of that journal
and check every `UNKNOWN` or `SUBMITTING` intent against the venue. Only after
that review may a human remove the exact stale lock directory. Keep the journal
and its evidence. Symlink changes and hard-linked journals are refused because
they cannot establish one stable execution owner.

Full reference: [../docs/API.md](../docs/API.md).

---

## SolTUI bridge and auto-reload

Everything the SolTUI app can do is also a SolTUI registry command (`soltui/commands.py`), and the
extension reaches that registry through a Chrome **native messaging** host, `com.mitchhudson.soltui`
(`soltui/native_host.py`). Two registry commands forward calls to it: `soltuiCommands` (list) and
`soltuiCall --command <name> --params '{...}'`. Both return **soltui's own envelope, unchanged**
(`{ok, command, result, error}`): the extension message, `node tools/cli.js` and the API return
exactly what `soltui call` prints. A missing, crashed or slow host is an ordinary `failed` or
`timeout` envelope with an install hint, never an exception. The extension adds no access rules of its
own: a command with `requires_confirm` needs `confirm: true` inside `params` on every surface, and soltui
refuses without it.

```bash
node tools/cli.js soltuiCommands --json
node tools/cli.js soltuiCall --command liquidity.status --json
curl -s -X POST -H "Authorization: Bearer $SMT_API_TOKEN" -H 'content-type: application/json' \
  -d '{"command":"liquidity.status","params":{}}' http://127.0.0.1:8787/v1/soltuiCall
```

- **Permission.** The manifest gains `nativeMessaging` and nothing else. Chrome only lets the origins in
  the host manifest's `allowed_origins` talk to the host. Install the host with
  `python -m soltui.native_host_install install`, then reload the extension once so the new permission
  takes effect.
- **Transports.** A dashboard renews a session through `soltuiSession`; the service worker retains one
  multiplexed `connectNative` port while dashboard leases or requests need it. Native replay/job state
  survives successive calls, and status/cancellation can answer during long commands. Without a dashboard,
  probes use a short-lived port. The CLI/API spawn the same host and speak the same 4-byte framing.
  Both feed `src/core/soltui.js`, which keeps envelopes unchanged. Quick calls get 30 s; long calls get
  15 min. A timed-out dashboard call is not retried and does not close other calls. Check status before
  continuing; a submit may have succeeded. `SOLTUI_NATIVE_HOST` or `SOLTUI_PYTHON` select node hosts.
- **No engine lock.** `soltuiCall` does not take the engine's store lock, so a long backtest never stalls a tick.
- **Dashboard.** The SolTUI panel (`src/ui/soltui-panel.js`) lists `soltuiCommands`, builds the form from
  each command's param types, gates `requires_confirm` behind a checkbox, sends only listed names, and
  renders untrusted values as text. Parameter edits and every attempt reset confirmation. Workspaces,
  tables, CSV, charts and the editor are described in [dashboard parity](../docs/EXTENSION-TUI-PARITY.md).
- **Wallet pubkey button.** Next to the dashboard's Wallet pubkey field, **Use soltui Solana address**
  (`src/ui/wallet-pubkey.js`) sends `soltuiCall` for the read-only soltui command `wallet.addresses`, which returns the
  public Solana and EVM addresses saved in soltui Settings and never an xpub or key material. The page checks the
  reply is a Solana public key (32 bytes of Base58), fills the field and says so; the owner still clicks Save. The
  page writes no `chrome.storage` itself.
- **Auto-reload on update.** A 1-minute `chrome.alarms` job asks the host for `buildHash`, a SHA-256 over
  `manifest.json` and everything under `src/` in the extension directory. When the hash differs from the
  one stored in `chrome.storage.local` (`soltuiBuild`) it calls `chrome.runtime.reload()`, under these rules
  (`src/core/autoreload.js`):
  the first observation only stores the hash; an unreachable host never reloads and is logged once until it
  recovers; a reload is **deferred, not forgotten,** while any tick, reconcile, submit or cancel is queued or
  running, or a dashboard session remains open (the engine lock and native session leases), **or a 1000x scalp window is
  watching a live position** (0.43.0: a take profit or stop loss on a live position, an entry in flight, or live Auto; the
  window renews a heartbeat in `chrome.storage.session`, `src/core/live-watch.js`, and a heartbeat read that fails counts
  as a watch), because a reload closes the window and leaves the position open with nothing watching its levels. The
  window's version badge then reads **update waiting**, and the wait is one `auto-reload-waiting` event. A manual reload
  from chrome://extensions or a browser restart is not held back. The final check and the reload happen inside that
  lock, so a tick cannot start between "idle" and "reloaded". Each reload is one `auto-reload` event
  (hash prefixes, `armed`, `killSwitch`; no secret) in the existing event log.
  **A reload is an update, so it disarms**: `handleInstalled` forces `armed: false` on every update and keeps
  the kill switch and mode. After an auto-reload the operator re-arms deliberately.
  The hash covers the directory the host serves (`<repo>/extension`), which is the unpacked path Chrome Beta
  loads for this extension id.

---

## Layout

```
manifest.json              MV3 manifest: storage, alarms, nativeMessaging, notifications; Jupiter, Base/Solana RPC and DefiLlama hosts
src/core/grid.js           Pure grid engine — levels, side selection, planning, capital needs
src/core/risk.js           Risk rails and batch admission
src/core/pnl.js            FIFO matching, snapshots, equity curve, drawdown, CSV
src/core/engine.js         The tick: reconcile -> ingest fills -> plan -> admit -> place
src/core/commands.js       The command registry — every action, transport-agnostic
src/core/soltui.js         soltui bridge: envelope passthrough, timeouts, clean errors (transport injected)
src/core/autoreload.js     Auto-reload gate: first observation, idle check, host-down logging
src/core/alerts.js         Pure alert rules: modelled / backtest / quoted, merge, acks, notify filter
src/market/net.js          Read-only fetch + JSON-RPC (refuses any non-read method), endpoint fallback
src/market/evm.js          Hand-rolled ABI slice: selectors, words, int24, strings, exact unit conversion
src/market/tokens.js       Chains, endpoints, known Base and Solana tokens
src/market/holdings.js     Base and Solana balances in USD; partial failures named, never zeroed
src/market/pools.js        DefiLlama yields: normalise, rank by 30-day mean, 10-minute cache
src/market/quote.js        Swap quotes: Jupiter Metis; Slipstream on-chain CL math with range refusal
src/jupiter/http.js        Retry/backoff, Retry-After, request budget, per-attempt timeout
src/jupiter/price.js       Price API, tolerant of both response shapes
src/jupiter/trigger.js     Trigger V2: auth, vault, deposit craft, create, manage
src/venues/index.js        VenueAdapter contract, dry-run wrapper, read-only Perps
src/venues/triggerVenue.js The live-capable adapter
src/wallet/solana.js       base58, shortvec, signature insertion (no web3.js dependency)
src/wallet/signer.js       Null / pending-approval / session-key signers + encrypted vault
src/storage/store.js       IndexedDB journal + chrome.storage config
src/storage/fileStore.js   The same interfaces on JSON files, for the CLI and API
src/bg/service-worker.js   Alarm scheduling, message plumbing, badge, build-hash probe
src/bg/soltui-transport.js connectNative transport to the soltui host
src/ui/dashboard.*         Tabbed dashboard shell and router; views in src/ui/view-*.js, helpers in ui-kit.js
src/ui/popup.*             Holdings, alerts, shortcuts; grid controls collapsed under "Grid"
icons/                     Toolbar and notification icons (generated, no external asset)
tools/cli.js               CLI surface, generated from the registry
tools/api-server.js        Local HTTP API surface, generated from the registry
tools/soltui-transport.js  Node transport to the same soltui host (CLI and API)
tools/dryrun.js            Headless end-to-end tick
tools/e2e.mjs              Real-browser e2e (Chrome for Testing, DevTools pipe); helpers in e2e/
test/                      Node tests, no npm dependencies (node:test)
```

No build step and no npm dependencies. The one runtime library is Lightweight Charts 5.2.1, vendored
and pinned in `vendor/lightweight-charts/` (see its README; loaded lazily by `src/ui/charts.js`).
Plain ESM modules load directly as an unpacked extension —
`@solana/web3.js` would have added a megabyte to a service worker for base58 and one signature
insertion, so those are ~150 lines in `src/wallet/solana.js` instead, with tests against real mints.

---

## Verification status

**Redesign gate (2026-11-07, 0.3.0):** 351 tests pass; the oscillating dry run still nets +$0.3492;
`npm run e2e` passes 21/21 in Chrome for Testing, with the network audit widened to the read-only
market calls and every JSON-RPC body checked for read methods. A live, read-only run against the
owner's public addresses read Base $2.25 and Solana $51.33, quoted 0.01 ETH → 22.32 USDC through
Slipstream and 0.5 SOL → 44.75 USDC through Jupiter, refused a 5,000 WETH Base quote past the active
range, and listed 5,403 Base and Solana pools. No transaction was built or signed.

**Historical offline gate (2026-11-07):** 303 tests pass. The deterministic oscillating
dry run closes one round trip: gross $0.3738, fees $0.0246, net +$0.3492, with no
unknown-fee fills. Public endpoint reachability passed; the keyed price check skipped.
Live money movement remains blocked without the transaction-intent verifier described
in `docs/jupiter-trigger-contract.md`. Unmatched sales, missing execution evidence and
unknown accounting costs hold new planning. The planner allows at most 10,000 rungs.

**Real-browser e2e (2026-11-07):** `npm run e2e` loads the unpacked extension into Chrome for
Testing (156.0.8078.47) and passes every check (20, or 21 with the production soltui host): the MV3 service worker starts, the extension
installs disarmed in dry-run, the popup and dashboard render, a dry-run `plan` is priced by a stubbed
read, a disarmed `tick` is skipped and journals nothing, the rails fail closed in the browser, a canary
API key appears in no DOM, response or `chrome.storage.sync`, and Chrome-level interception saw no request
other than the stubbed price read. It also drives the soltui bridge through the real extension and a real
native messaging host: `soltuiCommands` and a read-only `soltuiCall` return the same envelope as the
extension CLI and, with the production host, byte-identical to `soltui list` and `soltui call`; the
dashboard panel renders the result as text; a missing host is a clean `failed` envelope. This verifies
loading, dry-run behaviour and the read-only bridge only. It never arms or signs, it calls only commands
soltui lists as `read_only` (`e2e/lib/guard.mjs`), it does not exercise authenticated Jupiter responses,
and this test placed no live order. Not verified by any test: an actual `chrome.runtime.reload()`
in Chrome (the gate is unit-tested with a fake `reload`, because a reload would end the test session), and
the owner's own browser, which needs the one-time extension reload for the new `nativeMessaging`
permission.

The current offline economics gate is `node tools/dryrun.js --ticks 8 --osc 6 --offline 100 --assert-economics`.
The explicit assertion refuses tick errors, unknown fees, or a run without a positive closed round trip.
Exploratory `--walk` reports remain available without that assertion.

**Historical development receipts (the figures below are not the current gate):**

- `npm test` → **110 passing, 0 failing** (unit, integration and three-surface parity)
- `node tools/dryrun.js --ticks 8 --osc 6 --offline 100` → full tick loop with a down-then-up path:
  4 bids placed, filled as price fell, exits placed one rung above each lot, and on tick 8 an exit
  filled and took net P&L from −$2.33 to **+$0.04**. The closed trip captured **$0.620**, which is
  exactly `$12 notional × 516.7 bps rung width` — the economic contract holding end to end.
- `node tools/dryrun.js --ticks 4 --walk 5 --offline 100` → trending case: 4 bids placed, all 4
  fill as price falls to $85, no exit fills, net **−$3.90**. Correct for a one-way move, and the
  reason `--osc` exists. At the deeper trough of the oscillating run (price $76, −24%) the same
  grid sits at **−$8.62** with four open lots and no closed round trips.
- Price endpoint verified live with `curl` (keyless `lite-api.jup.ag/price/v3` → 200, SOL $73.64)
- Trigger V2 request/response shapes transcribed from the live docs, with client-side validation
  mirroring the documented server rules
- Ed25519 signing and the encrypted vault round-trip are covered by real WebCrypto tests

**Bugs caught and fixed during development:**

1. **Zero-spread exits** — the planner offered at the level it had just bought at. Gross zero, two
   fees paid, every cycle a loss. Fixed with the paired-exit model above.
2. **base58 phantom leading zero** — `base58Encode` returned 33 characters for 32 zero bytes and
   `base58Decode` returned 33 bytes for an all-`1` string, from a seeded `[0]` digit. That is the
   system-program / uninitialised-pubkey case.
3. **Reconciliation matched on exact price equality** — `intentKey` rounds to `level * 1e6`, so a
   venue echoing `69.2384` for our `69.238424` produced a different key, orphaning a live order and
   re-planning the same rung. That is a double-fire. Matching is now tolerant to 1 bp, and a test
   feeds real `normaliseOrders()`-shaped input (no `intentKey`, 4-decimal price) through
   `reconcile()` to assert one journal entry, not two.
4. **Fill quantity derived from current config** — editing `notionalPerRungUsd` would retroactively
   rewrite historical fill sizes. Quantity and execution value now require actual fill evidence;
   a planned intent does not prove either quantity or execution price.
5. **XSS-shaped table rendering** — journal rows interpolated venue-supplied order IDs and error
   strings into `innerHTML` behind a hand-rolled escaper, on a page holding extension privileges.
   Rows are now built with `createElement`/`textContent`.
6. **`window.prompt()` as the live-arm gate** — Chrome suppresses modal dialogs in an extension
   popup, so the confirmation would silently no-op or close the popup. Replaced with an inline
   typed confirmation.
7. **Cancelled orders booked as fills.** `getFills()` reads the orders/**history** endpoint, and
   history holds every *terminal* order — cancelled and expired as well as filled. There was no
   execution gate, so a cancelled order took its price from `triggerPriceUsd` and its quantity from
   the intent's **planned** size, then stored a fill for inventory the wallet never acquired and
   marked the intent `filled`. Reproduced end to end before fixing. `ingestFills` now requires
   positive evidence of both execution quantity and price, plus a real timestamp. Missing values
   hold planning. An explicit unexecuted cancellation can be ignored; other uncertain history
   remains visible for review.
8. **An unrecognised order envelope read as "no orders".** Covered under "Not verified" #2 below:
   an empty list is indistinguishable from a misread one to reconciliation, which treats it as
   "nothing is live" and re-plans every resting rung. Now refused.

**Measured on real SOL for the first time (2026-08-04).** The ladder economics were run
against the real daily and hourly series, not just synthetic bars —
`backtester/guides/ladder_grid.md` and `research/results/ladder_grid_sol.csv`.
Two results matter here:

- **A static ladder is out of range 86–93% of the time.** Using this extension's own
  `tools/dryrun.js` convention (0.85x–1.15x of price, 7 rungs, $12/rung), the ladder set
  once at the start of the daily series sat outside the market for 93.1% of bars. It still
  cut max drawdown from holding's **−96.27% to −11.46%**, which is the honest case for the
  strategy, but it earned +5.21% while holding earned +88.25%.
- **Re-centring in the simulator looked like the fix. The version that is safe to ship is
  not the version that was measured.** Reset the ladder from each block's opening price and
  the daily median becomes **+7.5% of deployed capital with 5 of 8 blocks positive**; the
  worst block still lost **22.5%**, consistent with the −$8.62 on $48 from the dry run.
  `planGrid` now has an opt-in `autoRecentre` (below) — but **that +7.5% does not transfer to
  it**, and the two must not be quoted together. The simulator moved the ladder
  unconditionally every block. `recentreDecision()` may only move it when nothing is resting
  and no lot is open, because `tick()` cannot cancel, so it fires far less often. Measured on
  the same daily series with `research/scripts/perps/measure-recentre.mjs`, it fires **once, on the first bar**,
  and then the ladder is frozen again for 1,874 bars.

**Not verified — do these before risking money:**

1. **Live Trigger signing remains blocked.** This historical test did not place a live order. The bundled signer cannot verify the economic intent of
   a remote-crafted deposit/cancellation transaction. Live signing refuses before sending it to
   the raw signer. A trusted verifier must be implemented and tested before any funded live test;
   a key and funded wallet alone do not satisfy that requirement.
2. **Order-list response envelope — still unverified, but now loud.** The field names in
   `normaliseOrders()` have never been checked against a real response, and that has not changed.
   What changed is the failure mode. It used to return `[]` for a shape it did not recognise, and
   reconciliation reads an empty list as "nothing is live" — so every resting rung looks orphaned
   and gets re-planned, which is the double-fire path. It now throws `OrderEnvelopeError`, and
   because `tick()` wraps its whole body, an unreadable envelope aborts the tick before anything is
   placed. An order missing a field reconciliation needs (`venueOrderId`, `side`,
   `triggerPriceUsd`) is refused by name rather than passed along unmatchable.

   So this item is *safer*, not *closed*: the mapping still needs checking against a live response.
   Use `normaliseOrders(body, { strict: false })` to inspect one by hand — it flags unusable orders
   instead of throwing. Accepted envelopes are `ORDER_LIST_KEYS`; required fields are
   `ORDER_REQUIRED_FIELDS`. Both are exported so correcting them is a one-line, visible diff.

   `getOpenOrders()` refuses unusable configured-pair records. `getFills()` preserves flagged
   records for inspection, but the engine holds planning when execution evidence is incomplete:
   skipped history could otherwise hide inventory or daily loss. Two candidate list keys holding arrays (`{orders: [], data: [...]}`)
   is treated as ambiguous and refused: taking the first would reintroduce the empty-list bug through
   a second door. A trigger price must be positive, not merely present, since `Number('')` is `0`.
3. **Fee attribution — where Trigger reports fees is still unconfirmed.** Fees are no longer
   coerced to zero when absent. `normaliseOrders()` leaves `feeUsd` as `null` and sets
   `feeUnknown`; `ingestFills()` still records the fill (dropping a real fill would lose inventory
   the wallet holds) but flags it and counts it on `result.feeUnknownFills`. A non-zero count means
   the reported P&L understates costs by however much those fees were. The count reaches humans in
   three places: `summarise()` puts it in the event log, the popup appends `?` to the fee total, and
   the dashboard renders `$0.00?` on any fill whose fee the venue never reported. A safeguard nobody
   can see is not a safeguard.
4. **Chrome alarm floor.** 30s is assumed; the engine logs the real wake delta. Watch it before
   trusting a sub-minute tick.
5. **Transaction signature insertion** is tested against synthetic transactions, not a real
   Jupiter deposit transaction.

**Deliberately stubbed, each throwing a message that says how to finish it:**

- `PerpsVenueReadOnly` — all methods throw `NotImplemented` with the concrete next step
  (decode position accounts via `getProgramAccounts` + the perps IDL)
- Jupiter Lend borrow as a margin source — `leverageFeasibility()` refuses and explains
- `PendingApprovalSigner` queues transactions but the dashboard has no approval UI yet, so
  the pending-approval primitive cannot complete an order; Trigger also requires its trusted verifier
- OCO/OTOCO bracket bodies exist in the client but the grid only emits `single` orders

---

## Legal and operational notes

- This integrates via Jupiter's **documented public APIs**, not by automating the jup.ag UI.
  Scraping or driving the frontend would be brittle and a worse ToS position. Review the
  [Jupiter SDK/API License Agreement](https://developers.jup.ag/docs/legal/sdk-api-license-agreement)
  before running this against real funds.
- **Three licence obligations this extension does not yet meet.** The agreement was read on
  2026-08-04 (see `../docs/trading-signals-concept-family.md` §6.1 for the full reading; **not legal
  advice**). It contains no clause against bots or automated trading, but it does require:
  §8.4 — the product must **prominently display "Powered by Jupiter"** to end users; §2.3 — it must
  prominently label *which* routing API is used ("Jupiter Ultra" vs "Metis"), and presenting output
  as merely "Jupiter" is explicitly called out; §6.1 and §13.1 — use is **fee-bearing with a 30-day
  minimum term paid in advance**, which sits awkwardly beside the portal's $0 "Free" tier. Liability
  is capped at **USD 100** (§10) under **Panama law** (§14).
- **§3.2(g) forbids combining API content with scraped content.** This repository contains both a
  scraped `../jup.ag/` mirror and `../pagesource` alongside this API client. Reading them to
  *understand* the platform is a different act from feeding them into the running product beside API
  responses. Keep that boundary explicit — nothing in `src/` reads either artifact today, and it
  should stay that way.
- Trigger V2 requires an API key for every call, and rate limits apply per tier. The client
  implements backoff and a request budget, but a tight tick across many rungs will still find the
  ceiling.
- Automated trading may have tax and reporting consequences. Every fill is a disposal; the CSV
  export exists for that reason.
- Minimum order size is **$10**, so a 7-rung grid needs meaningful capital before it is even legal
  on the venue. The dashboard computes the requirement for your configuration.

### Dashboard controls

Click table headers to sort. Tool cards run their default action directly; required inputs and live-order confirmation still open a form. Results expand below the controls. **Start all tests** creates a durable all-market, all-supported-interval batch and continues paper forward checks after backtesting. Each series uses its longest continuous cached window, with original timestamps and source hash retained in `batch.proof`. Missing history and unsupported strategies remain visible in its status. **Manually check** fetches fresh closed Coinbase minute candles and calculates current strategy directions independently of saved prediction expiry and voting floors. It does not add historical outcomes.

Live Signals offers Coinbase or Jupiter prices in both Chrome and SolTUI. Jupiter is a polled USD reference price for an exact Solana mint, with its fetch time and block ID; it does not provide an executable swap quote. Existing forecast evidence uses Coinbase candles. The embedded TradingView chart is a Coinbase pair reference with visible attribution, isolated in a remote frame; extension scripts stay local.

## ZEC Sniper forecast

Select ZEC in Jupiter 1000x Scalp. Open the Sniper tab to see the forecast. It runs while the window is open. A second ZEC window waits for the first to release the model. The first 31 consecutive real one-second closes establish a 30-second unchanged-price forecast. After another 30 seconds the first outcome updates the next estimate. Missing seconds, filled bars and stale quotes cancel the pending forecast. Reload keeps completed scores and weights in local extension storage and starts a fresh warm-up.

The model normalizes 1, 5 and 30-second returns by trailing realized volatility, then fits a bias and three coefficients with normalized least mean squares. Decay reduces the influence of older examples. The forecast is capped at ±1%. Each non-overlapping outcome is scored before training, without clipping realized errors. Lower mean absolute error in basis points is better. Compare with keeping the last close on the same windows. One basis point is 0.01%.

The two archived Jupiter sessions yielded 173 settled ZEC forecasts with 9.73 bp mean absolute error versus 9.02 bp unchanged. This short replay showed no advantage. The browser starts cold. The estimate has no effect on spot filters, bots, Auto, risk limits or orders.
