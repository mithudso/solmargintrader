# One-second bars and the next 30 seconds on Jupiter 1000x

Version: 1.6.0. Data: Jupiter Pyth oracle ticks, 2026-11-16 to 2026-11-17, 2026-11-27 and 2026-11-28; Coinbase top-of-book rows from the 2026-11-16 to 2026-11-17 capture.

On one-second bars of the Jupiter 1000x oracle price, recent direction persists a little: when twelve or more of sixteen trend readings agreed, the next 30 seconds went their way about 53% of the time. Fading an extreme lost. The 1000x payout needs 61% to 84% on moves of that size, so the read-out is a lean and not a rule that pays.

Nothing here was traded. Every figure is a count over recorded prices or the page's own payout arithmetic. The Chrome window built from these results is described in [the 1s scalp window guide](../../docs/JUPITER-1000X-SCALP.md).

## Short answers

| Question | Answer |
|---|---|
| Which 1s readings say anything about the next 30 seconds? | Trend readings, weakly. The best single one is a close beyond the previous 60 seconds' range: right 52.7%, 55.1% and 54.9% of the time on the three slices of the base recording, on about one second in six. |
| Do swing or reversal rules work at this scale? | No. Fading a Z-score beyond 2 was right 46% to 47% of the time. The repository's two-bar reversal rule was right 48.8% on the validation slice. Extremes continued more often than they reversed. |
| What is the most effective combined read-out? | A count of agreeing trend readings. Mixed grids were a coin flip (50.2%); grids with a net 12 or more of 16 one way were right 52.5%, 53.1% and 53.6%. |
| Does the slope ladder add anything? | A little at 5 and 10 seconds, when the slope and its second derivative agree: 52.5% to 53.4% at 5 seconds. From 20 seconds up, and for the 5 minute slope, following it was within a point of a coin flip. |
| How long before a slope reverses? | About as long as its own window: 5.9 s on average for the 5 second slope, 11 s for 10, 21 s for 20, 31 s for 30, 62 s for 60 and 287 s for 5 minutes. That is what a random walk gives. |
| Does always taking the setting with the highest hit rate help? | Not measurably. With 380 settings under test and each tile given the best of its kind, strong calls were right 55.1% ± 1.9 against 54.4% ± 2.0 with no switching on the base recording, 53.0% against 53.8% on the first live recording and 48.3% against 49.6% on the second. Switching with no waiting at all changed a tile's setting 1,994 times in 26 market-hours for the same result; the rule the window uses changed one 61 times. |
| Does a reading that is usually wrong work as an inverse reading? | No. No setting was reliably wrong: the worst of 380 was right 48.9% of the time. Betting against the 26 that were under 50% on the first 60% was right 49.7% ± 0.9 afterwards. Turning under-50% readings round inside the call changed strong calls from 54.4% to 54.6% on fewer seconds. |
| Is some combination of readings right more often than the call? | Not measurably. The best pairs and triples are a breakout of the last 120 seconds confirmed by fast readings: 55.3% to 56.2% on 6% to 12% of seconds afterwards, against 55.3% ± 3.1 for that breakout alone and 54.4% ± 2.2 for the strong call on 20% of seconds. A weighted fit of all 380 settings looked best where it was fitted (59.5%) and was 52.7% ± 2.1 afterwards. |
| Do more strong calls, or more agreement, mean more hits? | More agreeing readings, yes, weakly: all sixteen agreeing was right 55.6% ± 2.9, fourteen or fifteen 53.3%, fewer than twelve about 50%. More strong calls in a row, no: one strong call in the last 30 seconds was right 54.9% ± 6.9, six to fifteen 55.3% ± 3.0, sixteen or more 50.2% ± 7.4. BTC and ZEC both strong the same way was 57.0% ± 4.6 against 52.9% ± 2.5 for one alone, and that did not repeat on the second live recording. |
| Does anything point the right way before a large move? | Nothing that can be used. Looking back from the largest 5% of moves, the strong call had been right 61.3% ± 6.3 and the 60 second breakout 63.9% ± 6.9, but those seconds are picked by the move that followed. Looking forward, high volatility says a large move is coming (17.4% of seconds in the most volatile fifth against 1.6% in the calmest) and says nothing about which way: the strong call was right 52.6% there and 57.1% in the calmest fifth. |
| Does the feed carry volume or an order book? | No. The Jupiter oracle stream is a price and a time. Coinbase's best bid and ask, recorded beside it in the base capture, moved before the oracle did: the book's own 2 second change called the oracle's next 3 seconds 62.0% of the time. With the 2 second wait an order has, that is 53.6%, and with the book one second late the lead is mostly gone. |
| Is the call right more often on one coin? | Not that these recordings can show. Base capture, 33 hours each, scored with rates chosen on that same capture: BTC 54.8% ± 1.4, ZEC 52.4% ± 1.8. Live, an hour and a half each: HYPE 57.1% ± 8.3, the other four 48.8% to 50.4% ± 7 to 9. Telling two coins two points apart takes about nine days of ticks per coin. |
| Would following the call have made money at 1000x? | No. One call every 30 seconds lost 5.3% of collateral per trade on the held-out slice, with one trade in five liquidated inside 30 seconds. Strong calls alone averaged +0.7% with a standard error of 3.8, which is not distinguishable from zero. |

## Data

| Recording | Markets | Span | One-second bars per market | Used for |
|---|---|---|---|---|
| Base | BTC, ZEC | 2026-11-16 07:10 to 2026-11-17 16:27 UTC | 119,408 | Choosing readings; all three slices were seen during design |
| Live | SOL, BTC, ETH, ZEC, HYPE | 2026-11-27, 43 minutes | 2,604 | Untouched check: recorded after the design was fixed in code |

Both are ticks of the Jupiter Pyth oracle stream, the price the product opens and closes against. The stream published every 400 to 600 ms. A second with no tick repeats the last price; a silence over three seconds splits the series, and no reading spans the split. The base recording is the local `dual-quotes` capture (36 hourly files, 166 MB, kept outside the repository). The live ticks are in the repository at `research/json/scalp-1s-20261127/ticks-live.jsonl.gz`.

