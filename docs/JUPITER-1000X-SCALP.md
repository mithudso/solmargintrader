# Jupiter 1000x: 1s scalp window and exit guard

Version 2.43.0 · Extension 0.64.0 separates calendar timing from average stake.

## Calendar comparison

Open **Sniper → Calendar · paper comparison** on SOL, BTC or ETH.
The panel shows New York time and the fraction of a normal Follow 1000×
paper stake for the next opportunity. It starts collecting automatically
when the window receives live marks. On weekdays it reduces the simulated
stake from 9 am to noon. Saturday entries count as zero and Sunday keeps
the full stake. These are experimental sizing rules. The clock adjusts
for daylight saving time. Historical direction notes have no vote.

Calendar takes the same side, leverage, fill and exit as **Follow 1000×**.
The fraction is fixed when the signal arrives. For example, a 60% stake
turns a simulated 10% net loss into a 6% loss on the original budget. A
skipped winner costs the entire opportunity. Both averages use the same
count of completed Follow trades, including skips. Interrupted trades
contribute to neither average. Results reset with the window.

After the first matched close, **Average stake** includes zero for each skip.
**Fixed-size net** multiplies the unrounded average fraction by the mean net
Follow return. **Timing difference** subtracts that result from Calendar in
percentage points. If every trade used the same fraction, timing contributed
zero, even if the lower exposure avoided losses. This is a retrospective
comparison for this session. It cannot predict the next stake or profit.

If Coinbase lacks 100 consecutive closed bars with positive volume, the
spot scan explains the gap and blocks new entries for that interval. The
window retries in one minute. Another interval can still have complete data.

