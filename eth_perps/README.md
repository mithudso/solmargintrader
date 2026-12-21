# Daily Jupiter paper rotation

Version 1.9.0 adds ZEC, HYPE, NEAR, JUP and BNB on Jupiter GUM alongside
BTC, ETH and SOL on Jupiter JLP. The portfolio holds at most one long or short
at 10× with up to $10 simulated collateral and $100 exposure. GUM quantities
round down to the market's lot size. Results never increase the next stake.
Both funded checks remain closed. No mode can sign or send a transaction.

## How the portfolio chooses a coin

1. While flat, compare all eight markets every 20 minutes and at the next
   UTC day boundary. Use completed Kraken daily USD candles from January
   2022 or the later listing date and allow at least 100 days of warmup.
   Missing inputs leave the portfolio flat and trigger a retry in one minute.
   A mark older than 12 seconds cannot open a position.
2. Require a fresh 20-day breakout and the same-side profitability screen
   described below. A short also needs the negative oscillator signal.
   Evaluate past trades using current JLP hourly borrowing rates or GUM
   signed funding and taker fees as scenarios. Historical rates, fills
   and oracle marks are unavailable.
3. Count confirmations from the 9 versus 21 EMA, the 8/17/6 MACD histogram,
   RSI above 50 for longs or below 50 for shorts, and volume above its prior
   20-day mean. Volume supports either direction. Require at least three of
   four and a mark still beyond the breakout and within 1% of the signal
   close. Check JLP liquidity or GUM order limits, leverage, margin tier
   and remaining open interest capacity before ranking a setup.
4. Rank eligible setups by confirmations, then by breakout distance in units
   of prior 14-day average true range, then by stressed mean less 1.96 standard
   errors. Stay flat on an exact tie or when none qualifies. The indicators
   are correlated and the vote count is a heuristic, not a probability.
5. While holding, check public marks about every five seconds. JLP includes
   intervening ticks. GUM snapshots can miss moves between polls.
   Watch the 3% stop, 25.3% target, 24-day limit,
   estimated liquidation and daily stall signal. No competing entry can
   replace an open position. A sleeping computer or missing ticks can miss
   a stop. A loss can consume all simulated collateral.
6. Commit each exit before a new comparison. Immediately check the other
   markets using quotes no earlier than the exit. Exclude the market just
   closed for the rest of that UTC day. Never reuse the same breakout.
   A failed scan leaves the portfolio flat until a successful fresh review.

## Monitoring and evidence

Run `python3 -B -m eth_perps.rotation report` for the last decision, open
position, net results and drawdown. Use `status` for JSON, `history` for the
append-only review and trade log, or `check` for a fresh read-only preview.
Long and short votes describe the last completed candle. Trials shows the
number of completed historical examples for longs and shorts. Each side
needs at least 20 examples and must pass all profitability checks. A coin
can appear in the report while it builds that history.

GUM entries require funding data no older than five minutes. The forward
model estimates funding at UTC hour boundaries, applies the published
taker fee plus 5 bp slippage per fill and estimates liquidation from the
first maintenance tier. A funding gap keeps price exits active and suppresses
funding credits. Stress uses 100 bp per fill plus slippage, doubles funding
costs and gives no credit for favorable funding.

The rotation runs independently of the ETH-only TradingView chart. It needs
eight pinned Kraken 2026 Q3 daily histories in the local research cache.
Each update verifies the archive digest, seven days of overlapping public
prices and volume, and all later completed bars. Refresh the verified
archive before September 13, 2028 when the API window loses overlap.
For first installation, verify the previous observer is flat and stopped.
Use `python3 -B -m eth_perps.rotation init` once and then
`python3 -B -m eth_perps.rotation monitor`. Keep the ledger across restarts.
Do not run both observers together. When upgrading from 1.8.0, stop the old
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