A typical 30 second move was 2.7 basis points for BTC and 6.8 for ZEC in the base recording (median absolute move), and 2.5 for SOL in the live one.

## Method

The target is the sign of the return from a bar's close to the close 30 seconds later. Each reading is computed from bars up to and including that bar, and a test checks that no reading changes when later bars change. A reading votes up when positive and down when negative.

The base recording was split by time: the first 60% to choose parameters, the next 20% to check that a reading's sign held, the last 20% as a held-out slice. Bars whose 30 second outcome crosses a split boundary were dropped. A reading earned a tile when following its sign was right more than half the time on both of the first two slices, with one parameter set per family and at most 90 seconds of warm-up.

**What was seen when.** The tile set was fixed after reading tables that included the held-out 20%. That slice is therefore not a clean test. The live recording is the only sample that played no part in any choice, and it is short.

**Error bars.** Seconds overlap: 30 consecutive bars share most of one outcome. Standard errors below treat every 30 bars as one observation.

## Single readings

Share of seconds on which following the reading's sign was right, on the train and validation slices of the base recording, for the best parameter set in each family. "Kept" means it passed the two-slice rule.

| Family | Best parameter set | Train | Validation | Kept |
|---|---|---|---|---|
| Breakout of the prior range | 60 seconds | 52.7% | 55.1% | Yes |
| Momentum (rate of change) | 1 second | 52.1% | 52.2% | Yes |
| Heikin-Ashi run | | 51.7% | 52.0% | Yes |
| Slope ladder | 5 seconds | 51.5% | 51.5% | Yes |
| ZigZag leg | 1 basis point | 51.4% | 50.5% | Yes |
| Balance of power | 5 seconds | 51.3% | 51.3% | Yes |
| RSI (as trend) | 7 seconds | 51.3% | 50.5% | Yes |
| Efficiency ratio | 60 seconds | 51.1% | 50.6% | Yes |
| EMA cross | 3 / 10 seconds | 51.1% | 50.5% | Yes |
| Range position | 20 seconds | 51.0% | 50.5% | Yes |
| Z-score (as trend) | 20 seconds | 50.9% | 50.3% | Yes |
| Slope change (second derivative) | 10 seconds | 50.9% | 51.3% | Yes |
| Parabolic SAR | | 50.9% | 50.2% | Yes |
| Supertrend | 30 seconds | 50.9% | 50.9% | Yes |
| Regression slope t-statistic | 60 seconds | 50.7% | 50.9% | Yes |
| MACD histogram | 12, 26, 9 seconds | 50.3% | 51.1% | Yes |
| Directional movement | 30 seconds | 50.9% | 49.9% | No |
| Keltner position | 20 seconds | 51.1% | 49.9% | No |
| Two-bar reversal | 10 second bars | 50.4% | 48.8% | No |

The breakout reading is active on about 16% of seconds; the others on nearly all. The grid uses sixteen tiles: 2, 5 and 60 second momentum, 20 and 60 second breakouts, Heikin-Ashi run, balance of power, ZigZag leg, range position, efficiency, slope, RSI, Z-score, MACD histogram, Parabolic SAR and Supertrend. A 3/10 EMA cross passed narrowly and was left out as a near-duplicate of the momentum tiles.

Fading did worse than following. A close more than two standard deviations from its 20 second mean, traded as a reversal, was right 47.2%, 46.9% and 46.3% of the time on the three slices, and 41.0% on the live recording.

## The vote

Net votes out of sixteen. "Strong" is a net 12 or more, "lean" 6 to 11, "mixed" below 6. Each cell is the share of right calls with its standard error, then the share of seconds in that tier.

| Slice | Mixed | Lean | Strong | 60 s breakout alone |
|---|---|---|---|---|
| Train (first 60%) | 50.7% ± 1.5 | 51.1% ± 1.2 | 52.5% ± 1.2, 35% | 52.7% ± 1.8, 16% |
| Validation (next 20%) | 48.6% ± 2.6 | 49.8% ± 2.1 | 53.1% ± 2.2, 35% | 55.1% ± 3.1, 16% |
| Held-out (last 20%) | 50.1% ± 2.6 | 51.6% ± 2.0 | 53.6% ± 2.1, 34% | 54.9% ± 3.1, 16% |
| Base, BTC only | 50.3% ± 1.7 | 51.7% ± 1.3 | 53.9% ± 1.3, 36% | 54.7% ± 1.9, 17% |
| Base, ZEC only | 50.0% ± 1.7 | 50.2% ± 1.3 | 51.7% ± 1.4, 34% | 52.4% ± 2.0, 15% |
| Live, five markets | 48.4% ± 4.9 | 52.3% ± 4.0 | 54.3% ± 4.3, 33% | 57.7% ± 6.0, 16% |
| Live, SOL only | 45.2% ± 10.7 | 50.6% ± 8.8 | 55.6% ± 9.9, 31% | 59.2% ± 14.1, 15% |

The order mixed, lean, strong held on every slice, and the live recording agrees with the base in direction. Its error bars are wide: on their own the live figures do not separate 54% from 50%. The effect was larger for BTC than for ZEC.

The average move in the direction of a strong call was 0.45 to 0.96 basis points on the base slices and 0.24 on the live one. That is a fraction of the typical 30 second move.

Most of that move arrives early. Average move in the direction of the call, in basis points, over the whole base recording:

| Seconds after the call | 5 | 10 | 15 | 20 | 25 | 30 |
|---|---|---|---|---|---|---|
| Strong | 0.43 | 0.52 | 0.57 | 0.58 | 0.58 | 0.58 |
| Lean | 0.17 | 0.22 | 0.23 | 0.25 | 0.27 | 0.26 |
| Mixed | 0.05 | 0.08 | 0.09 | 0.10 | 0.07 | 0.03 |