Follow keeps collecting even when Adaptive and the primary model stay
in cash. All three original books, the saved paper bots and Auto retain
their settings. The spot preview in **Sniper v2** uses the last valid
closed bar. The calibration and transfer limits are in
[/Users/mitch/dev/solmargintrader/docs/SNIPER-V2.md](/Users/mitch/dev/solmargintrader/docs/SNIPER-V2.md#calendar-paper-control).

## Paper forecasts

On BTC, ETH, SOL and ZEC, open **Sniper**. Wait for 30 seconds of continuous
public marks and a confirmed 3 bp swing. Changing the visual reversal setting
leaves this study at 3 bp. A new turn or five seconds of further movement
updates the forecast. Move left estimates the additional favorable distance
until the next opposite turn or 30 seconds. Time left estimates when that
additional extreme occurs. No further extension counts as zero for both.
The displayed support grade reflects sample size. Overlapping examples
can share the same price path.

Each side shows an estimated net percentage of stake, win, bust and
doubling probabilities, and stressed return. The paper model ranks six
leverages per direction on the lower of ordinary and stressed net. It
stays in cash without a positive estimate in both or if modeled bust
risk exceeds 12%. That threshold is an experimental assumption. A bust
loses the entire simulated stake.

The **Follow 1000×** and **Adaptive** comparisons keep independent session
results even in cash. The former enters on each free opportunity. The latter
requires positive estimated net in both scenarios and ignores the other
vetoes. Each book permits a single position. A stale stream interrupts
open results. Closing the window clears session totals. Missed winners count
overlapping 1000× Follow doubles, including those during a busy interval.

To enable both references, open BTC and ETH Scalp windows on their own
market tabs alongside SOL or ZEC. Sharing defaults on. Each window can
turn it off. Only public Pyth quotes and feed identity pass between
windows of this extension. Missing or stale peers remove that evidence.
Neither the panel nor its controls change Auto, sign, submit or close trades.

The [study and limitations](../research/topics/methods/sniper-profit.md)
cover receipt timing, exit delays, stress costs and historical results.

## Price swings

In **Sniper** or above **Live Oracle**, watch the current leg, the last
confirmed turn and the extreme still forming. The default 3 basis points
equals 0.03%. A high at $100 is confirmed only when a later price reaches
$99.97 or less. Each higher price before confirmation moves the threshold.
A low requires the same percentage move up. Ties retain the first timestamp.

- The leg change and elapsed time run from the last confirmed extreme to
  the latest quote. The progress bar tracks the reversal from the forming
  extreme. The dashed line can move until a reversal confirms it.
- **Recent swings** lists up to eight turns, newest first. Each has the
  extreme time, confirmation time and delay on the exchange clock. Leg size
  and duration run between consecutive extremes. Higher and lower compare
  successive highs or successive lows. The first turn has no preceding leg.
- Each window tracks its own selected Pyth USD market. A new source, a
  disconnect, a bad quote, or a gap over two seconds on either clock restarts
  detection. Changing **Reversal** starts over at the last fresh quote.
  The threshold applies to this window until it closes.
- The spot scan, Oracle probabilities, existing chart ZigZag and Auto Swing
  entry rule are independent. A confirmed turn describes an observed move.
  It cannot establish a profitable reversal after delay, slippage and fees.

## What it is

A separate Chrome window for https://jup.ag/1000x . It does three things.

1. **Reads the next 30 seconds from one-second bars.** Sixteen trend readings on
   1s oracle bars vote up or down. The window shows the vote, a chart with the
   expected 30 second range drawn ahead of price, a slope ladder with a running
   accuracy gauge, and a score of its own calls.
2. **Opens a position from the window.** Long and Short press the Jupiter
   page's own order form: its size button, then its Long or Short button, at the
   leverage the page shows. One press sends: there is no unlock and no second press.
3. **Adds the take profit and stop loss the page lacks.** You set either or both,
   as distances from entry or as prices. A position opened from the window gets
   them armed from its real entry as soon as it is listed. When the oracle price
   reaches a level, the window alerts you, or presses that position's own
   **Close** button on the Jupiter page.

It never builds or signs a transaction and holds no key. Jupiter builds each
trade and your wallet signs it.

The read-out is a lean, not a signal that pays. The study behind it found that a
one-sided grid was right about 53% of the time over the next 30 seconds, and
that the 1000x payout needs far more than that. Read
[the study](../research/papers/SCALP-1S-STUDY.md) before trading on it.

## Open it

1. Load or reload the unpacked extension from
   `/Users/mitch/dev/solmargintrader/extension` (version 0.19.0 or later), then
   reload the Jupiter tab.
2. On https://jup.ag/1000x?market=SOL&mode=classic the Indicators overlay has a
   new **1s scalp** button in its title bar. Press it.
3. A 980 by 940 window opens for that market: read-outs on the left, the order
   form on the right of the chart. Pressing the button again brings it forward.
   Opening it from another market replaces it.

Every tile, column title, field and button explains itself on hover. The window
itself carries no explanatory paragraphs.

The dropdown at the top left chooses the coin the window watches. Choosing
another reloads the window on that market, so read-outs and scores start again.
Long and Short work only while the Jupiter tab shows the same market, and the
dropdown is locked while a take profit, stop loss or entry is live.

The window closes when its Jupiter tab closes. It stays open when the tab
reloads, so an armed guard can report that it lost the page.

## The read-out

One-second bars come only from the live stream: Jupiter's history service has no
resolution below one minute. The stream publishes about twice a second. A second
with no update repeats the last price; more than three silent seconds discard
the bars and start again. The grid therefore needs about 80 seconds after
opening, and after any gap.

| Part | What it shows |
| --- | --- |
| Call | A weighted vote of the sixteen readings (see [The weighted call](#the-weighted-call)). **UP** or **DOWN · strong** at a weighted score of 75% or more one way, **lean** from 37.5%, **MIXED** below. The line under it gives the vote count, the weighted score, the hit rate for that tier when the weighted call was replayed on the recording, the figure from the separate short live check with its error bar, and the typical 30 second move now. Hover the box for the full sentence. It stays in view across tabs. |
| Chart | 1s candles for the last 150 seconds. Ahead of price: a thick **likely** line, the most likely price over the next 30 seconds, and the bands inside which 68% and 90% of recorded 30 second moves ended, scaled by the last 30 seconds' volatility. The likely line is the current price plus the average move that followed weighted calls of the current tier in the replay: +0.56 bp after 5 seconds and +0.90 bp after 30 for a strong call, +0.21 and +0.49 for a lean, so much of it arrives early and it is small next to the bands. With a mixed grid it is flat. Entry, bust, take profit and stop loss appear as price lines. |
| Strips | Each row shows a forecast above its result. Green and red mean up and down above, right and wrong below. Dark results are pending or unscored. The 5s, 15s, 30s and 1m rows show two minutes of calls. The 5m and 10m rows show the latest call in each 5s and 10s interval respectively, covering 10 and 20 minutes. Every call is scored against the close exactly one horizon later. The 10m weights start equal and learn from live results only. Selecting 10s or 20s adds that row. Only the selected timeframe controls the main call. |
| Trend grid | The sixteen readings. Green votes up, red votes down, grey is neutral, dashed is warming up. Every tile also carries an arrow and its value, a thin bar for its say in the call, and six small numbers: its own running hit rate, in percent, over the next 5 s, 10 s, 20 s, 30 s, 1 min and 5 min. A ★ and a double border mark a tile whose setting the Experiments tab switched in. |
| Slope ladder | Per window (5s, 10s, 20s, 30s, 1m, 5m): the fitted slope, the range it has moved in, its second derivative, that range, how long the slope has held its sign, the average and longest completed run this session, and a running accuracy gauge. |
| Session score | Calls settled in this window so far. Seconds overlap, so it is a rough guide. |

### The sixteen readings

Every reading is positive when price has been rising, and votes with its sign.
All are computed on closed 1s bars only.

These are the starting settings. The Experiments tab can switch another setting of the same reading in, and the tile then shows that setting's name.

| Tile | Definition | Warm-up |
| --- | --- | --- |
| Momentum 2s, Momentum 5s, Momentum 60s | Percent change over 2, 5 and 60 seconds, in basis points | 3, 6, 61 s |
| Breakout 20s, Breakout 60s | +1 when the close exceeds the high of the previous 20 or 60 seconds, −1 below their low, else neutral | 21, 61 s |
| Heikin-Ashi run | Signed count of consecutive Heikin-Ashi bars of one colour, capped at 20 | 60 s |
| Balance of power | Mean of (close − open) / (high − low) over 5 seconds; a zero-range second counts as 0 | 5 s |
| ZigZag leg | Direction of the current swing after a 1 basis point close-only reversal | 60 s |
| Range position | Position of the close in the last 60 seconds' range, −0.5 to +0.5 | 60 s |
| Efficiency | Net change over 60 seconds divided by the distance travelled | 61 s |
| Slope 60s | t-statistic of a straight-line fit through the last 60 closes | 60 s |
| RSI 7 | Wilder RSI over 7 seconds, centred to −1…+1 | 60 s |
| Z-score 20 | Close against the mean of the last 20 closes, in sample standard deviations | 20 s |
| MACD hist | MACD(12,26,9) histogram on 1s closes, in basis points of price | 78 s |
| Parabolic SAR | +1 while the stop trails below price (start and step 0.02, cap 0.2) | 60 s |
| Supertrend | Direction from a 10 second mean true range, multiplier 3 | 60 s |

RSI and the Z-score are read as trend here, not as overbought or oversold: in
the recording, fading an extreme lost. The repository's two-bar reversal rule,
Keltner position and directional movement failed the selection rule and have no
tile. A 3/10 EMA cross passed narrowly and was left out as a near-duplicate of
the momentum tiles.

### Running hit rate per reading

Under each tile, six cells score that setting alone. Its vote at one second is
checked against the move from that second's close to the close 5, 10, 20, 30, 60
and 300 seconds later. Each cell shows the share that matched: green at 52 or
more, red at 48 or less, a dot until ten calls have settled at that interval
(the 5 minute cell needs more than five minutes). Counts fade with a half-life
of two hours of ticks, so recent calls weigh most, and they are saved per coin,
so a new window carries on where the last one stopped. A neutral tile makes no
call, a flat outcome is not counted, and nothing is scored across a feed break.
Hover a cell for its count. Seconds overlap, so these are running reads and not
trade records.

### The weighted call

Each reading's say in the call is how far its hit rate over the next 30 seconds
is above 50%, as a share of all sixteen edges. A reading at or under 50% has no
say, unless inverse votes are turned on in the Experiments tab. The hit rate is the live one pulled toward the recorded one: the recording
counts as 300 calls, so a new window starts on the recorded rates and live
results take over within minutes. The weighted score is the sum of each
reading's say times its vote, from −100% to +100%.

On the recorded rates the two breakout readings carry 29% of the say between
them, because breakouts have the best record; MACD carries 2%.

Replayed without looking ahead on the last 40% of the base recording (rates
learned only from earlier seconds, starting rates from the first 60%):

| Call | Strong: right, share of seconds, average move | Lean | Mixed |
| --- | --- | --- | --- |
| One reading, one vote (the earlier call) | 53.3% ± 1.5, 34%, +0.77 bp | 50.7% ± 1.4 | 49.3% ± 1.9 |
| Weighted | 54.4% ± 2.0, 20%, +0.90 bp | 51.8% ± 1.4 | 50.0% ± 1.4 |
| Weighted, clear winners switched in (the cautious rule) | 54.4% ± 1.9, 23%, +0.86 bp | 51.8% ± 1.4 | 50.1% ± 1.5 |
| Weighted, highest hit rate switched in (the default) | 55.1% ± 1.9, 23%, +0.78 bp | 51.6% ± 1.4 | 50.0% ± 1.5 |
| Weighted, readings under 50% voting the other way | 54.6% ± 2.3, 15%, +0.70 bp | 51.5% ± 1.5 | 50.6% ± 1.3 |

Weighting gained about one point and calls "strong" less often. That gain is
within one standard error, and on the 43 minute live check there was no visible
difference (strong 53.8% ± 4.7 weighted against 54.3% ± 4.3 unweighted). Read
it as a small improvement in the read-out, not as an edge: the payout arithmetic
in [the study](../research/papers/SCALP-1S-STUDY.md) still needs a hit rate far
above these figures.

The replay and the window differ in ways that keep those figures a guide. The
replay's starting rates come from the first 60% of the recording; the window
ships rates from all of it. The replay starts each market with no record; the
window carries its record from one session to the next. The replay scores a
mixed score by its sign to report the mixed tier; the window shows no direction
for it. The replay skips recorded stretches shorter than ten minutes; the window
scores every second.

## Sniper paper bots

In **1s scalp** on Jupiter 1000x, select **Sniper**. The tab starts with hourly
bars. Choose 5 minutes, 1 hour or 1 day independently of the Scalp timeframe.
The newest completed UTC bar supplies a next-open target. Long means positive
spot exposure. Cash blocks entry. An unavailable row explains why it cannot
be evaluated. Start with the interval and source time shown above the list.

**Add bot** starts a paper copy of control A. **On · View** shows its row in
**Paper bots**. **Off · Start** resumes a stopped copy. Each eligible rule has
one slot per interval, even with six custom bots. Compare each
separate tally against A over the same time span. A Sniper bot admits a fresh
strong up call only while its own rule and interval say Long. It ignores
shorts and keeps A’s simulated 1000× payout, timing, reversal exit and
60-second cooldown. Swing is off. A reading that turns to Cash, goes missing
or expires cannot open a trade or cancel a pending paper fill. Normal exits
continue. Each closed trade names its rule and interval in the trades table.
Sniper bots have no **To Auto** action. Reopening the market restores each
saved rule and interval. Running bots request fresh scans even if the
Sniper tab stays closed.

The read-only SolTUI command `scalp.sniper` runs the checkout’s Python
research engine using NumPy and pandas. It reads public Coinbase Exchange
USD spot candles and never substitutes Jupiter oracle ticks for volume.
Only the visible scan and intervals with running bots refresh after each
close. The tab blocks new entries on a failed read and retries after one
minute. **Refresh** requests an immediate read. A host without the command
or a missing USD pair produces no usable scan.

| Spot interval | Rules with sufficient input on SOL | Conditions |
|---|---|---|
| 5 min | 4, 7, 17, 25 | Up to 300 bars. Rule 7 needs a full day and retest. |
| 1 hour | 1, 2, 4, 7, 8, 10, 14, 17, 19, 25 | Up to 1,440 bars for this asset and 300 for its peer. Rule 10 needs 51 completed UTC days. |
| 1 day | 1, 5, 8, 15, 16, 17, 23 | Up to 300 bars. Rotation requires membership in the fixed BTC, ETH, SOL, LTC and LINK panel. |

Availability varies with history, gaps and indicator warm-up. The feed must
reach the most recent close with at least 100 consecutive positive-volume
bars. BTC cannot lead itself. Rule 14 compares BTC with ETH and others with
BTC. A missing panel member disables daily rotation and breadth readings.
Fixed membership introduces selection bias. The rotation figure is this
asset’s allocation against cash. It excludes other portfolio legs.

Rules 3, 6, 9, 11, 12, 13, 20, 21 and 22 need additional feeds. Rules 18
and 24 require hedged packages and cannot confirm a directional entry.
The numbered hypotheses and input definitions are in
`/Users/mitch/dev/solmargintrader/docs/OPPORTUNITY-STRATEGIES.md`

**Spot net** is the sample’s simulated cumulative return with next-open
fills and 27 basis points per side (25 fees and 2 slippage). Positions still
open are marked to the final close without a closing fee. No entries means
no return is shown. Fractional spot exposure never sets paper leverage.
These results do not establish profitable execution on Jupiter. This
display neither reads nor updates the registered SOL forward trial.

## Jump reversals on paper

1. Open **Sniper** on Classic BTC, ETH, SOL or ZEC. Under **Jump reversals**,
   check the status. Allow at least one minute of continuous oracle marks.
   **Watching for a fresh jump** means the next qualifying move can score.
2. Choose **Paper results**. Select **Paired only** and switch **Decision**
   between 3 and 6 seconds to compare jumps with matching direction, size,
   timestamp and receipt time. Clear the filter to include unpaired jumps.
   The counters show the paired and available totals for the selected history.
3. Open a rule to compare delays and the mean after dropping two top trades.
   Open **Forecast accuracy and liquidation timing** to see wait error on
   unresolved jumps separately. A smaller error that includes already completed
   retracements can exaggerate how well the forecast times a future reversal.
4. Use **Pause comparisons** to stop the study independently. **Stop all**
   and **Start all** also control it. Pausing or closing the window discards
   incomplete paths. Completed results stay local. No forecast can request
   an order, arm a watch or change Auto.

### Verify the local model

The fitted data stays private. To provision an unpacked copy, set `REPO` to
the absolute checkout path, `PRIOR` to the prior study output directory and
`JOINT` to the joint study output directory. Use Node 20 or later. Before
installing, make sure an extension reload can safely close the window.
Check the venue for open positions as well as local watches and pending entries.

```sh
node "$REPO/extension/tools/reversal-model.mjs" "$PRIOR/results.json" "$JOINT/models.json"
node "$REPO/extension/tools/reversal-model.mjs" --check
```

The check must report verified forecasts for all four assets at both clocks.
On later checks use only the second command. The installer publishes the
verified bytes in a single step and never replaces an existing file.
If the status is **Unavailable**, check the owner, private permissions and
original study outputs. Preserve any conflicting copy for review. A missing
or mismatched fit leaves the existing bots and their payouts intact.

### Interpret the paper scores

A jump is one oracle update of at least 3 basis points in either direction.
Scoring requires a continuous minute of earlier marks. Each trigger reserves
a minute, even during warmup. A gap over a second breaks the path.
Both clocks measure from receipt
of the jump and use only marks received strictly before the decision. Each
fit uses 80 earlier examples for that asset and clock. It estimates early
liquidation, clearing costs, best favorable move, seconds until the first
half retracement and net return. A wait of zero can mean the move already
retraced. Waits stop at 30 seconds and a missed retracement is marked separately.

**Positive net** uses the combined estimate. **Before retrace** also requires
that the jump has yet to retrace halfway and the neighbor mean stays positive
after dropping its best result. This second rule is exploratory. Compare both
with taking every jump, single forecasts, joint rank and the prior risk screen
(three seconds only). Favorable ranks can still lose money. The reference
simulation fills opposite the jump after two seconds, waits 15 seconds from
fill and allows two seconds to exit. It applies the Classic study's nonlinear
gains, fees, liquidation and profit cap. Only complete paths score. Each clock
reports its own denominator, with skips counted as zero per signal. Expand a
rule to compare delays. A cost crossing during the lock can end in a loss.
The ledger keeps 500 decisions per asset and fit across both clocks.

In **Paper bots**, expand a Classic bot's settings for a second calculation
on comparable closed trades. This uses its own recorded leverage and fills.
Saved extremes cannot resolve the order of two barrier hits. Such records
are omitted, as are voluntary exits without a verified lock. The historical
screen needs at least 20 comparable results on the same recorded timeframe
closed strictly before each call and a positive mean with and without the
largest win. New rows preserve the entry timeframe. Older rows may instead
reflect the timeframe at exit. Rows missing a timeframe are omitted.
For a bot on the same recorded timeframe, matching calls at the exact same
millisecond count once. Conflicting fills or results exclude that group.
Descriptive totals pool the eligible timeframes. The original
control continues to supply observations even when this screen would skip.

The standalone paper Sniper reports `paper_evidence` for up to 30 closed
round trips after both fees. The Kraken paper dashboard shows **Daily
evidence** for up to 30 consecutive matched daily changes in marked account
value. A collection gap breaks the sequence. A verdict requires fresh data,
a priced account and a fill within the measured window. **Pause refresh**
keeps the current rows visible while the stale-data check continues.
Both reports show totals after
dropping the best one and two observations and wait for 20 before classifying
the result. These diagnostics describe sensitivity to a few winners. They
do not establish profitable execution.

## The Experiments tab

The second tab keeps testing other settings of every reading, all the time the
window is open, on the same live ticks.

- **What is tested.** 380 settings of the sixteen readings. The readings with
  the most parameters have the most settings:

  | Reading | Settings | What is varied |
  |---|---|---|
  | MACD | 123 | 41 pairings of a fast average (3, 5, 8, 12, 16 or 20 s) with a slow one (10 to 90 s), each with a signal average of 5, 9 and 13 |
  | EMA cross | 51 | Fast 2 to 30 s against slow 5 to 120 s |
  | Parabolic SAR | 48 | Start and step each 0.005 to 0.05, cap 0.1, 0.2 or 0.4 |
  | Supertrend | 40 | Range of 5 to 60 s, multiplier 1 to 4 |
  | Momentum | 20 | 1 s to 5 min |
  | Breakout | 14 | 5 s to 10 min |
  | Slope, RSI, Z-score, range position, balance of power, ZigZag | 12 each | Windows of 2 s to 10 min; ZigZag 0.25 to 15 bp |
  | Efficiency | 11 | 5 s to 5 min |
  | Heikin-Ashi run | 1 | Has no setting |

  A MACD row reads fast / slow / signal, a SAR row start / step / cap.
- **At which intervals.** Each setting is scored at twelve: 3, 5, 10, 15, 20, 30,
  45, 60, 90 and 120 seconds, 3 and 5 minutes. These are not limited to the
  windows on the Live tab.
- **All settings.** One row per setting, one column per interval, each cell a
  hit rate in percent. A filled cell is a live result. A plain coloured number is
  the figure from the recording, shown until about two intervals' worth of live
  calls have settled. Rows are ranked at the interval chosen in **Rank by**, best
  current estimate first. ● marks a setting a tile uses. **Show** limits the
  table to one reading, for example the 123 MACD rows.
- **In use.** The sixteen tiles: the setting each one uses, its say in the call,
  its live and recorded hit rate at 30 seconds, and the best unused setting of
  the same kind with what the rule will do with it.
- **Switch settings.** Three choices, kept for the next window:
  - **Highest hit rate** (the default). A tile takes the unused setting of
    its kind with the highest current estimate over the next 30 seconds when
    that is at least 1 point above the estimate of the setting it has. Both
    settings need 40 independent calls' worth of settled 30 second calls
    first (1,200 call-seconds, so at least 20 minutes of ticks), and a tile
    that changed keeps its setting for 30 minutes. The estimate is the live
    hit rate, pulled toward the recorded one (the recording counts as 300
    calls). Any setting may be chosen, however many bars it needs. The window
    looks every 30 seconds; **Best other** says what it is waiting for.
  - **Only when clearly ahead.** The earlier rule, which almost never
    switches. Both settings need the same 40 independent calls' worth; the
    challenger's cautious estimate (the lower end of a 90% Wilson interval)
    must be above the current setting's live rate; the challenger must be at
    least 52% right; the recording must not rank it below the current setting;
    and a tile that just changed is left alone for ten minutes.
  - **Never.** Tiles stay as they are.

  A setting never replaces another kind of reading, and no two tiles use the
  same one. Each switch is listed under **Switches**.
- **Warm-up.** The grid is ready 78 seconds after opening or after a feed
  break, whatever is switched in. A chosen setting that needs more bars than
  the window has (MACD 20 / 90 needs 270) leaves its tile on the starting
  setting until it has them; **In use** says which setting is waiting.
- **Readings under 50%.** **Sit out** (the default): a reading whose hit rate
  is at or under 50% has no say in the call. **Vote the other way**: its vote
  is turned round and counts by how far under 50% it is. A tile counted that
  way is marked ⇄.
- **Inverse-vote experiment.** Both versions of the call are made every second
  from the same sixteen readings, whichever is in use, and each is scored
  against the price 30 seconds later. The table shows the live hit rate of
  each one's strong calls and of its strong and lean calls together on this
  coin, beside what the replay of the recording gave. ● marks the one in use.
  The line under it names the readings that are under 50% at that moment.
- **Starting settings** puts every tile back; the tiles then stay on them for
  the rule's hold time (30 minutes for **Highest hit rate**), so choose
  **Never** to keep them longer. **Forget results** (two presses) throws away
  what was learned for this coin, including the inverse-vote record.

Switching and inverse votes change only the read-outs. They never touch the
order panel, an armed level or a press on the Jupiter page.

What was learned by an earlier version of the grid is kept: a saved record is
carried over setting by setting, and the new settings start from their recorded
rates.

What to expect from the default rule: a tile changes about once in seven
hours of ticks, mostly early on, and the call is no better for it. Replayed on
the later part of the base recording the rule changed a tile's setting 61
times in 26 market-hours, tiles ran on a switched-in setting 89% of the time,
and strong calls were right 55.1% ± 1.9 of the time against 54.4% ± 2.0 with no
switching. On the two short live recordings it was 53.0% against 53.8%, and
48.3% against 49.6%. None of those differences is larger than its error.

The first version of this rule had no limits: it switched whenever another
setting's estimate was higher. Replayed, that changed a tile 1,994 times in the
same 26 hours, about five times per tile per hour, for the same result (54.7% ±
1.9). The three limits were added to stop the churn, and
[the study](../research/papers/SCALP-1S-STUDY.md) lists the six combinations
that were replayed; they were chosen for calm, not for a higher score.

Why it does not help: settings of one reading differ by a point or two over 30
seconds (MACD 12 / 26 / 9 was right 50.5% of the time on the recording and the
best of the 123 MACD settings 51.6%), and a hit rate measured over two hours of
ticks is uncertain by more than that, so the highest of many rates is partly
the luckiest. The setting a tile shows is the one that has done best lately,
not one known to be better.

What to expect from inverse votes: nothing to gain so far. Over 30 seconds no
setting was reliably wrong. On the first 60% of the recording 26 of the 380
were under 50%, the lowest at 48.9%, and betting against those on the rest was
right 49.7% ± 0.9 of the time. Inside the call, turning under-50% readings
round made strong calls 54.6% ± 2.3 on 15% of seconds against 54.4% ± 2.0 on
20%; on the first live recording 49.7% ± 5.4 against 53.8% ± 4.7. Together
with the default switch rule it was 55.1% on the recording, the same as
without inverse votes, and 50.6% ± 5.3 and 44.3% ± 5.6 on the two live
recordings. The live table is there to show if that changes.

Processing: reading all 380 settings takes about one millisecond per second of
ticks in the window, and the whole study replays in about a minute on one
machine. No second machine is needed for a grid this size or one several times
larger.

What the intervals show on the recording: every reading is right more often
over a few seconds than over 30. The median setting was right 53.4% of the time
over 3 seconds, 50.8% over 30 seconds and 50.4% over 5 minutes; the best
breakout 63% over 3 seconds and 54% over 30. A higher hit rate over a shorter
interval is not a better trade: the move in 3 seconds is a fraction of a basis
point, positions cannot be closed before 15 seconds, and the 1000x payout pays
nothing on wins under 0.2 bp. The call therefore stays on 30 seconds; the tab
shows the other intervals so they can be judged.

Results are kept in the browser's local storage, one record per coin. Two
windows on one coin each save their own results and the last one to save wins.
A stored record that does not fit this version's grid, or holds counts larger
than a live record can reach, is ignored.

### Slope ladder and reversal timing

For each window the slope is the least-squares slope of the closes, in basis
points of price per second. **Change** is the second derivative of a
least-squares parabola through the same window, in basis points per second
squared. A positive change means the slope is increasing. When slope and change
share a sign the move is steepening; when they differ it is fading.

**Held** counts the seconds since the slope last changed sign. **Avg / max** are
the mean and longest completed runs between sign changes in this session. A run
is timed only when both of its ends were seen: the run in progress when the
window opened, or when the feed broke, is left out. Hover a row for the recorded
baseline. In the recording a window's slope kept its sign for about the length
of the window on average (5.9 s for the 5s slope, 287 s for the 5m slope), which
is what a random walk produces. The longest runs were 72 s and 1,616 s.

### Slope accuracy gauge

The **Hit** column scores each window's slope as a call. Every second on which
the slope points up or down is checked 30 seconds later against the move from
that second's close. The gauge shows the share that matched over the calls
settled in the last ten minutes, as a bar centred on 50%, with the count. A flat
slope makes no call, and calls open when the feed breaks are dropped. Seconds
overlap, so the gauge is a running read and not a trade record. In the recording
the 5 second slope matched 51.6% of the time and the 5 minute slope about 50%.

## On the Jupiter Perps page

The **Perps paper** overlay on a Perps market (`https://jup.ag/perps/long/USDC-HYPE`
and the other SOL, ETH, BTC, ZEC and HYPE routes) has the same **1s scalp**
button. It opens this window for that market with every read-out: the call, the
chart with its projection, the trend grid, the slope ladder and the Experiments
tab. The price is the same public oracle stream, which covers all five markets.

What the order panel does there depends on the market.

### HYPE and ZEC: entries and a window-run take profit and stop loss

Jupiter offers no take profit or stop loss on these two beta markets. The page's
own code renders the positions row's TP / SL cell as `-- / --` with the text
"Take Profit / Stop Loss is not available for HYPE" (or ZEC), and the venue's
public market terms at `https://api.gum.ag/app/perps/markets` list market,
limit and post-only orders only. So on these markets the window runs the take
profit and stop loss itself, as it does on 1000x.

| Step | What the window presses on the Jupiter page |
| --- | --- |
| Long or Short | The side switch if it is on the other side, a leverage preset if you chose one, **HALF** or **MAX**, then the form's own **Long/Buy** or **Short/Sell** button, once |
| A level is reached (Press Close mode) | That position's own **Quick close** button, once, then **Confirm** if the page asks "Close Entire Position?" |

- **Size** is half or all of the USDC the page shows as available. A quarter and
  three quarters are not offered: the page has no button for them, and the
  window never types an amount on this page, because nothing on it would prove
  the page took a typed figure.
- **Leverage** is Page (whatever the form shows) or two of the page's presets:
  10× and 25× on HYPE, 25× and 50× on ZEC.
- **Stop loss** must sit inside the liquidation price, which the window reads
  from the position's row. Before a position exists, the "¼ liq." chips and the
  notes use an estimate: 1 / leverage less the first maintenance tier (200 bp on
  HYPE, 100 bp on ZEC). At 25× on ZEC that is 300 bp.
- **Estimated result** is the leveraged move less both taker fees (3.5 bp of
  position size each way).
- **Which price.** Levels are judged on the oracle price the window watches,
  not on the page's own mark price. The window shows how far apart the two are,
  refuses to arm when they differ by more than 25 bp or when the page has not
  been read in the last few seconds, requires a stop to sit at least 25 bp
  inside the liquidation price, and sounds its "not protecting" alarm if the
  two drift further apart than that while a level is armed.
- **One position per market.** This venue keeps one net position per market,
  so while a position in the window's market is listed, Long and Short are
  off: a second order would add to, shrink or flip it.
- **Leverage "Page".** The leverage the form shows when you press must still be
  there at the submit press, or nothing is pressed.
- The order form must be on its **Market** tab and the **Positions** tab must be
  showing.

The same rails as on 1000x apply: Long and Short are locked in every new window,
alert-only is the default, only real clicks count, one request is never
repeated, the extension never signs, and "Close All" is never pressed. A close
request finds its position by market, side and entry price; it selects the
Positions tab if another tab is showing; it confirms only a "Close Entire
Position?" question that names the same market and that its own press caused;
and a window opened on one venue is refused by the other venue's page.

**The window must stay open.** The take profit and stop loss exist only while
this window and the Jupiter tab are open and the price stream is fresh. A close
is a market order and the wallet may still ask for approval; until it is
approved nothing closes. At 25× to 50× that is a real limit: treat the stop as
a helper, not as a guarantee.

**Not verified on the real page.** The order form's controls were read on the
live HYPE page on 2026-11-28. No position was open, so the position row and the
close steps were taken from the page's code alone, and neither an open nor a
close has been exercised. The first real use is the first live test of each
press. Start in alert-only mode with a small balance, and check that the
listed position, its entry and its liquidation price read correctly in the
window before relying on Press Close. If the page's markup differs, the bridge
refuses and says why; it does not guess.

### SOL, ETH and BTC: read-outs only

There the window presses nothing and its order panel is replaced by a note.
These markets have Jupiter's own **Add TP / SL** in the positions list, which
Jupiter runs without any window staying open (seen in the page's code; not
exercised). Pressing that control from the window is not built.

The read-out's figures were measured on the 1000x oracle price, not on the
Perps mark price, and the average move after a strong call (under 1 bp) is
smaller than the fees to open and close a Perps position: about 7 bp of
position size on HYPE and ZEC, more on SOL, ETH and BTC.

## Opening a position

In short, on the Jupiter 1000x tab (not the Perps page):

1. Put the Jupiter page on the market you want, in **Classic** mode, with its **Positions** tab showing, and connect your wallet there.
2. Press **1s scalp** on the overlay. The window must be opened this way; a window opened by its address alone cannot reach the page.
3. In the window choose **Size** and **Leverage**, and type a take profit and stop loss if you want them (or press **No TP/SL**).
4. Press **Long** or **Short** once. That sends the order to the Jupiter page.
5. Approve in your wallet if it asks. When the position is listed, the levels you typed are armed from its real entry.

Long and Short are never greyed out. The line under them says that they are ready, or why a press would not go through ("A press would not go through: …"); a press that cannot go through reaches nothing on the Jupiter page and shows the reason. The badge beside **Order** is only the take profit and stop loss watch: **TP/SL off** means no level is being watched and does not block an entry. **Arm** is for a position that is already listed; it is off while none is.

| Step | What happens |
| --- | --- |
| Size | Choose ¼, ½, ¾ or All of the funds available for the pay token selected on the Jupiter page. A quarter, half and all press the page's own **25%**, **Half** and **Max**. Three quarters has no page button: the window presses **Max**, reads the amount, types three quarters of it and waits for the page's own line under the amount to change. In every case the amount the page then shows must be within 85% to 100% of that share of the balance it shows, or nothing is pressed. **$** (the owner, 2026-11-29: to test live trades at the page's smallest entry) types an exact dollar amount instead, from $5 up with at most two decimals. It is typed only when the pay token the page shows is a dollar stablecoin (USDC, USDT or JupUSD; otherwise "5" would mean 5 of that token), only when the page shows at least that much available, and Long or Short is pressed only once the page's own line under the amount has changed to show it took the figure. Typing a figure chooses **$**. The figure is remembered, and so is choosing **$**: a window opened after one left on **$** starts on **$**, so it does not fall back to a share of the balance. A share (¼ to All) is never remembered; without **$** a window starts on ¼. Live Auto trades use the same size, and the Auto line says what each live trade opens. Not offered on the Perps page, which this window never types into. |
| Leverage | **Page** uses whatever the Jupiter page's order form shows. **500×** or **1,000×** presses that preset on the page before the size is set, and refuses if the page does not switch. The choice is never remembered: each window starts on Page. |
| Levels | Leave **as** on *bp from entry* and type a take profit and a stop loss in basis points, or press **No TP**, **No SL** or **No TP/SL**. A stop loss at or beyond the bust distance (9.8 bp at 1,000×, 19.8 bp at 500×) is refused before anything is sent. |
| Press | One real click on **Long** or **Short** sends. A scripted click does nothing, and the second half of a double-click is not a second order. While a request is out, another press sends nothing. It works while Paper or live Auto runs, and the new position gets the levels typed here: Auto's trade has a watch of its own (see **A hand call while Auto runs**). A take profit or stop loss live on another hand position does not stand in the way: the new position then opens without levels, and the line under the buttons says so beforehand. |
| Send | The window asks the Jupiter tab once. The tab checks that it is on this window's market and in Classic mode, sets the size, waits for the page to accept it and presses the page's own Long or Short button. The page uses the leverage it shows. |
| Arm | When exactly one new position for that market, side and leverage is listed, the window selects it and arms the levels from its real entry price, in the mode chosen under **At a level**. If price has already passed a level by then, the guard arms anyway and acts on the next quote. If arming fails, it says the position is open without its levels, with a notification and tone. |

The request is never repeated. If the tab does not answer, the window says the
outcome is unknown, keeps the entry blocked and keeps watching for the position.
If no new position is listed within 60 seconds it says so; one listed within
the next ten minutes (a wallet prompt answered late) is still adopted and its
levels armed. The tab refuses a second entry while one is in progress or within
five seconds of the last, and gives up instead of pressing if the form takes
more than six seconds to settle, as it can in a hidden tab. Entries are refused
while a Close is being pressed, and while the positions list cannot be read in
full: the new position is found by comparing the list before and after. Chrome
asks before closing the window while an entry is out.

### A hand call while Auto runs

Since 0.46.0 the Order box is headed **Manual live trade** and its buttons read **Live long** and **Live short**, so it is plain that one press opens a real position on the Jupiter tab (the owner asked for a manual live position button on 2026-11-30, not seeing that these were it). The line under them says, before any press, either "Ready: one press of Live long or Live short opens … , a real position on the Jupiter tab" or exactly why a press would not go through right now. The buttons are never greyed out.

The owner, 2026-11-29: "I need the ability to make a manual live call w/ TP/SL
while paper or auto trades are going on." Since 0.41.0 the window keeps two
take profit and stop loss watches, each on its own position:

| Watch | Position | Levels | At a level |
| --- | --- | --- | --- |
| Order box | One opened by hand (Long or Short here), or one chosen under **Position** and armed | The Order box's take profit and stop loss | **At a level**: Alert only or Press Close |
| Auto | The live Auto trade | **Auto's levels** in the Auto box, in basis points from the trade's entry | Always Press Close |

- Paper Auto, Paper Blitz and the paper bots press nothing on the page and use neither watch, so a hand call beside
  them is the same as one with Auto off. Paper Auto plays Auto's levels itself (0.42.0, below).
- With live Auto running, a hand **Long** or **Short** opens a second position with the Order box's levels armed
  from its own entry. Auto's trade keeps its own levels and its own closing rules. A level or a signal closes only
  the position it belongs to: the page bridge presses the Close of the one row that matches that position's market,
  side, leverage and entry, and refuses when two rows match.
- When both fire, the window presses each Close in turn, one request per position per pass, so a close waiting out
  one position's 15 second hold never holds up the other's stop loss.
- On 1000x a position opened by hand no longer stops Auto: Auto waits only while its own last trade is still listed
  or watched. On the Perps page there is no live Auto, and an entry still needs the market to have no position.
- The **Position** list marks Auto's trade (**· Auto's trade**), and **Arm** refuses it while Auto's watch is on it.
  Once Auto is off, **Stop watching** under it ends Auto's watch, and the position can then be armed from the Order
  box.
- The chart draws Auto's levels as **auto TP** and **auto SL**, beside the Order box's.
- Auto's levels are remembered and locked while Auto runs. A window saved before 0.41.0 copies the Order box's
  levels to Auto's once if they were set the way Auto used them (distances, Press Close); the Order box keeps them.

### Updates wait for a live watch

A side agent, 2026-11-29: an update the main agent ships can reload the extension, and a reload closes the scalp
window, so a live stop loss stops being watched. Chrome loads the extension from the main checkout, and the service
worker reloads it within a minute of new code landing there (`src/core/autoreload.js`). It did so at 22:59 UTC that day,
under an open window. Until 0.43.0 that reload waited only for the grid engine and SolTUI.

Since 0.43.0 a scalp window that watches a live position writes a heartbeat to `chrome.storage.session` every 5
seconds (`src/core/live-watch.js`), and the reload waits while any heartbeat is under 20 seconds old. A live watch is a
take profit or stop loss armed on a live position (Alert only too), an entry in flight, or live Auto: the same things
that make the window ask before it closes. The reload checks again inside its lock, and a heartbeat read that fails
counts as a watch, so the update waits rather than the stop.

- The version badge then reads **vX · update waiting** (amber), with when the wait began in its hover text. The update
  loads by itself within a minute of the last live watch ending: the trade closes, the levels are disarmed, or the
  window is closed.
- Paper does not hold an update back. A paper run under way is dropped when the window closes.
- A manual reload (chrome://extensions) or a browser restart still closes the window. Before either, close live
  positions or keep the Jupiter tab in view, then reopen the window and check the trade is watched.

### Auto's levels in Paper

The owner, 2026-11-29: "Yes paper should act exactly like live." Until 0.42.0 Paper ignored Auto's levels, so
paper results never showed what a stop would have done to a trade that live Auto would have stopped. Since 0.42.0
Paper plays them the way the live watch plays them on a live trade:

| Step | Live Auto trade | Paper Auto trade |
| --- | --- | --- |
| Levels | Auto's take profit and stop loss, resolved from the real entry (`exit-guard.js` `resolveLevels`) | The same distances, resolved from the paper entry by the same function |
| Trigger | The first fresh oracle quote (2 s or younger) past a level; the stop is checked first | The same check (`crossed`), on every quote and on the 250 ms clock |
| Inside the hold | The watch triggers, and keeps pressing Close while the page shows its 15 s lock | Close is pressed the moment the hold ends |
| After the trigger | One close; the price coming back does not undo it; a signal adds no second close | The same |
| The close | Lands when the venue fills it | Lands after the paper close delay (5 to 10 s by default), at the oracle price then |
| Liquidation | Can overtake a pressed stop on a fast move | The same: the paper liquidation check keeps running until the close lands |

- A stop loss alone is a way out in Paper, as it is live. Paper refuses to start with a stop at or beyond its
  liquidation distance (9.8 bp at 1,000×, 19.8 bp at 500×), as a live entry refuses a stop at or beyond the bust.
- The Auto watch line shows the paper trade's levels (**Paper trade watched: TP … · SL …**), and then which level
  fired and when its close lands. The status line names the level (**closing (stop loss)**).
- Each trade row records the run's levels in **takeProfitBps** and **stopLossBps**, and the reason it closed
  (**takeProfit** or **stopLoss**).
- The paper bots and Paper Blitz have no live version and still carry no levels.
- The paper trades on ZEC from 2026-11-29 were replayed on the recorded oracle path (the recorder's price at each
  recorded close is within a median 0.03 bp of the trade's exit) with the owner's levels (10 bp, 4.95 bp), timed as
  live and as Paper now is. A level crossed inside the hold waits for the hold to end, the close lands 5, 7.5 or 10 s
  after the press, and liquidation is checked on every tick until it lands. They are the 53 trades of the paper
  bots A to F and Custom 1. Paper Auto made none that day, and the 8 Paper Blitz trades are left out, because a
  Blitz has no early close for a level to press. Totals are in % of one trade's collateral:

  | Leverage | Recorded (no levels) | With the levels, close lands 5 s / 7.5 s / 10 s after the press | Liquidated |
  | --- | --- | --- | --- |
  | 1,000× (11 trades, bots A and B) | −190.7% | −23.6% / +67.0% / +26.1% | 4 / 4 / 5 of 11 |
  | 500× (42 trades) | +464.4% | +604.2% / +450.5% / +592.9% | 0 |

  At 1,000× the stop helps, by about 165 to 260 points on these 11 trades, but 4 or 5 are still liquidated: the
  9.8 bp bust is close enough that a fast move passes it in the 15 s hold or while the close is landing. At 500× the
  result swings with the close delay and shows no reliable change. Two earlier versions of this replay were wrong.
  The first put every stopped trade out at exactly −4.95 bp (−37.8% at 1,000×, no liquidations), ignoring the hold
  and the close delay. The second still counted the 8 Blitz trades as if a level could close them, and called the
  trades Paper Auto's. Eleven trades on one day of one coin settle nothing: judge the stop on the Paper results from
  0.42.0 on, which follow live timing.

## Auto trading and the big-move timer

Both are off or idle when a window opens, and nothing about them is remembered between windows.

### Auto

The **Auto** group under Long and Short has three modes.

| Mode | What it does |
| --- | --- |
| Off | Nothing. |
| Paper | On each next strong call a pretend trade is pressed and timed the way a real one fills (see **Paper timing** below), paid the way a real one is after fees and the payout rules at the leverage chosen (see **Paper payout**), and scored when its close lands or it is liquidated. **Auto's levels** close it exactly as they close a live trade (0.42.0). Nothing is pressed on the Jupiter page. |
| Live | On each next strong call the window opens the trade itself, exactly as if you pressed Long (strong UP) or Short (strong DOWN): the size and leverage in the order panel are used, through the same checks, and **Auto's levels** (0.41.0: its own take profit and stop loss, always pressing Close) are armed from the trade's entry. It then closes the trade by the rules below. |

**Enter on** (0.35.0): any strong call, only one that is also a **Turn**, or only one that is also **Very strong**. A swing is not held back by it.

**Defaults** (0.37.0; the owner: "Make the least bad strategy options the default"). The window starts on the least bad backtested strategy that 1000x can trade (`AUTO_DEFAULTS` in `src/1000x/scalp-auto.js`; bot C in the suite):
- Enter on **any strong call**.
- **Close at the next strong opposite call** On, and **Take what you can get** On with the 5 s slope; the other closing rules Off.
- After the hold, a **new signal** only.
- Cooldown **60 s**.
- **Swing** On, only while the closing call is **Very strong**.
- Paper payout: the 1000x payout at **500×**.

1000x offers only 500× to 1,000× (in steps of 100), so the backtest's 100× rows, which lost less, cannot be traded there. The paper payout now refuses a 1000x leverage that 1000x does not offer; Perps still takes any leverage up to its cap. This default lost on every recording: −4.94, −2.21, −0.52 and −5.02% of the collateral per trade. Least bad is not a winner. Saved settings from before keep what was chosen; an after-hold reading still on the old default and a coin's 1000x payout still on 1,000× move to the new defaults once. Live trades use the leverage set on the Jupiter page: set 500× there to trade what this default tests.

What counts as a signal. A **strong** call is a weighted score of 75% or more one way. Auto acts on the **next** one: a strong call already showing when you switch on is ignored until it clears or turns the other way. A strong call that arrives while an entry cannot be pressed (the Jupiter tab is on another market, Auto's last trade is still listed, no fresh price) is dropped, not saved for later. Lean and mixed calls never open a trade.

Four closing rules, each an **On / Off** radio pair, all Off by default:

- **Close at the first reversal against me.** The first second the call is a lean or a strong the other way. A mixed call is not a reversal.
- **Close at the next strong opposite call.** A lean the other way does not close it; a strong one does.
- **Close at the second strong opposite call** (the owner, 2026-11-29). The first strong call against the trade is let pass; the second closes it. Each time the call turns strong against the trade after the hold counts once, however long it stays strong; under *the call showing* a strong call already against it when the hold ends is the first, under *a new signal only* it is not counted. With the rule above also On, the first call closes the trade and this one never comes.
- **Take what you can get** (the owner, 2026-11-29). After the hold, close a trade that is **in profit after fees** as soon as the chosen slope (5 s by default; 10, 20, 30, 60 s or 5 min) stops going its way: not rising for a long, not falling for a short, flat counting as stopped. It never closes a losing trade, so it is not a way out on its own: another closing rule (or, live, Auto's stop loss) must be On too. Paper values the trade by its **Paper payout**; live by the 1000x payout at the leverage the position is listed with, and not at all if that cannot be read. A paper close still lands 5 to 10 seconds after it is pressed, so the profit at the press is not promised at the close: the trades table shows what it came to.

**Swing** (On/Off, Off by default): when a trade is closed by a strong call the other way (either opposite rule), Auto opens a trade that way as soon as the close has landed, while that call still shows. It skips the cooldown and does not wait for a new call; it counts against Max trades. A close by any other rule, or a call that has faded by the time the close lands, opens nothing.

Two filters sit under Swing (the owner, 2026-11-29), both Off by default and both applying only with Swing On. **…only when the call is Very strong** opens the swing only while the closing call is also Very strong (see **Very strong**). **…only when the [5 s] slope points the new way** opens it only while the chosen slope (5, 10, 20, 30, 60 s or 5 min) is falling for a swing short or rising for a swing long; flat does not count. With both On, both must hold on the same second. Until they do, the swing waits as long as its call shows, and the status line says what it is waiting for; if the call fades first, nothing opens and the cooldown applies to the next entry. On the recordings, a strong call kept less of its move after a 5 second entry when it was Very strong or when the slope before it was already its way ([SIGNAL-SHADOW.md](../research/papers/SIGNAL-SHADOW.md), "By context"). That was measured on entries in general, not on swings, so these filters are there to be compared in Paper.

**Any rule that fires closes the trade.** Rules turned On and Auto's take profit and stop loss all work at once, and the first one to happen presses the position's own **Close** once. If two fire on the same second, the strong opposite call is the reason recorded. The line under the radios lists what will close the trade right now. A close is the page's own **Close** button, pressed through the same path as a take profit or stop loss, including the wait while the page still shows its minimum-hold countdown. Both signal rules apply only to a trade Auto opened. Auto's levels always press Close; **At a level** in the Order box is for hand trades. Paper plays Auto's levels exactly as live (0.42.0, under **Auto's levels in Paper**).

Rails, all in code (`scalp-auto.js`, `exit-guard.js`):

- **Real click to switch on.** A scripted change does nothing. Every window starts with Auto off.
- **A way out is required.** Live needs Auto's stop loss (basis points from entry) or a closing rule turned On. Paper needs a closing rule, because a paper trade has no stop. While running, the last way out cannot be turned Off.
- **One Auto trade at a time**, and none while Auto's last trade is still listed or watched. Since 0.41.0 a position opened by hand does not stop it on 1000x (each position has its own watch); before, any listed position did. A **cooldown** (default 60 s, any whole number from 0 to 600, remembered, locked while Auto is on) passes between a close and the next entry; a swing skips it.
- **A trade cap.** *Max trades* (default 3): up to 10,000 in Paper, at most 20 in Live, a cap on real money. Auto switches itself off when it is reached. **Run forever** (Paper only, 0.35.0) removes the cap: Paper opens trade after trade until switched off or stopped by something it cannot explain; Live refuses it.
- **It stops at the first thing it cannot explain.** An entry that is refused, not seen in the position list, or has an unknown outcome; a trade it cannot watch; a close that could not be pressed or was not confirmed. It never retries an entry. A notification says why.
- **A trade with no levels is still watched** (Auto's watch arms without levels) so that a closing signal can press its Close. If Auto is stopped while such a trade is open, the notification says it has no exit left.
- Closing the window while Live is on asks for confirmation.
- **Live is for 1000x only.** On the Perps page's HYPE and ZEC markets Live is refused and Paper works, because neither an open nor a close from this window has been exercised on that page, even by hand.

#### Paper bots

Open **Paper bots** beside **Sniper**, or use the shortcut in the order
panel. The tab uses the full window width. On narrow windows each bot has
a separate block with labelled results. The order controls remain below
the tab. An active live watch has a shortcut back to those controls.

- **Manage**. The six built-ins, custom bots and added Sniper filters start
  On. Switch a bot off to pause it for this market. **Stop all** discards
  unfinished simulations. **Start all** clears those stops.
  **Add from Auto settings** starts a paper copy with the current settings
  (up to six custom bots). **To Auto** copies settings while Auto is off
  and leaves its take profit and stop loss alone. Sniper bots have no
  **To Auto** action. Keep one Scalp window open per market to collect data.
- **Compare**. Sort by total net or trade count. Each row shows the current
  state, closed trades, win rate, average net, total net and last close.
  Win rate counts positive net results divided by all closed trades, including
  flat trades. Total net adds each return as a percentage of one trade’s
  collateral. It assumes equal collateral and does not compound. A dash means
  there is no measured result. **Settings** includes liquidation counts, exits,
  timing and, for built-ins, separate historical backtest evidence.
- **Choose a period**. **Saved history** uses the last 1,000 records shared
  by the coin’s trades table. Only completed, priced paper bot trades for
  this coin and venue count. Manual trades, Auto and Blitz are excluded.
  **This window** shows the last 1,000 bot closes recorded by this window
  since opening it. Unfinished simulations reset on reload. A missing price
  at entry discards that attempted fill and the bot waits for a new signal.
- **Inspect trades**. Choose **Trades** on a row to filter the history.
  Each row shows local close time, side, entry, exit, duration, exit reason
  and net. **Download CSV** exports all pages in the filter. New trades
  keep a bot ID. Older trades match by exact name only when unique.
  Unmatched records remain in **Removed or unmatched bots** and count in
  the overall results. Removing a bot keeps its closed records. Clearing
  the coin’s trades table also clears its saved paper history.

The six built-in bots (`src/1000x/scalp-bots-data.js`, chosen by `tools/scalp-bots-suite.mjs` from the backtest by a fixed rule): **A** the simplest setting as a control (enter on any strong call, reversal, the call showing, 60 s cooldown, 1,000×); **B** the best of the three above zero on both base halves (enter strong, second opposite, a new signal, no cooldown, swing with the 5 s slope, 1,000×); **C**, **D**, **E** the three least bad by their worst sample among the leverages 1000x offers (enter on any strong call, the next strong opposite call with take what you can get, a new signal after the hold, 60 s, a swing, at 500×; C is the window's defaults); **F** the best Turn entry by its worst sample (second opposite with take what you can get, 500×). Since 0.37.0 the suite holds only strategies 1000x can trade (500× to 1,000×). **None of them won the backtest**: they are there to be tested forward on live prices. In the window Very strong also counts the crowd, which the backtest could not, so C's swing into a Very strong call happens less often there.

**The backtest** ([SCALP-PAPER-BACKTEST.md](../research/papers/SCALP-PAPER-BACKTEST.md), 2026-11-29) ran the window's own Auto engine in Paper over the recordings for all 936 combinations of entry choice, closing rules, after-hold reading, cooldown, swing and leverage. None made money on all four samples; none was clearly profitable; 559 lost clearly. Every setting lost on average at every leverage: −5% to −13% of the collateral per trade at 1,000×, about −1% to −2% at 100×. Take what you can get made losses larger on the base recording.

**Short only** ([SHORT-ONLY-SCALP.md](../research/papers/SHORT-ONLY-SCALP.md), 2026-11-29): the owner asked whether the ZEC short-only pattern holds on the scalp. It does not. With `tools/scalp-backtest.mjs --sides`, short-only did worse than long-only on all four recordings (it beat long-only in 0 to 329 of 936 strategies), and no short-only strategy was positive with 95% confidence on any of them. Every recording rose; the earlier ZEC short-only win came while ZEC fell 25.8% over the 21 days. Over 25 to 40 seconds, the side of a trade is a bet on the session's direction. Since 0.44.0 **Short only or long only?**, under Paper bots, runs this test from the window: it asks SolTUI's native host to run `extension/tools/scalp-sides.mjs` (the soltui command `scalp.sides`, about 4 minutes), then shows a row per recording (drift, strategies better short-only, the two medians, the best short-only and how many were positive with 95% confidence) and a verdict. It presses nothing and changes no setting. Without SolTUI's host it says so. By hand: `cd extension && node tools/scalp-sides.mjs`.

**Short only in down markets, long only in up markets** ([SHORT-ONLY-REGIMES.md](../research/papers/SHORT-ONLY-REGIMES.md), 2026-11-30). A down market is both the 1 h and the 1 d slope below zero at the call second, each fitted only to prices up to that second; an up market, both above. On 28 days of Binance one-second data (5 coins, 12.0 million seconds) all 77 strategies tested lost in every market. Short-only did slightly worse in down markets than in up ones, gating short-only to down markets (or long-only to up markets) changed nothing measurable, and the next 30 seconds drifted down slightly whatever the slopes said. On the recorder's oracle (11-28 to 11-30) there was no down market to test; in its rising hours, long-only gated to up markets did better, as the side that matches a session's drift always has. `extension/tools/scalp-regimes.mjs`, over `research.scalp_1s_regime_calls`.

What the numbers say about it, read before switching Live on. A strong call was right 54% to 55% of the time over 30 seconds on the recording, and [the study](../research/papers/SCALP-1S-STUDY.md) found the 1000x payout needs far more. Whether closing at the first reversal beats holding to a stop has not been tested: [the lag study](../research/papers/LAG-STUDY.md) did not look at the window's own calls. Use Paper first and read its result line and its log. Live auto trades are real orders in a product with 1000x leverage; the stand-in page in the browser test is not the real page, and a live open and close from this window on the real Jupiter page have not been exercised by Auto.

A paper result has two parts: the price move from the oracle price when the paper position started to the oracle price when its close landed, in basis points, and what that paid, as a percent of the trade's collateral, after fees and the payout rules (**Paper payout** below). The status line totals both: how many trades made money after fees, the net total as a percent of one trade's collateral (every trade puts up the same), and how many were liquidated.

#### Paper payout

Chosen under **Paper payout** in the Auto group (the owner, 2026-11-29), remembered per coin, locked while Auto is on. The read-out under it states the liquidation distance and what the fees take at the leverage typed.

| Choice | What a paper trade is paid | Liquidated |
| --- | --- | --- |
| **1000x payout** (default on 1000x) | The 1000x program's own arithmetic (`scalp-model.js` `quotePosition`, as [Jupiter's profit and fees page](https://docs.jup.ag/user-docs/trade/1000x/profit-and-fees) gives it): a close fee of 0.2 bp of the position size comes out of the collateral on every close and liquidation (2% of it at 1,000×, 1% at 500×), a win under 0.2 bp pays nothing, a larger win pays 0.9 × size × d² ÷ (d + c) on the part d of the move above 0.2 bp, at most 25 times the collateral, less a win fee of 3% (4% on the part of the adjusted profit from $5,000 to $10,000, 5% above). It reproduced Jupiter's realized PnL to the micro-dollar on all 1,344 closes and 1,481 liquidations read from its public history on 2026-11-29 (`tools/verify-1000x-payout.mjs`). A 5 bp win at 1,000× pays about +24.7%; a 1 bp win still loses 0.4%; 5 bp against loses 52%. | 1/leverage less the close fee against it: 9.8 bp at 1,000×, 19.8 bp at 500× (the lowest 1000x offers). |
| **Perps** (default on the Perps page's HYPE and ZEC) | The leveraged move less a fee each way: (move − 2 × fee) × leverage. Fee defaults: 7 bp on SOL, ETH and BTC (6 bp base plus at least 1 bp impact), 3.5 bp on ZEC and HYPE. Leverage is capped at the market's own limit (250× on SOL, ETH and BTC, 50× on ZEC, 25× on HYPE); a coin with no Perps market is refused. | 1/leverage less both fees and a buffer: 20 bp maintenance on SOL, ETH and BTC; on ZEC and HYPE the first maintenance tier (100 or 200 bp) plus the 75 bp liquidation fee. That gives the distances in [the Perps paper guide](JUPITER-PERPS-PAPER.md): 6 bp at 250× and 166 bp at 50× on SOL, 18 bp at 50× and 218 bp at 25× on ZEC. The live estimate for a real ZEC or HYPE position uses the same terms (since 0.48.0). The JLP additive impact fee, paid only when the coin's last-minute long/short flow is above its threshold ($1M on SOL) and the trade adds to it, is left out unless the fee is raised to include it. |

The lower the leverage, the further away the liquidation. A paper trade is liquidated, losing all its collateral, the moment the oracle price passes that distance at any point while it is open, inside the hold and while a close is landing, not only at its close. Leverage is a whole number from 1 to 1,000. Left out: borrow and funding (a small fraction of a basis point over a trade of a minute or two), price impact beyond the fee, and network fees. A live trade is paid by the page; the trades table gives no net figure for it.

#### Trades table

Every finished Auto trade on the coin, paper and live, newest at the top, kept in this browser between windows (the last 1,000 per coin, under `jupiter1000xScalpTrades.<coin>`). The table shows the call time, side, entry and exit, the move, the furthest the price went for and against the trade while it was open, the leverage and payout it was paid at, the net result, what closed it and how long it took from the call. **Live and hand trades (since 0.34.0).** A position this window opens with Long or Short (by hand or by live Auto) gets a row when it leaves the page's list: *hand* or *live* in the Mode column. Its real result is then read from Jupiter's public history of the wallet's closed positions, the data behind the page's own History tab: the price the close filled at (Exit), the realized PnL after fees, the margin put up and what was paid back. Net % is that PnL over the margin. These are marked ✓, and the totals line adds them up in dollars. To read the history the window needs the wallet and the position's id. It finds both in Jupiter's public list of open positions, which it already reads every second for the crowd: the one new position that matches the one it just opened (market, side, leverage, the entry the page shows to its last decimal, opened after the press, the margin for a $ entry, and the wallet once known). The first match teaches the wallet; the line under the totals shows it, and **Forget wallet** clears it. The wallet is kept in this browser only and sent only to Jupiter's own API, which the page itself calls with it. Anything ambiguous matches nothing, and the row keeps the estimate from the last price seen. A result not in the history within three minutes says *not found*. A position opened on the Jupiter page itself, not from this window, is not logged.

**Download CSV** saves every row with every field a result was worked out from (65 columns including `botId`, times in UTC); **Copy** puts the same on the clipboard as tab-separated text for a spreadsheet; **Clear** empties the coin's table, and **Undo** brings it back until the window closes. A text cell a spreadsheet would read as a formula is prefixed with an apostrophe.

#### Signal shadow

**The fees are right** (checked 2026-11-29, after the owner pointed to [DefiLlama's adapter](https://github.com/DefiLlama/dimension-adapters/blob/master/dexs/jupiter-yolo.ts), which describes "a 2% fee on the profit of every winning trade" with losing trades free). That adapter measures Jupiter's fee revenue from one kind of ledger event, not what a trader is charged. What a trader is charged is in Jupiter's own rules and in the settlements: `node tools/verify-1000x-payout.mjs` read the public history of the 32 wallets trading at the time (2,825 positions from 2026-11-09 on). `quotePosition` gave every realized PnL exactly, including the close fee on losses and on wins inside the 0.2 bp deadband (a $100 position at 1,000× closed 0.02 bp up lost exactly $2.00), and the full collateral on every liquidation. Without the close fee and with a 2% win fee, as the adapter describes, the same arithmetic matched none of them. The only change made was the win-fee brackets above $5,000 of adjusted profit, which no trade under $200 of collateral reaches, so the backtest and the paper results ($10 of collateral) are unchanged. Run the check again to see whether the House rules have changed: it exits 1 on any mismatch.

**Blitz** (a 1000x mode with a timer of 15 s to 5 min, no manual close, liquidation active until the timer ends) was studied at 15 seconds ([BLITZ-15S.md](../research/papers/BLITZ-15S.md), 2026-11-29). The busier the last minute, the bigger the next 15 seconds' move: in the busiest tenth of minutes it averaged 1.8 to 2.4 times its usual size, on every coin and on Jupiter's oracle. Direction is harder. Following the last second's move, BTC's lead or the window's strong call was right 59% to 67% of the time 15 seconds later when filled at once, about 55% at a 2 second fill and a coin flip at 5. Those calls catch moves averaging under 1 bp. At that size a 15 second Blitz needs over 80% to break even, at either leverage, so every one lost 0.3% to 6% of the collateral per trade. A long and a short opened together pays only on moves past about 15 bp at 1,000×, and lost on every coin except possibly ZEC in its busiest hundredth of minutes, inside its error. The paper's section 4 adds three more checks:
- **Combining the votes:** the strong call with BTC's lead was best. It was about even filled at once and lost 3% at a 2 second fill.
- **The hedge** (1,000× on the favored side, 500× on the other) lost 4% to 5% per pair.
- **Perps at 25× to 50×** lost 2.4% to 4.8% per trade: the edge is about 1 bp, and the round-trip fee is 7 to 14 bp.

**A steady layout** (0.38.0; the owner: the crowd box wrapped lines and moved everything under it). The crowd's long/short split is now the background of the oracle price at the top of the window:
- **The frame:** fixed width, green for the share of the top ten that is long, red short, a dashed line at half.
- **Its border:** green or red when six or more lean one way, grey when the read is over 5 seconds old.
- **The counts** (`7L 3S`) are on the right; the full crowd read is in its tooltip.
- **The price** keeps a fixed number of decimals for its size, so its width does not change as it ticks.
- **Very strong and Turn** keep two lines' height, with the full current text in their tooltip. The other status lines reserve their height.

**Fill delay** (0.39.0; the owner asked to test whether a press really takes 5 seconds to fill). A 1000x position fills at the oracle price of the moment its transaction lands. Of 1,838 public positions opened while the recorder ran, 1,072 had a fill price that matched a recorded oracle tick exactly. Their block time minus that tick's publish time had a median of 0.0 s (80% within −0.6 to +0.2 s, block times being whole seconds). So the delay that matters is from the press to the landing: the wallet's approval, then the network.

The one press the window had logged before this (2026-11-29 04:26:07.070 UTC, a SOL short at 500×) shows the timing:
- The window pressed Short 0.1 s after asking.
- The fill price was first published 0.7 s after the press.
- Jupiter's history puts the open in the block second 04:26:09, so the press landed 1.9 to 2.9 s after it was made.
- The row appeared on the page 4.0 s after the press.

So one press took about 2.4 s, half the 5 s Paper has used. One press is not a distribution; the window now gathers one with every press.

The window now times every live and hand press:
- **Block:** Jupiter's open time for the position (whole seconds, counted at the middle) minus the press.
- **First:** the first oracle tick at or after the press at the fill price. The fill can be no earlier, so this is a lower bound.

The line under Paper timing shows the median and range over the last 50 presses, on any coin. **Use N s as the paper open delay** sets Paper's open delay (which Paper Blitz uses too) to that median. The trades table keeps both figures for each live and hand row (`fillBlockS`, `fillFirstS`).

Since 0.40.0 (the owner: "set it to 2s now", and yes to timing presses on the page):
- **Paper opens 2 s after a call** by default. A saved 5 s moves to 2 s once; any other saved delay is kept. The paper-strategy backtest keeps the 5 s it ran with.
- **Presses on the Jupiter page are timed too.** The page bridge has a passive click listener that records only the owner's own trusted clicks on the page's Long or Short, never the extension's scripted presses. It never stops, changes or repeats a click. The time comes back with the positions read the window already makes.
- **Each such press then works like a hand press.** It waits for the one new row of its side on the coin, is matched to Jupiter's public list, and is timed to its fill. When it closes it becomes a `page` row in the trades table with its real result.

**Paper Blitz** (0.38.0; the owner asked for it after the study). A box beside the Paper bots plays Blitz on paper, on the same calls and prices as Auto (`src/1000x/blitz-paper.js`). It presses nothing on the Jupiter page.
- **Timer:** 15 s (the default), 30 s, 1 min or 5 min. The position cannot be closed before; it closes at the price when the timer ends, and it is liquidated if the price passes its bust price on the way.
- **Leverage:** 500× to 1,000× only, as 1000x offers; 1,000× by default.
- **Opens on the call:** a long or a short when a new strong call turns on, or a Turn, or a Very strong call.
- **Or a long and a short together:** a bet on the size of the move alone, when the last minute's volatility is in the session's busiest tenth or hundredth. It learns the session for half an hour first and keeps six hours.
- **Fill:** after the Paper timing's open delay, at the price then.
- **Results:** each leg is a row in the trades table (`bot Blitz 15 s call` or `bot Blitz 15 s pair`), with the 1000x payout or −100% if liquidated. The box shows trades, how many came out ahead, and the mean and total net.

It is there to forward-test the study's two closest ideas on live prices; the study found neither pays.

How long a strong call keeps pointing the right way was measured on the recordings ([SIGNAL-SHADOW.md](../research/papers/SIGNAL-SHADOW.md)). Counted from the call itself, price went its way 58% to 65% of the time after 1 second, 54% to 62% after 10 seconds and 49% to 55% after 30, and was within about three points of a coin flip from a minute on. Counted from 5 seconds later, when a paper entry lands, most of that is gone: 51% to 54% up to two minutes on the base recording, about +0.1 to +0.3 bp on average at 30 seconds, and under 50% after 15 to 30 seconds on the live recordings. A second, third or fourth strong call the same way did not make the shadow longer or stronger in a way that held across the recordings. The shadow is mostly spent in the 5 seconds a press takes to land, and what is left is smaller than the 1000x close fee.

#### Paper timing

A real trade never fills at the price of the call (the owner, 2026-11-28): the position starts some seconds after Long or Short is pressed, the 1000x page will not close it for about 15 seconds, and a Close lands some seconds after it is pressed. Paper is timed the same way, so its result is what a real trade would have got:

| Step | Default | What Paper does |
| --- | --- | --- |
| Open | 5 s | The position starts this long after the call. Its entry is the oracle price then. Nothing else opens meanwhile. |
| Hold | 15 s | After it starts, the position cannot be closed for this long, whatever the signal, and nothing inside it counts (the owner, 2026-11-28): a reversal or opposite call that comes in the hold is dropped, not saved up to press Close when the hold ends. The closing rules are read again on each bar after the hold, on the call showing then, so a call that is still against the trade when the hold ends does close it, one bar later. The same 15 s applies to a live trade. The choice **After the hold, close on** (remembered) offers the other reading too: *a new signal only* closes only on a signal that begins after the hold, meaning the call has to turn against the trade on a bar when it was not against it the bar before, each rule judged on its own, so a call that turned inside the hold and stays there never closes the trade. A close that could not be sent is tried again on the same signal. Neither has been tested against the other. |
| Close | 5 to 10 s | The close lands a random time in this range after Close is pressed. Its exit is the oracle price then. |

So a trade made on a 15 second call takes at least 25 seconds from the call to the close (5 to open, 15 held, 5 to 10 to close), which is why the 30 second timeframe is the default. The status line counts each step down, and each closed trade's log line gives the seconds from the call to the close (`tookS`). The four figures are whole seconds from 0 to 60 under **Paper timing** in the Auto group; they are remembered, locked while Auto is on, and a trade keeps the timing it started with. A close lands at the first fresh price from its time on, so a gap in the price stream makes it late, not guessed. A paper entry that lands with no fresh price stops Auto, as a live entry with an unknown outcome does. Switching Auto off, or anything else stopping it, drops a paper trade under way: it is not counted, because it never reached its timed close. Live trades are timed by the Jupiter page itself; these figures do not touch them. A live result is estimated from the last price seen when the position left the list, not from the fill; check History for the real one.

### Timeframe

The **Timeframe** selector under the call offers 5, 10, 15, 20, 30 and 60 seconds (30 unless you choose; the choice is remembered; 5, 10 and 60 since 0.31.0). A 5 or 10 second call looks ahead less than the page's 15 second hold. It sets:

- how far ahead the call looks: each reading's say in the call is its hit rate over that many seconds, so the weights are different at 15 and 20 than at 30;
- when the session score judges a call: that many seconds after it was made (starting again when you change it);
- the chart's projection, which is drawn that far ahead;
- the big-move timer: the move that counts as big, the countdown and the window are each that long.

Every reading has a recorded hit rate at 5, 10, 15, 20, 30 and 60 seconds, so the weights start from recorded figures at each. What was recorded for 30 seconds only is how often a strong, lean or mixed call was right and the average path after it. At the other timeframes the call shows no such figure, and the chart's likely line stays flat. The Experiments tab still chooses each tile's setting by the 30 second rate and keeps its two 30 second aggregates, so tile switching is unchanged by the timeframe.

The 1000x page will not close a position before about 15 seconds, so 15 is the shortest a trade can be held. Shorter timeframes have a higher hit rate per call on the recording (the median setting was right 53.4% of the time over 3 seconds against 50.8% over 30), but the move in that time is a fraction of a basis point and the 1000x payout pays nothing on wins under 0.2 bp: a higher hit rate is not a better trade. Auto takes its signals from the call at the chosen timeframe, so the selector is locked while Auto is on. Nothing here has been tested as a trading rule at 15 or 20 seconds; use Paper.

### Crowd watch

Under the call, the **Crowd** box reads Jupiter's public list of open 1000x positions (`https://yolo-api.jup.ag/positions`, the data behind the page's **Top uPnL** list) once a second, takes the coin's ten open positions with the highest unrealized PnL, and shows:

- **the meter**: the share of those ten that are long (green from the left; the dashed line is half). It leans when six or more are on one side.
- **the line**: how many are long and short, how many are at 1000×, at 500× and at another leverage, and how many positions are open on the coin in all.

The top of that list is the trades that are winning now, so it leans the way price has just moved: a crowd of winning longs follows a rise. It is a read of the crowd, not a forecast, and nothing has measured it yet. A read over 5 seconds old is shown as stale and is not used. Where it is kept: every read of the session in the window (the last hour), the crowd at each call in the trades table (`crowdTop`, `crowdLong`, `crowdShort`, `crowd1000`, `crowd500`), and, for the long term, the market recorder's `1000x-crowd` stream (one row per change, per coin: the counts, each of the ten positions' side, leverage and PnL, and every open position's count and notional; `extension/tools/lib/market-recorder.mjs`, `--crowd-every 1`).

### Very strong

The line under the call says **VERY STRONG UP** (or DOWN) when a strong call has everything else the window reads on its side. There are five votes: the strong call, the 5 second slope, the 10 second slope, the chart's shape over the timeframe (see **Shapes**), and the crowd leaning the same way. All five must agree; a vote with nothing to read (a slope warming up, a range or compression, a stale crowd read) is not agreement. Otherwise the line says how many of the five agree and which do not. It was built, not measured: the crowd has no recording yet. The line keeps this window's own record on two clocks: each Very strong call that begins is scored one timeframe after the call, and one timeframe after the entry, which starts the paper open delay (5 s by default) after the call. Judge it by the entry figure: a trade starts there, and on the recordings most of a call's edge was gone by then. The trades table keeps whether the call that opened a trade was Very strong, and how many of the five agreed (`veryStrong`, `veryStrongAgree`). Auto does not use it.

### Turn

The line under Very strong says **TURN UP** (or DOWN) when a strong call marks a turn rather than extending a move, and lists why. Any of these makes a strong call a Turn: the 30 second slope is against it; the 30 seconds before the last 10 went the other way; the chart was a range over the last 30 seconds; or the chart is a V in its last third over 10, 30 or 60 seconds (a V rebound with price back in the top third of its range for an up call, an inverted V in the bottom third for a down call). When the V in its last third came out of the prior slope the other way, the line says so: that was the best of these on the recordings.

It was added (the owner, 2026-11-29) because, counted from an entry 5 seconds late, strong calls like these kept more of their move on the recordings than calls that extended one, and Very strong calls kept less ([SIGNAL-SHADOW.md](../research/papers/SIGNAL-SHADOW.md), "By context"). The differences were a few points and under 1.5 bp on average. The line keeps the window's own record on the same two clocks as Very strong: from the call, and from the entry the paper open delay later. The entry figure is the one a trade lives on. The trades table keeps whether the call that opened a trade was a Turn (`turn`, `turnBest`). Auto does not use it.

### Shapes

The **Shapes** table under the slope ladder reads the shape of the chart over the last 5, 10, 15, 20, 30 and 60 seconds, using the shape-aware study's detector ([SHAPE-AWARE-SPOT.md](../research/papers/SHAPE-AWARE-SPOT.md)) on one-second bars. The shapes are range, trend up or down, V rebound, inverted V, bowl, cap and compression. Each row also shows where price sits in that window's range, the path efficiency, and what followed that shape over the same number of seconds on the 33-hour recording ([SCALP-SHAPES.md](../research/papers/SCALP-SHAPES.md)). At 5 and 10 seconds the shapes lean the way they point: after a 5 second trend down or cap the next 5 seconds were up 42% of the time, after a trend up or bowl 52% to 53%, after a range 47% to 49%. By 30 seconds the differences have mostly gone. The moves are fractions of a basis point. The trades table keeps the shape at each call (`shapeAtCall`, `shapeWindowS`).

### Big-move timer

Under the call. A **big move** is a move over one timeframe (30 seconds unless you chose 15 or 20) of at least *k* times the usual noise over that time (default 4, set in the box), where the usual noise is the spread of one-second moves over the ten minutes before it. It needs about five and a half minutes of bars to have that noise, so it starts silent.

When one hits:

1. The line shows the move (direction, basis points, how many times usual) and counts down one timeframe.
2. At zero a short tone sounds (not if muted) and the line reads **MOVE WINDOW NOW** for one timeframe.
3. When the window closes, the timer checks whether price moved more than a typical move of that length (the median) and keeps the count (a change of timeframe starts the count again): "More than typical in 7 of 11".

It says **when** to look and not **which way**. The figures below were measured at 30 seconds; the 15 and 20 second timeframes have not been measured. On 27 days of Binance 1 second candles ([the lag study](../research/papers/LAG-STUDY.md)), after a move of four times the usual noise the next minute moved 1.3 to 2.0 times as far as usual in both directions, and the next 30 seconds went back against the move 49% to 59% of the time, so no direction can be read from the move. The 30 second delay is the owner's model: trades opened in reaction to a move close about 30 seconds later. On the recorded Jupiter 1000x volume counter, volume followed price moves by 45 to 75 seconds; the counter books the notional of positions when they are opened and when they are closed (Jupiter's definition of leaderboard volume), so the timer's own count is the live test of whether a window 30 seconds after a big move is busier than usual. It does not feed Auto.

The owner's follow-up hypothesis (2026-11-29): a big move sets off a same-way move 20 to 30 seconds later, and the slope now reflects the trend of 30 seconds ago ("periods of big movement, overcompensation, and reversal"). [BIG-MOVE-CYCLE.md](../research/papers/BIG-MOVE-CYCLE.md) found neither. Across 28 days of Binance and 33 hours of the oracle and Coinbase, the 20 to 30 s window after a big move did not go the move's way. In busy markets it gave back about 2 bp, as any move of that size does there. The 10 s slope now did not follow the 30 s trend that ended 30 s before (correlation −0.007 to +0.005). On 2026-11-29 alone, a big move ran on 3 to 4 bp in its first 20 s on both the oracle and Coinbase, and 6 sigma moves then gave back about 5 bp. That was absent across November and in the first half of the same 33 hours, so it is a mood of the day, not a rule. No trade on it beat a trade at a random time on Binance.

## The exit guard

| Step | What happens |
| --- | --- |
| Read | Once a second the window asks the Jupiter tab for the rows of its positions table: market, side, leverage, entry, mark, bust and the state of the row's button. |
| Set | Type a take profit, a stop loss, or both. **as** chooses how the fields are read: *bp from entry* (distance in basis points from the position's entry) or *price*. The quick buttons fill a level from a distance or from the way to bust, and **No TP**, **No SL** and **No TP/SL** clear them. Each level shows its price or distance and the page formula's estimated result. |
| Arm | Choose **Alert me only** (the default) or **Press Close on the Jupiter page**, then press Arm. Arming needs a real click. |
| Watch | Each oracle quote is compared with the levels. A quote older than two seconds is ignored. When no fresh price arrives, or the Jupiter page cannot be read, the panel says **ARMED BUT NOT PROTECTED**, and after four seconds it notifies you and sounds a tone, repeating every 30 seconds. A price stream that gave up is started again every 15 seconds. |
| Act | At a level the window notifies you and sounds a tone. In close mode it asks the tab to press Close for that one row. If the page still shows the 15 second hold countdown it retries every 250 ms for up to 30 seconds. |
| Confirm | After the press, the guard waits for the row to leave the list and then reports **Closed**. The row counts as gone only after three complete reads in a row miss it; a read with a row still opening or unreadable proves nothing. If the row is still listed after 25 seconds, or the page stopped answering, it reports **Not confirmed** and does not press again. |

### Rails, in code

- **Alert only is the default for levels. Entries take one real click.** Until
  2026-11-28 Long and Short also needed an Unlock tick and, by default, a
  confirming second press. The owner had both removed: they made the buttons
  unusable, and the wallet's own approval is the confirmation that counts. What
  is left is what keeps a press from doing something other than what was asked:
  a real click only, one request at a time and never repeated, the amount and
  the page's own button checked on the Jupiter page before it is pressed, and a
  stop loss refused if it lies at or beyond the bust distance.
- **The page's own Long and Short being disabled does not disable the window's.**
  The Jupiter page keeps them disabled until an amount is in its field. The
  window sets the amount as part of the press, and the page bridge checks the
  page's button after that. Checking it before, as the window did until
  0.24.0, could never succeed on an empty form.
- **Entries use the page's own controls.** The window presses the page's size
  button and its Long or Short button. It types an amount only for three
  quarters, from the page's own Max, and refuses if the page does not show that
  amount back. The leverage is the page's own: either what it shows, or its
  500× or 1,000× preset pressed for you.
- **One entry request, never repeated**, and none within five seconds of the last.
- **Right market, right mode.** The tab refuses an entry when it shows another
  market than the window's, or a mode other than Classic.
- **One position, exact match.** The bridge presses only when exactly one listed
  row matches the armed market, side, leverage and entry text. Two identical
  rows cannot be armed, and are refused as ambiguous at the press.
- **Only the row's own button, only when it says exactly "Close" and is
  enabled.** "Close all", "Close position" and locked modes are never pressed.
- **No second press** for the same row within ten seconds, and never after a
  press the page did not confirm.
- **No guessed numbers.** Levels are plain decimals you typed. An entry or bust
  price the page shows in another format is refused. An entry more than 20% from
  the live price counts as misread.
- **A price typed as a distance is refused.** The two fields show their unit.
  In *bp from entry*, a number within 3% of the coin's price (71.90 with SOL at
  71.70) is refused with a prompt to switch **as** to *price*: read as a
  distance it would put the level about 0.7% away.
- **Levels must make sense.** Take profit on the winning side of the current
  price; stop loss on the losing side and inside the bust price. A stop loss is
  refused when the page's bust price cannot be read.
- **A request that is out cannot be withdrawn.** Disarm works only while the
  guard is armed and waiting. A press that lands after the 30 second wait ran
  out is still recorded as a press.
- **The window is not closed under a live guard.** Opening the scalp window for
  another market is refused until you disarm. If the Jupiter tab itself closes,
  the window stays open and reports that it lost the page.
- **Only the extension's own worker** can reach the page bridge, and only the
  window that worker opened for that tab can ask for a close.
- **Failures are loud.** Every refusal ends in a visible **COULD NOT CLOSE**
  state with the reason, a notification and a tone.

Source: `extension/src/1000x/exit-guard.js`, `extension/src/1000x/entry-plan.js`,
`extension/src/1000x/page-bridge.js`,
`extension/src/bg/jupiter-scalp-window.js` and the `jupiterScalpWindow` command
in `extension/src/core/commands.js`. The guard is separate from the grid engine:
it has its own arm switch and the grid's kill switch does not affect it.

### What it cannot do

- **It cannot sign.** Each open and each close needs your wallet's signature.
  If the wallet asks, nothing happens until you approve. Keep the Jupiter tab
  and the wallet reachable.
- **It cannot set an entry price.** An open fills at the oracle price recorded
  about two seconds after submission. A level in basis points is measured from
  that real entry. Leverage is limited to the page's own 500× and 1,000× presets
  or whatever the page already shows.
- **Large sizes may stop at a page dialog.** The page can ask for a message
  before opening a large position. The window then reports that no new position
  was listed; finish on the Jupiter tab.
- **It cannot set a fill price.** Jupiter's documentation says a close fills at
  the oracle price recorded about two seconds after submission, with no price
  limit. A stop loss near the bust price can still be liquidated first.
- **It cannot close inside the first 15 seconds** of a position.
- **It stops when its window closes** and when Chrome quits. Chrome asks before
  closing a window with a live guard. With the Jupiter tab closed it can only
  alert. Keep the window open; it may sit behind other windows. In a hidden
  window Chrome slows timers to about once a second, which delays retries and
  confirmation but not the trigger, which runs on each arriving quote.
- **It reads the English desktop table.** On a narrow window (card layout) or
  another language it reports that it cannot read positions.
- **One guard at a time**, for one position of the window's market.
- **No trailing stop, no partial close, no time stop.** The product closes whole
  positions only.

## Evidence and limits

The positions table and the close flow were read from the public bundle
`https://jup.ag/assets/1000x-Bz57naGJ.js` in the local archive at
`/Users/mitch/.local/state/jup1000x-overlay-2348/public-site/` : a `table` with
the headers Position, Value / PnL, Entry / Mark price, Bust price, Size,
Collateral, Held and Status; one `tr` per position; a button in the last cell
that reads "Close", "Close in Ns" or "Closing…". On 2026-11-27 the live page
showed the same headers with no rows, because no position was open. On
2026-11-30 it showed no table at all with none open, only "Your Degen positions
will appear here" under its "Positions (0)" tab; the bridge reads that count of
zero as an empty list (extension 0.49.0). These are
portal internals with no compatibility promise. If Jupiter changes the table,
the bridge refuses rather than guesses.

The order form was read from the same bundle: a `form` labelled "Degen market
order" holding the amount input `#degen-amount`, buttons reading "25%", "Half"
and "Max", an available-balance button, leverage buttons, and the two submit
buttons marked `data-side="long"` and `data-side="short"`.

**Not verified:** an open or a close on the real page. No position was opened
for this work, and the three-quarter amount in particular has only been typed
into a stand-in for the page's input. The first real use is the first live test
of each press, the wallet prompt and the confirmation. Start with a quarter, in
alert-only mode.

## Verification

```sh
cd /Users/mitch/dev/solmargintrader/extension
npm test
npm run e2e:scalp -- --evidence /tmp/smt-scalp
npm run e2e:scalp -- --full --evidence /tmp/smt-scalp-full
```

`npm test` includes the Python parity of all sixteen readings and all 380
experiment settings, the slope ladder and the payout arithmetic on recorded
oracle bars, the scoring, weighting, both switch rules and the inverse-vote call of the Experiments tab, the guard state machine, the
page bridge and the window ownership rules. `npm run e2e:scalp` loads the
extension into Chrome for Testing against a local stand-in for the Jupiter page
and a loopback oracle stream. It checks that the window opens on a real click
only, that the order form sits beside the chart and every tile and column has
hover text, that alert mode presses nothing, that close mode presses the row's
own Close exactly once after the hold lock clears and never "Close all", that a
stale price shows the unprotected warning, that Long and Short are ready with no
unlock while the stand-in page keeps its own side buttons disabled for want of an
amount, that a scripted press does nothing, that one real press of Long presses the
page's Max, types three quarters, presses Long once and arms the levels from the new
entry, that a press on the wrong market or outside Classic reaches nothing and says why, that the slope gauge fills in, and that the Experiments tab lists 380
settings at 12 intervals with live results, filters them by reading and shows
the inverse-vote experiment while the call and the order panel stay on screen, that the window opened from a SOL, ETH or BTC Perps route shows the
read-outs with no order control, that on a ZEC Perps stand-in one press of Long
presses the page's side, preset, HALF and submit buttons once with nothing typed,
the levels are armed from the listed entry, and a stop presses Quick close once
and Confirm once, that the mute button is kept, and that **Paper timing** starts on 5, 15 and 5 to 10 seconds, is saved, says why a shortest close longer than the longest is refused, and is locked while Auto runs. `--full` also waits out the warm-up.
It never visits the real site and connects no wallet.

A "blocked by CORS policy" error on `https://yolo-api.jup.ag/...` in the extension's Errors page: that API sends no
CORS header, and the window reads it only because the manifest's host permission exempts extension pages from CORS.
`node tools/1000x-cors-probe.mjs [--coin ZEC] [--reads 30]` loads the extension into Chrome for Testing with real
network and reads the public positions list from the scalp window; it presses nothing. On 2026-11-29 it gave 30 of
30 reads with no CORS error on Chrome 156 and on 159 (the owner's Beta), so one such error with the permission
granted is a moment without the exemption, most likely the extension reloading under an open window. The window
catches the failed read and tries again a second later.

It came back once on SOL the same day, after 0.42.0 reached the checkout Chrome loads from. Chrome Beta's profile
showed the extension reloaded at 22:59 UTC, with the host permission granted and not withheld. The probe then gave
30 of 30 reads on SOL on Chrome 156 and on 159, with none blocked. One such error after a reload needs no action;
errors that keep counting up would point to a withheld permission (the extension's **Site access**).

Sources:

https://jup.ag/1000x?market=SOL&mode=classic

https://docs.jup.ag/user-docs/trade/1000x/trading.md

https://developer.chrome.com/docs/extensions/reference/api/tabs#method-sendMessage
