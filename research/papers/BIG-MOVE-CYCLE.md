# After a big move: a same-way move 20 to 30 seconds later, then a reversal?

Version: 1.0.0. Data: Binance 1 second candles for SOL, BTC, ETH, ZEC and HYPE, 2026-11-01 to 2026-11-28 (27 to 28 days each). The market recorder's Pyth oracle ticks (the price Jupiter 1000x settles on) for the same five coins, 2026-11-28 10:37 to 2026-11-29 20:09 UTC: a span of 33.5 hours, 28 of them recorded, on a Saturday and a Sunday. The recorder's Coinbase trades over the seconds the oracle also covers: 27 to 28 hours each for SOL, BTC and ETH, and 12.6 for ZEC. Coinbase has no HYPE market.

## The question

The owner, 2026-11-29:

> My hypthesis is that big movements will trigget a same direction movement 20-30s later. And the slope of the current ticks are a result of what traders perceived as the trend 30s ago.
>
> So periods of Big movement, overcompensation, and reversal.

Three claims, each tested on data nobody tuned:

1. After a big move, price moves the same way again 20 to 30 seconds later.
2. The slope now follows the trend of 30 seconds ago.
3. The whole thing is a cycle: a big move, an overshoot, then a reversal, especially when the market is busy.

`python -m research.big_move_cycle_study` reproduces every table. The outputs are in [`research/json/big-move-cycle-20261129/`](../json/big-move-cycle-20261129/).

## Answers

| Claim | Answer |
| --- | --- |
| A same-way move 20 to 30 s after a big move | **No.** On 28 days of Binance, the 20 to 30 s window after a big move was −0.20 bp against ordinary times (−0.51 to +0.11). Against momentum of the move's size it was +0.06 (−0.28 to +0.40). Over the last 33 hours it was +0.35 bp on the oracle and −0.42 on Coinbase. When the market was busy it went **against** the move by 1.9 bp (−3.2 to −0.8), about what ordinary moves of that size do in busy markets. |
| The slope now follows the trend of 30 s ago | **No.** The 10 s slope now correlated with the 30 s slope that ended 30 s ago at −0.007 on Binance (−0.014 to +0.000), +0.003 on the oracle and +0.005 on Coinbase. After a big earlier trend, the slope 30 s later pointed the same way 47.6% of the time. The only memory is between **adjacent** windows: a 10 s slope and the 10 s just before it correlate at +0.11 to +0.14 on the oracle and Coinbase and +0.03 on Binance, and that is gone by 20 s. |
| Big move, overshoot, reversal | **Not across November.** Over the last 33 hours, something like it showed in the **first 20 s**, not at 20 to 30 s. A big move went on another 3 to 4 bp in its first 20 s, and the 6 sigma moves gave back about 5 bp over the next minute. The oracle and Coinbase showed it alike, so it was the market, not the oracle lagging. It came from the second half of those hours: in the first half the 20 s follow-through was zero and the 20 to 30 s window went back 1.4 bp. On Binance across November neither part appeared, and after 6 sigma moves the next minute went slightly **further** the move's way. |
| Does any of it pay on 1000x | **No.** On Binance every trade on the primary events lost 5.5% to 12.5% of the collateral on average, within 2.5 points of a trade at a random time. On the last 33 hours, riding the move from the event made +9.2% a trade at 500× over 30 s. It lost 13.5% a trade in the first half and made 25.1% in the second, so that is a sample of one Sunday, not an edge. |

## Method

Fixed before any result was seen:

- **A big move** is the onset second at which the move over the last W seconds reaches k times the usual noise for W seconds. The usual noise is the standard deviation of the 1 s returns over the 1,800 s before the move began, times √W. The move does not inflate its own yardstick. W is 5, 10 or 30 s and k is 3, 4 or 6. The primary test is W = 30, k = 4, the window's big-move timer and the [lag study's](LAG-STUDY.md) event. Events are at least 180 s apart, so the paths after them never overlap.
- **The windows**, on the path signed by the move (+ means further its way): E = 0 to 20 s, O = 20 to 30 s (the hypothesis), R = 30 to 90 s (the reversal) and R2 = 30 to 180 s.
- **Uncertainty.** Whole days are resampled 2,000 times, all coins together, because the coins move together. With fewer than 20 days holding events, no interval is given.
- **Slopes.** The least-squares slope of log price over 5, 10 or 30 s, in random-walk standard deviations of a slope that long, against the slope over an earlier window that ended L seconds before. The pre-registered pairs are (now 10 s, then 30 s, L = 30), (10, 10, 30), (30, 30, 30) and (5, 30, 30). A correlogram over L is descriptive.
- **Trades** on the 1000x payout (deadband, curve, win fee, close fee, bust) at 500× and 1,000×, filled 2 s after the press, each held 15 s (1000x's minimum) or 30 s:
  - ride the move from the event (fill t+2);
  - ride into the overshoot (fill t+20);
  - fade the reversal (fill t+32, against the move).

Settled in four rounds of code review, before the final run:

- **Two baselines per coin**, refitted inside every resample so their own error is in the interval.
  - *Ordinary times* is the main comparison: every 60th second, signed by its own move, whatever its size. It takes out drift.
  - *Linear momentum* is a sensitivity check: ordinary 1 to 3 sigma moves, fitted as a straight line in units of the yardstick and extended to each event's size. It takes out momentum that simply grows with the move. It is an extrapolation: on synthetic momentum it over-corrected by about 1.7 standard errors. A result counts here only if it holds against both.
- **The cycle statistic** is the share of events with O > 0 and then R < 0, less that share at ordinary times.
- **Data quality.**
  - An event needs at least 300 non-zero returns in its yardstick, a move of at least 3 bp, and a print in at least half the seconds of its own move. Binance fills a second with no trade from the last close.
  - Ordinary times and the slope windows need the same prints.
  - A bust is judged on each second's high and low.
  - Recorder files are read file by file, and a truncated one (the hour still being written) keeps what was read.
- **Busy and calm**, judged from the past only: the noise over the last 30 minutes against the last 6 hours at the start of the move. Busy is 1.5 or more. Events in the first 6 hours of a stretch are counted as unclassified.
- **The recorder sources use 6 hour blocks**, because trend and volatility last for hours. That makes 6 to 7 blocks in 33 hours, so **no interval is given for the oracle or Coinbase**. Their rows are descriptive.

The tests (`research/tests/test_big_move_cycle_study.py`, 33) include a calibration: on 60 synthetic walks with no memory but bursts of volatility, half of them two coins pooled, each statistic's 95% interval missed zero at most 15% of the time and 10% overall. On 360 more walks a reviewer measured 6.5% overall and up to 8% for one statistic, so the intervals are slightly narrow. They also check the method's power, below.

## 1. The 20 to 30 second window

Primary events (a 30 s move of 4 sigma or more). The O window against both baselines, in bp; + is further the move's way:

| Source | Events | Median move | O vs ordinary times | O vs linear momentum |
| --- | --- | --- | --- | --- |
| Binance, 28 days | 5,208 | 19.3 bp | −0.20 (−0.51 to +0.11) | +0.06 (−0.28 to +0.40) |
| Binance, busy (6% of events) | 299 | 42.4 bp | **−1.92 (−3.16 to −0.78)** | −0.84 (−2.15 to +0.61) |
| Binance, calm | 4,869 | 18.7 bp | −0.11 (−0.42 to +0.22) | +0.12 (−0.22 to +0.47) |
| Oracle, 33 h | 343 | 16.2 bp | +0.35 | +0.21 |
| Coinbase, same seconds | 124 | 15.2 bp | −0.42 | −0.35 |

Nothing points the move's way. Every coin alone agrees: on Binance, against ordinary times, SOL −0.08, BTC +0.01, ETH −0.09, ZEC −0.72, HYPE −0.40, each interval including zero. In the 20 to 30 s window, price went back slightly more often than it went on: 51% against 44% on Binance and 54% against 45% on the oracle. The rest of the time it did not move.

The one interval clear of zero is busy markets, and it points the other way. Twenty to thirty seconds after a big move in a busy market, price gave back about 2 bp. Against momentum of that size it is −0.8, inside noise. So busy markets give back a little after any move, in proportion to its size, and big moves are no different.

The study can see an effect of this size. A planted 6 bp overshoot at 20 to 30 s in a random walk is measured at +4.9 bp (+4.1 to +5.8) from 41 events. Binance has 5,208 primary events, and its interval is about a third as wide.

## 2. The path after a big move

The mean signed path after a primary event, in bp from the event's price:

| Seconds after | 5 | 10 | 15 | 20 | 25 | 30 | 60 | 90 | 120 | 180 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Binance, 28 days | +0.3 | +0.1 | 0.0 | +0.1 | −0.1 | −0.3 | +0.3 | +0.5 | +0.6 | +0.5 |
| Oracle, 33 h | +1.3 | +1.8 | +2.3 | +3.7 | +4.2 | +4.0 | +4.3 | +3.8 | +3.3 | +3.0 |
| Coinbase, same seconds | +1.6 | +2.4 | +3.1 | +4.2 | +3.8 | +3.7 | +3.2 | +1.7 | +1.4 | −0.2 |

On Binance across November a big move simply stopped: the next three minutes stayed within a bp of the event's price. Over the last 33 hours it went on by about a quarter of its size in the first 20 to 25 s, then stalled. On Coinbase it then drifted back.

The first 20 s and the next minute against the baselines:

| Source | E vs ordinary | E vs linear | R (30 to 90 s) vs ordinary | R vs linear |
| --- | --- | --- | --- | --- |
| Binance, 28 days | −0.03 (−0.57 to +0.52) | −0.23 (−0.78 to +0.37) | +0.72 (+0.07 to +1.40) | +0.28 (−0.41 to +1.01) |
| Binance, 6 sigma moves (1,360) | +0.13 (−1.38 to +1.65) | −0.21 (−1.74 to +1.33) | +2.34 (+0.31 to +4.66) | +1.66 (−0.36 to +3.97) |
| Oracle, 33 h | +3.51 | +2.98 | −0.33 | −1.83 |
| Oracle, 6 sigma moves (139) | +8.54 | +7.68 | −4.63 | −6.87 |
| Coinbase, same seconds | +4.15 | +4.12 | −2.09 | −3.13 |
| Coinbase, 6 sigma moves (62) | +9.06 | +9.42 | −5.53 | −6.88 |

On Binance the only lean is after the minute is out. The 30 to 90 s window went slightly further the move's way after big moves: +0.7 bp against ordinary times, +0.3 against momentum, inside noise. That is the opposite of a reversal. The two recorder sources agree with each other: a follow-through in the first 20 s, and a give-back after the 6 sigma moves. Halving the oracle's 33 hours:

| Oracle | Events | E vs ordinary | O vs ordinary | R vs ordinary |
| --- | --- | --- | --- | --- |
| First half (to 03:23 UTC on the 29th) | 134 | +0.29 | −1.41 | +0.29 |
| Second half | 199 | +5.80 | +1.41 | −0.73 |

The first half shows no follow-through at all, and a give-back at 20 to 30 s. The second half shows all of it. Busy and calm do not separate it either: on the oracle the follow-through sat in the calm events (+5.9 bp, 192 events), and only 8 were busy. It belongs to that day, not to big moves in general and not to busy markets.

The cycle as such does not show. On Binance 22.2% of events went on at 20 to 30 s and then back over the next minute, against 21.5% at ordinary times. Coin by coin, with a window that did not move counted half each way, the difference is −0.1 points (−1.3 to +1.2). On the oracle it was 26.2% against 22.6% (+3.6 points), and on Coinbase 27.4% against 21.8% (+5.9), with no interval.

## 3. The slope now and the trend 30 seconds ago

Correlation of the later slope with the earlier one, both in random-walk standard deviations, all coins:

| Pair (now, then, lag) | Binance | Oracle | Coinbase |
| --- | --- | --- | --- |
| 10 s now, 30 s ending 30 s ago | −0.007 (−0.014 to +0.000) | +0.003 | +0.005 |
| 10 s, 10 s, 30 s | −0.006 (−0.011 to −0.001) | +0.013 | +0.012 |
| 30 s, 30 s, 30 s | +0.001 (−0.011 to +0.013) | | |
| 5 s now, 30 s ending 30 s ago | −0.004 (−0.010 to +0.002) | | |

After an earlier 30 s trend of 2.5 random-walk standard deviations or more, the 10 s slope 30 s later pointed the same way 47.6% of the time on Binance (47.0% to 48.1%) and 48.4% on the oracle. The one Binance correlation clear of zero is on the wrong side and explains 0.004% of the slope.

The correlogram of 10 s slopes, by how long before the earlier window ended:

| Lag | 10 s | 15 s | 20 s | 30 s | 40 s | 60 s | 90 s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Binance | +0.028 | +0.021 | +0.013 | −0.006 | −0.006 | +0.007 | +0.006 |
| Oracle | +0.106 | +0.032 | +0.020 | +0.013 | +0.001 | +0.011 | +0.001 |
| Coinbase | +0.139 | +0.048 | +0.011 | +0.012 | +0.003 | +0.017 | +0.002 |

The memory there is lies in the next few seconds and is gone by 20. There is no bump at 30 s, just as the lag study found for exchange volume.

## 4. Trades on 1000x

Primary events, filled 2 s after the press, mean net % of the collateral per trade, at 500× (1,000× where shown):

| Trade | Binance, 15 s | Binance, 30 s | Binance, 30 s at 1,000× | Binance, 30 s vs a random time | Oracle, 30 s | Coinbase, 30 s |
| --- | --- | --- | --- | --- | --- | --- |
| Ride from the event | −5.9 (−7.7 to −4.0) | −7.2 (−9.7 to −4.3) | −10.6 (−15.2 to −5.6) | −1.0 (−3.6 to +1.8) | +9.2 | +8.7 |
| Ride into the overshoot | −6.7 (−8.1 to −5.4) | −5.5 (−7.4 to −3.6) | −9.3 (−13.1 to −5.3) | +1.2 (−0.8 to +3.2) | −3.6 | −7.6 |
| Fade the reversal | −7.0 (−8.4 to −5.7) | −8.1 (−9.9 to −6.4) | −12.5 (−15.2 to −9.6) | **−2.1 (−3.8 to −0.6)** | −4.2 | −4.1 |

On Binance, riding the move does no better than a random time, and fading the reversal does worse. At these sizes the 1000x payout's cost decides the result, as in the [Blitz study](BLITZ-15S.md). On the recorder hours, riding the move from the event is the one positive line. It made money only in the second half: −13.5% a trade in the first half and +25.1% in the second. It won 37% of the time on the oracle and 41% on Coinbase. Nothing here should open a live trade.

## What it means for the window

- There is no "20 to 30 seconds later" to trade, and no 30 second slope lag. The big-move timer stays what it is: it says when the market is about to be more active, not which way.
- After a big move, the first 20 seconds can run on by a quarter of the move, and the price the 1000x settles on shows it too. That happened on 2026-11-29, not across November. If it is worth watching, the honest test is forward. A paper bot could ride each big move on a 30 s Blitz at 500×, scored on the oracle as it happens, over days with different moods. The recorder keeps collecting, and this study can be re-run on its archive as it grows. With 20 days recorded, the oracle rows get intervals.

## Limits

- **33 hours of the oracle and Coinbase,** one weekend, 343 and 124 primary events, with no interval. The 28 days of Binance are the weight of evidence, and they cover a different period. The two overlap only on 2026-11-28, in the oracle's first half.
- **The linear-momentum baseline is model-dependent.** On synthetic momentum it over-corrected by about 1.7 standard errors. Fitting it on fresh 1 sigma crossings instead, as one review suggested, was worse: 3 to 5. Ordinary times is the comparison the answers rest on.
- **A slow drift is not taken out.** A bigger move is more likely to agree with a slow drift, which the ordinary baseline does not remove. On synthetic hourly drift shared across coins, the 0 to 20 s interval missed zero about 13% of the time instead of 5%. That favours finding a follow-through, and Binance still shows none.
- **The baselines are estimated** from ordinary times, and their error is in the intervals. A coin with events but no baseline in a row is left out of that row and counted. None was left out in the final run.
- **Binance, not Jupiter, for the month.** A Binance candle's high and low are trades, and the oracle's are its published ticks. A bust on the oracle can differ from a bust on Binance.
- **Coinbase** has no HYPE. Its ZEC covers 12.6 of the 33 hours, and its SOL, ETH and ZEC printed in only 25% to 51% of their seconds.
- Nothing here is a profit claim. The trades are priced on the 1000x payout, but a real fill depends on the moment the transaction lands (see the fill delay in [the scalp guide](../../docs/JUPITER-1000X-SCALP.md)).

## Reproduce

```sh
uv run --no-project --python 3.13 --with numpy --with pandas python -m research.big_move_cycle_study \
  --binance <folder of <COIN>USDT-1s-YYYY-MM-DD.zip from data.binance.vision> \
  --archive <recorder archive, for example /Volumes/dasdata/CoinTradingData> \
  --out research/json/big-move-cycle-20261129
uv run --no-project --python 3.13 --with numpy --with pandas python -m unittest research.tests.test_big_move_cycle_study
```

The recorder archive is not in the repository. The final run read it at 20:09 UTC on 2026-11-29.