After a strong call three quarters of the 30 second average is in by 5 seconds and it is flat from 15 seconds on. The window draws this path as its most-likely price line.

### Weighting the vote by each reading's hit rate

The window now weighs each reading by how far its running hit rate over 30 seconds is above 50%; a reading at or under 50% has no say. The running rate is a decayed count (half-life 7,200 seconds of ticks) blended with a starting rate that counts as 300 calls. Strong is a weighted score of 0.75 or more one way, lean 0.375 or more.

The replay is causal. A reading's rate at second *t* counts only calls made 30 or more seconds earlier, the starting rates come from the first 60% of the base recording, and the calls scored are those of the last 40%. Rates are kept per market.

| Aggregate | Strong | Lean | Mixed | Settings switched |
|---|---|---|---|---|
| One reading, one vote | 53.3% ± 1.5, 34% of seconds, +0.77 bp | 50.7% ± 1.4 | 49.3% ± 1.9 | |
| Weighted | 54.4% ± 2.0, 20%, +0.90 bp | 51.8% ± 1.4 | 50.0% ± 1.4 | |
| Weighted, clear winners switched in | 54.4% ± 1.9, 23%, +0.86 bp | 51.8% ± 1.4 | 50.1% ± 1.5 | 0 (3 before the slice) |
| Weighted, highest hit rate switched in (the default) | 55.1% ± 1.9, 23%, +0.78 bp | 51.6% ± 1.4 | 50.0% ± 1.5 | 61 |
| Live, one vote | 54.3% ± 4.3, 33% | 52.3% ± 4.0 | 48.4% ± 4.9 | |
| Live, weighted | 53.8% ± 4.7, 27% | 50.1% ± 4.0 | 49.5% ± 4.2 | 0 |
| Live, highest hit rate switched in | 53.0% ± 4.8, 26% | 49.8% ± 4.0 | 50.2% ± 4.1 | 65 |

Weighting gained about one point for strong and lean calls on the base recording and made "strong" rarer. Each gain is within one standard error, and the live recording shows no difference. After a weighted strong call the average move was +0.56 bp at 5 seconds and +0.90 bp at 30 (lean: +0.21 and +0.49); the window's most-likely line now follows these paths. A score under the lean threshold is scored here by its sign to fill the mixed column; the window shows no direction for it. The thresholds 0.75 and 0.375 and the two constants were fixed before the replay and were not tuned on it; they were also not chosen by any search, so a better pair may exist.

### Two strong calls in a row

Does waiting for a second strong call help? A strong run is a stretch of consecutive seconds with a strong weighted call the same way. On the last 40% of the base recording there were 20,944 runs; the median lasted 2 seconds and a third lasted one. "Reversed" is price on the other side of the call 30 seconds later. "Flipped" is a strong call the other way within 60 seconds. The last two columns are price going that far against the call at any second of the 30.

| Strong call | Correct at 30 s | Reversed | Flipped within 60 s | 5 bp against on the way | 9.8 bp against (1000x bust) |
|---|---|---|---|---|---|
| First second of a run | 54.5% ± 1.0 | 45.5% | 57.6% | 27.1% | 12.6% |
| Second in a row | 54.7% ± 1.0 | 45.3% | 55.6% | 27.5% | 12.9% |
| Third to fifth | 54.3% ± 1.2 | 45.7% | 54.2% | 26.9% | 12.4% |
| Sixth to tenth | 53.9% ± 2.0 | 46.0% | 52.1% | 26.9% | 10.7% |
| Eleventh on (193 seconds) | 48.2% ± 5.5 | 51.8% | 54.4% | 33.7% | 13.0% |
| Live 2026-11-27 (43 min), second in a row | 52.7% ± 2.7 | 47.3% | 59.3% | 20.1% | 9.7% |
| Live 2026-11-28 (45 min), second in a row | 49.9% ± 2.7 | 50.0% | 69.2% | 20.2% | 6.4% |
| Unweighted vote, second in a row | 53.5% ± 0.9 | 46.5% | 55.2% | 31.5% | 14.0% |

A second strong call in a row is no better than the first: 54.7% against 54.5%, well inside the error. On a second live recording, made on 2026-11-28 after these studies were written, two in a row were right only half the time and strong calls as a whole were right 49.6% ± 4.8 (unweighted: 46.9% ± 4.2). The two short live recordings disagree with each other, which is what a 45 minute sample can do: its error is about five points, so it cannot tell 54% from 50%. Taken together the live evidence for the strong call is about 52% ± 3. Longer runs are not better either. After two in a row price was against the call 30 seconds later 45% of the time, a strong call the other way followed within a minute more often than not, and in about one case in eight (one in ten on the live recording) price reached the 1000x bust distance against the call inside the 30 seconds. The bust share depends on how volatile the market is; BTC and ZEC here. Errors use one sample per 30 second block.

### Betting against a reading whose hit rate is under 50%

For every reading and second, its own running hit rate was computed from calls already settled (at least 300 of them), with a ten minute memory and with the two hour memory the window uses. Whenever that rate was under 50%, the reading's next call was scored. Betting against it wins exactly when it was wrong.

| Sample | Memory | Calls made while under 50% | Betting against then won | Following it while over 50% won |
|---|---|---|---|---|
| Sixteen tiles, whole base recording | 10 min | 38% | 49.0% ± 0.6 | 51.2% |
| Sixteen tiles, whole base recording | 2 h | 20% | 49.0% ± 0.6 | 51.3% |
| Sixteen tiles, last 40% | 10 min | 36% | 48.6% ± 1.0 | 51.1% |
| Sixteen tiles, at or under 48% | 10 min | 32% | 48.8% ± 0.7 | 51.5% |
| All 380 settings, whole base recording | 10 min | | 49.5% ± 0.6 | 51.1% |
| Sixteen tiles, live 2026-11-27 | 10 min | 32% | 46.9% ± 2.8 | 52.1% |
| Sixteen tiles, live 2026-11-27 | 2 h | 29% | 45.7% ± 2.7 | 51.3% |
| Sixteen tiles, live 2026-11-28 | 10 min | 54% | 52.4% ± 2.6 | 47.1% |
| Sixteen tiles, live 2026-11-28 | 2 h | 43% | 52.0% ± 2.6 | 46.9% |

Betting against a reading that has dipped under 50% lost on the two-day base recording (49%) and on the first live recording (46% to 47%), and won on the second (52%). On that second recording every trend reading was wrong more often than right, above 50% or below it, so fading anything would have won: that is a stretch where the market reversed, not evidence that a reading's own dip predicts its next call. Over all three samples fading is a coin flip. A reading under 50% is mostly a reading having a normal bad stretch, and it goes back to being right about 51% of the time. No single tile's fade beat 50.6%. The aggregate says the same: giving a tile under 50% a negative say, in place of none, made strong calls 54.6% ± 2.3 on 15% of seconds against 54.4% ± 2.0 on 20% on the base recording, 49.7% ± 5.4 against 53.8% ± 4.7 on the first live recording and 49.2% ± 6.7 against 49.6% ± 4.8 on the second. The window keeps giving such a tile no say by default. Since version 1.5.0 it also makes the inverse-vote call every second and scores it beside the default, and a setting in the Experiments tab puts it in charge.

#### A setting that was usually wrong

The test above asks whether a reading's bad stretch predicts its next call. A plainer version of the question: take every setting that was wrong more often than right on the first 60% of the base recording, and bet against it on the rest.

| Interval | Settings under 50% on the first 60% (of 380) | Lowest hit rate among them | Betting against them afterwards | Of those, still under 50% afterwards |
|---|---|---|---|---|
| 5 s | 1 | 49.7% | 49.8% ± 0.4 | 0 |
| 30 s | 26 | 48.9% | 49.7% ± 0.9 | 0 |
| 60 s | 18 | 48.4% | 50.0% ± 1.3 | 12 |
| 5 min | 106 | 47.2% | 51.0% ± 2.8 | 92 |

There is nothing to invert at the interval the call uses. Over 30 seconds 354 of the 380 settings were right more often than wrong, the 26 others were between 48.9% and 50.0%, and every one of those 26 was back above 50% on the rest of the recording. Nine are slow settings of other readings (5 and 10 minute Z-score and range position, 5 minute slope, momentum and efficiency, a 15 bp ZigZag, RSI 120, a 30 second slope) and seventeen are MACD settings with a fast average of 12 to 20 seconds. They are a coin flip, not a contrary signal, and betting against a coin flip is a coin flip. At 5 minutes more settings sit under 50%, which is the weak mean reversion the wider grid shows at that interval, and betting against them was right 51.0% ± 2.8: one third of a standard error from nothing. On the two live recordings, betting against the settings that were under 50% on the whole base recording was right 48.4% ± 2.4 and 51.7% ± 2.4 over 30 seconds. The second is the stretch where every trend reading lost.

### A wider grid of settings and intervals

The same recording scored 380 settings of fourteen kinds of reading at twelve intervals from 3 seconds to 5 minutes (`experiments` in `summary.json`). The readings with more than one parameter have the most: 123 MACD settings (41 pairings of a fast average of 3 to 20 seconds with a slow one of 10 to 90, each with a signal average of 5, 9 and 13), 51 EMA crosses, 48 Parabolic SAR settings (start, step and cap varied separately) and 40 Supertrend settings (8 lengths by 5 multipliers). The readings with one parameter have 11 to 20 settings each. Hit rate of following one setting, whole base recording:

| Interval | 3 s | 5 s | 10 s | 30 s | 60 s | 5 min |
|---|---|---|---|---|---|---|
| Median of the 380 settings | 53.4% | 52.8% | 51.9% | 50.8% | 51.0% | 50.4% |
| 60 s breakout | 62.8% | 61.0% | 58.0% | 53.6% | 53.8% | 50.3% |
| 2 s momentum | 56.8% | 55.6% | 54.1% | 52.0% | 51.8% | 50.9% |
| 60 s slope | 50.8% | 50.8% | 50.6% | 50.9% | 51.0% | 49.2% |

Persistence is strongest over the first few seconds and is gone by five minutes. A breakout is the best single setting at every interval, and its window matters little: the fourteen breakout windows from 5 seconds to 10 minutes were right 52.2% to 53.2% over 30 seconds on the first 60% and a median of 54.0% afterwards. A short interval is not a better trade for that: the average move over 3 seconds is a fraction of a basis point, a position cannot be closed before 15 seconds, and wins under 0.2 bp pay nothing.

How much the setting matters within one kind of reading, over 30 seconds. The first two columns are the first 60% of the recording; the last two are the rest.

| Reading | Settings | Worst to best, first 60% | Best setting on the first 60% | That setting afterwards | Median setting afterwards |
|---|---|---|---|---|---|
| Breakout | 14 | 52.2% to 53.2% | 120 s | 55.3% | 54.0% |
| Balance of power | 12 | 50.7% to 52.3% | 2 s | 52.7% | 51.5% |
| Momentum | 20 | 49.6% to 52.1% | 1 s | 52.2% | 51.1% |
| Supertrend | 40 | 50.6% to 51.8% | 20 s × 1 | 51.9% | 51.4% |
| MACD | 123 | 49.7% to 51.4% | 3 / 17 / 5 | 52.0% | 51.3% |
| ZigZag | 12 | 49.3% to 51.9% | 0.25 bp | 51.9% | 50.7% |
| Z-score | 12 | 48.9% to 51.8% | 5 s | 52.1% | 50.7% |
| RSI | 12 | 49.9% to 51.7% | 3 s | 52.0% | 50.6% |
| Range position | 12 | 49.3% to 51.7% | 5 s | 52.0% | 50.7% |
| Slope | 12 | 49.3% to 51.5% | 5 s | 51.8% | 50.6% |
| EMA cross | 51 | 50.2% to 51.5% | 2 / 5 | 51.7% | 50.4% |
| Parabolic SAR | 48 | 50.2% to 51.4% | 0.02 / 0.05 / 0.4 | 51.6% | 50.6% |
| Efficiency | 11 | 49.6% to 51.3% | 5 s | 51.8% | 50.8% |

Two things stand out. The fastest setting of almost every reading was the best one, on both parts of the recording: a 3 second fast average for MACD, 2 / 5 for the EMA cross, 5 second windows for slope, Z-score, range position and efficiency. That is the same few seconds of persistence seen from fourteen angles, so a grid of sixteen fast settings holds less than sixteen opinions. And the whole spread within a reading is one to three points, with the standard MACD 12 / 26 / 9 at 50.5% and the best MACD at 51.6% over the whole recording. A standard error for one setting on the later 40% is about 0.9 points.

#### Always taking the setting with the highest hit rate

Since version 1.5.0 the window's default rule gives each tile the unused setting of its kind with the highest current estimate. The estimate is the running 30 second hit rate (half-life 7,200 seconds) pulled toward the recorded rate, which counts as 300 calls. A setting of any length may be chosen. A chosen setting that does not have its bars yet, after opening or a feed break, leaves the tile on its starting setting until it does, so the grid's warm-up stays at 78 seconds.

The plainest form of the rule has no limits: every 30 seconds, switch whenever another setting's estimate is higher. Replayed without looking ahead (starting rates from the first 60%, calls scored on the last 40%), that form changed a tile's setting 1,994 times in 26 market-hours, about five times per tile per hour, for no gain. The owner asked for a calmer rule that still switches, so three limits were added and six combinations of them replayed:

| Calls both settings need | Tile held after a change | Lead needed | Switches, base | Tile-time on a switched setting | Strong, base | Strong, live 11-27 | Strong, live 11-28 |
|---|---|---|---|---|---|---|---|
| none | none | any | 1,994 | 90% | 54.7% ± 1.9 | 53.9% ± 4.4 | 47.6% ± 4.8 |
| 40 independent | 10 min | any | 745 | 87% | 54.8% ± 1.8 | 52.0% ± 4.8 | 47.1% ± 4.5 |
| 40 independent | 30 min | any | 407 | 89% | 54.7% ± 1.8 | 52.8% ± 4.8 | 48.2% ± 4.6 |
| 40 independent | 30 min | 0.5 point | 127 | 89% | 55.1% ± 1.8 | 53.1% ± 4.8 | 48.2% ± 4.6 |
| **40 independent** | **30 min** | **1 point** | **61** | **89%** | **55.1% ± 1.9** | **53.0% ± 4.8** | **48.3% ± 4.6** |
| 120 independent | 30 min | 1 point | 54 | 77% | 54.7% ± 1.7 | 53.8% ± 4.7 | 49.6% ± 4.8 |
| No switching | | | 0 | 0% | 54.4% ± 2.0 | 53.8% ± 4.7 | 49.6% ± 4.8 |

"40 independent" is 1,200 settled 30 second calls, so at least 20 minutes of ticks. The window uses the row in bold: both settings need their 40 independent calls, the challenger's estimate must be at least one point above the incumbent's, and a tile that changed keeps its setting for 30 minutes. It switched 61 times in the 26 market-hours, about once per tile in seven hours, and tiles still ran on a switched-in setting 89% of the time: the rule moves early to a setting it rates higher and then stays there. The last limit row waits an hour for its calls, so on a 43 minute recording it never switches.

Every row is within one standard error of every other, and of no switching. The limits were chosen for calm, not for the highest figure in the table, and choosing among six rows on the data that scores them would overstate the winner anyway. The reason nothing separates is in the table before this one: within a reading the settings differ by a point or two, a running rate over two hours of ticks is uncertain by more than that, and the highest of 123 noisy rates is partly the luckiest one. The rule should not be read as tuning that has improved the call. It costs nothing measurable, and it shows on the tile which setting has done best lately.

The earlier cautious rule is still in the window ("Only when clearly ahead"): same kind, at least 40 independent calls' worth on both, the lower end of the challenger's 90% Wilson interval above the incumbent's live rate, at least 52% right, not ranked below the incumbent on the recording, and ten minutes between changes of one tile. Replayed on the wider grid it switched three settings in the first 60% of the recording and none afterwards, and left the call unchanged. A parity fixture ties the extension's record, weights, both switch rules and the inverse-vote score to this module's (`rule` in `extension/test/fixtures/1000x-scalp-parity.json`), and `switch_rule_limits` in `summary.json` holds the table above. Sixty-second momentum and sixty-second efficiency vote identically, since both are the sign of the 60 second change.

## Combinations, agreement, large moves, the order book and coins

Five questions asked of the same recordings after the window shipped. Rankings, fits, thresholds and cut-offs were learned on the first 60% of the base recording (BTC and ZEC, 33 hours) and read on the last 40%. The tiles and the settings were chosen with the whole base recording in view, so the last 40% is not a clean test either; only the two live recordings (five coins, about 45 minutes each) are untouched, and they are short.

Error bars in this section count seconds of the clock, not calls. Two markets that call in the same second are one look, because they move together, and 30 consecutive seconds are one look, because their outcomes overlap. That makes these bars wider than the ones in the tables above, which treat each market's calls as its own.

### A combination of readings

Twenty-nine readings went in: the sixteen tiles and the best setting of each kind on the first 60%. A combination speaks when all its members agree. All 29 single readings, 406 pairs and 3,654 triples were ranked on the first 60% by hit rate, among those that spoke on at least 5% of seconds (3% for triples).

| Combination, best of its size on the first 60% | First 60% | Last 40% | Share of seconds | Live 11-27 | Live 11-28 |
|---|---|---|---|---|---|
| Breakout, 120 s | 53.2% | 55.3% ± 3.1 | 11.5% | 55.6% ± 11.5 | 52.0% ± 11.8 |
| Breakout, 120 s, with balance of power, 2 s | 53.7% | 55.5% ± 3.7 | 7.7% | 56.1% ± 13.5 | 52.6% ± 14.1 |
| Breakout, 120 s, with balance of power, 2 s, and MACD 3/17/5 | 54.1% | 56.2% ± 4.1 | 6.4% | 56.2% ± 15.0 | 52.3% ± 15.2 |
| Strong call, for comparison | | 54.4% ± 2.2 | 20% | 53.8% | 49.6% |

Every combination at the top is the 120 second breakout with fast readings that agree with it. Adding members makes it speak less often and moves the hit rate by less than one standard error. The strong call is within one standard error of all of them on three times the seconds.

A weighted fit (ridge regression of the outcome on the votes, fitted on the first 60%, "confident" being the top fifth of its scores there) did no better:

| Fit | First 60%, confident | Last 40%, all | Last 40%, confident | Live 11-27, confident | Live 11-28, confident |
|---|---|---|---|---|---|
| The sixteen tiles | 53.3% | 51.9% ± 1.3 | 52.4% ± 2.2 | 53.3% ± 7.3 | 47.2% ± 7.1 |
| All 380 settings | 59.5% | 51.4% ± 1.3 | 52.7% ± 2.1 | 50.6% ± 6.7 | 48.2% ± 6.4 |

The 380-setting fit is the pattern to remember: 59.5% where it was fitted, 52.7% afterwards. More freedom fitted more noise.

### More agreement, and more strong calls

The plain count of agreeing readings, last 40%:

| Net readings one way, of 16 | Right | Seconds |
|---|---|---|
| 16 | 55.6% ± 2.9 | 10,431 |
| 14 or 15 | 53.3% ± 2.8 | 10,749 |
| 12 or 13 | 51.2% ± 2.7 | 11,381 |
| 8 to 11 | 50.5% ± 2.0 | 21,133 |
| 4 to 7 | 50.2% ± 1.9 | 26,376 |
| 1 to 3 | 49.5% ± 2.8 | 10,348 |

Full agreement was right most often, and under twelve the count says nothing. On the first 60% full agreement was 52.5%, and on the live recordings 58.0% ± 10.0 and 50.7% ± 10.2, so the step from fourteen to sixteen is not established.

A strong call that follows other strong calls is no better than one alone. Counting strong calls the same way in the 30 seconds up to and including the call, last 40%:

| Strong calls in the last 30 s | Right | Live 11-27 | Live 11-28 |
|---|---|---|---|
| 1 | 54.9% ± 6.9 | | |
| 2 to 5 | 54.0% ± 3.5 | 52.2% ± 10.5 | 51.0% ± 10.4 |
| 6 to 15 | 55.3% ± 3.0 | 55.6% ± 8.7 | 49.6% ± 8.6 |
| 16 to 30 | 50.2% ± 7.4 | 52.3% ± 13.8 | 45.7% ± 14.1 |

A call that has been strong for most of the last half minute was the worst row on the base recording and on the second live one. This agrees with the earlier finding on two strong calls in a row.

Two markets agreeing looked better on the base recording and did not hold up. A strong call on BTC or ZEC while the other was strong the same way was right 57.0% ± 4.6; one alone, 52.9% ± 2.5. On the live recordings, with five coins, a strong call with at least one other coin strong the same way was 54.8% ± 9.5 against 53.0% ± 10.3 alone, then 48.3% ± 9.7 against 50.7% ± 9.9.

### Before a large move

A large move is one of the largest 5% of 30 second moves of its market, with the size learned on the first 60%: 10.1 basis points on BTC, 25.3 on ZEC. Looking back from the large moves of the last 40% (about 216 separate looks):

| Reading | Right before a large move | Spoke before | Right over all seconds |
|---|---|---|---|
| 60 s breakout | 63.9% ± 6.9 | 18.6% | 55.0% ± 2.5 |
| Strong call | 61.3% ± 6.3 | 23.3% | 54.4% ± 2.2 |
| Any call | 56.3% ± 4.2 | 100% | 51.6% ± 1.3 |
| 5 s momentum | 55.9% ± 4.2 | 99.9% | 51.8% ± 1.3 |
| 60 s momentum | 53.7% ± 4.2 | 100% | 51.0% ± 1.3 |

These are not usable figures. The error bars allow for the calls before large moves coming in runs of uneven length: a reading that speaks through one long volatile stretch has had one long look, not many. The seconds were picked by what followed them: a large move is a continuation more often than a small one is, so any trend reading scores higher when only large outcomes are counted. On the live recordings the strong call before a large move was right 45.9% ± 23.6 and 55.6% ± 21.1, and the breakout 43.7% ± 24.9 and 66.7% ± 23.4, on 14 and 25 looks.

The usable form of the question is what can be seen beforehand. Volatility over the last 30 seconds, cut into fifths on the first 60%:

| Volatility fifth | Followed by a large move | Strong call right |
|---|---|---|
| Calmest | 1.6% | 57.1% ± 3.5 |
| 2 | 2.0% | 53.8% ± 4.9 |
| 3 | 2.2% | 53.1% ± 5.6 |
| 4 | 5.1% | 52.1% ± 5.5 |
| Most volatile | 17.4% | 52.6% ± 4.9 |

Volatility says how large the next move is likely to be: eleven times as many large moves follow the most volatile fifth as the calmest. It does not say which way, and the strong call was, if anything, better when the market was calm. On the live recordings the cut-offs are those recordings' own, and the fifths show no pattern.

### Volume and the order book

The Jupiter oracle stream carries a price and the oracle's time for each market, about twice a second. It has no volume and no order book: the 1000x and pool markets are priced by the oracle. Jupiter's catalogs give open interest and 24 hour volume for each market every few seconds, and its order-book Perps markets give a best bid and ask. None of that was in these recordings.

The base capture does hold Coinbase's best bid and ask for BTC and ZEC beside the oracle ticks. Each book reading's direction was scored against the oracle's move over the next 3 to 30 seconds, last 40%. The oracle's ticks reached the recorder a median 0.21 seconds after the oracle's own time, and the book is placed on the recorder's clock with that allowed for.

| Book reading | 3 s | 5 s | 10 s | 30 s | 3 s, after a 2 s wait | 30 s, after a 2 s wait |
|---|---|---|---|---|---|---|
| Book's own change over 2 s | 62.0% | 59.7% | 56.9% | 53.9% | 53.6% | 51.2% |
| Size at the bid against size at the ask | 57.4% | 56.5% | 55.0% | 52.4% | 53.5% | 51.1% |
| Book above or below its usual distance from the oracle | 57.2% | 55.8% | 54.2% | 52.9% | 51.2% | 50.9% |

Standard errors are 0.4 points at 3 seconds and 1.3 at 30. The book leads: Coinbase moves, and the oracle follows within seconds. An order on the 1000x page fills at an oracle price about two seconds later, and by then most of the lead is spent. With the book held back one second, as a slower connection would have it, its own change still called the next 3 seconds 55.7% of the time, and the distance from the oracle fell under 50%. The lead is about a second long.

Beside the call, over 30 seconds:

| Seconds | Right | Share of seconds | Mean move the call's way | After a 2 s wait |
|---|---|---|---|---|
| Strong call | 54.4% ± 2.2 | 20.0% | +0.90 bp | 51.8%, +0.50 bp |
| Strong call, book agrees | 56.9% ± 3.1 | 9.6% | +1.43 bp | 52.5%, +0.62 bp |
| Strong call, book disagrees | 52.4% ± 2.9 | 10.2% | +0.46 bp | 51.6%, +0.45 bp |
| Book far from its usual distance, alone | 58.2% ± 2.2 | 19.2% | +1.59 bp | 52.8%, +0.41 bp |
| Book far, and a strong call the same way | 61.3% ± 5.9 | 2.5% | +2.74 bp | 53.2%, +1.09 bp |

"Far" is the top fifth of the deviation on the first 60%. The book is the first input in this study that beats the price's own history at the moment it is read. What is left after the wait an order has is within two standard errors of the strong call alone. It was measured on two markets over 13 hours, and it is not in the window.

### One coin against another

The window's own call, with switching, scored per market:

| Recording | Market | Hours | Strong call right | Strong calls |
|---|---|---|---|---|
| Base (rates and tiles chosen on it) | BTC | 33.2 | 54.8% ± 1.4 | 39,702 |
| | ZEC | 33.2 | 52.4% ± 1.8 | 24,071 |
| Live, both days | HYPE | 1.5 | 57.1% ± 8.3 | 1,095 |
| | ZEC | 1.5 | 50.4% ± 6.6 | 1,745 |
| | ETH | 1.5 | 49.4% ± 7.3 | 1,414 |
| | BTC | 1.5 | 48.9% ± 7.2 | 1,445 |
| | SOL | 1.5 | 48.8% ± 8.6 | 1,023 |

BTC against ZEC on the base recording is 1.1 standard errors apart (p = 0.55 after allowing for two markets compared), and that recording is the one the rates were chosen on. On the live recordings no coin is distinguishable from the others; the highest of five is always somewhere, and HYPE's lead is 0.8 standard errors.

A strong call is made on about one second in five, and 30 of them make one independent look. To tell two coins two points apart with error bars of 0.7 points takes about 5,000 looks per coin, which is about nine days of ticks. A continuous recording of every Jupiter 1000x and Perps market, with Coinbase's book and trades beside them, was started on 2026-11-28 to supply that; `research/scripts/scalp_1s_coins.py` reads its oracle files directly.

## Slope ladder

For each window, the share of seconds on which following the slope's sign was right over the next 30 seconds, then the same when the slope's second derivative agreed with it ("steepening") and when it disagreed ("fading"). Train, validation, held-out.

| Window | Slope | Steepening | Fading |
|---|---|---|---|
| 5 s | 51.5%, 51.5%, 52.1% | 52.5%, 52.7%, 53.4% | 50.5%, 50.5%, 50.8% |
| 10 s | 50.9%, 50.8%, 51.5% | 51.8%, 52.2%, 52.7% | 49.9%, 49.5%, 50.4% |
| 20 s | 50.2%, 50.0%, 50.2% | 50.8%, 50.9%, 51.0% | 49.5%, 49.2%, 49.3% |
| 30 s | 49.8%, 50.0%, 50.3% | 50.0%, 50.5%, 50.6% | 49.7%, 49.4%, 50.0% |
| 60 s | 50.7%, 50.9%, 51.5% | 49.5%, 50.6%, 51.2% | 51.9%, 51.3%, 51.8% |
| 5 min | 49.3%, 49.2%, 51.5% | 50.2%, 49.7%, 51.5% | 48.4%, 48.7%, 51.5% |

A short slope that is still steepening is the useful case. At 60 seconds the pattern flips, by a small margin. The 5 minute slope carried no consistent information about the next 30 seconds.

### Time before a reversal

A run is the time a window's slope keeps one sign. Only runs with both ends inside a continuous stretch are counted. Base recording, both markets together.

| Window | Runs | Average | Median | 90th percentile | Longest |
|---|---|---|---|---|---|
| 5 s | 40,764 | 5.9 s | 4 s | 12 s | 72 s |
| 10 s | 21,541 | 11.1 s | 9 s | 23 s | 100 s |
| 20 s | 11,348 | 21.0 s | 17 s | 42 s | 188 s |
| 30 s | 7,695 | 30.9 s | 25 s | 62 s | 253 s |
| 60 s | 3,846 | 61.7 s | 48 s | 127 s | 446 s |
| 5 min | 802 | 287 s | 239 s | 561 s | 1,616 s |

The average run is about one window long at every scale. Down-runs were a little longer than up-runs (6.8 s against 5.4 s for BTC's 5 second slope, 310 s against 274 s for its 5 minute slope; closer for ZEC). There is no hidden cycle in these figures: a slope fitted over W seconds changes sign about every W seconds on a random walk too. The table is a baseline for reading the live "held" column, not a timer for the next turn.

## What a 30 second call is worth at 1000x

The page's payout is lopsided. Losses are linear in the adverse move. Wins are zero inside the first 0.2 basis points and reduced beyond it, and closing costs 2% of collateral at 1000x. Net result as a share of collateral, from the saved frontend arithmetic:

| Move | In your favour | Against you |
|---|---|---|
| 1 bp | −0.4% | −12% |
| 2 bp | +4.2% | −22% |
| 3 bp | +10.4% | −32% |
| 5 bp | +24.7% | −52% |
| 8 bp | +48.4% | −82% |
| 10 bp | +64.9% | −100% (liquidated at 9.8 bp) |
| 20 bp | +149.9% | −100% |

For equal-sized moves, breaking even needs a hit rate of 84% at 2 basis points, 76% at 3, 68% at 5, 63% at 8 and 61% at 10. A 1 basis point win cannot cover the close fee at any hit rate.

Following the vote, one decision every 30 seconds, filled two seconds later, held 30 seconds, closed two seconds late, liquidated if the observed path touched the boundary:

| Sample | Rule | Trades | Mean result | Winners | Liquidated |
|---|---|---|---|---|---|
| Held-out (BTC, ZEC) | Any call | 1,528 | −5.3% ± 2.1 | 42% | 20% |
| Held-out | Strong calls only | 569 | +0.7% ± 3.8 | 44% | 17% |
| Held-out | Always long | 1,596 | −7.9% ± 2.3 | 39% | 21% |
| Held-out | Always short | 1,596 | −9.5% ± 1.8 | 42% | 22% |
| Live (five markets) | Any call | 400 | −5.6% ± 2.7 | 42% | 8% |
| Live | Strong calls only | 115 | +4.6% ± 6.2 | 51% | 7% |

Strong calls did better than blind entries and their mean is within one standard error of zero on both samples. This is an observed-path simulation on oracle ticks: moves between ticks are unknown, and the two second fill delay is the documentation's figure, not a measurement.

## The 30 second range

The cone on the chart scales the last 30 seconds' 1s volatility by √30. In the first 80% of the base recording, 68% of 30 second moves ended within 1.39 times that figure and 90% within 2.67 times. On the held-out slice those bands held 68.6% and 90.5% of moves. On the live recording they held 62.2% and 83.0%: the range was too narrow that day.

## Limits

- **Two days.** The base recording covers 33 hours of two markets and the live one 43 minutes of five. Persistence at this scale may depend on the session and on how the oracle aggregates venues.
- **The held-out slice was seen.** Only the live recording is untouched, and it cannot confirm a three point edge by itself.
- **Selection.** About twenty families and seventy parameter sets were tried when the tiles were chosen, and a family needed only to beat 50% on two slices to earn a tile. The window now picks among 380 settings as it runs, which is more selection, not less: the best of many noisy rates overstates itself. A reading with no information passes that rule about one time in four, and no correction for the number of tries was applied. The base figures, including the ones the window quotes, are therefore optimistic.
- **Oracle prices, not fills.** Opens and closes fill at a later oracle price with no price limit.
- **Overlapping seconds.** Error bars assume one independent observation per 30 seconds, which is approximate. The follow-up section also counts two markets calling in the same second as one observation; the earlier tables do not, and their bars are narrower for it.
- **The order book was Coinbase's, for two markets, over 13 scored hours.** Its lead over the oracle is a fact about that venue and those hours. Nothing was measured on fills.
- **Many questions, one recording.** The follow-up section reads the same last 40% five more ways. A row that stands out among dozens is expected by chance.
- **No costs beyond the page formula.** Network fees, rent and the wait for queued profit are left out.
- **One horizon.** Only 30 seconds was studied.

## What would count as evidence

A fixed rule (strong call, or 60 second breakout with the grid agreeing), a fixed hold and exit, and a paper record of at least a few hundred independent calls on live ticks, scored with the payout formula above. The window's session score is a rough guide to that; it counts overlapping seconds.

## Reproduce

```sh
python -m research.scalp_1s_study --base ~/.local/state/oracle-leverage/dual-quotes \
  --live research/json/scalp-1s-20261127/ticks-live.jsonl.gz \
  --extra-live research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz --out research/json/scalp-1s-20261127 \
  --fixture extension/test/fixtures/1000x-scalp-parity.json --js extension/src/1000x/scalp-model-data.js \
  --experiments-js extension/src/1000x/scalp-experiments-data.js
python -m unittest research.tests.test_scalp_1s
```

The follow-up section:

```sh
python -m research.scalp_1s_questions --base ~/.local/state/oracle-leverage/dual-quotes \
  --live research/json/scalp-1s-20261127/ticks-live.jsonl.gz \
  --live research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz \
  --out research/json/scalp-1s-questions-20261128/summary.json
python -m research.scalp_1s_coins --ticks research/json/scalp-1s-20261127/ticks-live.jsonl.gz \
  --ticks research/json/scalp-1s-20261127/ticks-live-20261128.jsonl.gz \
  --out research/json/scalp-1s-questions-20261128/coins-live.json
python -m research.scalp_1s_coins --base ~/.local/state/oracle-leverage/dual-quotes \
  --out research/json/scalp-1s-questions-20261128/coins-base.json
python -m unittest research.tests.test_scalp_1s_questions
```

`research/json/scalp-1s-20261127/summary.json` holds every table of the earlier sections and the input hashes; `research/json/scalp-1s-questions-20261128/` holds the follow-up section's. `research/json/scalp-1s-20261127/model.json` holds the constants the extension ships. The feature definitions are in `research/scripts/scalp_1s_features.py` and are ported to `extension/src/1000x/scalp-indicators.js`, with a parity test on recorded bars.
